"""Authentication HTTP endpoints (FR-AUTH-1 … FR-AUTH-5)."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.auth_http import clear_auth_cookies, set_auth_cookies, user_response
from app.api.dependencies import (
    AuthServiceDep,
    CurrentAuthDep,
    DbSessionDep,
    SettingsDep,
)
from app.domain.enums import UiLanguage
from app.domain.exceptions import AuthenticationError, RateLimitError
from app.schemas.auth import (
    LoginRequest,
    MessageResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RegisterRequest,
    RegisterResponse,
    SessionResponse,
    VerifyEmailRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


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
    user = auth_service.register(
        email=str(body.email),
        password=body.password,
        display_name=body.display_name,
        ui_language=UiLanguage(body.ui_language),
    )
    session.commit()
    return RegisterResponse(
        user=user_response(user),
        message="Account created. Please verify your email before logging in.",
    )


@router.post("/verify-email", response_model=SessionResponse)
def verify_email(
    body: VerifyEmailRequest,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
) -> SessionResponse:
    user = auth_service.verify_email(body.token)
    session.commit()
    return SessionResponse(user=user_response(user))


@router.post("/password-reset/request", response_model=MessageResponse)
def password_reset_request(
    body: PasswordResetRequest,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
) -> MessageResponse:
    message = auth_service.request_password_reset(email=str(body.email))
    session.commit()
    return MessageResponse(message=message)


@router.post("/password-reset/confirm", response_model=MessageResponse)
def password_reset_confirm(
    body: PasswordResetConfirmRequest,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
) -> MessageResponse:
    auth_service.confirm_password_reset(raw_token=body.token, new_password=body.new_password)
    session.commit()
    return MessageResponse(message="Password updated. You can log in with your new password.")


@router.post("/login", response_model=SessionResponse)
def login(
    body: LoginRequest,
    response: Response,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> SessionResponse:
    try:
        user, tokens = auth_service.login(email=str(body.email), password=body.password)
    except (AuthenticationError, RateLimitError):
        # Persist failed attempts so lockout survives the request rollback.
        session.commit()
        raise
    session.commit()
    set_auth_cookies(
        response,
        settings=settings,
        session_token=tokens.session_token,
        csrf_token=tokens.csrf_token,
    )
    return SessionResponse(user=user_response(user))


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
    clear_auth_cookies(response, settings)


@router.get("/me", response_model=SessionResponse)
def me(auth: CurrentAuthDep) -> SessionResponse:
    return SessionResponse(user=user_response(auth.user))
