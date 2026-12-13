"""Password reset, lockout, account, and admin endpoint tests."""

from __future__ import annotations

import re
from collections.abc import Generator
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.email.sender import MemoryEmailSender
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
NEW_PASSWORD = "correct-horse-2"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def auth_client(migrated_database: str) -> Generator[TestClient]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=migrated_database,
        app_origin=ORIGIN,
        login_max_failures=3,
        login_lockout_seconds=900,
    )
    with TestClient(create_app(settings)) as client:
        yield client


def _mailer(client: TestClient) -> MemoryEmailSender:
    app = client.app
    assert isinstance(app, FastAPI)
    mailer = app.state.mailer
    assert isinstance(mailer, MemoryEmailSender)
    return mailer


def _token_from_latest_email(client: TestClient) -> str:
    mailer = _mailer(client)
    match = re.search(r"https?://\S+", mailer.messages[-1].text_body)
    assert match is not None
    token = parse_qs(urlparse(match.group(0)).query).get("token", [None])[0]
    assert token
    return token


def _register_and_verify(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "accept_terms": True,
            "display_name": "User",
            "ui_language": "en",
        },
    )
    assert response.status_code == 201, response.text
    verify = client.post(
        "/api/v1/auth/verify-email",
        json={"token": _token_from_latest_email(client)},
    )
    assert verify.status_code == 200, verify.text
    body: dict[str, Any] = verify.json()
    return body


def _login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text


def _csrf(client: TestClient) -> str:
    token = client.cookies.get(CSRF_COOKIE)
    assert token is not None
    return token


def test_password_reset_flow(auth_client: TestClient) -> None:
    email = "reset-user@example.com"
    _register_and_verify(auth_client, email)

    missing = auth_client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "missing@example.com"},
    )
    assert missing.status_code == 200
    assert "If an account exists" in missing.json()["message"]

    before = len(_mailer(auth_client).messages)
    reset_req = auth_client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": email},
    )
    assert reset_req.status_code == 200
    assert reset_req.json()["message"] == missing.json()["message"]
    assert len(_mailer(auth_client).messages) == before + 1

    confirm = auth_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": _token_from_latest_email(auth_client), "new_password": NEW_PASSWORD},
    )
    assert confirm.status_code == 200

    assert (
        auth_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": PASSWORD},
            headers={"Origin": ORIGIN},
        ).status_code
        == 401
    )
    _login(auth_client, email, NEW_PASSWORD)


def test_login_lockout_returns_429(auth_client: TestClient) -> None:
    email = "lockout@example.com"
    _register_and_verify(auth_client, email)

    for _ in range(3):
        response = auth_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "wrong-password!!"},
            headers={"Origin": ORIGIN},
        )
        assert response.status_code in {401, 429}

    locked = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "TOO_MANY_REQUESTS"


def test_change_password_and_delete_account(auth_client: TestClient) -> None:
    email = "account@example.com"
    _register_and_verify(auth_client, email)
    _login(auth_client, email)
    csrf = _csrf(auth_client)

    wrong = auth_client.patch(
        "/api/v1/account/password",
        json={"current_password": "WrongPassword1!", "new_password": NEW_PASSWORD},
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert wrong.status_code == 403
    assert wrong.json()["error"]["code"] == "INVALID_CURRENT_PASSWORD"
    assert auth_client.get("/api/v1/auth/me").status_code == 200

    changed = auth_client.patch(
        "/api/v1/account/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert changed.status_code == 204
    assert auth_client.get("/api/v1/auth/me").status_code == 401

    _login(auth_client, email, NEW_PASSWORD)
    csrf = _csrf(auth_client)
    deleted = auth_client.request(
        "DELETE",
        "/api/v1/account",
        json={"password": NEW_PASSWORD},
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert deleted.status_code == 204
    assert (
        auth_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": NEW_PASSWORD},
            headers={"Origin": ORIGIN},
        ).status_code
        == 401
    )


def test_admin_list_and_disable(auth_client: TestClient, migrated_database: str) -> None:
    from app.data.db import Database
    from app.data.repositories.users import UserRepository
    from app.domain.enums import UserRole

    admin_email = "admin@example.com"
    user_email = "member@example.com"
    _register_and_verify(auth_client, admin_email)
    _register_and_verify(auth_client, user_email)

    database = Database(migrated_database)
    with database.session_factory() as session:
        users = UserRepository(session)
        admin = users.get_by_email(admin_email)
        assert admin is not None
        admin.role = UserRole.ADMIN.value
        session.commit()
    database.dispose()

    _login(auth_client, user_email)
    assert auth_client.get("/api/v1/admin/users").status_code == 403
    member_csrf = _csrf(auth_client)
    auth_client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, CSRF_HEADER: member_csrf},
    )

    _login(auth_client, admin_email)
    csrf = _csrf(auth_client)
    listed = auth_client.get("/api/v1/admin/users")
    assert listed.status_code == 200
    assert listed.json()["total"] >= 2
    assert auth_client.get("/api/v1/admin/usage").status_code == 200

    member_id = next(item["id"] for item in listed.json()["items"] if item["email"] == user_email)
    assert isinstance(UUID(member_id), UUID)

    disabled = auth_client.patch(
        f"/api/v1/admin/users/{member_id}",
        json={"is_active": False},
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    enabled = auth_client.patch(
        f"/api/v1/admin/users/{member_id}",
        json={"is_active": True},
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert enabled.status_code == 200

    role = auth_client.patch(
        f"/api/v1/admin/users/{member_id}/role",
        json={"role": "admin"},
        headers={"Origin": ORIGIN, CSRF_HEADER: csrf},
    )
    assert role.status_code == 200
    assert role.json()["role"] == "admin"


def test_last_admin_cannot_delete_own_account(
    auth_client: TestClient, migrated_database: str
) -> None:
    from sqlalchemy import update

    from app.data.db import Database
    from app.data.models.user import User
    from app.data.repositories.users import UserRepository
    from app.domain.enums import UserRole

    only_admin = "only-admin@example.com"
    second_admin = "second-admin@example.com"
    _register_and_verify(auth_client, only_admin)
    _register_and_verify(auth_client, second_admin)

    database = Database(migrated_database)

    def set_admins(*emails: str) -> None:
        with database.session_factory() as session:
            session.execute(update(User).values(role=UserRole.USER.value))
            users = UserRepository(session)
            for email in emails:
                user = users.get_by_email(email)
                assert user is not None
                user.role = UserRole.ADMIN.value
            session.commit()

    try:
        set_admins(only_admin)
        _login(auth_client, only_admin)
        refused = auth_client.request(
            "DELETE",
            "/api/v1/account",
            json={"password": PASSWORD},
            headers={"Origin": ORIGIN, CSRF_HEADER: _csrf(auth_client)},
        )
        assert refused.status_code == 409, refused.text
        assert refused.json()["error"]["details"]["reason"] == "last_admin"
        assert auth_client.get("/api/v1/auth/me").status_code == 200

        set_admins(only_admin, second_admin)
        deleted = auth_client.request(
            "DELETE",
            "/api/v1/account",
            json={"password": PASSWORD},
            headers={"Origin": ORIGIN, CSRF_HEADER: _csrf(auth_client)},
        )
        assert deleted.status_code == 204, deleted.text
    finally:
        database.dispose()
