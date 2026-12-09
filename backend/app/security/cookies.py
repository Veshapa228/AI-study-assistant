"""Session and CSRF cookie names and attributes (ADR 0002)."""

from __future__ import annotations

from typing import Any

from app.config.settings import Settings

SESSION_COOKIE = "session"
CSRF_COOKIE = "csrf"
HOST_SESSION_COOKIE = "__Host-session"
HOST_CSRF_COOKIE = "__Host-csrf"
CSRF_HEADER = "X-CSRF-Token"


def session_cookie_name(settings: Settings) -> str:
    """``__Host-`` prefix in production (requires Secure, Path=/, no Domain)."""
    return HOST_SESSION_COOKIE if settings.is_production else SESSION_COOKIE


def csrf_cookie_name(settings: Settings) -> str:
    return HOST_CSRF_COOKIE if settings.is_production else CSRF_COOKIE


def cookie_common_kwargs(settings: Settings, *, max_age: int) -> dict[str, Any]:
    """Shared flags for both auth cookies."""
    return {
        "max_age": max_age,
        "path": "/",
        "secure": settings.is_production,
        "samesite": "lax",
    }
