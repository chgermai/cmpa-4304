"""schema / seed / check command-line tools, without a database.

oracledb.connect is replaced in every test, so nothing can reach a real
database even if RUNBOOK_DB_* variables happen to be set.
"""

import json

import oracledb
import pytest

from backend.db import check, connection, schema, seed
from backend.db.oracle_repository import COLUMNS
from tests.conftest import FIXTURE, make

SECRET_HOST = "secret-host.example.invalid"
DB_ENV = {
    "RUNBOOK_DB_USER": "runbook_app",
    "RUNBOOK_DB_PASSWORD": "pw-not-printed",
    "RUNBOOK_DB_DSN": f"(description=(host={SECRET_HOST}))",
}


@pytest.fixture(autouse=True)
def no_real_connect(monkeypatch):
    def refuse(**kwargs):
        raise AssertionError("tests must not connect to a database")

    monkeypatch.setattr(oracledb, "connect", refuse)
    for name in DB_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def db_env(monkeypatch):
    for name, value in DB_ENV.items():
        monkeypatch.setenv(name, value)


def assert_safe(text):
    assert SECRET_HOST not in text and "pw-not-printed" not in text


# --- schema -------------------------------------------------------------------


def test_schema_file_splits_into_one_plsql_block():
    [block] = schema.split_blocks(schema.SCHEMA_FILE.read_text())
    assert block.startswith("DECLARE") and block.endswith("END;")
    assert "CREATE TABLE procedures" in block
    for name in ("keywords", "checks", "resolution", "escalate_if"):
        assert f"CHECK ({name} IS JSON)" in block


def test_schema_columns_match_model():
    text = schema.SCHEMA_FILE.read_text()
    for column in COLUMNS:
        assert f"\n            {column} " in text


def test_schema_requires_yes(capsys):
    assert schema.main([]) == 2
    assert "--yes" in capsys.readouterr().out


# --- check --------------------------------------------------------------------


def test_check_names_missing_variables(capsys):
    assert check.main() == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL: ") and "RUNBOOK_DB_PASSWORD" in out


def test_check_connection_failure_is_safe(db_env, monkeypatch, capsys):
    def fail(**kwargs):
        raise oracledb.DatabaseError(f"DPY-6005: cannot connect (host={SECRET_HOST})")

    monkeypatch.setattr(oracledb, "connect", fail)
    assert check.main() == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL: cannot connect")
    assert_safe(out)


def test_safe_message_hints():
    class Detail:
        full_code = "ORA-00942"

    assert "schema --yes" in connection.safe_message(oracledb.DatabaseError(Detail()))


# --- seed ---------------------------------------------------------------------


def test_seed_requires_yes_and_does_not_connect(capsys):
    assert seed.main([]) == 2
    assert "Validated" in capsys.readouterr().out


def test_seed_refuses_invalid_file(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('[{"id": "rb-1"}]')
    assert seed.main(["--yes", "--file", str(bad)]) == 1
    assert capsys.readouterr().out.startswith("FAIL: ")


def test_merge_sql_uses_binds_only():
    assert "MERGE INTO procedures" in seed.SQL_MERGE
    for column in COLUMNS:
        assert f":{column} AS {column}" in seed.SQL_MERGE


def test_plan_splits_inserts_updates_unchanged_extra():
    changed = make("rb-2", "Port Errors CHANGED", "Switching", "Medium", "x", ["crc"])
    existing = {p.id: p for p in FIXTURE if p.id != "rb-1"}
    existing["rb-2"] = changed
    existing["rb-77"] = make("rb-77", "Old", "Routing", "Low", "y", [])
    inserts, updates, unchanged, extra = seed.plan(FIXTURE, existing)
    assert [p.id for p in inserts] == ["rb-1"]
    assert [p.id for p in updates] == ["rb-2"]
    assert sorted(p.id for p in unchanged) == ["rb-10", "rb-9"]
    assert extra == ["rb-77"]


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, **binds):
        self.conn.rows_result = self.conn.existing_rows

    def fetchall(self):
        return self.conn.rows_result

    def setinputsizes(self, **sizes):
        self.conn.sizes = sizes

    def executemany(self, sql, rows):
        self.conn.merged = (sql, rows)


class FakeConnection:
    def __init__(self, existing_rows):
        self.existing_rows, self.merged, self.committed, self.closed = existing_rows, None, False, False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True


def test_seed_merges_changed_rows_and_reports(db_env, monkeypatch, tmp_path, capsys):
    data = tmp_path / "procedures.json"
    data.write_text(json.dumps([p.model_dump() for p in FIXTURE]))
    rb1 = next(p for p in FIXTURE if p.id == "rb-1")
    existing = [tuple(json.dumps(v) if isinstance(v, list) else v for v in (rb1.model_dump()[c] for c in COLUMNS))]
    fake = FakeConnection(existing)
    monkeypatch.setattr(oracledb, "connect", lambda **kwargs: fake)

    assert seed.main(["--yes", "--file", str(data)]) == 0
    out = capsys.readouterr().out
    assert "OK: 3 inserted, 0 updated, 1 unchanged" in out
    sql, rows = fake.merged
    assert sql == seed.SQL_MERGE and sorted(r["id"] for r in rows) == ["rb-10", "rb-2", "rb-9"]
    assert json.loads(rows[0]["keywords"]) and isinstance(rows[0]["keywords"], str)
    assert set(fake.sizes) == {"keywords", "checks", "resolution", "escalate_if"}
    assert fake.committed and fake.closed
    assert_safe(out)
