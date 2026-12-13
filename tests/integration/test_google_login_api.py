"""Sign in with Google: new accounts, linking by email, and finishing sign-up."""

from __future__ import annotations

import time
import uuid
from collections.abc import Generator
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config.settings import Settings
from app.main import create_app
from app.security import google_oauth
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from tests.integration.test_auth_api import (
    ORIGIN,
    PASSWORD,
    _login,
    _register,
    _verify_via_email,
)
from tests.integration.test_auth_api import auth_client as auth_client  # noqa: F401

pytestmark = pytest.mark.integration

CLIENT_ID = "test-client.apps.googleusercontent.com"


@pytest.fixture
def google_client(migrated_database: str) -> Generator[TestClient]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=migrated_database,
        app_origin=ORIGIN,
        google_client_id=CLIENT_ID,
        google_client_secret=SecretStr("test-secret"),
    )
    with TestClient(create_app(settings), follow_redirects=False) as client:
        yield client


class FakeGoogle:
    """Stands in for Google's token endpoint: returns claims for the next sign-in."""

    def __init__(self) -> None:
        self.claims: dict[str, Any] = {}
        self.codes: list[str] = []

    def exchange(self, settings: Settings, *, code: str, verifier: str) -> dict[str, Any]:
        self.codes.append(code)
        assert verifier
        return dict(self.claims)


@pytest.fixture
def fake_google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    fake = FakeGoogle()
    monkeypatch.setattr(google_oauth, "exchange_code", fake.exchange)
    return fake


def _sign_in(
    client: TestClient, fake: FakeGoogle, *, sub: str, email: str, name: str = "Ana Google"
) -> Any:
    start = client.get("/api/v1/auth/google/start", params={"next": "/quizzes.html"})
    assert start.status_code == 303
    google_url = urlparse(start.headers["location"])
    assert google_url.netloc == "accounts.google.com"
    query = parse_qs(google_url.query)
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [f"{ORIGIN}/api/v1/auth/google/callback"]
    assert query["code_challenge_method"] == ["S256"]
    fake.claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": int(time.time()) + 600,
        "nonce": query["nonce"][0],
        "sub": sub,
        "email": email,
        "email_verified": True,
        "name": name,
    }
    return client.get(
        "/api/v1/auth/google/callback", params={"code": "one-time", "state": query["state"][0]}
    )


def test_button_is_hidden_until_configured(auth_client: TestClient) -> None:
    assert auth_client.get("/api/v1/auth/google/config").json() == {"enabled": False}
    start = auth_client.get("/api/v1/auth/google/start", follow_redirects=False)
    assert start.headers["location"] == "/login.html?google_error=google_unavailable"


def test_new_google_user_picks_a_username_and_accepts_terms(
    google_client: TestClient, fake_google: FakeGoogle
) -> None:
    assert google_client.get("/api/v1/auth/google/config").json() == {"enabled": True}
    sub = uuid.uuid4().hex
    email = f"g-{sub[:8]}@example.com"
    back = _sign_in(google_client, fake_google, sub=sub, email=email)
    assert back.status_code == 303
    assert back.headers["location"] == "/google-signup.html"
    assert SESSION_COOKIE not in back.cookies  # no account yet

    pending = google_client.get("/api/v1/auth/google/pending").json()
    assert pending["email"] == email
    assert pending["display_name"] == "Ana Google"
    assert pending["suggested_username"].startswith("ana_google")

    url = "/api/v1/auth/google/complete"
    headers = {"Origin": ORIGIN}
    no_terms = google_client.post(url, json={"username": f"ana_{sub[:6]}"}, headers=headers)
    assert no_terms.json()["error"]["details"]["reason"] == "terms_required"

    done = google_client.post(
        url,
        json={"username": f"ana_{sub[:6]}", "accept_terms": True, "ui_language": "ka"},
        headers=headers,
    )
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["next"] == "/quizzes.html"
    assert body["user"]["username"] == f"ana_{sub[:6]}"
    assert body["user"]["has_password"] is False
    assert body["user"]["google_linked"] is True
    assert body["user"]["email_verified_at"] is not None
    assert google_client.get("/api/v1/auth/me").status_code == 200

    # The pending sign-up is used up.
    assert google_client.get("/api/v1/auth/google/pending").status_code == 401

    # Signing in with Google again goes straight in.
    google_client.post("/api/v1/auth/logout", headers=headers)
    again = _sign_in(google_client, fake_google, sub=sub, email=email)
    assert again.headers["location"] == "/quizzes.html"
    assert SESSION_COOKIE in again.cookies


