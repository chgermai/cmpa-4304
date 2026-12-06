"""Repository behavior: ordering, filters, lookups, counts."""

from pathlib import Path

import pytest

from backend.models import ProcedureDataError
from backend.repository import JsonProcedureRepository


def ids(procedures):
    return [p.id for p in procedures]


def test_list_is_in_numeric_id_order(repo):
    assert ids(repo.list()) == ["rb-1", "rb-2", "rb-9", "rb-10"]


def test_filter_by_category_is_case_insensitive(repo):
    assert ids(repo.list(category="routing")) == ["rb-1", "rb-10"]


def test_filter_by_severity(repo):
    assert ids(repo.list(severity="HIGH")) == ["rb-1"]


def test_filters_combine(repo):
    assert ids(repo.list(category="Switching", severity="Medium")) == ["rb-2"]


def test_unknown_filter_value_returns_empty(repo):
    assert repo.list(category="Nope") == []


def test_get(repo):
    assert repo.get("rb-9").title == "Multicast Loss"
    assert repo.get("rb-99") is None


def test_categories_and_count(repo):
    assert [(c.name, c.count) for c in repo.categories()] == [("Routing", 2), ("Switching", 2)]
    assert repo.count() == 4


def test_json_repository_loads_real_file():
    path = Path(__file__).resolve().parent.parent / "data" / "procedures.json"
    repo = JsonProcedureRepository(path)
    assert repo.count() == sum(c.count for c in repo.categories()) > 0


def test_json_repository_fails_loudly_on_bad_file(tmp_path):
    bad = tmp_path / "procedures.json"
    bad.write_text('[{"id": "rb-01"}]')
    with pytest.raises(ProcedureDataError):
        JsonProcedureRepository(bad)
