"""Authentication use cases: register, login, logout, verify email, resolve session."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.data.models.user import SecurityToken, User, UserSession
from app.data.repositories.login_attempts import LoginAttemptRepository
from app.data.repositories.security_tokens import SecurityTokenRepository
from app.data.repositories.sessions import SessionRepository
from app.data.repositories.users import UserRepository
from app.domain.enums import SecurityTokenPurpose, UiLanguage, UserRole
from app.domain.exceptions import (
    AuthenticationError,
    ConflictError,
    ServiceUnavailableError,
    ValidationError,
)
from app.email.sender import EmailMessage, EmailSender
from app.email.templates import verification_email
from app.security.emails import normalize_email
from app.security.passwords import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.security.tokens import generate_token, hash_token

logger = logging.getLogger(__name__)

GENERIC_LOGIN_FAILURE = "Invalid email or password."
GENERIC_REGISTER_CONFLICT = "Unable to create an account with that email."
EMAIL_NOT_VERIFIED = "Please verify your email before logging in."
INVALID_VERIFICATION_LINK = "This verification link is invalid or has expired."


@dataclass(frozen=True, slots=True)
class SessionTokens:
    """Raw tokens returned once to the API layer for Set-Cookie."""

    session_token: str
    csrf_token: str


@dataclass(frozen=True, slots=True)
class AuthenticatedSession:
    user: User
    session: UserSession


class AuthService:
    def __init__(self, session: Session, settings: Settings, mailer: EmailSender) -> None:
        self._session = session
        self._settings = settings
        self._mailer = mailer
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)
        self._security_tokens = SecurityTokenRepository(session)
        self._login_attempts = LoginAttemptRepository(session)

    def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        ui_language: UiLanguage = UiLanguage.EN,
    ) -> User:
        """Create an unverified account and email a verification link (FR-AUTH-1, FR-AUTH-2)."""
        cleaned_name = display_name.strip()
        if not cleaned_name or len(cleaned_name) > 100:
            raise ValidationError(
                "Display name must be between 1 and 100 characters.",
                details={"field": "display_name"},
            )
        validate_password_strength(password, min_length=self._settings.password_min_length)

        user = User(
            email=normalize_email(email),
            display_name=cleaned_name,
            password_hash=hash_password(password),
            role=UserRole.USER.value,
            ui_language=ui_language.value,
            is_active=True,
        )
        try:
            self._users.add(user)
        except IntegrityError as exc:
            raise ConflictError(GENERIC_REGISTER_CONFLICT) from exc

        raw_token = generate_token()
        now = datetime.now(UTC)
        self._security_tokens.add(
            SecurityToken(
                user_id=user.id,
                purpose=SecurityTokenPurpose.VERIFY_EMAIL.value,
                token_hash=hash_token(raw_token),
                expires_at=now + timedelta(seconds=self._settings.security_token_ttl_seconds),
            )
        )
        self._session.flush()
        self._send_verification_email(user, raw_token=raw_token)
        return user

    def verify_email(self, raw_token: str) -> User:
        """Mark the account verified when ``raw_token`` is unused and unexpired (FR-AUTH-2)."""
        cleaned = raw_token.strip()
        if not cleaned:
            raise ValidationError(INVALID_VERIFICATION_LINK, details={"field": "token"})

        now = datetime.now(UTC)
        token = self._security_tokens.get_usable(
            cleaned,
            purpose=SecurityTokenPurpose.VERIFY_EMAIL,
            now=now,
        )
        if token is None:
            raise ValidationError(INVALID_VERIFICATION_LINK, details={"field": "token"})

        user = token.user
        if user.email_verified_at is None:
            self._users.mark_email_verified(user, when=now)
        self._security_tokens.mark_used(token, when=now)
        return user

    def login(self, *, email: str, password: str) -> tuple[User, SessionTokens]:
        """Validate credentials and create a new server-side session (FR-AUTH-3)."""
        now = datetime.now(UTC)
        user = self._users.get_by_email(email)

        if user is None or not verify_password(user.password_hash, password):
            self._login_attempts.add(email=email, succeeded=False, when=now)
            raise AuthenticationError(GENERIC_LOGIN_FAILURE)

        if not user.is_active:
            self._login_attempts.add(email=email, succeeded=False, when=now)
            raise AuthenticationError(GENERIC_LOGIN_FAILURE)

        if user.email_verified_at is None:
            self._login_attempts.add(email=email, succeeded=False, when=now)
            raise AuthenticationError(EMAIL_NOT_VERIFIED)

        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        self._login_attempts.add(email=email, succeeded=True, when=now)
        self._users.record_login(user, when=now)
        tokens = self._create_session(user, now=now)
        return user, tokens

    def logout(self, user_session: UserSession) -> None:
        self._sessions.delete(user_session)

    def resolve_session(self, raw_session_token: str | None) -> AuthenticatedSession | None:
        """Return the active session for a cookie value, or ``None`` if missing/expired."""
        if not raw_session_token:
            return None
        user_session = self._sessions.get_by_raw_token(raw_session_token)
        if user_session is None:
            return None

        now = datetime.now(UTC)
        if not self._session_is_valid(user_session, now=now):
            self._sessions.delete(user_session)
            return None

        if not user_session.user.is_active:
            self._sessions.delete(user_session)
            return None

        absolute_deadline = user_session.created_at + timedelta(
            seconds=self._settings.session_absolute_timeout_seconds
        )
        idle_expiry = now + timedelta(seconds=self._settings.session_idle_timeout_seconds)
        self._sessions.touch(
            user_session,
            when=now,
            expires_at=min(idle_expiry, absolute_deadline),
        )
        return AuthenticatedSession(user=user_session.user, session=user_session)

    def _send_verification_email(self, user: User, *, raw_token: str) -> None:
        language = UiLanguage(user.ui_language)
        verify_url = (
            f"{self._settings.app_origin.rstrip('/')}/verify-email.html?"
            f"{urlencode({'token': raw_token})}"
        )
        content = verification_email(
            language=language,
            display_name=user.display_name,
            verify_url=verify_url,
        )
        try:
            self._mailer.send(
                EmailMessage(
                    to_address=user.email,
                    subject=content.subject,
                    text_body=content.text_body,
                    html_body=content.html_body,
                )
            )
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning(
                "Failed to send verification email to %s: %s",
                user.email,
                type(exc).__name__,
            )
            raise ServiceUnavailableError(
                "We could not send the verification email. Please try again shortly."
            ) from exc

    def _create_session(self, user: User, *, now: datetime) -> SessionTokens:
        session_token = generate_token()
        csrf_token = generate_token()
        absolute_deadline = now + timedelta(seconds=self._settings.session_absolute_timeout_seconds)
        idle_expiry = now + timedelta(seconds=self._settings.session_idle_timeout_seconds)
        self._sessions.add(
            UserSession(
                user_id=user.id,
                token_hash=hash_token(session_token),
                csrf_token_hash=hash_token(csrf_token),
                last_seen_at=now,
                expires_at=min(idle_expiry, absolute_deadline),
            )
        )
        return SessionTokens(session_token=session_token, csrf_token=csrf_token)

    def _session_is_valid(self, user_session: UserSession, *, now: datetime) -> bool:
        if user_session.expires_at <= now:
            return False
        absolute_deadline = user_session.created_at + timedelta(
            seconds=self._settings.session_absolute_timeout_seconds
        )
        return absolute_deadline > now
