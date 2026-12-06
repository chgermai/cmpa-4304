"""HTTP tests for every endpoint, run against the fixture dataset."""

import logging

import pytest
from fastapi.testclient import TestClient

from backend.config import load_settings
from backend.dependencies import get_repository
from backend.main import create_app
from backend.models import ProcedureDataError
from backend.repository import DatabaseUnavailable, RepositoryHealth

API = "/api/v1"


def settings(**env):
    return load_settings({k.upper(): v for k, v in env.items()})


@pytest.fixture
def client(repo):
    with TestClient(create_app(settings(), repository=repo)) as c:
        yield c


def ids(response):
    return [item["id"] for item in response.json()["items"]]


def assert_error(response, status, code):
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    return body["error"]


# --- health -------------------------------------------------------------------


def test_health(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "procedures": 4,
        "version": "1.0.0",
        "repository": "json",
        "database": "not_used",
    }


# --- categories ---------------------------------------------------------------


def test_categories_with_counts(client):
    r = client.get(f"{API}/categories")
    assert r.status_code == 200
    assert r.json() == [{"name": "Routing", "count": 2}, {"name": "Switching", "count": 2}]


# --- list ---------------------------------------------------------------------


def test_list_defaults(client):
    r = client.get(f"{API}/procedures")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 4 and body["limit"] == 20 and body["offset"] == 0
    assert ids(r) == ["rb-1", "rb-2", "rb-9", "rb-10"]
    assert set(body["items"][0]) == {"id", "title", "category", "severity", "symptom"}


def test_list_total_matches_category_counts(client):
    total = client.get(f"{API}/procedures").json()["total"]
    assert total == sum(c["count"] for c in client.get(f"{API}/categories").json())


@pytest.mark.parametrize(
    "params, expected",
    [
        ({"category": "Routing"}, ["rb-1", "rb-10"]),
        ({"category": "routing"}, ["rb-1", "rb-10"]),
        ({"severity": "medium"}, ["rb-2"]),
        ({"category": "Switching", "severity": "TBD"}, ["rb-9"]),
        ({"category": "No such category"}, []),
        ({"severity": "Low"}, []),
    ],
)
def test_filters(client, params, expected):
    r = client.get(f"{API}/procedures", params=params)
    assert r.status_code == 200
    assert ids(r) == expected
    assert r.json()["total"] == len(expected)


def test_search_ranks_best_match_first(client):
    assert ids(client.get(f"{API}/procedures", params={"q": "bgp"})) == ["rb-1", "rb-10", "rb-2"]


def test_search_every_word_must_match(client):
    assert ids(client.get(f"{API}/procedures", params={"q": "BGP peer"})) == ["rb-1"]
    r = client.get(f"{API}/procedures", params={"q": "bgp zzz"})
    assert r.status_code == 200 and ids(r) == [] and r.json()["total"] == 0


def test_search_combines_with_filters(client):
    r = client.get(f"{API}/procedures", params={"q": "bgp", "category": "Switching"})
    assert ids(r) == ["rb-2"]


def test_pagination(client):
    r = client.get(f"{API}/procedures", params={"limit": 2, "offset": 1})
    assert ids(r) == ["rb-2", "rb-9"]
    assert (r.json()["total"], r.json()["limit"], r.json()["offset"]) == (4, 2, 1)
    r = client.get(f"{API}/procedures", params={"offset": 10})
    assert ids(r) == [] and r.json()["total"] == 4


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"limit": "abc"}])
def test_bad_pagination_is_422(client, params):
    error = assert_error(client.get(f"{API}/procedures", params=params), 422, "validation_error")
    assert error["details"][0]["location"].startswith("query.")


# --- detail -------------------------------------------------------------------


def test_get_procedure(client):
    r = client.get(f"{API}/procedures/rb-9")
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Multicast Loss"
    assert body["escalate_to"] == "TBD"  # returned unchanged, never filled in
    assert set(body) == {
        "id", "title", "category", "severity", "symptom",
        "keywords", "checks", "resolution", "escalate_if", "escalate_to",
    }


