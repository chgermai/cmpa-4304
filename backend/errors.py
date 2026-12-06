"""One JSON shape for every error:

    {"error": {"code": "...", "message": "...", "details": ...}}

Handlers cover our own ApiError, HTTP errors raised by FastAPI/Starlette
(unknown routes, wrong methods), request validation errors, and anything
unexpected (logged with its stack trace, never returned to the client).
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.models import ErrorResponse
from backend.repository import DatabaseUnavailable

log = logging.getLogger("backend")


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def error_response(status_code: int, code: str, message: str, details: Any = None, headers=None):
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def error_example(code: str, message: str, details: Any = None) -> dict:
    """OpenAPI `responses` entry documenting one error example."""
    return {"application/json": {"example": {"error": {"code": code, "message": message, "details": details}}}}


HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}

DATABASE_UNAVAILABLE_MESSAGE = "The procedure database is unavailable. Try again shortly."

# OpenAPI `responses` entry shared by every endpoint that reads procedures.
DATABASE_UNAVAILABLE = {
    "model": ErrorResponse,
    "description": "The procedure database is unreachable (oracle repository only).",
    "content": error_example("database_unavailable", DATABASE_UNAVAILABLE_MESSAGE),
}


async def _api_error(request: Request, exc: ApiError):
    return error_response(exc.status_code, exc.code, exc.message, exc.details)


async def _http_error(request: Request, exc: StarletteHTTPException):
    code = HTTP_CODES.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
    if exc.status_code == 404 and message == "Not Found":
        message = f"No route for {request.url.path}. See /api/docs for the available endpoints."
    return error_response(exc.status_code, code, message, headers=getattr(exc, "headers", None))


async def _validation_error(request: Request, exc: RequestValidationError):
    details = [
        {"location": ".".join(str(p) for p in err["loc"]), "message": err["msg"]}
        for err in exc.errors()
    ]
    return error_response(422, "validation_error", "One or more request parameters are invalid.", details)


async def _database_unavailable(request: Request, exc: DatabaseUnavailable):
    # The cause was already logged (without connection details) where it was raised.
    return error_response(503, "database_unavailable", DATABASE_UNAVAILABLE_MESSAGE)


async def _unhandled_error(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return error_response(500, "internal_error", "Internal server error.")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(DatabaseUnavailable, _database_unavailable)
    app.add_exception_handler(Exception, _unhandled_error)
