"""HTTP-level auth abuse rate limits (register / password-reset / login IP)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app
from tests.conftest import UNREACHABLE_DATABASE_URL

ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def limited_client() -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=UNREACHABLE_DATABASE_URL,
        app_origin=ORIGIN,
        auth_rate_limit_window_seconds=3600,
        auth_register_max_per_ip=2,
        auth_password_reset_max_per_ip=2,
        auth_password_reset_max_per_email=2,
        auth_login_max_per_ip=2,
        trust_proxy_headers=True,
    )
    # Unreachable DB returns 500; keep those as responses so we can still trip IP limits.
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        yield client


def test_register_rate_limited_per_ip(limited_client: TestClient) -> None:
    payload = {
        "email": "one@example.com",
        "password": "correct-horse-1",
        "display_name": "One",
        "ui_language": "en",
    }
    # Database is unreachable; we only care that the limiter fires before DB work on the 3rd call.
    first = limited_client.post("/api/v1/auth/register", json=payload)
    second = limited_client.post(
        "/api/v1/auth/register",
        json={**payload, "email": "two@example.com"},
    )
    third = limited_client.post(
        "/api/v1/auth/register",
        json={**payload, "email": "three@example.com"},
    )
    # First two may be 503 (DB) or 201; the third must be 429 from the IP throttle.
    assert first.status_code != 429
    assert second.status_code != 429
    assert third.status_code == 429
    body = third.json()["error"]
    assert body["code"] == "TOO_MANY_REQUESTS"
    assert "retry_after_seconds" in body["details"]
    assert third.headers.get("Retry-After") is not None


def test_password_reset_rate_limited_per_ip(limited_client: TestClient) -> None:
    for email in ("a@example.com", "b@example.com"):
        response = limited_client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": email},
        )
        assert response.status_code != 429
    blocked = limited_client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "c@example.com"},
    )
    assert blocked.status_code == 429


def test_login_rate_limited_per_ip_via_forwarded_header(limited_client: TestClient) -> None:
    headers = {"Origin": ORIGIN, "X-Forwarded-For": "203.0.113.50"}
    for _ in range(2):
        response = limited_client.post(
            "/api/v1/auth/login",
            json={"email": "anyone@example.com", "password": "correct-horse-1"},
            headers=headers,
        )
        assert response.status_code != 429
    blocked = limited_client.post(
        "/api/v1/auth/login",
        json={"email": "anyone@example.com", "password": "correct-horse-1"},
        headers=headers,
    )
    assert blocked.status_code == 429
