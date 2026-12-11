"""Tests for the health check endpoints and request-ID handling."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_database
from tests.conftest import FakeDatabase


def test_liveness_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_ok_when_database_reachable(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_database] = lambda: FakeDatabase(healthy=True)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_readiness_503_when_database_unreachable(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_database] = lambda: FakeDatabase(healthy=False)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "checks": {"database": "unavailable"}}


def test_readiness_with_real_unreachable_database_reports_unavailable(client: TestClient) -> None:
    """Uses the real ``Database`` class pointed at a closed port: must fail fast, not crash."""
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "unavailable"


def test_response_includes_generated_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32
    assert request_id.isalnum()


def test_valid_client_request_id_is_reused(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "frontend-abc.123"})

    assert response.headers["X-Request-ID"] == "frontend-abc.123"


def test_malicious_client_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "evil\r\nINFO fake log line"})

    assert response.headers["X-Request-ID"] != "evil\r\nINFO fake log line"
    assert len(response.headers["X-Request-ID"]) == 32


def test_openapi_schema_is_served_under_api_prefix(client: TestClient) -> None:
    response = client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    assert "/api/v1/health" in response.json()["paths"]


def test_openapi_and_docs_disabled_in_production() -> None:
    from app.config.settings import Settings
    from app.main import create_app
    from tests.conftest import UNREACHABLE_DATABASE_URL
    from tests.test_settings import _production_settings

    production = _production_settings()
    with TestClient(create_app(production)) as production_client:
        assert production_client.get("/docs").status_code == 404
        assert production_client.get("/api/v1/openapi.json").status_code == 404

    development = Settings(
        _env_file=None,
        app_env="development",
        database_url=UNREACHABLE_DATABASE_URL,
    )
    with TestClient(create_app(development)) as development_client:
        assert development_client.get("/docs").status_code == 200
        assert development_client.get("/api/v1/openapi.json").status_code == 200
