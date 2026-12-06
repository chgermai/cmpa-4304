"""Procedure search: simple token matching with weighted ranking.

Kept deliberately simple and self-contained so it can be replaced later
(better matching, fuzzy search, database full-text search). Routers call
only `search()`.

Rules:
- The query is lowercased and split on whitespace into tokens.
- A procedure matches only if EVERY token is a substring of at least one of
  title, keywords, symptom or category (AND, so extra words narrow results).
  This is the same matching the browser-only version used.
- Score per token: +3 if in the title, +2 if in any keyword, +1 if in the
  symptom or category. Higher scores come first; ties keep the input order
  (the repository returns id order).
- An empty query returns the input unchanged.
"""

from backend.models import Procedure

TITLE_WEIGHT = 3
KEYWORD_WEIGHT = 2
OTHER_WEIGHT = 1


def tokenize(query: str | None) -> list[str]:
    return (query or "").lower().split()


def score(procedure: Procedure, tokens: list[str]) -> int:
    """Ranking score, or 0 if any token is missing everywhere (no match)."""
    title = procedure.title.lower()
    keywords = [k.lower() for k in procedure.keywords]
    other = f"{procedure.symptom} {procedure.category}".lower()

    total = 0
    for token in tokens:
        token_score = 0
        if token in title:
            token_score += TITLE_WEIGHT
        if any(token in k for k in keywords):
            token_score += KEYWORD_WEIGHT
        if token in other:
            token_score += OTHER_WEIGHT
        if token_score == 0:
            return 0
        total += token_score
    return total


def search(procedures: list[Procedure], query: str | None) -> list[Procedure]:
    """Procedures matching every token in `query`, best match first."""
    tokens = tokenize(query)
    if not tokens:
        return list(procedures)
    scored = [(score(p, tokens), p) for p in procedures]
    # sorted() is stable, so equal scores keep the incoming (id) order.
    return [p for s, p in sorted(scored, key=lambda pair: -pair[0]) if s > 0]
