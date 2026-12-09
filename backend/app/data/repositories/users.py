"""Persistence for ``User`` rows."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models.user import User
from app.security.emails import normalize_email


class UserRepository:
    """Owner-aware lookups will appear when other user-owned tables exist.

    Email uniqueness is enforced by ``ix_users_email_lower``; callers should catch integrity
    errors and map them to a generic conflict message (FR-AUTH-1).
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        normalized = normalize_email(email)
        statement = select(User).where(func.lower(User.email) == normalized)
        return self._session.scalars(statement).one_or_none()

    def add(self, user: User) -> User:
        self._session.add(user)
        self._session.flush()
        return user

    def mark_email_verified(self, user: User, *, when: datetime) -> None:
        user.email_verified_at = when

    def record_login(self, user: User, *, when: datetime) -> None:
        user.last_login_at = when
