"""Tests for the standard error response format (docs/API_INTEGRATION.md)."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.domain.exceptions import (
    ConflictError,
    EmptyDocumentError,
    FileTooLargeError,
    NotFoundError,
    PermissionDeniedError,
    UnreadableDocumentError,
    UnsupportedFileTypeError,
    UsageQuotaExceededError,
)


class LoginForm(BaseModel):
    email: str
    pin: int


@pytest.fixture
def error_client(app: FastAPI) -> Iterator[TestClient]:
    """Client for an app with extra test-only routes that trigger each error type."""

    @app.get("/test/not-found")
    def raise_not_found() -> None:
        raise NotFoundError("Document not found.")

    @app.get("/test/conflict")
    def raise_conflict() -> None:
        raise ConflictError("A subject with this name already exists.", details={"field": "name"})

    @app.get("/test/forbidden")
    def raise_forbidden() -> None:
        raise PermissionDeniedError("Administrator access required.")

    @app.get("/test/too-large")
    def raise_too_large() -> None:
        raise FileTooLargeError("File too large.")

    @app.get("/test/unsupported-type")
    def raise_unsupported_type() -> None:
        raise UnsupportedFileTypeError("Unsupported type.")

    @app.get("/test/empty-document")
    def raise_empty_document() -> None:
        raise EmptyDocumentError("No text found.")

    @app.get("/test/unreadable-document")
    def raise_unreadable_document() -> None:
        raise UnreadableDocumentError("File is damaged.")

    @app.get("/test/usage-quota")
    def raise_usage_quota() -> None:
        raise UsageQuotaExceededError(
            "Monthly chat limit reached.",
            details={"quota": "chat", "used": 500000, "limit": 500000},
        )

    @app.get("/test/crash")
    def raise_unexpected() -> None:
        raise RuntimeError("connection to db failed: password=supersecret")

    @app.post("/test/validation")
    def validate(form: LoginForm) -> LoginForm:
        return form

    # Routes are matched in order and the frontend mount at "/" matches everything,
    # so it must stay after the routes added here.
    frontend = next(
        route for route in app.router.routes if getattr(route, "name", "") == "frontend"
    )
    app.router.routes.remove(frontend)
    app.router.routes.append(frontend)

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def assert_error_format(body: dict[str, object], code: str) -> None:
    assert set(body) == {"error"}
    error = body["error"]
    assert isinstance(error, dict)
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]


@pytest.mark.parametrize(
    ("path", "status_code", "code"),
    [
        ("/test/not-found", 404, "NOT_FOUND"),
        ("/test/conflict", 409, "CONFLICT"),
        ("/test/forbidden", 403, "FORBIDDEN"),
        ("/test/too-large", 413, "PAYLOAD_TOO_LARGE"),
        ("/test/unsupported-type", 415, "UNSUPPORTED_MEDIA_TYPE"),
        ("/test/empty-document", 422, "EMPTY_DOCUMENT"),
        ("/test/unreadable-document", 422, "UNREADABLE_DOCUMENT"),
        ("/test/usage-quota", 429, "USAGE_QUOTA_EXCEEDED"),
    ],
)
def test_domain_errors_map_to_http_status(
    error_client: TestClient, path: str, status_code: int, code: str
) -> None:
    response = error_client.get(path)

    assert response.status_code == status_code
    assert_error_format(response.json(), code)


def test_domain_error_details_are_returned(error_client: TestClient) -> None:
    response = error_client.get("/test/conflict")

    assert response.json()["error"]["details"] == {"field": "name"}


def test_unknown_route_returns_standard_404(error_client: TestClient) -> None:
    response = error_client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert_error_format(response.json(), "NOT_FOUND")


def test_wrong_method_returns_standard_405(error_client: TestClient) -> None:
    response = error_client.post("/api/v1/health")

    assert response.status_code == 405
    assert_error_format(response.json(), "METHOD_NOT_ALLOWED")


def test_validation_error_lists_fields_without_echoing_input(error_client: TestClient) -> None:
    response = error_client.post(
        "/test/validation", json={"email": "a@example.com", "pin": "my-secret-value"}
    )

    assert response.status_code == 422
    body = response.json()
    assert_error_format(body, "VALIDATION_ERROR")
    assert body["error"]["details"]["fields"][0]["location"] == ["body", "pin"]
    assert "my-secret-value" not in response.text


def test_unexpected_error_hides_internal_details(error_client: TestClient) -> None:
    response = error_client.get("/test/crash")

    assert response.status_code == 500
    assert_error_format(response.json(), "INTERNAL_ERROR")
    assert "supersecret" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text
    assert response.headers.get("X-Request-ID")


def test_unreachable_database_returns_503_not_500(app: FastAPI) -> None:
    """The ``app`` fixture points at a closed port: a DB-backed endpoint must degrade to 503."""
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "someone@example.com", "password": "correct horse battery"},
            headers={"Origin": "http://testserver"},
        )

    assert response.status_code == 503
    assert_error_format(response.json(), "SERVICE_UNAVAILABLE")
    assert response.headers.get("Retry-After") == "5"
    assert "127.0.0.1" not in response.text
    assert "psycopg" not in response.text.lower()
