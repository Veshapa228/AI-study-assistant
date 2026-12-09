"""Shared helpers for auth cookie responses."""

from __future__ import annotations

from typing import Any

from fastapi import Response

from app.config.settings import Settings
from app.schemas.auth import UserResponse
from app.security.cookies import cookie_common_kwargs, csrf_cookie_name, session_cookie_name


def user_response(user: Any) -> UserResponse:
    return UserResponse.model_validate(user)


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
    common = cookie_common_kwargs(settings, max_age=0)
    response.delete_cookie(key=session_cookie_name(settings), path=common["path"])
    response.delete_cookie(key=csrf_cookie_name(settings), path=common["path"])
