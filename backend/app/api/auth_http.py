"""Shared helpers for auth cookie responses."""

from __future__ import annotations

from typing import Any

from fastapi import Response

from app.config.settings import Settings
from app.schemas.auth import UserResponse
from app.security.cookies import cookie_common_kwargs, csrf_cookie_name, session_cookie_name


def user_response(user: Any) -> UserResponse:
    response = UserResponse.model_validate(user)
    response.google_linked = bool(getattr(user, "google_sub", None))
    avatar_id = getattr(user, "avatar_id", None)
    if avatar_id is not None:
        response.avatar_url = f"/api/v1/profiles/{user.id}/avatar/{avatar_id}"
    return response


def set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    session_token: str,
    csrf_token: str,
) -> None:
    common = cookie_common_kwargs(
        settings,
        max_age=settings.session_absolute_timeout_seconds,
    )
    response.set_cookie(
        key=session_cookie_name(settings),
        value=session_token,
        httponly=True,
        **common,
    )
    response.set_cookie(
        key=csrf_cookie_name(settings),
        value=csrf_token,
        httponly=False,
        **common,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    # delete_cookie must mirror set_cookie flags or browsers keep Secure/__Host- cookies.
    common = cookie_common_kwargs(settings, max_age=0)
    delete_kwargs = {
        "path": common["path"],
        "secure": common["secure"],
        "samesite": common["samesite"],
    }
    response.delete_cookie(
        key=session_cookie_name(settings),
        httponly=True,
        **delete_kwargs,
    )
    response.delete_cookie(
        key=csrf_cookie_name(settings),
        httponly=False,
        **delete_kwargs,
    )
