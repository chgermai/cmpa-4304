from typing import Annotated

from fastapi import APIRouter, Depends

from backend.dependencies import get_repository
from backend.models import CategoryCount
from backend.repository import ProcedureRepository

router = APIRouter(tags=["categories"])


@router.get(
    "/categories",
    operation_id="listCategories",
    summary="List categories with procedure counts",
    response_model=list[CategoryCount],
)
def list_categories(
    repo: Annotated[ProcedureRepository, Depends(get_repository)],
) -> list[CategoryCount]:
    """Every category, sorted by name, with how many procedures it holds.
    Use a `name` as the `category` filter on GET /api/v1/procedures."""
    return repo.categories()
