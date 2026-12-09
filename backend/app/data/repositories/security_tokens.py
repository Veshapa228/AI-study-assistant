"""Persistence for email verification and password-reset tokens."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.data.models.user import SecurityToken
from app.domain.enums import SecurityTokenPurpose
from app.security.tokens import hash_token


class SecurityTokenRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: SecurityToken) -> SecurityToken:
        self._session.add(token)
        self._session.flush()
        return token

    def get_usable(
        self,
        raw_token: str,
        *,
        purpose: SecurityTokenPurpose,
        now: datetime,
    ) -> SecurityToken | None:
        """Return a matching token that is unused and not expired."""
        statement = (
            select(SecurityToken)
            .where(
                SecurityToken.token_hash == hash_token(raw_token),
                SecurityToken.purpose == purpose.value,
                SecurityToken.used_at.is_(None),
                SecurityToken.expires_at > now,
            )
            .options(joinedload(SecurityToken.user))
        )
        return self._session.scalars(statement).unique().one_or_none()

    def mark_used(self, token: SecurityToken, *, when: datetime) -> None:
        token.used_at = when

    def invalidate_unused_for_user(
        self,
        user_id: uuid.UUID,
        *,
        purpose: SecurityTokenPurpose,
        when: datetime,
    ) -> None:
        """Mark outstanding tokens of ``purpose`` as used (e.g. after a successful reset)."""
        statement = select(SecurityToken).where(
            SecurityToken.user_id == user_id,
            SecurityToken.purpose == purpose.value,
            SecurityToken.used_at.is_(None),
        )
        for token in self._session.scalars(statement):
            token.used_at = when
