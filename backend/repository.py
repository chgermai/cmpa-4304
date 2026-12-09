"""Data access for procedures.

Routers depend only on the `ProcedureRepository` interface, never on where the
data lives. Two implementations:

- `JsonProcedureRepository` (default): data/procedures.json, loaded at startup.
- `OracleProcedureRepository` (backend/db/oracle_repository.py): Oracle
  Autonomous Database, selected with RUNBOOK_REPOSITORY=oracle.

Both return identical results: filters narrow the rows, then the shared
`search` module ranks them and `page_results` applies limit/offset.
"""

# Deferred (string) annotations: the classes below define a method named
# `list`, which would otherwise shadow the builtin in later annotations such
# as `list[CategoryCount]` and fail at import on Python < 3.14.
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from backend.models import CategoryCount, Procedure, ProcedureDataError, parse_procedures
from backend.search import search
from backend.synonyms import Synonyms


def procedure_sort_key(procedure: Procedure) -> tuple[int, str]:
    """Order by the number in the id, so rb-9 sorts before rb-10."""
    number = procedure.id.split("-", 1)[1]
    return (int(number), procedure.id)


@dataclass(frozen=True)
class ProcedureResults:
    """One page of matches. `total` counts all matches, not just this page."""

    items: list[Procedure]
    total: int


@dataclass(frozen=True)
class RepositoryHealth:
    """What /health reports about the data source. Never contains connection details.

    repository: "json" or "oracle"
    database:   "not_used" (json), "ok" or "unreachable" (oracle)
    procedures: number of procedures, or None if it could not be counted
    """

    repository: str
    database: str
    procedures: int | None

    @property
    def available(self) -> bool:
        return self.database != "unreachable"


class DatabaseUnavailable(Exception):
    """The database could not be reached or failed. Carries no connection details;
    the API turns it into HTTP 503 `database_unavailable`."""


class ProcedureRepository(Protocol):
    """Read access to procedures."""

    def list(
        self,
        q: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ProcedureResults:
        """Procedures matching the filters (exact, case-insensitive; None = no filter)
        and the search text `q`. Ranked best first when `q` is given, otherwise id order."""
        ...

    def get(self, procedure_id: str) -> Procedure | None:
        """One procedure by id, or None if there is no such id."""
        ...

    def categories(self) -> list[CategoryCount]:
        """Each category with its number of procedures, sorted by name."""
        ...

    def health(self) -> RepositoryHealth:
        """Data source status. Must not raise for an unreachable database."""
        ...

    def close(self) -> None:
        """Release resources (connection pool). Called at app shutdown."""
        ...


def matches_filters(procedure: Procedure, category: str | None, severity: str | None) -> bool:
    """Exact, case-insensitive category/severity match. None or "" = no filter."""
    return (not category or procedure.category.casefold() == category.casefold()) and (
        not severity or procedure.severity.casefold() == severity.casefold()
    )


def page_results(
    filtered: list[Procedure], q: str | None, limit: int, offset: int, synonyms: Synonyms | None = None
) -> ProcedureResults:
    """Rank already-filtered procedures with the search module, then page them.
    Shared by every repository so ordering is identical across data sources."""
    ordered = sorted(filtered, key=procedure_sort_key)
    matches = search(ordered, q, synonyms)
    return ProcedureResults(items=matches[offset : offset + limit], total=len(matches))


def count_categories(procedures: list[Procedure]) -> list[CategoryCount]:
    counts = Counter(p.category for p in procedures)
    return [CategoryCount(name=name, count=n) for name, n in sorted(counts.items())]


class InMemoryProcedureRepository:
    """Holds already-validated procedures in memory. Also used directly by tests."""

    kind = "json"

    def __init__(self, procedures: list[Procedure], synonyms: Synonyms | None = None):
        self._synonyms = synonyms
        self._procedures = sorted(procedures, key=procedure_sort_key)
        self._by_id = {p.id: p for p in self._procedures}

    def list(
        self,
        q: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ProcedureResults:
        filtered = [p for p in self._procedures if matches_filters(p, category, severity)]
        return page_results(filtered, q, limit, offset, self._synonyms)

    def get(self, procedure_id: str) -> Procedure | None:
        return self._by_id.get(procedure_id)

    def categories(self) -> list[CategoryCount]:
        return count_categories(self._procedures)

    def health(self) -> RepositoryHealth:
        return RepositoryHealth(repository=self.kind, database="not_used", procedures=len(self._procedures))

    def close(self) -> None:
        pass


def load_procedures_file(path: Path) -> list[Procedure]:
    """Read and validate a procedures JSON file. Raises ProcedureDataError."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProcedureDataError(str(path), ["file not found"]) from None
    except json.JSONDecodeError as exc:
        raise ProcedureDataError(
            str(path), [f"not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"]
        ) from None
    return parse_procedures(raw, source=str(path))


class JsonProcedureRepository(InMemoryProcedureRepository):
    """Loads and validates the JSON file once, at construction (app startup).

    Invalid data raises ProcedureDataError, which stops the app from starting.
    The file is not re-read while running: restart the service to pick up edits.
    """

    def __init__(self, path: Path, synonyms: Synonyms | None = None):
        self.path = path
        super().__init__(load_procedures_file(path), synonyms)
