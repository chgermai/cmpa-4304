from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from backend.dependencies import get_repository
from backend.errors import DATABASE_UNAVAILABLE, ApiError, error_example
from backend.models import ErrorResponse, Procedure, ProcedurePage, ProcedureSummary
from backend.repository import ProcedureRepository

router = APIRouter(tags=["procedures"])

Repo = Annotated[ProcedureRepository, Depends(get_repository)]

VALIDATION_ERROR = {
    "model": ErrorResponse,
    "description": "Invalid query parameters.",
    "content": error_example(
        "validation_error",
        "One or more request parameters are invalid.",
        [{"location": "query.limit", "message": "Input should be less than or equal to 100"}],
    ),
}


@router.get(
    "/procedures",
    operation_id="listProcedures",
    summary="Search and list procedures",
    response_model=ProcedurePage,
    responses={422: VALIDATION_ERROR, 503: DATABASE_UNAVAILABLE},
)
def list_procedures(
    repo: Repo,
    q: Annotated[
        str | None,
        Query(
            max_length=200,
            description=(
                "Search text. Split into words; a procedure matches only if every word appears "
                "(case-insensitive substring) in its title, keywords, symptom or category. "
                "Results are ranked: title hits weigh most, then keyword hits, then symptom/category."
            ),
            examples=["bgp provider"],
        ),
    ] = None,
    category: Annotated[
        str | None,
        Query(description="Exact category name (case-insensitive). See GET /api/v1/categories.",
              examples=["BGP & Routing"]),
    ] = None,
    severity: Annotated[
        str | None,
        Query(description="Exact severity (case-insensitive), e.g. `Critical`, `High`, `Medium`.",
              examples=["High"]),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="Page size (1-100).")] = 20,
    offset: Annotated[int, Query(ge=0, description="Number of matches to skip.")] = 0,
) -> ProcedurePage:
    """List procedures, optionally filtered by category and severity and searched with `q`.

    Typical troubleshooting flow: search with `q` describing the symptom, pick the best
    match from `items`, then fetch the full procedure with GET /api/v1/procedures/{id}.
    Unknown category or severity values return an empty page, not an error.
    """
    results = repo.list(q=q, category=category, severity=severity, limit=limit, offset=offset)
    return ProcedurePage(
        items=[ProcedureSummary.from_procedure(p) for p in results.items],
        total=results.total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/procedures/{procedure_id}",
    operation_id="getProcedure",
    summary="Get one procedure",
    response_model=Procedure,
    responses={
        404: {
            "model": ErrorResponse,
            "description": "No procedure has this id.",
            "content": error_example("procedure_not_found", "No procedure with id 'rb-99'."),
        },
        503: DATABASE_UNAVAILABLE,
    },
)
def get_procedure(
    repo: Repo,
    procedure_id: Annotated[str, Path(description="Procedure id, e.g. `rb-03`.", examples=["rb-03"])],
) -> Procedure:
    """The full procedure: symptom, ordered checks, ordered resolution steps, and when and
    to whom to escalate.

    Fields whose value is "TBD" are not defined yet: treat them as unknown and escalate
    rather than guessing.
    """
    procedure = repo.get(procedure_id)
    if procedure is None:
        raise ApiError(404, "procedure_not_found", f"No procedure with id {procedure_id!r}.")
    return procedure
