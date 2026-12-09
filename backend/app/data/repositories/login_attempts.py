"""Persistence for login attempt history (FR-AUTH-5)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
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

    def count_recent_failures(self, email: str, *, since: datetime) -> int:
        normalized = normalize_email(email)
        statement = (
            select(func.count())
            .select_from(LoginAttempt)
            .where(
                LoginAttempt.email_normalized == normalized,
                LoginAttempt.succeeded.is_(False),
                LoginAttempt.attempted_at >= since,
            )
        )
        return int(self._session.scalar(statement) or 0)
