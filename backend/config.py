"""Settings read from environment variables (never hard-coded).

RUNBOOK_REPOSITORY    Data source: "json" (default) or "oracle".
RUNBOOK_DATA_PATH     Procedures JSON file. Default: <repo>/data/procedures.json
RUNBOOK_DB_USER       Oracle user (required when RUNBOOK_REPOSITORY=oracle).
RUNBOOK_DB_PASSWORD   Oracle password (required for oracle). Secret.
RUNBOOK_DB_DSN        Full (description=...) connect string, TLS (required for
                      oracle). Treated as sensitive: never logged or returned.
RUNBOOK_CORS_ORIGINS  Comma-separated exact origins allowed to call the API from
                      another site. Default: empty, so CORS is off. Production
                      needs none, because nginx serves the page and the API from
                      the same origin.
RUNBOOK_SYNONYMS_PATH Search synonym groups. Default: <repo>/backend/synonyms.json
                      Invalid or missing file stops startup.
RUNBOOK_SERVE_STATIC  "1" (local dev only) also serves public/ at "/", so one
                      uvicorn process runs the whole site. Default: "0".

The password and DSN are excluded from repr() so they cannot end up in logs or
tracebacks by printing the settings. Errors name missing variables, never values.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = REPO_ROOT / "public"
DEFAULT_SYNONYMS_PATH = REPO_ROOT / "backend" / "synonyms.json"

REPOSITORIES = ("json", "oracle")
DB_VARIABLES = ("RUNBOOK_DB_USER", "RUNBOOK_DB_PASSWORD", "RUNBOOK_DB_DSN")


class ConfigError(Exception):
    """Invalid configuration. Messages name variables, never their values."""


@dataclass(frozen=True)
class DatabaseSettings:
    user: str
    password: str = field(repr=False)
    dsn: str = field(repr=False)


@dataclass(frozen=True)
class Settings:
    data_path: Path
    cors_origins: tuple[str, ...]
    serve_static: bool
    repository: str = "json"
    database: DatabaseSettings | None = None
    synonyms_path: Path = DEFAULT_SYNONYMS_PATH


def load_database_settings(env: dict[str, str] | None = None) -> DatabaseSettings:
    """The three RUNBOOK_DB_* variables. Raises ConfigError naming any that are missing."""
    env = os.environ if env is None else env
    missing = [name for name in DB_VARIABLES if not env.get(name, "").strip()]
    if missing:
        raise ConfigError("Missing required environment variable(s): " + ", ".join(missing))
    return DatabaseSettings(
        user=env["RUNBOOK_DB_USER"].strip(),
        password=env["RUNBOOK_DB_PASSWORD"],
        dsn=env["RUNBOOK_DB_DSN"].strip(),
    )


def load_settings(env: dict[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    repository = env.get("RUNBOOK_REPOSITORY", "").strip().lower() or "json"
    if repository not in REPOSITORIES:
        raise ConfigError(f"RUNBOOK_REPOSITORY must be one of {', '.join(REPOSITORIES)}.")
    origins = tuple(o.strip() for o in env.get("RUNBOOK_CORS_ORIGINS", "").split(",") if o.strip())
    return Settings(
        data_path=Path(env.get("RUNBOOK_DATA_PATH") or REPO_ROOT / "data" / "procedures.json"),
        cors_origins=origins,
        serve_static=env.get("RUNBOOK_SERVE_STATIC", "0").strip().lower() in ("1", "true", "yes"),
        repository=repository,
        database=load_database_settings(env) if repository == "oracle" else None,
        synonyms_path=Path(env.get("RUNBOOK_SYNONYMS_PATH") or DEFAULT_SYNONYMS_PATH),
    )
