"""Request/response schemas for conversations and messages."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.domain.enums import ConversationScope
from app.schemas.social import AttachmentOut


class ConversationCreate(BaseModel):
    scope_type: ConversationScope
    scope_document_id: uuid.UUID | None = None
    scope_subject_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=200)


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    scope_type: str
    scope_document_id: uuid.UUID | None
    scope_subject_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ConversationListOut(BaseModel):
    items: list[ConversationOut]
    total: int


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    # FR-CHAT-4: optional web enrichment; off by default.
    web_search: bool = False
    # Tutor mode: guiding questions and hints instead of the answer.
    tutor: bool = False


class MessageSourceOut(BaseModel):
    rank: int
    source_type: str
    source_label: str
    chunk_id: uuid.UUID | None
    url: str | None


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    web_search_used: bool
    created_at: datetime
    sources: list[MessageSourceOut] = Field(default_factory=list)
    # Concept diagram saved for this answer (ADR 0013), shaped like app.schemas.diagram.Diagram.
    diagram: dict[str, Any] | None = None
    # Picture or file the student sent with this question (shaped like the friends' chat one).
    attachment: AttachmentOut | None = None


class MessageListOut(BaseModel):
    items: list[MessageOut]
    total: int
