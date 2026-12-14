"""Persistence for conversations, messages and citation rows."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.data.models.conversation import Conversation, Message, MessageSource
from app.domain.enums import MessageRole


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Conversation], int]:
        conditions = [Conversation.user_id == user_id]
        total = int(
            self._session.scalar(select(func.count()).select_from(Conversation).where(*conditions))
            or 0
        )
        rows = list(
            self._session.scalars(
                select(Conversation)
                .where(*conditions)
                .order_by(Conversation.updated_at.desc(), Conversation.id)
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def get_for_user(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation | None:
        return self._session.scalars(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        ).one_or_none()

    def add(self, conversation: Conversation) -> Conversation:
        self._session.add(conversation)
        self._session.flush()
        return conversation

    def delete(self, conversation: Conversation) -> None:
        self._session.delete(conversation)
        self._session.flush()


class MessageRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_conversation(
        self, conversation_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Message], int]:
        conditions = [Message.conversation_id == conversation_id]
        total = int(
            self._session.scalar(select(func.count()).select_from(Message).where(*conditions)) or 0
        )
        role_order = case((Message.role == MessageRole.USER.value, 0), else_=1)
        rows = list(
            self._session.scalars(
                select(Message)
                .where(*conditions)
                .order_by(Message.created_at.asc(), role_order, Message.id)
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def recent_for_conversation(self, conversation_id: uuid.UUID, *, limit: int) -> list[Message]:
        role_order = case((Message.role == MessageRole.USER.value, 0), else_=1)
        rows = list(
            self._session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc(), role_order.desc(), Message.id.desc())
                .limit(limit)
            )
        )
        rows.reverse()
        return rows

    def get_in_conversation(
        self, conversation_id: uuid.UUID, message_id: uuid.UUID
    ) -> Message | None:
        return self._session.scalars(
            select(Message).where(
                Message.id == message_id, Message.conversation_id == conversation_id
            )
        ).one_or_none()

    def question_before(self, answer: Message) -> Message | None:
        """The user message an assistant message answers (both rows share one timestamp)."""
        return self._session.scalars(
            select(Message)
            .where(
                Message.conversation_id == answer.conversation_id,
                Message.role == MessageRole.USER.value,
                Message.created_at <= answer.created_at,
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        ).one_or_none()

    def add(self, message: Message) -> Message:
        self._session.add(message)
        self._session.flush()
        return message

    def sources_for_messages(self, message_ids: Sequence[uuid.UUID]) -> list[MessageSource]:
        if not message_ids:
            return []
        return list(
            self._session.scalars(
                select(MessageSource)
                .where(MessageSource.message_id.in_(list(message_ids)))
                .order_by(MessageSource.message_id, MessageSource.rank)
            )
        )

    def add_sources(self, sources: Sequence[MessageSource]) -> None:
        self._session.add_all(sources)
        self._session.flush()
