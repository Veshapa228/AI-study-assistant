"""Google sign-in with OpenID Connect (authorization code flow with PKCE).

The browser is sent to Google with a random ``state``, ``nonce`` and PKCE challenge kept in a
short-lived HttpOnly cookie. Google sends the browser back with a one-time code, which the
server exchanges directly with Google over TLS. Because the ID token arrives in that direct
response from Google's token endpoint, its signature does not need to be checked separately
(OpenID Connect Core 3.1.3.7); its issuer, audience, expiry, nonce and email are checked here.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config.settings import Settings
from app.domain.exceptions import AuthenticationError

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - a URL, not a password
ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
FLOW_COOKIE = "sm_google_flow"
PENDING_COOKIE = "sm_google_pending"
FLOW_MAX_AGE_SECONDS = 600


@dataclass(frozen=True, slots=True)
class GoogleFlow:
    """What the browser must bring back from Google for the sign-in to count."""

    state: str
    nonce: str
    verifier: str
    next_path: str

    def to_cookie(self) -> str:
        raw = json.dumps([self.state, self.nonce, self.verifier, self.next_path])
        return base64.urlsafe_b64encode(raw.encode()).decode()

    @classmethod
    def from_cookie(cls, value: str | None) -> GoogleFlow | None:
        if not value:
            return None
        try:
            state, nonce, verifier, next_path = json.loads(base64.urlsafe_b64decode(value))
        except (ValueError, TypeError):
            return None
        if not all(isinstance(part, str) for part in (state, nonce, verifier, next_path)):
            return None
        return cls(state, nonce, verifier, safe_next_path(next_path))


@dataclass(frozen=True, slots=True)
class GoogleIdentity:
    subject: str
    email: str
    name: str


def safe_next_path(value: str | None) -> str:
    """Only same-site paths, so the sign-in cannot redirect people to another website."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    return value[:300]


def new_flow(next_path: str | None) -> GoogleFlow:
    return GoogleFlow(
        state=secrets.token_urlsafe(24),
        nonce=secrets.token_urlsafe(24),
        verifier=secrets.token_urlsafe(48),
        next_path=safe_next_path(next_path),
    )


def authorize_url(settings: Settings, flow: GoogleFlow) -> str:
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(flow.verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": flow.state,
            "nonce": flow.nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _decode_claims(id_token: str) -> dict[str, Any]:
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError) as exc:
        raise AuthenticationError(
            "Google sign-in failed.", details={"reason": "google_failed"}
        ) from exc
    if not isinstance(claims, dict):
        raise AuthenticationError("Google sign-in failed.", details={"reason": "google_failed"})
    return claims


def identity_from_claims(
    claims: dict[str, Any], *, settings: Settings, nonce: str, now: float | None = None
) -> GoogleIdentity:
    """Check the ID token's claims and return who signed in."""
    failed = AuthenticationError("Google sign-in failed.", details={"reason": "google_failed"})
    current = time.time() if now is None else now
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if (
        claims.get("iss") not in ISSUERS
        or settings.google_client_id not in audiences
        or not isinstance(claims.get("exp"), int | float)
        or claims["exp"] < current - 60
        or not secrets.compare_digest(str(claims.get("nonce", "")), nonce)
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
    ):
        raise failed
    email = claims.get("email")
    if not isinstance(email, str) or claims.get("email_verified") is not True:
        raise AuthenticationError(
            "Your Google account's email address is not verified.",
            details={"reason": "google_email_unverified"},
        )
    name = claims.get("name") if isinstance(claims.get("name"), str) else ""
    return GoogleIdentity(subject=claims["sub"], email=email, name=(name or "").strip()[:100])


def exchange_code(settings: Settings, *, code: str, verifier: str) -> dict[str, Any]:
    """Trade the one-time code for Google's ID token claims (direct call to Google)."""
    secret = (
        settings.google_client_secret.get_secret_value() if settings.google_client_secret else ""
    )
    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise AuthenticationError(
            "Google could not be reached. Please try again.", details={"reason": "google_failed"}
        ) from exc
    if response.status_code != 200:
        raise AuthenticationError("Google sign-in failed.", details={"reason": "google_failed"})
    id_token = response.json().get("id_token")
    if not isinstance(id_token, str):
        raise AuthenticationError("Google sign-in failed.", details={"reason": "google_failed"})
    return _decode_claims(id_token)
