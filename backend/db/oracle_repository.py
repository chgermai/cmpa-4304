"""Procedure repository backed by Oracle Autonomous Database.

python-oracledb in thin mode over TLS: no Oracle client and no wallet. Select it
with RUNBOOK_REPOSITORY=oracle plus RUNBOOK_DB_USER, RUNBOOK_DB_PASSWORD and
RUNBOOK_DB_DSN (see backend/config.py).

- Connection pool (min 1, max 4), created lazily on first use so the API still
  starts when the database is down; closed at app shutdown.
- Every statement uses bind variables.
- Category/severity filters run in SQL; ranking and paging use the same shared
  code as the JSON repository (`page_results`), so results are identical.
- Any database error becomes DatabaseUnavailable (HTTP 503). Logs carry only
  the Oracle error code (e.g. ORA-12545, DPY-6005), never the DSN, host,
  user or password.
"""

# The class defines a method named `list`; defer annotations so it doesn't
# shadow the builtin in later annotations on Python < 3.14.
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import oracledb

from backend.config import DatabaseSettings
from backend.models import CategoryCount, Procedure
from backend.repository import (
    DatabaseUnavailable,
    ProcedureResults,
    RepositoryHealth,
    matches_filters,
    page_results,
)
from backend.synonyms import Synonyms

log = logging.getLogger("backend")

POOL_MIN = 1
POOL_MAX = 4
POOL_WAIT_MS = 5_000  # how long a request waits for a free pooled connection
CONNECT_TIMEOUT_S = 10  # TCP connect timeout per attempt
CALL_TIMEOUT_MS = 10_000  # per database round trip

LIST_FIELDS = ("keywords", "checks", "resolution", "escalate_if")
COLUMNS = ("id", "title", "category", "severity", "symptom", "escalate_to", *LIST_FIELDS)
SELECT = f"SELECT {', '.join(COLUMNS)} FROM procedures"

SQL_LIST = (
    SELECT
    + " WHERE (:category IS NULL OR UPPER(category) = UPPER(:category))"
    + " AND (:severity IS NULL OR UPPER(severity) = UPPER(:severity))"
)
SQL_GET = SELECT + " WHERE id = :id"
SQL_CATEGORIES = "SELECT category, COUNT(*) FROM procedures GROUP BY category"
SQL_COUNT = "SELECT COUNT(*) FROM procedures"


def error_code(exc: Exception) -> str:
    """Safe identifier for a database error: the Oracle/DPY code only, never
    the message (messages can include host names or connect strings)."""
    detail = exc.args[0] if exc.args else None
    return getattr(detail, "full_code", None) or type(exc).__name__


def _clob_as_str(cursor: Any, metadata: Any) -> Any:
    """Fetch CLOB columns as Python strings instead of LOB locators."""
    if metadata.type_code is oracledb.DB_TYPE_CLOB:
        return cursor.var(oracledb.DB_TYPE_LONG, arraysize=cursor.arraysize)
    return None


def row_to_procedure(row: tuple[Any, ...]) -> Procedure:
    """Map a PROCEDURES row (columns in COLUMNS order) to a validated Procedure."""
    record = dict(zip(COLUMNS, row))
    for name in LIST_FIELDS:
        record[name] = json.loads(record[name])
    return Procedure.model_validate(record)


def create_pool(settings: DatabaseSettings) -> Any:
    return oracledb.create_pool(
        user=settings.user,
        password=settings.password,
        dsn=settings.dsn,
        min=POOL_MIN,
        max=POOL_MAX,
        increment=1,
        getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
        wait_timeout=POOL_WAIT_MS,
        tcp_connect_timeout=CONNECT_TIMEOUT_S,
    )


class OracleProcedureRepository:
    kind = "oracle"

    def __init__(
        self,
        settings: DatabaseSettings,
        pool_factory: Callable[[], Any] | None = None,
        synonyms: Synonyms | None = None,
    ):
        self._synonyms = synonyms
        # pool_factory lets tests supply a fake pool; production uses create_pool.
        self._pool_factory = pool_factory or (lambda: create_pool(settings))
        self._pool: Any = None
        self._lock = threading.Lock()

    # --- connection handling ---------------------------------------------------

    def _get_pool(self) -> Any:
        with self._lock:
            if self._pool is None:
                self._pool = self._pool_factory()
            return self._pool

    @contextmanager
    def _cursor(self) -> Iterator[Any]:
        try:
            connection = self._get_pool().acquire()
        except oracledb.Error as exc:
            log.error("Oracle connection failed (%s)", error_code(exc))
            raise DatabaseUnavailable() from None
        try:
            connection.call_timeout = CALL_TIMEOUT_MS
            connection.outputtypehandler = _clob_as_str
            with connection.cursor() as cursor:
                yield cursor
        except oracledb.Error as exc:
            log.error("Oracle query failed (%s)", error_code(exc))
            raise DatabaseUnavailable() from None
        finally:
            try:
                connection.close()  # returns a pooled connection to the pool
            except oracledb.Error:
                pass

    # --- ProcedureRepository ---------------------------------------------------

    def list(
        self,
        q: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ProcedureResults:
        with self._cursor() as cursor:
            cursor.execute(SQL_LIST, category=category or None, severity=severity or None)
            procedures = [row_to_procedure(row) for row in cursor.fetchall()]
        # Re-apply the shared filter so matching rules are exactly the JSON
        # repository's (Python casefold), then rank and page with shared code.
        filtered = [p for p in procedures if matches_filters(p, category, severity)]
        return page_results(filtered, q, limit, offset, self._synonyms)

    def get(self, procedure_id: str) -> Procedure | None:
        with self._cursor() as cursor:
            cursor.execute(SQL_GET, id=procedure_id)
            row = cursor.fetchone()
        return row_to_procedure(row) if row else None

    def categories(self) -> list[CategoryCount]:
        with self._cursor() as cursor:
            cursor.execute(SQL_CATEGORIES)
            rows = cursor.fetchall()
        # Sorted in Python, not ORDER BY, so the order matches the JSON
        # repository regardless of the session's NLS_SORT.
        return [CategoryCount(name=name, count=int(n)) for name, n in sorted(rows)]

    def health(self) -> RepositoryHealth:
        try:
            with self._cursor() as cursor:
                cursor.execute(SQL_COUNT)
                (count,) = cursor.fetchone()
        except DatabaseUnavailable:
            return RepositoryHealth(repository=self.kind, database="unreachable", procedures=None)
        return RepositoryHealth(repository=self.kind, database="ok", procedures=int(count))

    def close(self) -> None:
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            try:
                pool.close(force=True)
            except oracledb.Error as exc:
                log.warning("Oracle pool close failed (%s)", error_code(exc))
