"""Settings read from environment variables.

RUNBOOK_DATA_PATH     Procedures JSON file. Default: <repo>/data/procedures.json
RUNBOOK_CORS_ORIGINS  Comma-separated exact origins allowed to call the API from
                      another site. Default: empty, so CORS is off. Production
                      needs none, because nginx serves the page and the API from
                      the same origin.
RUNBOOK_SERVE_STATIC  "1" (local dev only) also serves public/ at "/", so one
                      uvicorn process runs the whole site. Default: "0".
"""

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = REPO_ROOT / "public"


@dataclass(frozen=True)
class Settings:
    data_path: Path
    cors_origins: tuple[str, ...]
    serve_static: bool


def load_settings(env: dict[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    origins = tuple(o.strip() for o in env.get("RUNBOOK_CORS_ORIGINS", "").split(",") if o.strip())
    return Settings(
        data_path=Path(env.get("RUNBOOK_DATA_PATH") or REPO_ROOT / "data" / "procedures.json"),
        cors_origins=origins,
        serve_static=env.get("RUNBOOK_SERVE_STATIC", "0").strip().lower() in ("1", "true", "yes"),
    )
