"""Persistence for login attempt history (FR-AUTH-5)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.data.models.user import LoginAttempt
from app.security.emails import normalize_email


class LoginAttemptRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, *, email: str, succeeded: bool, when: datetime | None = None) -> LoginAttempt:
        attempt = LoginAttempt(
            email_normalized=normalize_email(email),
            succeeded=succeeded,
        )
        if when is not None:
            attempt.attempted_at = when
        self._session.add(attempt)
        self._session.flush()
        return attempt

    def count_failures_since_last_success(self, email: str, *, since: datetime) -> int:
        """Count failed attempts after the most recent success (or ``since`` if none)."""
        normalized = normalize_email(email)
        last_success_at = self._session.scalar(
            select(func.max(LoginAttempt.attempted_at)).where(
                LoginAttempt.email_normalized == normalized,
                LoginAttempt.succeeded.is_(True),
                LoginAttempt.attempted_at >= since,
            )
        )
        if last_success_at is not None:
            # Strictly after the success so same-timestamp earlier failures are ignored.
            failure_filter = LoginAttempt.attempted_at > last_success_at
        else:
            failure_filter = LoginAttempt.attempted_at >= since
        statement = (
            select(func.count())
            .select_from(LoginAttempt)
            .where(
                LoginAttempt.email_normalized == normalized,
                LoginAttempt.succeeded.is_(False),
                failure_filter,
            )
        )
        return int(self._session.scalar(statement) or 0)

    def latest_failure_at(self, email: str, *, since: datetime) -> datetime | None:
        normalized = normalize_email(email)
        return self._session.scalar(
            select(LoginAttempt.attempted_at)
            .where(
                LoginAttempt.email_normalized == normalized,
                LoginAttempt.succeeded.is_(False),
                LoginAttempt.attempted_at >= since,
            )
            .order_by(desc(LoginAttempt.attempted_at))
            .limit(1)
        )
