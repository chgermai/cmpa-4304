"""Check the database connection and the PROCEDURES table.

    python -m backend.db.check

Runs SELECT 1 FROM dual and counts PROCEDURES rows. Prints one line, OK or
FAIL plus a safe message (no password, DSN or host), and exits 0 or 1.
"""

from __future__ import annotations

import sys

import oracledb

from backend.db.connection import ToolError, connect, safe_message


def main() -> int:
    try:
        connection = connect()
    except ToolError as exc:
        print(f"FAIL: {exc}")
        return 1
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM dual")
            cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM procedures")
            (count,) = cursor.fetchone()
    except oracledb.Error as exc:
        print(f"FAIL: connected, but {safe_message(exc)}")
        return 1
    finally:
        connection.close()
    print(f"OK: connected; PROCEDURES has {count} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
