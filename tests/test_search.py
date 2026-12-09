"""Unit tests for backend.search and backend.synonyms (no HTTP)."""

import json
from pathlib import Path

import pytest

from backend.repository import JsonProcedureRepository
from backend.search import score, search, tokenize
from backend.synonyms import DEFAULT_SYNONYMS_PATH, SynonymDataError, load_synonyms, parse_synonyms
from tests.conftest import make


def ids(procedures):
    return [p.id for p in procedures]


def test_tokenize():
    assert tokenize("  BGP   Peer ") == ["bgp", "peer"]
    assert tokenize(None) == []


def test_empty_query_returns_everything_in_order(repo):
    everything = repo.list(limit=100).items
    assert ids(search(everything, "")) == ids(everything)
    assert ids(search(everything, None)) == ids(everything)
    assert ids(search(everything, "   ")) == ids(everything)


def test_case_insensitive(repo):
    assert ids(search(repo.list(limit=100).items, "MULTICAST")) == ["rb-9"]


def test_substring_match(repo):
    assert ids(search(repo.list(limit=100).items, "multi")) == ["rb-9"]


def test_every_token_must_match(repo):
    assert set(ids(search(repo.list(limit=100).items, "bgp"))) == {"rb-1", "rb-2", "rb-10"}
    assert ids(search(repo.list(limit=100).items, "bgp peer")) == ["rb-1"]
    assert search(repo.list(limit=100).items, "bgp nothing-matches-this") == []


def test_ranking_title_then_keywords_then_symptom(repo):
    # rb-1: title + keyword, rb-10: keyword only, rb-2: symptom only.
    assert ids(search(repo.list(limit=100).items, "bgp")) == ["rb-1", "rb-10", "rb-2"]


def test_category_is_searched(repo):
    assert ids(search(repo.list(limit=100).items, "switching")) == ["rb-2", "rb-9"]


def test_ties_keep_input_order(repo):
    # "routing" only hits the category of rb-1 and rb-10, so both score 2
    # (symptom/category weight 1, doubled for an exact hit)
    # and keep the repository's id order.
    rb1, rb10 = repo.get("rb-1"), repo.get("rb-10")
    assert score(rb1, ["routing"]) == score(rb10, ["routing"]) == 2
    assert ids(search(repo.list(limit=100).items, "routing")) == ["rb-1", "rb-10"]


# --- synonym search ------------------------------------------------------------
# Run against the real procedures and the shipped synonym file, so they also
# catch a data or synonym edit that breaks an expected lookup.

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "procedures.json"
SYNONYMS = load_synonyms(DEFAULT_SYNONYMS_PATH)

# Recorded from the search before synonyms were added (commit bc40e94).
BGP_BEFORE_SYNONYMS = ["rb-27", "rb-01", "rb-28", "rb-29", "rb-05", "rb-12", "rb-16", "rb-18"]
ROUTING_BEFORE_SYNONYMS = ["rb-12", "rb-18", "rb-29", "rb-16", "rb-08", "rb-01", "rb-05", "rb-27", "rb-28"]


@pytest.fixture(scope="module")
def real():
    return JsonProcedureRepository(DATA_FILE).list(limit=100).items


def find(procedures, q):
    return ids(search(procedures, q, SYNONYMS))


@pytest.mark.parametrize(
    "q, expected",
    [
        ("bouncing", ["rb-29"]),  # flap group -> "unstable" in rb-29's title
        ("cert", ["rb-31"]),
        ("packet size", ["rb-33"]),  # whole-query phrase -> "large packets", "mtu", ...
        ("reboot", ["rb-29", "rb-22"]),  # rb-22 only through "restart"
    ],
)
def test_synonym_finds_procedure(real, q, expected):
    assert find(real, q) == expected


def test_synonyms_are_ignored_when_not_passed(real):
    assert ids(search(real, "bouncing")) == []
    assert ids(search(real, "packet size")) == []


def test_tokenize_keeps_whole_query_phrase_as_one_token():
    assert tokenize("Packet  Size", SYNONYMS) == ["packet size"]
    assert tokenize("internet down", SYNONYMS) == ["internet down"]
    assert tokenize("packet size", None) == ["packet", "size"]
    assert tokenize("packet loss today", SYNONYMS) == ["packet", "loss", "today"]


def test_only_whole_terms_are_expanded(real):
    # "bounc" is part of "bouncing" but not a term, so it has no synonyms.
    assert find(real, "bounc") == []


