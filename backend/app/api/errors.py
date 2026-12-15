"""Centralized exception handling that produces the standard error response format."""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.exc import DBAPIError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import REQUEST_ID_HEADER
from app.config.logging import request_id_var
from app.domain.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
    EmptyDocumentError,
    FileTooLargeError,
    InvalidCurrentPasswordError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServiceUnavailableError,
    UnreadableDocumentError,
    UnsupportedFileTypeError,
    UsageQuotaExceededError,
    ValidationError,
)
from app.schemas.errors import ErrorBody, ErrorResponse

logger = logging.getLogger(__name__)

ERROR_CODES_BY_STATUS: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "NOT_AUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    503: "SERVICE_UNAVAILABLE",
}

STATUS_BY_DOMAIN_ERROR: dict[type[DomainError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    PermissionDeniedError: 403,
    ValidationError: 422,
    AuthenticationError: 401,
    InvalidCurrentPasswordError: 403,
    ServiceUnavailableError: 503,
    RateLimitError: 429,
    UsageQuotaExceededError: 429,
    FileTooLargeError: 413,
    UnsupportedFileTypeError: 415,
    EmptyDocumentError: 422,
    UnreadableDocumentError: 422,
}


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build a response in the standard ``{"error": {...}}`` format."""
    body = ErrorResponse(error=ErrorBody(code=code, message=message, details=details or {}))
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


# Starlette's handler type requires ``exc: Exception``; each handler is only ever called with
# the exception class it is registered for, so ``cast`` narrows the type without a runtime check.


async def handle_domain_error(_request: Request, exc: Exception) -> JSONResponse:
    error = cast(DomainError, exc)
    status_code = next(
        (status for cls, status in STATUS_BY_DOMAIN_ERROR.items() if isinstance(error, cls)),
        400,
    )
    headers: dict[str, str] | None = None
    if isinstance(error, RateLimitError):
        retry_after = error.details.get("retry_after_seconds")
        if isinstance(retry_after, int) and retry_after > 0:
            headers = {"Retry-After": str(retry_after)}
    return error_response(status_code, error.code, error.message, error.details, headers=headers)


# The friendly page for an address that matches no page. API and other machine paths keep the
# JSON error format.
NOT_FOUND_PAGE = Path(__file__).resolve().parents[3] / "frontend" / "not-found.html"
_MACHINE_PATHS = ("/api/", "/mcp", "/oauth", "/.well-known/")


def _wants_page(request: Request) -> bool:
    return (
        request.method in {"GET", "HEAD"}
        and not request.url.path.startswith(_MACHINE_PATHS)
        and "text/html" in request.headers.get("accept", "")
    )


async def handle_http_exception(request: Request, exc: Exception) -> Response:
    error = cast(StarletteHTTPException, exc)
    if error.status_code == 404 and _wants_page(request) and NOT_FOUND_PAGE.is_file():
        return HTMLResponse(NOT_FOUND_PAGE.read_text(encoding="utf-8"), status_code=404)
    code = ERROR_CODES_BY_STATUS.get(error.status_code, "HTTP_ERROR")
    message = (
        error.detail if isinstance(error.detail, str) else HTTPStatus(error.status_code).phrase
    )
    return error_response(error.status_code, code, message, headers=error.headers)


async def handle_validation_error(_request: Request, exc: Exception) -> JSONResponse:
    error = cast(RequestValidationError, exc)
    # The submitted "input" value is intentionally omitted: it may contain passwords.
    fields = [
        {
            "location": list(item.get("loc", ())),
            "message": item.get("msg", ""),
            "type": item.get("type", ""),
        }
        for item in error.errors()
    ]
    return error_response(
        422,
        "VALIDATION_ERROR",
        "The request contains invalid data.",
        {"fields": fields},
    )


DATABASE_UNAVAILABLE_MESSAGE = "The service is temporarily unavailable. Please try again shortly."


async def handle_database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """Connection-level database failures (server down, restarting, pool exhausted) are
    temporary: answer 503 with Retry-After instead of a 500 and a full traceback per request."""
    error = cast(DBAPIError, exc)
    if not isinstance(error, OperationalError) and not error.connection_invalidated:
        # Other driver errors (e.g. a constraint violation) are real bugs: keep them as 500s.
        return await handle_unexpected_error(request, exc)
    # Only the type is logged: driver messages can contain host names and credentials.
    logger.warning(
        "Database unavailable while processing %s %s: %s",
        request.method,
        request.url.path,
        type(error.orig).__name__ if error.orig is not None else type(error).__name__,
    )
    headers = {"Retry-After": "5"}
    request_id = request_id_var.get()
    if request_id:
        headers[REQUEST_ID_HEADER] = request_id
    return error_response(503, "SERVICE_UNAVAILABLE", DATABASE_UNAVAILABLE_MESSAGE, headers=headers)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception(
        "Unhandled error while processing %s %s",
        request.method,
        request.url.path,
        exc_info=exc,
    )
    request_id = request_id_var.get()
    return error_response(
        500,
        "INTERNAL_ERROR",
        "An unexpected error occurred. Please try again later.",
        headers={REQUEST_ID_HEADER: request_id} if request_id else None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Install all exception handlers on the application."""
    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(DBAPIError, handle_database_unavailable)
    app.add_exception_handler(Exception, handle_unexpected_error)
