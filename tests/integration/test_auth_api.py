"""HTTP-level authentication tests (register, verify, login, logout, CSRF)."""

from __future__ import annotations

import re
from collections.abc import Generator
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.email.sender import MemoryEmailSender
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


def _mailer(client: TestClient) -> MemoryEmailSender:
    app = client.app
    assert isinstance(app, FastAPI)
    mailer = app.state.mailer
    assert isinstance(mailer, MemoryEmailSender)
    return mailer


def _token_from_email(mailer: MemoryEmailSender) -> str:
    assert len(mailer.messages) >= 1
    match = re.search(r"https?://\S+", mailer.messages[-1].text_body)
    assert match is not None
    query = parse_qs(urlparse(match.group(0)).query)
    token = query.get("token", [None])[0]
    assert token
    return token


def _register(client: TestClient, email: str, *, ui_language: str = "en") -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "accept_terms": True,
            "display_name": "Test User",
            "ui_language": ui_language,
        },
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _verify_via_email(client: TestClient) -> dict[str, Any]:
    token = _token_from_email(_mailer(client))
    response = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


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


def test_register_sends_verification_email_and_login_after_verify(auth_client: TestClient) -> None:
    email = "roundtrip@example.com"
    body = _register(auth_client, email)
    assert body["user"]["email"] == email
    assert body["user"]["email_verified_at"] is None

    mailer = _mailer(auth_client)
    assert len(mailer.messages) == 1
    assert mailer.messages[0].to_address == email
    assert "Confirm your email address" in mailer.messages[0].subject
    assert "verify-email.html?token=" in mailer.messages[0].text_body

    blocked = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert blocked.status_code == 401

    verified = _verify_via_email(auth_client)
    assert verified["user"]["email_verified_at"] is not None

    # Reusing the same token must fail.
    reused = auth_client.post(
        "/api/v1/auth/verify-email",
        json={"token": _token_from_email(mailer)},
    )
    assert reused.status_code == 422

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
    assert auth_client.get("/api/v1/auth/me").status_code == 401


def test_georgian_verification_email(auth_client: TestClient) -> None:
    _mailer(auth_client).messages.clear()
    _register(auth_client, "ka-user@example.com", ui_language="ka")
    message = _mailer(auth_client).messages[-1]
    assert "ელფოსტა" in message.subject


def test_invalid_verification_token(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/verify-email",
        json={"token": "not-a-real-token"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_logout_requires_csrf(auth_client: TestClient) -> None:
    email = "csrf@example.com"
    _register(auth_client, email)
    _verify_via_email(auth_client)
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
            "accept_terms": True,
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
            "accept_terms": True,
            "display_name": "Short",
            "ui_language": "en",
        },
    )
    assert response.status_code == 422


class _RejectingMailer:
    """Mimics a provider that refuses the recipient (Resend's testing sender, for example)."""

    def send(self, message: object) -> None:
        import smtplib

        raise smtplib.SMTPDataError(
            450, b"You can only send testing emails to your own email address."
        )


def test_register_when_email_is_refused_explains_and_creates_no_account(
    auth_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    app = auth_client.app
    assert isinstance(app, FastAPI)
    original = app.state.mailer
    app.state.mailer = _RejectingMailer()
    try:
        response = auth_client.post(
            "/api/v1/auth/register",
            json={
                "email": "refused@example.com",
                "password": PASSWORD,
                "accept_terms": True,
                "display_name": "Refused",
                "ui_language": "en",
            },
        )
    finally:
        app.state.mailer = original
    assert response.status_code == 503, response.text
    assert response.json()["error"]["details"]["reason"] == "email_send_failed"
    # The provider's reason reaches the log, not just the exception type.
    assert "own email address" in caplog.text
    # Nothing was kept, so the same address can register once email works.
    _register(auth_client, "refused@example.com")