def test_google_links_an_existing_account_with_the_same_email(
    google_client: TestClient, fake_google: FakeGoogle
) -> None:
    email = f"linked-{uuid.uuid4().hex[:8]}@example.com"
    _register(google_client, email)
    _verify_via_email(google_client)
    back = _sign_in(google_client, fake_google, sub="sub-linked-" + email, email=email.upper())
    assert back.headers["location"] == "/quizzes.html"
    me = google_client.get("/api/v1/auth/me").json()["user"]
    assert me["email"] == email
    assert me["google_linked"] is True
    assert me["has_password"] is True
    # The password still works too.
    google_client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})
    _login(google_client, email)

    # A different Google account with the same email is refused.
    other = _sign_in(google_client, fake_google, sub="someone-else", email=email)
    assert other.headers["location"] == "/login.html?google_error=google_other_account"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"aud": "another-app"}, "google_failed"),
        ({"iss": "https://evil.example"}, "google_failed"),
        ({"exp": 1}, "google_failed"),
        ({"nonce": "replayed"}, "google_failed"),
        ({"email_verified": False}, "google_email_unverified"),
    ],
)
def test_bad_google_tokens_are_refused(
    google_client: TestClient,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, Any],
    reason: str,
) -> None:
    original = fake_google.exchange

    def tampered(settings: Settings, *, code: str, verifier: str) -> dict[str, Any]:
        return {**original(settings, code=code, verifier=verifier), **change}

    monkeypatch.setattr(google_oauth, "exchange_code", tampered)
    back = _sign_in(google_client, fake_google, sub="tamper", email="tamper@example.com")
    assert back.headers["location"] == f"/login.html?google_error={reason}"
    assert SESSION_COOKIE not in back.cookies


def test_callback_needs_the_matching_state(
    google_client: TestClient, fake_google: FakeGoogle
) -> None:
    google_client.get("/api/v1/auth/google/start")
    forged = google_client.get(
        "/api/v1/auth/google/callback", params={"code": "x", "state": "attacker"}
    )
    assert forged.headers["location"] == "/login.html?google_error=google_failed"
    assert fake_google.codes == []  # never asked Google


def test_next_path_stays_on_this_site() -> None:
    assert google_oauth.safe_next_path("https://evil.example/") == "/"
    assert google_oauth.safe_next_path("//evil.example/") == "/"
    assert google_oauth.safe_next_path("/\\evil.example") == "/"
    assert google_oauth.safe_next_path("/notes.html?id=1") == "/notes.html?id=1"


def test_google_only_account_can_set_a_password(
    google_client: TestClient, fake_google: FakeGoogle
) -> None:
    sub = uuid.uuid4().hex
    email = f"p-{sub[:8]}@example.com"
    _sign_in(google_client, fake_google, sub=sub, email=email)
    google_client.post(
        "/api/v1/auth/google/complete",
        json={"username": f"p_{sub[:8]}", "accept_terms": True},
        headers={"Origin": ORIGIN},
    )
    # No current password is asked for: the account has none yet.
    changed = google_client.patch(
        "/api/v1/account/password",
        json={"new_password": PASSWORD},
        headers={"Origin": ORIGIN, CSRF_HEADER: google_client.cookies[CSRF_COOKIE]},
    )
    assert changed.status_code == 204, changed.text
    # Changing the password signs out; the new password now works for logging in.
    assert _login(google_client, email)["user"]["has_password"] is True
