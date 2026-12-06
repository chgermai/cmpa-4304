"""FastAPI dependencies shared by routers."""

from fastapi import Request

from backend.repository import ProcedureRepository


def get_repository(request: Request) -> ProcedureRepository:
    """The repository created at startup. Tests can replace this dependency
    with app.dependency_overrides[get_repository]."""
    return request.app.state.repository
