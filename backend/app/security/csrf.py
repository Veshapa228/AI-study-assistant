"""CSRF and Origin checks for cookie-authenticated state changes (ADR 0002)."""

from __future__ import annotations

import hmac

from fastapi import Request

from app.config.settings import Settings
from app.data.models.user import UserSession
from app.domain.exceptions import PermissionDeniedError
from app.security.cookies import CSRF_HEADER
from app.security.tokens import hash_token

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def validate_origin(request: Request, settings: Settings) -> None:
    """Reject cross-origin state-changing requests.

    Browsers send ``Origin`` on cross-site and most same-site POST requests. ``TestClient``
    and same-origin navigations may omit it; in production a missing Origin is rejected.
    """
    if request.method.upper() in _SAFE_METHODS:
        return
    origin = request.headers.get("Origin")
    if origin is None:
        if settings.is_production:
            raise PermissionDeniedError("Missing Origin header.")
        return
    if origin != settings.app_origin:
        raise PermissionDeniedError("Invalid Origin header.")


def validate_csrf(request: Request, user_session: UserSession) -> None:
    """Require ``X-CSRF-Token`` to match the session's stored CSRF hash."""
    if request.method.upper() in _SAFE_METHODS:
        return
    raw = request.headers.get(CSRF_HEADER)
    if not raw or not hmac.compare_digest(hash_token(raw), user_session.csrf_token_hash):
        raise PermissionDeniedError("Invalid or missing CSRF token.")
