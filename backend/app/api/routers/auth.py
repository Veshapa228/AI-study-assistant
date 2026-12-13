"""Authentication HTTP endpoints (FR-AUTH-1 … FR-AUTH-5)."""

from __future__ import annotations

import secrets
from urllib.parse import quote

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import RedirectResponse

from app.api.auth_http import clear_auth_cookies, set_auth_cookies, user_response
from app.api.dependencies import (
    AuthServiceDep,
    CurrentAuthDep,
    DbSessionDep,
    SettingsDep,
)
from app.application.usernames import is_username_taken, pick_free_username
from app.config.settings import Settings
from app.domain.enums import UiLanguage
from app.domain.exceptions import (
    AuthenticationError,
    ConflictError,
    RateLimitError,
    ValidationError,
)
from app.domain.usernames import normalize_username
from app.schemas.auth import (
    GoogleCompleteRequest,
    GoogleCompleteResponse,
    GoogleConfigResponse,
    GooglePendingResponse,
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
from app.security import google_oauth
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


# --- Google sign-in --------------------------------------------------------------------------


def _google_cookie(response: Response, settings: Settings, name: str, value: str) -> None:
    response.set_cookie(
        name,
        value,
        max_age=google_oauth.FLOW_MAX_AGE_SECONDS,
        path="/api/v1/auth/google",
        secure=settings.is_production,
        httponly=True,
        samesite="lax",  # sent on Google's top-level redirect back to us
    )


def _google_error(reason: str) -> RedirectResponse:
    return RedirectResponse(f"/login.html?google_error={quote(reason)}", status_code=303)


@router.get("/google/config", response_model=GoogleConfigResponse)
def google_config(settings: SettingsDep) -> GoogleConfigResponse:
    """Whether to show the "Continue with Google" button."""
    return GoogleConfigResponse(enabled=settings.google_login_enabled)


@router.get("/google/start")
def google_start(request: Request, settings: SettingsDep, next: str = "/") -> RedirectResponse:  # noqa: A002
    """Send the browser to Google's account chooser."""
    if not settings.google_login_enabled:
        return _google_error("google_unavailable")
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    enforce_rate_limit(
        _rate_limiter(request),
        key=f"auth:google:ip:{ip}",
        limit=settings.auth_login_max_per_ip,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    flow = google_oauth.new_flow(next)
    response = RedirectResponse(google_oauth.authorize_url(settings, flow), status_code=303)
    _google_cookie(response, settings, google_oauth.FLOW_COOKIE, flow.to_cookie())
    return response


@router.get("/google/callback")
def google_callback(
    request: Request,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Google sends the browser back here with a one-time code."""
    flow = google_oauth.GoogleFlow.from_cookie(request.cookies.get(google_oauth.FLOW_COOKIE))
    if error == "access_denied":
        response = _google_error("google_cancelled")
    elif (
        not settings.google_login_enabled
        or flow is None
        or not code
        or not state
        or not secrets.compare_digest(state, flow.state)
    ):
        response = _google_error("google_failed")
    else:
        try:
            claims = google_oauth.exchange_code(settings, code=code, verifier=flow.verifier)
            identity = google_oauth.identity_from_claims(
                claims, settings=settings, nonce=flow.nonce
            )
            outcome = auth_service.google_sign_in(identity, next_path=flow.next_path)
        except (AuthenticationError, ValidationError) as exc:
            session.rollback()
            response = _google_error(str(exc.details.get("reason", "google_failed")))
        else:
            session.commit()
            if isinstance(outcome, str):
                response = RedirectResponse("/google-signup.html", status_code=303)
                _google_cookie(response, settings, google_oauth.PENDING_COOKIE, outcome)
            else:
                _user, tokens = outcome
                response = RedirectResponse(flow.next_path, status_code=303)
                set_auth_cookies(
                    response,
                    settings=settings,
                    session_token=tokens.session_token,
                    csrf_token=tokens.csrf_token,
                )
    response.delete_cookie(google_oauth.FLOW_COOKIE, path="/api/v1/auth/google")
    return response


@router.get("/google/pending", response_model=GooglePendingResponse)
def google_pending(
    request: Request, auth_service: AuthServiceDep, session: DbSessionDep
) -> GooglePendingResponse:
    """Details for the "finish signing up" page of a new Google user."""
    pending = auth_service.google_pending(request.cookies.get(google_oauth.PENDING_COOKIE))
    return GooglePendingResponse(
        email=pending.email,
        display_name=pending.display_name,
        suggested_username=pick_free_username(session, pending.display_name, pending.email),
    )


@router.post("/google/complete", response_model=GoogleCompleteResponse)
def google_complete(
    body: GoogleCompleteRequest,
    request: Request,
    response: Response,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> GoogleCompleteResponse:
    """Create the account of a new Google user after they pick a username and accept the Terms."""
    try:
        user, tokens, next_path = auth_service.complete_google_signup(
            request.cookies.get(google_oauth.PENDING_COOKIE),
            username=body.username,
            accept_terms=body.accept_terms,
            ui_language=UiLanguage(body.ui_language),
        )
    except ConflictError:
        session.commit()  # keep the removal of a sign-up that can no longer finish
        raise
    session.commit()
    set_auth_cookies(
        response,
        settings=settings,
        session_token=tokens.session_token,
        csrf_token=tokens.csrf_token,
    )
    response.delete_cookie(google_oauth.PENDING_COOKIE, path="/api/v1/auth/google")
    return GoogleCompleteResponse(user=user_response(user), next=next_path)
