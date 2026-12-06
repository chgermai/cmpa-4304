"""Repository behavior: ordering, filters, lookups, counts."""

import typing
from pathlib import Path

import pytest

from backend.models import ProcedureDataError
from backend.repository import (
    InMemoryProcedureRepository,
    JsonProcedureRepository,
    ProcedureRepository,
)


def ids(results):
    return [p.id for p in results.items]


def test_list_is_in_numeric_id_order(repo):
    assert ids(repo.list()) == ["rb-1", "rb-2", "rb-9", "rb-10"]


def test_filter_by_category_is_case_insensitive(repo):
    assert ids(repo.list(category="routing")) == ["rb-1", "rb-10"]


def test_filter_by_severity(repo):
    assert ids(repo.list(severity="HIGH")) == ["rb-1"]


def test_filters_combine(repo):
    assert ids(repo.list(category="Switching", severity="Medium")) == ["rb-2"]


def test_unknown_filter_value_returns_empty(repo):
    assert repo.list(category="Nope").items == []


def test_get(repo):
    assert repo.get("rb-9").title == "Multicast Loss"
    assert repo.get("rb-99") is None


def test_categories_and_count(repo):
    assert [(c.name, c.count) for c in repo.categories()] == [("Routing", 2), ("Switching", 2)]
    health = repo.health()
    assert (health.repository, health.database, health.procedures) == ("json", "not_used", 4)
    assert health.available


def test_json_repository_loads_real_file():
    path = Path(__file__).resolve().parent.parent / "data" / "procedures.json"
    repo = JsonProcedureRepository(path)
    assert repo.health().procedures == sum(c.count for c in repo.categories()) > 0


def test_json_repository_fails_loudly_on_bad_file(tmp_path):
    bad = tmp_path / "procedures.json"
    bad.write_text('[{"id": "rb-01"}]')
    with pytest.raises(ProcedureDataError):
        JsonProcedureRepository(bad)


@pytest.mark.parametrize("cls", [ProcedureRepository, InMemoryProcedureRepository])
def test_annotations_resolve_despite_list_method(cls):
    # The `list` method must not shadow the builtin in annotations. Python
    # 3.12 evaluates them at import; reading them forces the same on 3.14.
    for name in ("list", "categories", "get", "health"):
        typing.get_type_hints(getattr(cls, name))


def test_list_searches_ranks_and_pages(repo):
    results = repo.list(q="bgp")
    assert ids(results) == ["rb-1", "rb-10", "rb-2"] and results.total == 3
    page = repo.list(q="bgp", limit=1, offset=1)
    assert ids(page) == ["rb-10"] and page.total == 3


def test_empty_filter_strings_mean_no_filter(repo):
    assert repo.list(category="", severity="").total == 4
