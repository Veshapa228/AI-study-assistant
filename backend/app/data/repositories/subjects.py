"""Persistence for ``Subject`` rows. Every query is scoped to the owning user."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models.document import Document, Subject


class SubjectRepository:
    """Name uniqueness per user is enforced by ``ix_subjects_user_id_name_lower``."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[tuple[Subject, int]], int]:
        """Return ``(subject, document_count)`` pairs ordered by name, plus the total count."""
        total = int(
            self._session.scalar(
                select(func.count()).select_from(Subject).where(Subject.user_id == user_id)
            )
            or 0
        )
        document_counts = (
            select(Document.subject_id, func.count().label("document_count"))
            .where(Document.user_id == user_id)
            .group_by(Document.subject_id)
            .subquery()
        )
        statement = (
            select(Subject, func.coalesce(document_counts.c.document_count, 0))
            .outerjoin(document_counts, document_counts.c.subject_id == Subject.id)
            .where(Subject.user_id == user_id)
            .order_by(func.lower(Subject.name), Subject.id)
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.execute(statement).all()
        return [(subject, int(count)) for subject, count in rows], total

    def get_for_user(self, user_id: uuid.UUID, subject_id: uuid.UUID) -> Subject | None:
        statement = select(Subject).where(Subject.id == subject_id, Subject.user_id == user_id)
        return self._session.scalars(statement).one_or_none()

    def get_by_name(self, user_id: uuid.UUID, name: str) -> Subject | None:
        statement = select(Subject).where(
            Subject.user_id == user_id,
            func.lower(Subject.name) == name.lower(),
        )
        return self._session.scalars(statement).one_or_none()

    def document_count(self, subject: Subject) -> int:
        statement = (
            select(func.count())
            .select_from(Document)
            .where(Document.subject_id == subject.id, Document.user_id == subject.user_id)
        )
        return int(self._session.scalar(statement) or 0)

    def delete(self, subject: Subject) -> None:
        self._session.delete(subject)
        self._session.flush()
