"""Persistence for ``UserSession`` rows."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session, joinedload

from app.data.models.user import UserSession
from app.security.tokens import hash_token


class SessionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, user_session: UserSession) -> UserSession:
        self._session.add(user_session)
        self._session.flush()
        return user_session

    def get_by_raw_token(self, raw_token: str) -> UserSession | None:
        """Look up a session by the raw cookie value, loading the related user."""
        statement = (
            select(UserSession)
            .where(UserSession.token_hash == hash_token(raw_token))
            .options(joinedload(UserSession.user))
        )
        return self._session.scalars(statement).unique().one_or_none()

    def touch(self, user_session: UserSession, *, when: datetime, expires_at: datetime) -> None:
        user_session.last_seen_at = when
        user_session.expires_at = expires_at

    def delete(self, user_session: UserSession) -> None:
        self._session.delete(user_session)

    def delete_all_for_user(self, user_id: uuid.UUID) -> int:
        result = self._session.execute(delete(UserSession).where(UserSession.user_id == user_id))
        if not isinstance(result, CursorResult):
            return 0
        return int(result.rowcount or 0)
