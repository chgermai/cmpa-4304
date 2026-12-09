"""Synonym groups for search, loaded and validated once at startup.

The file (backend/synonyms.json) is a JSON object with a "groups" array. Each
group is an array of terms that mean the same thing to someone searching, for
example ["flap", "flapping", "bouncing"]. Other top-level keys ("version",
"description") are allowed and ignored.

Validation fails fast with SynonymDataError, listing every problem, when:
- the file is missing or is not valid JSON;
- the top level is not an object with a "groups" array;
- a group is not an array of at least 2 terms;
- a term is not a non-empty lowercase string with single spaces between words
  (such a term could never equal a lowercased, whitespace-split query);
- a term appears more than once, in the same group or in different groups.

How search uses the groups is described in backend/search.py.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.config import REPO_ROOT

DEFAULT_SYNONYMS_PATH = REPO_ROOT / "backend" / "synonyms.json"


class SynonymDataError(Exception):
    """The synonym file is invalid. `problems` lists every issue found."""

    def __init__(self, source: str, problems: list[str]):
        self.source = source
        self.problems = problems
        lines = "\n".join(f"  - {p}" for p in problems)
        super().__init__(f"Invalid synonym data in {source} ({len(problems)} problem(s)):\n{lines}")


@dataclass(frozen=True)
class Synonyms:
    """Term -> the other terms in its group. Build with parse_synonyms()."""

    _alternatives: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def __contains__(self, term: object) -> bool:
        return term in self._alternatives

    def __len__(self) -> int:
        return len(self._alternatives)

    def alternatives(self, term: str) -> tuple[str, ...]:
        """The other terms in `term`'s group, in file order; () if it is in no group."""
        return self._alternatives.get(term, ())


def _term_problem(term: Any) -> str | None:
    if not isinstance(term, str):
        return f"must be a string, got {type(term).__name__}"
    if not term.strip():
        return "must not be empty"
    if term != term.lower():
        return "must be lowercase"
    if term != " ".join(term.split()):
        return "must not have leading, trailing or repeated spaces"
    return None


def parse_synonyms(raw: Any, source: str = "synonym data") -> Synonyms:
    """Validate decoded JSON and return Synonyms. Raises SynonymDataError."""
    if not isinstance(raw, dict) or not isinstance(raw.get("groups"), list):
        raise SynonymDataError(source, ['top level must be an object with a "groups" array'])

    problems: list[str] = []
    first_seen: dict[str, int] = {}
    groups: list[list[str]] = []
    for g, group in enumerate(raw["groups"], start=1):
        if not isinstance(group, list):
            problems.append(f"group {g}: must be an array of terms, got {type(group).__name__}")
            continue
        if len(group) < 2:
            problems.append(f"group {g}: needs at least 2 terms, has {len(group)}")
        terms = []
        for t, term in enumerate(group, start=1):
            problem = _term_problem(term)
            if problem:
                problems.append(f"group {g}, term {t}: {problem}")
                continue
            if term in first_seen:
                where = "earlier in this group" if first_seen[term] == g else f"in group {first_seen[term]}"
                problems.append(f'group {g}: "{term}" already appears {where}')
                continue
            first_seen[term] = g
            terms.append(term)
        groups.append(terms)

    if problems:
        raise SynonymDataError(source, problems)
    return Synonyms({term: tuple(t for t in terms if t != term) for terms in groups for term in terms})


def load_synonyms(path: Path = DEFAULT_SYNONYMS_PATH) -> Synonyms:
    """Read and validate a synonym file. Raises SynonymDataError."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SynonymDataError(str(path), ["file not found"]) from None
    except json.JSONDecodeError as exc:
        raise SynonymDataError(
            str(path), [f"not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"]
        ) from None
    return parse_synonyms(raw, source=str(path))
