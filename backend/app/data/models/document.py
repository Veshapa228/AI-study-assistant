"""Subject, document, processing-job and chunk ORM models (Phase 4).

Ownership is enforced by the database as well as by the services: a document's
``(subject_id, user_id)`` must reference a subject of the same user, and a chunk's
``(document_id, user_id)`` must reference a document of the same user. Owner-filtered queries
on ``document_chunks.user_id`` therefore cannot be fooled by inconsistent rows.

There are no ORM relationships between these tables on purpose: the composite foreign keys
share ``user_id``, and repositories query explicitly instead. Deletes cascade in the database.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin, TimestampMixin
from app.documents.types import DocumentFormat
from app.domain.enums import DocumentStatus, JobStatus

# Must match Settings.embedding_dimensions / ADR 0009 (Cohere embed-multilingual-v3.0).
EMBEDDING_DIMENSIONS = 1024


def _values(enum: type[DocumentFormat | DocumentStatus | JobStatus]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Subject(TimestampMixin, Base):
    """A user's course or topic that groups documents (FR-SUBJ-1)."""

    __tablename__ = "subjects"
    __table_args__ = (
        Index("ix_subjects_user_id_name_lower", "user_id", text("lower(name)"), unique=True),
        # Target of the composite foreign key from documents.
        UniqueConstraint("id", "user_id", name="uq_subjects_id_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    # Listed under "Studying" on the owner's profile page.
    show_on_profile: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class Document(TimestampMixin, Base):
    """Uploaded study material; the file itself lives in file storage (ADR 0007)."""

    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "sha256", name="uq_documents_user_id_sha256"),
        # Target of the composite foreign key from document_chunks.
        UniqueConstraint("id", "user_id", name="uq_documents_id_user_id"),
        CheckConstraint(f"file_type IN ({_values(DocumentFormat)})", name="file_type_values"),
        CheckConstraint(f"status IN ({_values(DocumentStatus)})", name="status_values"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DocumentStatus.PENDING.value,
    )
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    page_count: Mapped[int | None] = mapped_column(Integer)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessingJob(TimestampMixin, Base):
    """Background extraction job, claimed with ``FOR UPDATE SKIP LOCKED`` (ADR 0004)."""

    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index("ix_processing_jobs_status_created_at", "status", "created_at"),
        CheckConstraint(f"status IN ({_values(JobStatus)})", name="status_values"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=JobStatus.PENDING.value)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A requeued job is not claimed again before this time (retry backoff); NULL = immediately.
    run_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Exception class name or error code only; never document content.
    last_error: Mapped[str | None] = mapped_column(String(100))


class DocumentChunk(CreatedAtMixin, Base):
    """A retrievable piece of a document's text with page range, embedding and keyword index."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_document_chunks_document_id_chunk_index",
        ),
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_document_chunks_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    token_count: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    embedding_model: Mapped[str | None] = mapped_column(String(100))
    # ``simple`` config: no language stemmer, works for Georgian and English keywords.
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('simple', coalesce(content, ''))", persisted=True),
    )
