"""Bad procedure data must fail loudly, naming the record and field."""

import copy

import pytest

from backend.models import PROCEDURE_EXAMPLE, ProcedureDataError, parse_procedures


def record(**overrides):
    r = copy.deepcopy(PROCEDURE_EXAMPLE)
    r.update(overrides)
    return r


def problems_for(raw):
    with pytest.raises(ProcedureDataError) as info:
        parse_procedures(raw)
    return info.value.problems


def test_valid_record_parses():
    [p] = parse_procedures([record()])
    assert p.id == "rb-03"
    assert p.keywords[0] == "multicast"


def test_tbd_values_are_valid_and_unchanged():
    [p] = parse_procedures([record(severity="TBD", escalate_to="TBD", escalate_if=["TBD"])])
    assert (p.severity, p.escalate_to, p.escalate_if) == ("TBD", "TBD", ["TBD"])


def test_top_level_must_be_a_list():
    assert "top level must be a JSON array" in problems_for({"id": "rb-01"})[0]


def test_wrong_type_is_rejected():
    [problem] = problems_for([record(keywords="bgp")])
    assert "record 0 (rb-03)" in problem and "keywords" in problem


def test_number_is_not_coerced_to_string():
    [problem] = problems_for([record(severity=3)])
    assert "severity" in problem


def test_missing_field_is_rejected():
    r = record()
    del r["symptom"]
    [problem] = problems_for([r])
    assert "symptom" in problem and "Field required" in problem


def test_extra_field_is_rejected():
    [problem] = problems_for([record(owner="someone")])
    assert "owner" in problem


def test_blank_string_is_rejected():
    [problem] = problems_for([record(title="   ")])
    assert "title" in problem and "blank" in problem


def test_bad_id_format_is_rejected():
    [problem] = problems_for([record(id="03")])
    assert "id" in problem


def test_duplicate_id_is_rejected():
    [problem] = problems_for([record(), record()])
    assert "duplicate id 'rb-03'" in problem


def test_all_problems_are_reported_at_once():
    problems = problems_for([record(id="rb-01", title=""), record(id="rb-02", checks="x")])
    assert len(problems) == 2
    assert any("rb-01" in p for p in problems) and any("rb-02" in p for p in problems)
