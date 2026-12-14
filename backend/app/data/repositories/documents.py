"""Persistence for documents, their processing jobs and their chunks.

Methods that serve user requests take the owner's ``user_id``; only the background worker
looks rows up by ID alone, for jobs it has claimed.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.data.models.document import Document, DocumentChunk, ProcessingJob
from app.domain.enums import DocumentStatus, JobStatus


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Document], int]:
        conditions = [Document.user_id == user_id]
        if subject_id is not None:
            conditions.append(Document.subject_id == subject_id)
        total = int(
            self._session.scalar(select(func.count()).select_from(Document).where(*conditions)) or 0
        )
        statement = (
            select(Document)
            .where(*conditions)
            .order_by(Document.created_at.desc(), Document.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.scalars(statement)), total

    def get_for_user(self, user_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        statement = select(Document).where(Document.id == document_id, Document.user_id == user_id)
        return self._session.scalars(statement).one_or_none()

    def get_by_hash(self, user_id: uuid.UUID, sha256: str) -> Document | None:
        statement = select(Document).where(Document.user_id == user_id, Document.sha256 == sha256)
        return self._session.scalars(statement).one_or_none()

    def count_ready_for_subject(self, user_id: uuid.UUID, subject_id: uuid.UUID) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.user_id == user_id,
                    Document.subject_id == subject_id,
                    Document.status == DocumentStatus.READY.value,
                )
            )
            or 0
        )

    def count_for_user(self, user_id: uuid.UUID) -> int:
        statement = select(func.count()).select_from(Document).where(Document.user_id == user_id)
        return int(self._session.scalar(statement) or 0)

    def storage_keys_for_subject(self, user_id: uuid.UUID, subject_id: uuid.UUID) -> list[str]:
        statement = select(Document.storage_key).where(
            Document.user_id == user_id,
            Document.subject_id == subject_id,
        )
        return list(self._session.scalars(statement))

    def get_for_update(
        self, document_id: uuid.UUID, *, skip_locked: bool = False
    ) -> Document | None:
        """Lock a document row for the worker.

        Returns ``None`` if the user deleted the document meanwhile, or, with ``skip_locked``,
        if another transaction (such as a user's delete) holds the lock right now.
        """
        statement = (
            select(Document)
            .where(Document.id == document_id)
            .with_for_update(skip_locked=skip_locked)
        )
        return self._session.scalars(statement).one_or_none()

    def add(self, document: Document) -> Document:
        self._session.add(document)
        self._session.flush()
        return document

    def delete(self, document: Document) -> None:
        self._session.delete(document)
        self._session.flush()


class ProcessingJobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, job: ProcessingJob) -> ProcessingJob:
        self._session.add(job)
        self._session.flush()
        return job

    def get_for_document(self, document_id: uuid.UUID) -> ProcessingJob | None:
        statement = select(ProcessingJob).where(ProcessingJob.document_id == document_id)
        return self._session.scalars(statement).one_or_none()

    def get(self, job_id: uuid.UUID) -> ProcessingJob | None:
        return self._session.get(ProcessingJob, job_id)

    def claim_next(self, *, stale_before: datetime, now: datetime) -> ProcessingJob | None:
        """Lock the oldest runnable job, skipping jobs other workers have locked.

        A job is runnable when it is pending and its retry backoff (``run_after``) has passed, or
        when it is still marked as running but was locked before ``stale_before`` (its worker
        crashed or was restarted, NFR-REL-1).
        """
        statement = (
            select(ProcessingJob)
            .where(
                or_(
                    (ProcessingJob.status == JobStatus.PENDING.value)
                    & or_(ProcessingJob.run_after.is_(None), ProcessingJob.run_after <= now),
                    (ProcessingJob.status == JobStatus.RUNNING.value)
                    & (ProcessingJob.locked_at < stale_before),
                )
            )
            .order_by(ProcessingJob.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        return self._session.scalars(statement).one_or_none()


class DocumentChunkRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def replace_for_document(self, document: Document, chunks: Sequence[DocumentChunk]) -> None:
        """Delete a document's previous chunks (reprocessing) and store the new ones."""
        self._session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        self._session.add_all(chunks)
        self._session.flush()

    def count_for_document(self, document_id: uuid.UUID) -> int:
        statement = (
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
        )
        return int(self._session.scalar(statement) or 0)

    def similarity_search(
        self,
        user_id: uuid.UUID,
        query_embedding: Sequence[float],
        *,
        limit: int,
        document_id: uuid.UUID | None = None,
        subject_id: uuid.UUID | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Return the closest chunks for ``user_id``, optionally scoped to a document or subject.

        Distance is cosine distance (``<=>``). Owner filter is mandatory (ADR 0003).
        """
        distance = DocumentChunk.embedding.cosine_distance(list(query_embedding)).label("distance")
        statement = (
            select(DocumentChunk, distance)
            .where(
                DocumentChunk.user_id == user_id,
                DocumentChunk.embedding.is_not(None),
            )
            .order_by(distance)
            .limit(limit)
        )
        if document_id is not None:
            statement = statement.where(DocumentChunk.document_id == document_id)
        if subject_id is not None:
            statement = statement.join(
                Document,
                (Document.id == DocumentChunk.document_id)
                & (Document.user_id == DocumentChunk.user_id),
            ).where(Document.subject_id == subject_id)
        rows = self._session.execute(statement).all()
        return [(chunk, float(dist)) for chunk, dist in rows]
