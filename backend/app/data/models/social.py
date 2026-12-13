"""Friends, blocks and shared study material (social features, stage 1)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin
from app.domain.enums import FriendshipStatus, SharedItemType


def _values(enum: type[FriendshipStatus | SharedItemType]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Friendship(CreatedAtMixin, Base):
    """A friend request or friendship. The pair is stored ordered so it exists only once."""

    __tablename__ = "friendships"
    __table_args__ = (
        UniqueConstraint("user_low_id", "user_high_id", name="uq_friendships_pair"),
        CheckConstraint("user_low_id < user_high_id", name="friendship_pair_ordered"),
        CheckConstraint(
            "requester_id IN (user_low_id, user_high_id)", name="friendship_requester_in_pair"
        ),
        CheckConstraint(f"status IN ({_values(FriendshipStatus)})", name="friendship_status"),
        Index("ix_friendships_user_high_id", "user_high_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_low_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    user_high_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserBlock(CreatedAtMixin, Base):
    """The blocker no longer receives requests, shares or messages from the blocked user."""

    __tablename__ = "user_blocks"
    __table_args__ = (
        UniqueConstraint("blocker_id", "blocked_id", name="uq_user_blocks_pair"),
        CheckConstraint("blocker_id <> blocked_id", name="user_block_not_self"),
        Index("ix_user_blocks_blocked_id", "blocked_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    blocker_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


class SharedItem(CreatedAtMixin, Base):
    """A note, quiz or deck sent to a friend: a snapshot the recipient can save as a copy."""

    __tablename__ = "shared_items"
    __table_args__ = (
        CheckConstraint(f"item_type IN ({_values(SharedItemType)})", name="shared_item_type"),
        Index("ix_shared_items_recipient_id_created_at", "recipient_id", "created_at"),
        Index("ix_shared_items_sender_id_created_at", "sender_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    sender_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    item_type: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str | None] = mapped_column(String(500))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
