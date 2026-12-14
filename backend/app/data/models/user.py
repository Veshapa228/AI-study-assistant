"""Account and authentication ORM models (Phase 3)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin, TimestampMixin
from app.domain.enums import ProfileVisibility, SecurityTokenPurpose, UiLanguage, UserRole


class User(TimestampMixin, Base):
    """Registered account (FR-AUTH-1, FR-I18N-1, FR-ADMIN-*)."""

    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_email_lower", text("lower(email)"), unique=True),
        Index("ix_users_username", "username", unique=True),
        Index("ix_users_invite_code", "invite_code", unique=True),
        Index("ix_users_google_sub", "google_sub", unique=True),
        CheckConstraint(
            "username ~ '^[a-z][a-z0-9_]{2,29}$'",
            name="username_format",
        ),
        CheckConstraint(
            f"role IN ('{UserRole.USER.value}', '{UserRole.ADMIN.value}')",
            name="role_values",
        ),
        CheckConstraint(
            f"ui_language IN ('{UiLanguage.EN.value}', '{UiLanguage.KA.value}')",
            name="ui_language_values",
        ),
        CheckConstraint(
            "profile_visibility IN ("
            f"'{ProfileVisibility.EVERYONE.value}', '{ProfileVisibility.FRIENDS.value}')",
            name="profile_visibility_values",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.USER.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # A temporary ban: the account cannot sign in until then. A permanent ban is is_active=False.
    banned_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ui_language: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        default=UiLanguage.EN.value,
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Public handle for finding friends (lowercase), chosen when registering.
    username: Mapped[str] = mapped_column(String(30), nullable=False)
    # When the person agreed to the Terms of Service (null for accounts made before the terms).
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Google account linked for "Continue with Google" (the stable "sub" id, not the email).
    google_sub: Mapped[str | None] = mapped_column(String(255))
    # False for accounts created with Google until the person sets a password themselves.
    has_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    # Secret part of the personal invite link; created on first use and resettable.
    invite_code: Mapped[str | None] = mapped_column(String(32))
    # Public profile: a short "about me", the current profile picture (its file is stored as
    # <user_id>/avatar/<avatar_id>.webp) and who may open the profile page.
    bio: Mapped[str | None] = mapped_column(String(300))
    avatar_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    profile_visibility: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=ProfileVisibility.EVERYONE.value,
        server_default=ProfileVisibility.EVERYONE.value,
    )

    sessions: Mapped[list[UserSession]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    security_tokens: Mapped[list[SecurityToken]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserSession(CreatedAtMixin, Base):
    """Server-side session; only the token hash is stored (ADR 0002, FR-AUTH-3)."""

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    user: Mapped[User] = relationship(back_populates="sessions")


class SecurityToken(CreatedAtMixin, Base):
    """Single-use email verification or password-reset token (FR-AUTH-2, FR-AUTH-4)."""

    __tablename__ = "security_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ("
            f"'{SecurityTokenPurpose.VERIFY_EMAIL.value}', "
            f"'{SecurityTokenPurpose.RESET_PASSWORD.value}')",
            name="purpose_values",
        ),
        Index("ix_security_tokens_token_hash", "token_hash", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="security_tokens")


class LoginAttempt(Base):
    """Failed/successful login attempt for rate limiting (FR-AUTH-5)."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_email_attempted_at", "email_normalized", "attempted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AdminRoleChange(CreatedAtMixin, Base):
    """Audit log for admin role grants and revocations (FR-ADMIN-2)."""

    __tablename__ = "admin_role_changes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )
    old_role: Mapped[str] = mapped_column(String(20), nullable=False)
    new_role: Mapped[str] = mapped_column(String(20), nullable=False)


class PendingOAuthSignup(CreatedAtMixin, Base):
    """A Google sign-in for a new person, waiting for them to pick a username and accept the
    Terms. Only the hash of the browser's token is stored; rows expire after a few minutes."""

    __tablename__ = "pending_oauth_signups"
    __table_args__ = (Index("ix_pending_oauth_signups_token_hash", "token_hash", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    next_path: Mapped[str] = mapped_column(String(300), nullable=False, default="/")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
