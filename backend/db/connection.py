"""Single connections for the command-line tools (schema, seed, check).

The API itself uses the pool in oracle_repository.py. Messages produced here
are safe to print: they name variables and Oracle error codes, never the
password, DSN or host.
"""

from __future__ import annotations

from typing import Any

import oracledb

from backend.config import ConfigError, load_database_settings
from backend.db.oracle_repository import CONNECT_TIMEOUT_S, error_code

HINTS = {
    "ORA-00942": "PROCEDURES table not found. Run: python -m backend.db.schema --yes",
    "ORA-01017": "invalid username or password",
    "ORA-28000": "account is locked",
    "ORA-01950": "no tablespace quota for the user",
}


class ToolError(Exception):
    """A failure with a message that is safe to print."""


def safe_message(exc: Exception) -> str:
    code = error_code(exc)
    hint = HINTS.get(code)
    return f"{code}: {hint}" if hint else f"database error {code}"


def connect() -> Any:
    """Connect with the RUNBOOK_DB_* variables. Raises ToolError with a safe message."""
    try:
        settings = load_database_settings()
    except ConfigError as exc:
        raise ToolError(str(exc)) from None
    try:
        connection = oracledb.connect(
            user=settings.user,
            password=settings.password,
            dsn=settings.dsn,
            tcp_connect_timeout=CONNECT_TIMEOUT_S,
        )
    except oracledb.Error as exc:
        raise ToolError("cannot connect: " + safe_message(exc)) from None
    connection.call_timeout = 30_000
    return connection
