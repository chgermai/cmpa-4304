"""FastAPI application for the Network Operations Runbook.

Run locally (from the repo root):
    RUNBOOK_SERVE_STATIC=1 uvicorn backend.main:app --reload

Production runs the same `app` under systemd behind nginx; see deploy/.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend import __version__
from backend.config import PUBLIC_DIR, Settings, load_settings
from backend.errors import install_error_handlers
from backend.models import ProcedureDataError
from backend.repository import JsonProcedureRepository, ProcedureRepository
from backend.routers import categories, health, procedures
from backend.synonyms import SynonymDataError, load_synonyms

log = logging.getLogger("backend")

API_PREFIX = "/api/v1"

DESCRIPTION = """
Read-only API for the Network Operations Runbook: procedures that guide network
operations staff to resolve common network issues, or escalate them correctly.

**Typical flow for people and agents**

1. `GET /api/v1/procedures?q=<symptom words>`: find candidate procedures, best match first.
2. `GET /api/v1/procedures/{id}`: read the checks, resolution steps and escalation rules.
3. If any `escalate_if` condition is true, escalate to `escalate_to` and hand over what the
   `Include:` item lists.

**Conventions**

- A value of `"TBD"` means "not defined yet". Treat it as unknown and escalate; never guess.
- `checks` and `resolution` are ordered lists. `resolution` ends with `Follow-up:` steps.
- Every error has the shape `{"error": {"code", "message", "details"}}`.
"""

TAGS = [
    {"name": "procedures", "description": "Search, list and read runbook procedures."},
    {"name": "categories", "description": "Procedure categories, for filtering."},
    {"name": "health", "description": "Service status."},
]


def create_app(settings: Settings | None = None, repository: ProcedureRepository | None = None) -> FastAPI:
    """Build the app. With no `repository`, the one named by RUNBOOK_REPOSITORY is
    created at startup: json (default) loads and validates settings.data_path, and
    invalid data stops startup with every problem logged; oracle creates its
    connection pool on first use, so the API starts even if the database is down."""
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Validated on every start, so a bad synonym file is caught at deploy time.
        try:
            synonyms = load_synonyms(settings.synonyms_path)
        except SynonymDataError as exc:
            log.critical("Refusing to start: %s", exc)
            raise
        log.info("Loaded %d synonym terms from %s", len(synonyms), settings.synonyms_path)
        if repository is not None:
            app.state.repository = repository
        elif settings.repository == "oracle":
            # Imported only when selected, so json mode never loads the driver.
            from backend.db.oracle_repository import OracleProcedureRepository

            app.state.repository = OracleProcedureRepository(settings.database, synonyms=synonyms)
            status = app.state.repository.health()
            log.info("Using oracle repository: database %s", status.database)
        else:
            try:
                app.state.repository = JsonProcedureRepository(settings.data_path, synonyms)
            except ProcedureDataError as exc:
                log.critical("Refusing to start: %s", exc)
                raise
            log.info("Loaded %d procedures from %s", app.state.repository.health().procedures, settings.data_path)
        try:
            yield
        finally:
            app.state.repository.close()

    app = FastAPI(
        title="Network Operations Runbook API",
        version=__version__,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    install_error_handlers(app)

    if settings.cors_origins:
        if "*" in settings.cors_origins:
            log.warning("RUNBOOK_CORS_ORIGINS contains '*': any website can call this API.")
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET"],
        )

    for module in (procedures, categories, health):
        app.include_router(module.router, prefix=API_PREFIX)

    if settings.serve_static:
        # Local dev only: production nginx serves public/ itself. Mounted last so
        # API routes take priority.
        app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="public")

    return app


app = create_app()
