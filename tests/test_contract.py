"""Repository contract: the same assertions run against every implementation.

- json:   JsonProcedureRepository on data/procedures.json (always runs)
- oracle: OracleProcedureRepository on the real database (marker `oracle`;
          skipped unless RUNBOOK_DB_USER, RUNBOOK_DB_PASSWORD, RUNBOOK_DB_DSN
          are set). Seed it first: python -m backend.db.seed --yes

The parity tests at the end also require the database to hold exactly the
contents of data/procedures.json.
"""

from pathlib import Path

import pytest

from backend.repository import JsonProcedureRepository, procedure_sort_key
from backend.search import score, tokenize

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "procedures.json"


def json_repository(synonyms=None):
    return JsonProcedureRepository(DATA_FILE, synonyms)


def oracle_repository(synonyms=None):
    from backend.config import load_database_settings
    from backend.db.oracle_repository import OracleProcedureRepository

    return OracleProcedureRepository(load_database_settings(), synonyms=synonyms)


@pytest.fixture(params=["json", pytest.param("oracle", marks=pytest.mark.oracle)])
def repository(request):
    repo = json_repository() if request.param == "json" else oracle_repository()
    yield repo
    repo.close()


def ids(results):
    return [p.id for p in results.items]


def test_health(repository):
    health = repository.health()
    assert health.repository == repository.kind
    assert health.database == ("not_used" if repository.kind == "json" else "ok")
    assert health.procedures == sum(c.count for c in repository.categories()) > 0


def test_default_list_is_numeric_id_order(repository):
    results = repository.list(limit=100)
    assert results.total == repository.health().procedures
    assert results.items == sorted(results.items, key=procedure_sort_key)
    assert len(repository.list().items) == min(20, results.total)


def test_pagination_slices_the_same_ordering(repository):
    everything = repository.list(limit=100).items
    page = repository.list(limit=2, offset=1)
    assert page.items == everything[1:3] and page.total == len(everything)
    assert repository.list(offset=10_000).items == []


def test_category_filter_is_exact_and_case_insensitive(repository):
    for category in repository.categories():
        results = repository.list(category=category.name.upper(), limit=100)
        assert results.total == category.count
        assert {p.category for p in results.items} == {category.name}
    assert repository.list(category="No such category").total == 0


def test_severity_filter(repository):
    for severity in {p.severity for p in repository.list(limit=100).items}:
        results = repository.list(severity=severity.lower(), limit=100)
        assert results.total > 0 and {p.severity for p in results.items} == {severity}


@pytest.mark.parametrize("q", ["bgp", "bgp provider", "MULTICAST", "port"])
def test_search_matches_every_word_and_ranks(repository, q):
    results = repository.list(q=q, limit=100)
    tokens = tokenize(q)
    scores = [score(p, tokens) for p in results.items]
    assert all(s > 0 for s in scores)
    assert scores == sorted(scores, reverse=True)


def test_get(repository):
    first = repository.list(limit=1).items[0]
    assert repository.get(first.id) == first
    assert repository.get("rb-0") is None


# --- parity: the database holds exactly data/procedures.json ------------------

PARITY_QUERIES = [
    {},
    {"limit": 100},
    {"q": "bgp", "limit": 100},
    {"q": "bgp provider"},
    {"category": "BGP & Routing"},
    {"severity": "high", "limit": 5, "offset": 2},
]


@pytest.mark.oracle
@pytest.mark.parametrize("query", PARITY_QUERIES)
def test_oracle_matches_json(query):
    json_repo, oracle_repo = json_repository(), oracle_repository()
    try:
        assert oracle_repo.list(**query) == json_repo.list(**query)
    finally:
        oracle_repo.close()


@pytest.mark.oracle
def test_oracle_matches_json_records_and_categories():
    json_repo, oracle_repo = json_repository(), oracle_repository()
    try:
        assert oracle_repo.categories() == json_repo.categories()
        for procedure in json_repo.list(limit=100).items:
            assert oracle_repo.get(procedure.id) == procedure
    finally:
        oracle_repo.close()


# --- synonym search: same results from both data sources -----------------------

SYNONYM_QUERIES = ["bouncing", "cert", "packet size", "reboot", "internet down", "bgp provider", "bgp"]


@pytest.mark.parametrize("q", SYNONYM_QUERIES)
def test_synonym_search_matches_shared_search(repository, q):
    """With synonyms, each repository returns exactly what search() gives."""
    from backend.search import search
    from backend.synonyms import load_synonyms

    synonyms = load_synonyms()
    expanded = json_repository(synonyms) if repository.kind == "json" else oracle_repository(synonyms)
    try:
        everything = repository.list(limit=100).items
        assert expanded.list(q=q, limit=100).items == search(everything, q, synonyms)
    finally:
        expanded.close()


@pytest.mark.oracle
@pytest.mark.parametrize("q", SYNONYM_QUERIES)
def test_oracle_matches_json_with_synonyms(q):
    from backend.synonyms import load_synonyms

    synonyms = load_synonyms()
    json_repo, oracle_repo = json_repository(synonyms), oracle_repository(synonyms)
    try:
        assert oracle_repo.list(q=q, limit=100) == json_repo.list(q=q, limit=100)
    finally:
        oracle_repo.close()
