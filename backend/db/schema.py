"""Apply backend/db/schema.sql (idempotent) without an Oracle client.

    python -m backend.db.schema --yes

Without --yes it only lists the blocks it would run. Run as the application
user (runbook_app) with the RUNBOOK_DB_* variables set.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import oracledb

from backend.db.connection import ToolError, connect, safe_message

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def split_blocks(text: str) -> list[str]:
    """Split on lines containing only "/" (SQL*Plus style). Leading comment lines
    are removed from each block, and comment-only chunks are dropped."""
    blocks, current = [], []
    for line in text.splitlines():
        if line.strip() == "/":
            blocks.append("\n".join(current))
            current = []
        else:
            current.append(line)
    blocks.append("\n".join(current))

    def strip_leading_comments(chunk: str) -> str:
        lines = chunk.splitlines()
        while lines and (not lines[0].strip() or lines[0].strip().startswith("--")):
            lines.pop(0)
        return "\n".join(lines).strip()

    return [b for b in map(strip_leading_comments, blocks) if b]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.db.schema", description=__doc__.split("\n\n")[0])
    parser.add_argument("--yes", action="store_true", help="actually run the DDL")
    args = parser.parse_args(argv)

    blocks = split_blocks(SCHEMA_FILE.read_text(encoding="utf-8"))
    if not args.yes:
        print(f"Would run {len(blocks)} block(s) from {SCHEMA_FILE.name}. Re-run with --yes to apply.")
        return 2
    try:
        connection = connect()
    except ToolError as exc:
        print(f"FAIL: {exc}")
        return 1
    try:
        with connection.cursor() as cursor:
            for block in blocks:
                cursor.execute(block)
    except oracledb.Error as exc:
        print(f"FAIL: {safe_message(exc)}")
        return 1
    finally:
        connection.close()
    print(f"OK: schema applied ({len(blocks)} block(s); existing objects left as they were)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
