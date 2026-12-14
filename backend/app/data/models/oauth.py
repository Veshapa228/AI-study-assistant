"""Apps connected through OAuth to the MCP server (for example Claude or ChatGPT).

An app registers itself (``OAuthClient``), a person approves it once (``OAuthGrant``), and the
app then holds short-lived access tokens and a refresh token (``OAuthToken``). Only SHA-256
hashes of codes and tokens are stored, like sign-in sessions.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin


class OAuthClient(CreatedAtMixin, Base):
    """An app that registered itself with dynamic client registration (RFC 7591)."""

    __tablename__ = "oauth_clients"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    client_name: Mapped[str] = mapped_column(String(100), nullable=False)
    redirect_uris: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)


class OAuthGrant(CreatedAtMixin, Base):
    """One person's approval of one app; disconnecting deletes it and all its tokens."""

    __tablename__ = "oauth_grants"
    __table_args__ = (
        UniqueConstraint("user_id", "client_ref", name="uq_oauth_grants_user_id_client_ref"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    client_ref: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scope: Mapped[str] = mapped_column(String(200), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthCode(CreatedAtMixin, Base):
    """A one-time authorization code, exchanged within minutes for tokens (PKCE S256)."""

    __tablename__ = "oauth_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("oauth_grants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    code_challenge: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OAuthToken(CreatedAtMixin, Base):
    """An access token (about an hour) or a refresh token (rotated on every use)."""

    __tablename__ = "oauth_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("oauth_grants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
