"""Unit tests for backend.search (no HTTP)."""

from backend.search import score, search, tokenize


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
    # "routing" only hits the category of rb-1 and rb-10, so both score 1
    # and keep the repository's id order.
    rb1, rb10 = repo.get("rb-1"), repo.get("rb-10")
    assert score(rb1, ["routing"]) == score(rb10, ["routing"]) == 1
    assert ids(search(repo.list(limit=100).items, "routing")) == ["rb-1", "rb-10"]
