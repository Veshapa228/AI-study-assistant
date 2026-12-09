"""Authentication HTTP endpoints (FR-AUTH-1, FR-AUTH-3)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from app.api.dependencies import (
    AuthServiceDep,
    CurrentAuthDep,
    DbSessionDep,
    SettingsDep,
)
from app.domain.enums import UiLanguage
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
    SessionResponse,
    UserResponse,
    VerifyEmailRequest,
)
from app.security.cookies import (
    cookie_common_kwargs,
    csrf_cookie_name,
    session_cookie_name,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_response(user: Any) -> UserResponse:
    return UserResponse.model_validate(user)


def _set_auth_cookies(
    response: Response,
    *,
    settings: SettingsDep,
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


def _clear_auth_cookies(response: Response, settings: SettingsDep) -> None:
    common = cookie_common_kwargs(settings, max_age=0)
    response.delete_cookie(key=session_cookie_name(settings), path=common["path"])
    response.delete_cookie(key=csrf_cookie_name(settings), path=common["path"])


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    body: RegisterRequest,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
) -> RegisterResponse:
    """Create an account and send a verification email (FR-AUTH-1, FR-AUTH-2)."""
    user = auth_service.register(
        email=str(body.email),
        password=body.password,
        display_name=body.display_name,
        ui_language=UiLanguage(body.ui_language),
    )
    session.commit()
    return RegisterResponse(
        user=_user_response(user),
        message="Account created. Please verify your email before logging in.",
    )


@router.post("/verify-email", response_model=SessionResponse)
def verify_email(
    body: VerifyEmailRequest,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
) -> SessionResponse:
    """Confirm the email address using the one-time token from the verification link."""
    user = auth_service.verify_email(body.token)
    session.commit()
    return SessionResponse(user=_user_response(user))


@router.post("/login", response_model=SessionResponse)
def login(
    body: LoginRequest,
    response: Response,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> SessionResponse:
    user, tokens = auth_service.login(email=str(body.email), password=body.password)
    session.commit()
    _set_auth_cookies(
        response,
        settings=settings,
        session_token=tokens.session_token,
        csrf_token=tokens.csrf_token,
    )
    return SessionResponse(user=_user_response(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    auth: CurrentAuthDep,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> None:
    auth_service.logout(auth.session)
    session.commit()
    _clear_auth_cookies(response, settings)


@router.get("/me", response_model=SessionResponse)
def me(auth: CurrentAuthDep) -> SessionResponse:
    """Return the current user when a valid session cookie is present."""
    return SessionResponse(user=_user_response(auth.user))
