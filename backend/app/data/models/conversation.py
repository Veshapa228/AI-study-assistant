"""Conversation and message ORM models (Phase 6, FR-CHAT-*)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin, TimestampMixin
from app.domain.enums import ConversationScope, MessageRole, SourceType


def _values(enum: type[ConversationScope | MessageRole | SourceType]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Conversation(TimestampMixin, Base):
    """A user's chat thread scoped to a document, subject, or all materials."""

    __tablename__ = "conversations"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_conversations_scope_document_id", "scope_document_id"),
        Index("ix_conversations_scope_subject_id", "scope_subject_id"),
        CheckConstraint(
            f"scope_type IN ({_values(ConversationScope)})",
            name="scope_type_values",
        ),
        CheckConstraint(
            "(scope_type = 'all' AND scope_document_id IS NULL"
            " AND scope_subject_id IS NULL) OR "
            "(scope_type = 'document' AND scope_document_id IS NOT NULL"
            " AND scope_subject_id IS NULL) OR "
            "(scope_type = 'subject' AND scope_subject_id IS NOT NULL"
            " AND scope_document_id IS NULL)",
            name="scope_fields_match_type",
        ),
        ForeignKeyConstraint(
            ["scope_document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            ondelete="CASCADE",
            name="fk_conversations_scope_document_user",
        ),
        ForeignKeyConstraint(
            ["scope_subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            ondelete="CASCADE",
            name="fk_conversations_scope_subject_user",
        ),
        # Target of message_sources is via messages; cascade from user.
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New chat")
    scope_type: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    scope_subject_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class Message(CreatedAtMixin, Base):
    """One turn in a conversation."""

    __tablename__ = "messages"
    __table_args__ = (CheckConstraint(f"role IN ({_values(MessageRole)})", name="role_values"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    web_search_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Concept diagram drawn on request from an assistant answer (ADR 0013); null until then.
    diagram: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # A picture or file the student sent with a question (one per message); null otherwise.
    attachment_key: Mapped[str | None] = mapped_column(String(200))
    attachment_name: Mapped[str | None] = mapped_column(String(150))
    attachment_type: Mapped[str | None] = mapped_column(String(100))
    attachment_size: Mapped[int | None] = mapped_column(Integer)


class MessageSource(CreatedAtMixin, Base):
    """A citation attached to an assistant message (FR-CHAT-2)."""

    __tablename__ = "message_sources"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_message_sources_chunk_id", "chunk_id"),
        CheckConstraint(f"source_type IN ({_values(SourceType)})", name="source_type_values"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("document_chunks.id", ondelete="SET NULL"),
    )
    source_label: Mapped[str] = mapped_column(String(500), nullable=False)
    url: Mapped[str | None] = mapped_column(String(2000))
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