def test_exact_match_outranks_synonym_only_match(real):
    # rb-29 contains "reboot"; rb-22 only "restart" (a synonym), so rb-29 is first.
    assert find(real, "reboot")[0] == "rb-29"
    # rb-29 has both words as typed; rb-28 needs a synonym for "provider" but
    # has the higher score. Exact-token count wins.
    rb28, rb29 = (next(p for p in real if p.id == i) for i in ("rb-28", "rb-29"))
    tokens = tokenize("bgp provider", SYNONYMS)
    assert score(rb28, tokens, SYNONYMS) > score(rb29, tokens, SYNONYMS)
    assert find(real, "bgp provider") == ["rb-01", "rb-29", "rb-28"]


def test_exact_hit_beats_higher_scoring_synonym_hits():
    exact = make("rb-1", "Plain", "Other", "Low", "The link keeps bouncing.", ["x"])
    synonym = make("rb-2", "Flap", "Other", "Low", "It flaps.", ["flapping"])
    # synonym-only: title 3 + keyword 2 + symptom 1 = 6; exact symptom only: 1 x 2 = 2.
    assert score(synonym, ["bouncing"], SYNONYMS) == 6 > score(exact, ["bouncing"], SYNONYMS) == 2
    assert ids(search([synonym, exact], "bouncing", SYNONYMS)) == ["rb-1", "rb-2"]


def test_every_token_must_match_with_synonyms(real):
    assert find(real, "reboot") == ["rb-29", "rb-22"]
    assert find(real, "reboot router") == ["rb-29"]
    assert find(real, "bouncing bgp") == ["rb-29"]
    assert find(real, "bouncing multicast") == []


def test_queries_outside_synonym_groups_are_unchanged(real):
    # "bgp" is in a group, but its partner "border gateway protocol" appears in
    # no procedure; "routing" is in no group at all.
    assert find(real, "bgp") == ids(search(real, "bgp")) == BGP_BEFORE_SYNONYMS
    assert find(real, "routing") == ids(search(real, "routing")) == ROUTING_BEFORE_SYNONYMS


# --- synonym file: loading and fail-fast validation ---------------------------
def test_shipped_file_is_valid():
    synonyms = load_synonyms(DEFAULT_SYNONYMS_PATH)
    assert "bouncing" in synonyms
    assert synonyms.alternatives("flap") == ("flapping", "bouncing", "unstable", "up down")
    assert synonyms.alternatives("not-a-term") == ()


def test_other_top_level_keys_are_ignored():
    synonyms = parse_synonyms({"version": 1, "description": "x", "groups": [["a", "b"]]})
    assert synonyms.alternatives("a") == ("b",) and synonyms.alternatives("b") == ("a",)


def problems_for(raw):
    with pytest.raises(SynonymDataError) as caught:
        parse_synonyms(raw)
    return caught.value.problems


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(SynonymDataError, match="file not found"):
        load_synonyms(tmp_path / "nope.json")


def test_invalid_json_is_rejected(tmp_path):
    path = tmp_path / "synonyms.json"
    path.write_text('{"groups": [["a", "b"],]}', encoding="utf-8")
    with pytest.raises(SynonymDataError, match="not valid JSON"):
        load_synonyms(path)


@pytest.mark.parametrize("raw", [[], {"version": 1}, {"groups": {"a": "b"}}])
def test_wrong_top_level_is_rejected(raw):
    assert problems_for(raw) == ['top level must be an object with a "groups" array']


@pytest.mark.parametrize("group", [[], ["only"]])
def test_group_with_fewer_than_two_terms_is_rejected(group):
    assert problems_for({"groups": [["a", "b"], group]}) == [f"group 2: needs at least 2 terms, has {len(group)}"]


@pytest.mark.parametrize(
    "term, problem",
    [
        ("", "must not be empty"),
        ("   ", "must not be empty"),
        ("Flap", "must be lowercase"),
        (3, "must be a string, got int"),
        (None, "must be a string, got NoneType"),
        (" flap", "must not have leading, trailing or repeated spaces"),
        ("up  down", "must not have leading, trailing or repeated spaces"),
    ],
)
def test_bad_term_is_rejected(term, problem):
    assert problems_for({"groups": [["ok", term]]}) == [f"group 1, term 2: {problem}"]


def test_term_in_two_groups_is_rejected():
    problems = problems_for({"groups": [["flap", "bouncing"], ["loop", "bouncing"]]})
    assert problems == ['group 2: "bouncing" already appears in group 1']


def test_term_twice_in_one_group_is_rejected():
    assert problems_for({"groups": [["a", "b", "a"]]}) == ['group 1: "a" already appears earlier in this group']


def test_every_problem_is_reported_at_once(tmp_path):
    path = tmp_path / "synonyms.json"
    path.write_text(json.dumps({"groups": [["A", "b"], ["c"], ["b", "d"]]}), encoding="utf-8")
    with pytest.raises(SynonymDataError) as caught:
        load_synonyms(path)
    assert len(caught.value.problems) == 3
    assert str(path) in str(caught.value)
