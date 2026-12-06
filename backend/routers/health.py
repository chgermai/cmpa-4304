from typing import Annotated

from fastapi import APIRouter, Depends

from backend import __version__
from backend.dependencies import get_repository
from backend.models import Health
from backend.repository import ProcedureRepository

router = APIRouter(tags=["health"])


@router.get("/health", operation_id="getHealth", summary="Service status", response_model=Health)
def health(repo: Annotated[ProcedureRepository, Depends(get_repository)]) -> Health:
    """Returns `status: ok` and the number of procedures loaded. Used by the deploy
    script and monitoring to confirm the API is up."""
    return Health(status="ok", procedures=repo.count(), version=__version__)
