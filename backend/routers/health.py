from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from backend import __version__
from backend.dependencies import get_repository
from backend.models import Health
from backend.repository import ProcedureRepository

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    operation_id="getHealth",
    summary="Service status",
    response_model=Health,
    responses={
        503: {
            "model": Health,
            "description": "The database is unreachable.",
            "content": {
                "application/json": {
                    "example": {
                        "status": "unavailable",
                        "procedures": None,
                        "version": "1.0.0",
                        "repository": "oracle",
                        "database": "unreachable",
                    }
                }
            },
        }
    },
)
def health(repo: Annotated[ProcedureRepository, Depends(get_repository)]):
    """Reports the data source in use (`repository`), whether its database is reachable
    (`database`) and how many procedures are available. Returns 503 when the database
    is unreachable, so `curl -f` checks fail. Used by the deploy script and monitoring.
    Never includes connection details."""
    info = repo.health()
    body = Health(
        status="ok" if info.available else "unavailable",
        procedures=info.procedures,
        version=__version__,
        repository=info.repository,
        database=info.database,
    )
    if not info.available:
        return JSONResponse(status_code=503, content=body.model_dump())
    return body
