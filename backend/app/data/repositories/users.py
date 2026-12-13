"""Persistence for ``User`` rows."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.data.models.user import User
from app.domain.enums import UserRole
from app.security.emails import normalize_email

UserFilter = Literal["all", "admins", "banned"]
_LIKE_SPECIAL = re.compile(r"([\\%_])")


class UserRepository:
    """Email uniqueness is enforced by ``ix_users_email_lower``."""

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

    def delete(self, user: User) -> None:
        self._session.delete(user)

    def list_users(
        self,
        *,
        limit: int,
        offset: int,
        query: str | None = None,
        user_filter: UserFilter = "all",
    ) -> tuple[list[User], int]:
        """Newest first. ``query`` matches name, username or email (case-insensitive)."""
        conditions = []
        cleaned = (query or "").strip()
        if cleaned:
            pattern = f"%{_LIKE_SPECIAL.sub(r'\\\1', cleaned)}%"
            conditions.append(
                or_(
                    User.email.ilike(pattern, escape="\\"),
                    User.display_name.ilike(pattern, escape="\\"),
                    User.username.ilike(pattern, escape="\\"),
                )
            )
        if user_filter == "admins":
            conditions.append(User.role == UserRole.ADMIN.value)
        elif user_filter == "banned":
            conditions.append(or_(User.is_active.is_(False), User.banned_until > datetime.now(UTC)))
        total = int(
            self._session.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
        )
        statement = (
            select(User)
            .where(*conditions)
            .order_by(User.created_at.desc(), User.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.scalars(statement)), total

    def count_admins(self) -> int:
        return int(
            self._session.scalar(
                select(func.count()).select_from(User).where(User.role == UserRole.ADMIN.value)
            )
            or 0
        )

    def usage_summary(self) -> dict[str, int]:
        total = int(self._session.scalar(select(func.count()).select_from(User)) or 0)
        active = int(
            self._session.scalar(
                select(func.count()).select_from(User).where(User.is_active.is_(True))
            )
            or 0
        )
        verified = int(
            self._session.scalar(
                select(func.count()).select_from(User).where(User.email_verified_at.is_not(None))
            )
            or 0
        )
        admins = self.count_admins()
        return {
            "users_total": total,
            "users_active": active,
            "users_verified": verified,
            "users_admin": admins,
        }

    def mark_email_verified(self, user: User, *, when: datetime) -> None:
        user.email_verified_at = when

    def record_login(self, user: User, *, when: datetime) -> None:
        user.last_login_at = when

    def set_password_hash(self, user: User, password_hash: str) -> None:
        user.password_hash = password_hash
        user.has_password = True  # e.g. a Google account that now also has a password

    def set_active(self, user: User, *, is_active: bool) -> None:
        user.is_active = is_active

    def set_role(self, user: User, *, role: UserRole) -> None:
        user.role = role.value

    def update_profile(
        self,
        user: User,
        *,
        display_name: str | None = None,
        ui_language: str | None = None,
    ) -> None:
        if display_name is not None:
            user.display_name = display_name
        if ui_language is not None:
            user.ui_language = ui_language
