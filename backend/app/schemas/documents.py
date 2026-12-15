"""Request and response schemas for subject and document endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SubjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class SubjectUpdateRequest(BaseModel):
    """Fields that are left out stay unchanged; an empty description removes it."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class SubjectResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    document_count: int
    created_at: datetime
    updated_at: datetime


class SubjectListResponse(BaseModel):
    items: list[SubjectResponse]
    total: int
    limit: int
    offset: int


class DocumentResponse(BaseModel):
    """Public document fields; the content hash and storage key are never returned."""

    id: UUID
    subject_id: UUID
    original_filename: str
    file_type: Literal["pdf", "docx", "pptx", "md"]
    size_bytes: int
    status: Literal["pending", "processing", "ready", "failed"]
    error_code: str | None
    error_message: str | None
    page_count: int | None
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int
