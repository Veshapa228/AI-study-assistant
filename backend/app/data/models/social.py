"""Friends, blocks and shared study material (social features, stage 1)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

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


class DirectThread(CreatedAtMixin, Base):
    """A conversation: one-to-one between two users (pair stored ordered, once), or a group.

    A group has no pair; its people are in ``group_members`` and it has a title and an owner.
    """

    __tablename__ = "direct_threads"
    __table_args__ = (
        UniqueConstraint("user_low_id", "user_high_id", name="uq_direct_threads_pair"),
        CheckConstraint("user_low_id < user_high_id", name="direct_thread_pair_ordered"),
        CheckConstraint(
            "(is_group AND user_low_id IS NULL AND user_high_id IS NULL AND title IS NOT NULL)"
            " OR (NOT is_group AND user_low_id IS NOT NULL AND user_high_id IS NOT NULL)",
            name="direct_thread_kind",
        ),
        Index("ix_direct_threads_user_high_id", "user_high_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_low_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE")
    )
    user_high_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE")
    )
    is_group: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    title: Mapped[str | None] = mapped_column(String(80))
    # Who manages a group (rename, remove people). Passed on when they leave.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Highest message id each side has read; unread = newer messages from the other side.
    low_read_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    high_read_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class GroupMember(CreatedAtMixin, Base):
    """A person in a group conversation; ``created_at`` is when they joined."""

    __tablename__ = "group_members"
    __table_args__ = (Index("ix_group_members_user_id", "user_id"),)

    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("direct_threads.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Highest message id this person has read; unread = newer messages from others.
    read_message_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )


class DirectMessage(CreatedAtMixin, Base):
    """One message. The increasing integer id is the polling cursor."""

    __tablename__ = "direct_messages"
    __table_args__ = (
        Index("ix_direct_messages_thread_id_id", "thread_id", "id"),
        Index("ix_direct_messages_reply_to_id", "reply_to_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("direct_threads.id", ondelete="CASCADE"), nullable=False
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The message this one answers; kept as a quote even if that message is deleted later.
    reply_to_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("direct_messages.id", ondelete="SET NULL")
    )
    # One optional file or photo. The key is built from IDs, never from the uploaded name.
    attachment_key: Mapped[str | None] = mapped_column(String(200))
    attachment_name: Mapped[str | None] = mapped_column(String(150))
    attachment_type: Mapped[str | None] = mapped_column(String(100))
    attachment_size: Mapped[int | None] = mapped_column(Integer)

    reply_to: Mapped[DirectMessage | None] = relationship(
        remote_side="DirectMessage.id", lazy="joined", join_depth=1
    )


class MessageReport(CreatedAtMixin, Base):
    """A user's report of a message, for an administrator to review."""

    __tablename__ = "message_reports"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_message_reports_reporter_id", "reporter_id"),
        UniqueConstraint("message_id", "reporter_id", name="uq_message_reports_message_reporter"),
        Index(
            "ix_message_reports_open",
            "created_at",
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    message_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("direct_messages.id", ondelete="CASCADE"), nullable=False
    )
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(500))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str | None] = mapped_column(String(20))
