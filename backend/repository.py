"""Data access for procedures.

Routers depend only on the `ProcedureRepository` interface, never on where the
data lives. Today the data comes from data/procedures.json
(`JsonProcedureRepository`). A later database version implements the same
methods, and nothing above this module changes.
"""

# Deferred (string) annotations: the classes below define a method named
# `list`, which would otherwise shadow the builtin in later annotations such
# as `list[CategoryCount]` and fail at import on Python < 3.14.
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Protocol

from backend.models import CategoryCount, Procedure, ProcedureDataError, parse_procedures


def procedure_sort_key(procedure: Procedure) -> tuple[int, str]:
    """Order by the number in the id, so rb-9 sorts before rb-10."""
    number = procedure.id.split("-", 1)[1]
    return (int(number), procedure.id)


class ProcedureRepository(Protocol):
    """Read access to procedures. All lists are returned in id order."""

    def list(self, category: str | None = None, severity: str | None = None) -> list[Procedure]:
        """Procedures matching the filters (exact match, case-insensitive). None = no filter."""
        ...

    def get(self, procedure_id: str) -> Procedure | None:
        """One procedure by id, or None if there is no such id."""
        ...

    def categories(self) -> list[CategoryCount]:
        """Each category with its number of procedures, sorted by name."""
        ...

    def count(self) -> int:
        """Total number of procedures."""
        ...


class InMemoryProcedureRepository:
    """Holds already-validated procedures in memory. Also used directly by tests."""

    def __init__(self, procedures: list[Procedure]):
        self._procedures = sorted(procedures, key=procedure_sort_key)
        self._by_id = {p.id: p for p in self._procedures}

    def list(self, category: str | None = None, severity: str | None = None) -> list[Procedure]:
        cat = category.casefold() if category else None
        sev = severity.casefold() if severity else None
        return [
            p
            for p in self._procedures
            if (cat is None or p.category.casefold() == cat)
            and (sev is None or p.severity.casefold() == sev)
        ]

    def get(self, procedure_id: str) -> Procedure | None:
        return self._by_id.get(procedure_id)

    def categories(self) -> list[CategoryCount]:
        counts = Counter(p.category for p in self._procedures)
        return [CategoryCount(name=name, count=n) for name, n in sorted(counts.items())]

    def count(self) -> int:
        return len(self._procedures)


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

    def __init__(self, path: Path):
        self.path = path
        super().__init__(load_procedures_file(path))
