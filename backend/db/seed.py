"""Load data/procedures.json into the PROCEDURES table.

    python -m backend.db.seed            # dry run: validates the file, no connection
    python -m backend.db.seed --yes      # writes, using MERGE (safe to re-run)

The file is validated with the same Procedure model as the API first; invalid
data writes nothing. Existing rows are compared first so the report separates
inserted, updated and unchanged rows. Rows in the table that are not in the
file are reported but never deleted. Everything is one transaction.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import oracledb
from pydantic import ValidationError

from backend.db.connection import ToolError, connect, safe_message
from backend.db.oracle_repository import COLUMNS, LIST_FIELDS, SELECT, _clob_as_str, row_to_procedure
from backend.models import Procedure, ProcedureDataError
from backend.repository import load_procedures_file

DEFAULT_FILE = Path("data/procedures.json")

SQL_MERGE = (
    "MERGE INTO procedures t USING (SELECT "
    + ", ".join(f":{c} AS {c}" for c in COLUMNS)
    + " FROM dual) s ON (t.id = s.id)"
    + " WHEN MATCHED THEN UPDATE SET "
    + ", ".join(f"t.{c} = s.{c}" for c in COLUMNS if c != "id")
    + " WHEN NOT MATCHED THEN INSERT (" + ", ".join(COLUMNS) + ")"
    + " VALUES (" + ", ".join(f"s.{c}" for c in COLUMNS) + ")"
)


def to_binds(procedure: Procedure) -> dict[str, str]:
    data = procedure.model_dump()
    return {c: json.dumps(data[c], ensure_ascii=False) if c in LIST_FIELDS else data[c] for c in COLUMNS}


def plan(file_procs: list[Procedure], existing: dict[str, Procedure]):
    """Split the file into rows to insert, rows to update, and unchanged ids."""
    inserts = [p for p in file_procs if p.id not in existing]
    updates = [p for p in file_procs if p.id in existing and existing[p.id] != p]
    unchanged = [p for p in file_procs if p.id in existing and existing[p.id] == p]
    extra = sorted(set(existing) - {p.id for p in file_procs})
    return inserts, updates, unchanged, extra


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.db.seed", description=__doc__.split("\n\n")[0])
    parser.add_argument("--yes", action="store_true", help="actually write to the database")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE, help="procedures JSON (default: %(default)s)")
    args = parser.parse_args(argv)

    try:
        procedures = load_procedures_file(args.file)
    except ProcedureDataError as exc:
        print(f"FAIL: {exc}")
        return 1
    if not args.yes:
        print(f"Validated {len(procedures)} procedures in {args.file}. Re-run with --yes to write them to PROCEDURES.")
        return 2

    try:
        connection = connect()
    except ToolError as exc:
        print(f"FAIL: {exc}")
        return 1
    try:
        connection.outputtypehandler = _clob_as_str
        with connection.cursor() as cursor:
            cursor.execute(SELECT)
            existing = {p.id: p for p in map(row_to_procedure, cursor.fetchall())}
            inserts, updates, unchanged, extra = plan(procedures, existing)
            changed = inserts + updates
            if changed:
                cursor.setinputsizes(**{c: oracledb.DB_TYPE_CLOB for c in LIST_FIELDS})
                cursor.executemany(SQL_MERGE, [to_binds(p) for p in changed])
        connection.commit()
    except oracledb.Error as exc:
        connection.rollback()
        print(f"FAIL: {safe_message(exc)} (nothing written)")
        return 1
    except ValidationError:
        connection.rollback()
        print("FAIL: an existing PROCEDURES row does not match the Procedure model (nothing written)")
        return 1
    finally:
        connection.close()

    print(f"OK: {len(inserts)} inserted, {len(updates)} updated, {len(unchanged)} unchanged")
    if extra:
        print(f"Note: {len(extra)} row(s) in PROCEDURES are not in the file and were left as is: {', '.join(extra)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
