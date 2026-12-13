"""Deleting sign-in records that are no longer needed.

The worker calls this every so often. Without it, sessions that are never used again, old
email and password-reset links, sign-in attempts and abandoned Google sign-ups would stay
in the database forever (the Privacy Policy promises they are only kept for a short time).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.data.models.user import LoginAttempt, PendingOAuthSignup, SecurityToken, UserSession

# Sign-in attempts are only needed for the short lockout window; a month is plenty.
LOGIN_ATTEMPT_RETENTION = timedelta(days=30)
# Keep expired links a little longer, so a late click still finds the row and gets the
# usual "this link has expired" message rather than a different error.
SECURITY_TOKEN_GRACE = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class PurgeCounts:
    sessions: int
    security_tokens: int
    login_attempts: int
    pending_signups: int

    @property
    def total(self) -> int:
        return self.sessions + self.security_tokens + self.login_attempts + self.pending_signups


def _rows(result: Any) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def purge_expired_auth_rows(session: Session, *, now: datetime | None = None) -> PurgeCounts:
    """Delete expired sign-in rows; the caller commits."""
    current = now or datetime.now(UTC)
    return PurgeCounts(
        # A session's expires_at is already capped at its absolute lifetime.
        sessions=_rows(
            session.execute(delete(UserSession).where(UserSession.expires_at < current))
        ),
        security_tokens=_rows(
            session.execute(
                delete(SecurityToken).where(
                    SecurityToken.expires_at < current - SECURITY_TOKEN_GRACE
                )
            )
        ),
        login_attempts=_rows(
            session.execute(
                delete(LoginAttempt).where(
                    LoginAttempt.attempted_at < current - LOGIN_ATTEMPT_RETENTION
                )
            )
        ),
        pending_signups=_rows(
            session.execute(
                delete(PendingOAuthSignup).where(PendingOAuthSignup.expires_at < current)
            )
        ),
    )
