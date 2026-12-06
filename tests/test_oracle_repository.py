"""OracleProcedureRepository against a fake pool: no database connection.

The fake cursor understands the repository's SQL constants and applies the
binds to the fixture rows, so these tests check row mapping, bind usage,
parity with the JSON repository, and that failures become 503s without
leaking connection details. Real-database tests are in test_contract.py.
"""

import json
import logging

import oracledb
import pytest
from fastapi.testclient import TestClient

from backend.config import DatabaseSettings, load_settings
from backend.db import oracle_repository as orm
from backend.db.oracle_repository import COLUMNS, OracleProcedureRepository
from backend.main import create_app
from backend.repository import DatabaseUnavailable, InMemoryProcedureRepository
from tests.conftest import FIXTURE

SECRET_HOST = "secret-host.example.invalid"
SETTINGS = DatabaseSettings(user="runbook_app", password="pw-not-logged", dsn=f"(description=(host={SECRET_HOST}))")


def to_row(p):
    data = p.model_dump()
    return tuple(json.dumps(data[c]) if isinstance(data[c], list) else data[c] for c in COLUMNS)


class FakeCursor:
    def __init__(self, rows, calls):
        self.rows, self.calls, self.result = rows, calls, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, **binds):
        self.calls.append((sql, binds))
        rows = self.rows
        if sql == orm.SQL_LIST:
            cat, sev = binds["category"], binds["severity"]
            self.result = [r for r in rows if (cat is None or r[2].upper() == cat.upper())
                           and (sev is None or r[3].upper() == sev.upper())]
        elif sql == orm.SQL_GET:
            self.result = [r for r in rows if r[0] == binds["id"]]
        elif sql == orm.SQL_CATEGORIES:
            counts = {}
            for r in rows:
                counts[r[2]] = counts.get(r[2], 0) + 1
            self.result = list(counts.items())
        elif sql == orm.SQL_COUNT:
            self.result = [(len(rows),)]
        else:
            raise AssertionError("unexpected SQL")

    def fetchall(self):
        return list(self.result)

    def fetchone(self):
        return self.result[0] if self.result else None


class FakeConnection:
    def __init__(self, pool):
        self.pool = pool

    def cursor(self):
        return FakeCursor(self.pool.rows, self.pool.calls)

    def close(self):
        self.pool.released += 1


class FakePool:
    def __init__(self, rows, fail=None):
        self.rows, self.fail, self.calls = rows, fail, []
        self.acquired = self.released = 0
        self.closed = False

    def acquire(self):
        if self.fail:
            raise self.fail
        self.acquired += 1
        return FakeConnection(self)

    def close(self, force=False):
        self.closed = True


def connect_error():
    return oracledb.DatabaseError(f"DPY-6005: cannot connect to database (host={SECRET_HOST})")


@pytest.fixture
def pool():
    return FakePool([to_row(p) for p in FIXTURE])


@pytest.fixture
def oracle(pool):
    return OracleProcedureRepository(SETTINGS, pool_factory=lambda: pool)


QUERIES = [
    {},
    {"q": "bgp"},
    {"q": "BGP peer"},
    {"category": "routing"},
    {"severity": "TBD", "category": "Switching"},
    {"q": "bgp", "limit": 1, "offset": 1},
    {"category": "Nope"},
]


@pytest.mark.parametrize("query", QUERIES)
def test_list_matches_json_repository(oracle, repo, query):
    assert oracle.list(**query) == repo.list(**query)


def test_get_categories_health_match_json_repository(oracle, repo):
    assert oracle.get("rb-9") == repo.get("rb-9")
    assert oracle.get("rb-99") is None
    assert oracle.categories() == repo.categories()
    health = oracle.health()
    assert (health.repository, health.database, health.procedures) == ("oracle", "ok", 4)


def test_values_are_bound_not_built_into_sql(oracle, pool):
    oracle.list(category="Routing'; DROP TABLE procedures --", severity="High")
    oracle.get("rb-1")
    for sql, binds in pool.calls:
        assert sql in (orm.SQL_LIST, orm.SQL_GET)
        assert "DROP" not in sql and "rb-1" not in sql
    assert pool.calls[0][1] == {"category": "Routing'; DROP TABLE procedures --", "severity": "High"}
    assert pool.calls[1][1] == {"id": "rb-1"}


def test_empty_filters_bind_null(oracle, pool):
    oracle.list(category="", severity=None)
    assert pool.calls[0][1] == {"category": None, "severity": None}


def test_pool_is_lazy_released_and_closed(pool):
    created = []
    repo = OracleProcedureRepository(SETTINGS, pool_factory=lambda: created.append(1) or pool)
    assert created == []
    repo.get("rb-1")
    repo.categories()
    assert created == [1] and pool.acquired == pool.released == 2
    repo.close()
    assert pool.closed


def test_unreachable_database_raises_and_logs_code_only(caplog):
    repo = OracleProcedureRepository(SETTINGS, pool_factory=lambda: FakePool([], fail=connect_error()))
    with caplog.at_level(logging.ERROR, logger="backend"):
        for call in (lambda: repo.list(), lambda: repo.get("rb-1"), repo.categories):
            with pytest.raises(DatabaseUnavailable):
                call()
    assert "Oracle connection failed" in caplog.text
    assert SECRET_HOST not in caplog.text and "pw-not-logged" not in caplog.text


def test_health_reports_unreachable_without_raising():
    repo = OracleProcedureRepository(SETTINGS, pool_factory=lambda: FakePool([], fail=connect_error()))
    health = repo.health()
    assert (health.database, health.procedures, health.available) == ("unreachable", None, False)


def test_error_code_never_returns_message():
    assert orm.error_code(connect_error()) == "DatabaseError"
    assert SECRET_HOST not in orm.error_code(connect_error())


def test_app_with_oracle_settings_starts_and_returns_503_when_db_down(monkeypatch, caplog):
    def failing_pool(settings):
        raise connect_error()

    monkeypatch.setattr(orm, "create_pool", failing_pool)
    settings = load_settings({
        "RUNBOOK_REPOSITORY": "oracle",
        "RUNBOOK_DB_USER": "runbook_app",
        "RUNBOOK_DB_PASSWORD": "pw-not-logged",
        "RUNBOOK_DB_DSN": f"(description=(host={SECRET_HOST}))",
    })
    with caplog.at_level(logging.INFO, logger="backend"):
        with TestClient(create_app(settings)) as client:
            health = client.get("/api/v1/health")
            listing = client.get("/api/v1/procedures")
    assert health.status_code == 503 and health.json()["database"] == "unreachable"
    assert listing.status_code == 503 and listing.json()["error"]["code"] == "database_unavailable"
    for text in (health.text, listing.text, caplog.text):
        assert SECRET_HOST not in text and "pw-not-logged" not in text


def test_json_repository_is_still_the_default():
    with TestClient(create_app(load_settings({}))) as client:
        body = client.get("/api/v1/health").json()
    assert (body["repository"], body["database"]) == ("json", "not_used")


def test_inmemory_and_oracle_share_kind_names():
    assert InMemoryProcedureRepository.kind == "json" and OracleProcedureRepository.kind == "oracle"
