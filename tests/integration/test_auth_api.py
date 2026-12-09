"""HTTP-level authentication tests (register, login, logout, me, CSRF)."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.data.models.user import User
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def auth_client(migrated_database: str) -> Generator[TestClient]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=migrated_database,
        app_origin=ORIGIN,
    )
    with TestClient(create_app(settings)) as client:
        yield client


def _register(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "display_name": "Test User",
            "ui_language": "en",
        },
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _verify_email(engine: Engine, email: str) -> None:
    with Session(engine) as session:
        user = session.scalars(select(User).where(User.email == email.lower())).one()
        user.email_verified_at = datetime.now(UTC)
        session.commit()


def _login(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    assert SESSION_COOKIE in response.cookies
    assert CSRF_COOKIE in response.cookies
    body: dict[str, Any] = response.json()
    return body


def test_register_login_me_logout_round_trip(auth_client: TestClient, engine: Engine) -> None:
    email = "roundtrip@example.com"
    body = _register(auth_client, email)
    assert body["user"]["email"] == email
    assert body["user"]["email_verified_at"] is None

    blocked = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert blocked.status_code == 401
    assert blocked.json()["error"]["code"] == "NOT_AUTHENTICATED"

    _verify_email(engine, email)
    _login(auth_client, email)

    me = auth_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == email

    csrf = auth_client.cookies.get(CSRF_COOKIE)
    assert csrf is not None
    logout = auth_client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert logout.status_code == 204

    me_after = auth_client.get("/api/v1/auth/me")
    assert me_after.status_code == 401


def test_logout_requires_csrf(auth_client: TestClient, engine: Engine) -> None:
    email = "csrf@example.com"
    _register(auth_client, email)
    _verify_email(engine, email)
    _login(auth_client, email)

    missing = auth_client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})
    assert missing.status_code == 403

    wrong = auth_client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, CSRF_HEADER: "not-the-real-token"},
    )
    assert wrong.status_code == 403


def test_duplicate_register_is_generic_conflict(auth_client: TestClient) -> None:
    email = "dup-api@example.com"
    _register(auth_client, email)
    again = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": email.upper(),
            "password": PASSWORD,
            "display_name": "Other",
            "ui_language": "ka",
        },
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONFLICT"


def test_login_unknown_user_is_generic(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 401
    assert "Invalid email or password" in response.json()["error"]["message"]


def test_short_password_rejected_on_register(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": "short@example.com",
            "password": "short",
            "display_name": "Short",
            "ui_language": "en",
        },
    )
    assert response.status_code == 422