def test_missing_procedure_is_404(client):
    error = assert_error(client.get(f"{API}/procedures/rb-99"), 404, "procedure_not_found")
    assert "rb-99" in error["message"]


# --- errors and app setup -----------------------------------------------------


def test_unknown_route_uses_error_shape(client):
    assert_error(client.get(f"{API}/nope"), 404, "not_found")


def test_wrong_method_uses_error_shape(client):
    assert_error(client.post(f"{API}/procedures"), 405, "method_not_allowed")


def test_unexpected_error_is_500_without_details(repo):
    app = create_app(settings(), repository=repo)

    def broken():
        raise RuntimeError("secret internals")

    app.dependency_overrides[get_repository] = broken
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get(f"{API}/health")
    error = assert_error(r, 500, "internal_error")
    assert "secret" not in r.text and error["details"] is None


def test_docs_and_openapi(client):
    assert client.get("/api/docs").status_code == 200
    spec = client.get("/api/openapi.json").json()
    operation_ids = {op["operationId"] for path in spec["paths"].values() for op in path.values()}
    assert operation_ids == {"listProcedures", "getProcedure", "listCategories", "getHealth"}


def test_cors_off_by_default(client):
    r = client.get(f"{API}/health", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_allows_only_configured_origins(repo):
    app = create_app(settings(runbook_cors_origins="https://a.example, https://b.example"), repository=repo)
    with TestClient(app) as c:
        ok = c.get(f"{API}/health", headers={"Origin": "https://b.example"})
        other = c.get(f"{API}/health", headers={"Origin": "https://evil.example"})
    assert ok.headers["access-control-allow-origin"] == "https://b.example"
    assert "access-control-allow-origin" not in other.headers


def test_cors_wildcard_logs_warning(repo, caplog):
    with caplog.at_level(logging.WARNING, logger="backend"):
        create_app(settings(runbook_cors_origins="*"), repository=repo)
    assert "any website" in caplog.text


def test_bad_data_stops_startup(tmp_path):
    bad = tmp_path / "procedures.json"
    bad.write_text('[{"id": "rb-01"}]')
    app = create_app(settings(runbook_data_path=str(bad)))
    with pytest.raises(ProcedureDataError):
        with TestClient(app):
            pass


def test_static_files_served_only_when_enabled(repo):
    with TestClient(create_app(settings(), repository=repo)) as c:
        assert c.get("/").status_code == 404
    app = create_app(settings(runbook_serve_static="1"), repository=repo)
    with TestClient(app) as c:
        assert "Network Operations Runbook" in c.get("/").text
        assert c.get(f"{API}/health").status_code == 200  # API still wins over static
        assert c.get("/data/procedures.json").status_code == 404  # data is not public


# --- smoke test against the real data file ------------------------------------


def test_real_data_smoke():
    with TestClient(create_app(settings())) as c:
        assert c.get(f"{API}/procedures/rb-03").status_code == 200
        assert c.get(f"{API}/procedures", params={"q": "bgp"}).json()["total"] > 0


# --- database unavailable (fake repository; no real database) ----------------


class DownRepository:
    """Behaves like the Oracle repository when the database is unreachable."""

    kind = "oracle"

    def list(self, **kwargs):
        raise DatabaseUnavailable()

    def get(self, procedure_id):
        raise DatabaseUnavailable()

    def categories(self):
        raise DatabaseUnavailable()

    def health(self):
        return RepositoryHealth(repository="oracle", database="unreachable", procedures=None)

    def close(self):
        pass


@pytest.fixture
def down_client():
    with TestClient(create_app(settings(), repository=DownRepository())) as c:
        yield c


@pytest.mark.parametrize("path", ["/procedures", "/procedures/rb-1", "/categories"])
def test_database_unavailable_is_503(down_client, path):
    error = assert_error(down_client.get(API + path), 503, "database_unavailable")
    assert error["details"] is None


def test_health_reports_unreachable_database_as_503(down_client):
    r = down_client.get(f"{API}/health")
    assert r.status_code == 503
    assert r.json() == {
        "status": "unavailable",
        "procedures": None,
        "version": "1.0.0",
        "repository": "oracle",
        "database": "unreachable",
    }
