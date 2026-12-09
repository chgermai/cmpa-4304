"""Procedure search: token matching with weighted ranking and synonym groups.

Kept deliberately simple and self-contained so it can be replaced later
(better matching, fuzzy search, database full-text search). Every repository
(JSON and Oracle) ranks through `search()`, so results are identical.

Rules:
- The query is lowercased and split on whitespace into tokens. If the whole
  query is a multi-word term in a synonym group (for example "internet down"),
  that phrase is a single token instead.
- A token's synonyms are the other terms in the group that contains the token
  as a whole term ("cert" -> "certificate", "ssl", ...). Tokens in no group
  have no synonyms. Partial words are not looked up: "certif" has none.
- A token hits a field if the token, or any of its synonyms, is a substring of
  that field. Fields: title, keywords, and symptom or category.
- A procedure matches only if EVERY token hits at least one field (AND, so
  extra words narrow results).
- Score per token, per field: title 3, keyword 2, symptom or category 1, times
  2 when the typed token itself is in the field, times 1 when only a synonym
  is. So an exact hit is worth twice a synonym-only hit.
- Order: procedures with more tokens found as typed come first, then higher
  scores. A procedure that matches every token exactly therefore never ranks
  below one that needs a synonym for any token. Ties keep the input order (the
  repository returns id order).
- Queries whose tokens are in no group behave exactly as before synonyms:
  same matches, same order (scores are simply doubled).
- An empty query returns the input unchanged. With no synonyms passed, no
  expansion happens.
"""

from __future__ import annotations

from backend.models import Procedure
from backend.synonyms import Synonyms

TITLE_WEIGHT = 3
KEYWORD_WEIGHT = 2
OTHER_WEIGHT = 1

EXACT_FACTOR = 2
SYNONYM_FACTOR = 1

NO_SYNONYMS = Synonyms()


def tokenize(query: str | None, synonyms: Synonyms | None = None) -> list[str]:
    tokens = (query or "").lower().split()
    phrase = " ".join(tokens)
    if len(tokens) > 1 and synonyms is not None and phrase in synonyms:
        return [phrase]
    return tokens


def match(procedure: Procedure, tokens: list[str], synonyms: Synonyms | None = None) -> tuple[int, int]:
    """(tokens found as typed, score), or (0, 0) if any token hits no field."""
    synonyms = synonyms or NO_SYNONYMS
    fields = (
        (TITLE_WEIGHT, [procedure.title.lower()]),
        (KEYWORD_WEIGHT, [k.lower() for k in procedure.keywords]),
        (OTHER_WEIGHT, [f"{procedure.symptom} {procedure.category}".lower()]),
    )

    exact_tokens = 0
    total = 0
    for token in tokens:
        alternatives = synonyms.alternatives(token)
        token_score = 0
        token_exact = False
        for weight, texts in fields:
            if any(token in text for text in texts):
                token_score += weight * EXACT_FACTOR
                token_exact = True
            elif any(alt in text for text in texts for alt in alternatives):
                token_score += weight * SYNONYM_FACTOR
        if token_score == 0:
            return 0, 0
        exact_tokens += token_exact
        total += token_score
    return exact_tokens, total


def score(procedure: Procedure, tokens: list[str], synonyms: Synonyms | None = None) -> int:
    """Ranking score, or 0 if any token hits no field (no match)."""
    return match(procedure, tokens, synonyms)[1]


def search(procedures: list[Procedure], query: str | None, synonyms: Synonyms | None = None) -> list[Procedure]:
    """Procedures matching every token in `query`, best match first."""
    tokens = tokenize(query, synonyms)
    if not tokens:
        return list(procedures)
    ranked = [(match(p, tokens, synonyms), p) for p in procedures]
    # sorted() is stable, so equal keys keep the incoming (id) order.
    ranked.sort(key=lambda pair: (-pair[0][0], -pair[0][1]))
    return [p for (_, s), p in ranked if s > 0]
