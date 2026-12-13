"""Authentication HTTP endpoints (FR-AUTH-1 … FR-AUTH-5)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.auth_http import clear_auth_cookies, set_auth_cookies, user_response
from app.api.dependencies import (
    AuthServiceDep,
    CurrentAuthDep,
    DbSessionDep,
    SettingsDep,
)
from app.application.usernames import is_username_taken
from app.domain.enums import UiLanguage
from app.domain.exceptions import AuthenticationError, RateLimitError, ValidationError
from app.domain.usernames import normalize_username
from app.schemas.auth import (
    LoginRequest,
    MessageResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RegisterRequest,
    RegisterResponse,
    SessionResponse,
    UsernameAvailabilityResponse,
    VerifyEmailRequest,
)
from app.security.emails import normalize_email
from app.security.rate_limit import InMemoryRateLimiter, client_ip, enforce_rate_limit

router = APIRouter(prefix="/auth", tags=["auth"])


def _rate_limiter(request: Request) -> InMemoryRateLimiter:
    limiter: InMemoryRateLimiter = request.app.state.rate_limiter
    return limiter


USERNAME_CHECKS_PER_WINDOW = 120


@router.get("/username-available", response_model=UsernameAvailabilityResponse)
def username_available(
    username: str,
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
) -> UsernameAvailabilityResponse:
    """Lets the registration form say "taken" while the person types (usernames are public)."""
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    enforce_rate_limit(
        _rate_limiter(request),
        key=f"auth:username-check:ip:{ip}",
        limit=USERNAME_CHECKS_PER_WINDOW,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    try:
        cleaned = normalize_username(username[:40])
    except ValidationError as exc:
        return UsernameAvailabilityResponse(
            username=username[:40],
            available=False,
            reason=str(exc.details.get("reason", "username_format")),
        )
    if is_username_taken(session, cleaned):
        return UsernameAvailabilityResponse(
            username=cleaned, available=False, reason="username_taken"
        )
    return UsernameAvailabilityResponse(username=cleaned, available=True)


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    body: RegisterRequest,
    request: Request,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> RegisterResponse:
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    enforce_rate_limit(
        _rate_limiter(request),
        key=f"auth:register:ip:{ip}",
        limit=settings.auth_register_max_per_ip,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    user = auth_service.register(
        email=str(body.email),
        password=body.password,
        display_name=body.display_name,
        ui_language=UiLanguage(body.ui_language),
        username=body.username,
        accept_terms=body.accept_terms,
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
    request: Request,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    email_key = normalize_email(str(body.email))
    limiter = _rate_limiter(request)
    enforce_rate_limit(
        limiter,
        key=f"auth:password-reset:ip:{ip}",
        limit=settings.auth_password_reset_max_per_ip,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    enforce_rate_limit(
        limiter,
        key=f"auth:password-reset:email:{email_key}",
        limit=settings.auth_password_reset_max_per_email,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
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
    request: Request,
    response: Response,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> SessionResponse:
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    enforce_rate_limit(
        _rate_limiter(request),
        key=f"auth:login:ip:{ip}",
        limit=settings.auth_login_max_per_ip,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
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
