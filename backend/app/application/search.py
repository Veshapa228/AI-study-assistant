"""Global title/name search across the user's own materials (FR-SEARCH-1)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.data.models.document import Document, Subject
from app.data.models.study import FlashcardDeck, Note, Quiz
from app.domain.exceptions import ValidationError

_ESCAPE = re.compile(r"([\\%_])")
_MIN_QUERY = 1
_MAX_QUERY = 100
_PER_TYPE = 8


@dataclass(frozen=True, slots=True)
class SearchHit:
    resource_type: str
    resource_id: uuid.UUID
    title: str
    href: str
    subject_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class SearchGroup:
    resource_type: str
    items: list[SearchHit]


@dataclass(frozen=True, slots=True)
class SearchResults:
    query: str
    groups: list[SearchGroup]


class SearchService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def search(self, user_id: uuid.UUID, query: str) -> SearchResults:
        cleaned = " ".join(query.split())
        if len(cleaned) < _MIN_QUERY:
            raise ValidationError(
                "Search query must not be empty.",
                details={"field": "q"},
            )
        if len(cleaned) > _MAX_QUERY:
            raise ValidationError(
                f"Search query must be at most {_MAX_QUERY} characters.",
                details={"field": "q"},
            )
        pattern = f"%{_ESCAPE.sub(r'\\\1', cleaned)}%"
        groups = [
            SearchGroup(
                resource_type="subject",
                items=self._subjects(user_id, pattern),
            ),
            SearchGroup(
                resource_type="document",
                items=self._documents(user_id, pattern),
            ),
            SearchGroup(
                resource_type="note",
                items=self._notes(user_id, pattern),
            ),
            SearchGroup(
                resource_type="quiz",
                items=self._quizzes(user_id, pattern),
            ),
            SearchGroup(
                resource_type="deck",
                items=self._decks(user_id, pattern),
            ),
        ]
        return SearchResults(query=cleaned, groups=[group for group in groups if group.items])

    def _subjects(self, user_id: uuid.UUID, pattern: str) -> list[SearchHit]:
        rows = self._session.scalars(
            select(Subject)
            .where(
                Subject.user_id == user_id,
                or_(
                    Subject.name.ilike(pattern, escape="\\"),
                    Subject.description.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(func.lower(Subject.name), Subject.id)
            .limit(_PER_TYPE)
        ).all()
        return [
            SearchHit(
                resource_type="subject",
                resource_id=row.id,
                title=row.name,
                href=f"/subject.html?id={row.id}",
                subject_id=row.id,
            )
            for row in rows
        ]

    def _documents(self, user_id: uuid.UUID, pattern: str) -> list[SearchHit]:
        rows = self._session.scalars(
            select(Document)
            .where(
                Document.user_id == user_id,
                Document.original_filename.ilike(pattern, escape="\\"),
            )
            .order_by(func.lower(Document.original_filename), Document.id)
            .limit(_PER_TYPE)
        ).all()
        return [
            SearchHit(
                resource_type="document",
                resource_id=row.id,
                title=row.original_filename,
                href=f"/subject.html?id={row.subject_id}",
                subject_id=row.subject_id,
            )
            for row in rows
        ]

    def _notes(self, user_id: uuid.UUID, pattern: str) -> list[SearchHit]:
        rows = self._session.scalars(
            select(Note)
            .where(Note.user_id == user_id, Note.title.ilike(pattern, escape="\\"))
            .order_by(func.lower(Note.title), Note.id)
            .limit(_PER_TYPE)
        ).all()
        return [
            SearchHit(
                resource_type="note",
                resource_id=row.id,
                title=row.title,
                href=f"/notes.html?id={row.id}",
                subject_id=row.subject_id,
            )
            for row in rows
        ]

    def _quizzes(self, user_id: uuid.UUID, pattern: str) -> list[SearchHit]:
        rows = self._session.scalars(
            select(Quiz)
            .where(Quiz.user_id == user_id, Quiz.title.ilike(pattern, escape="\\"))
            .order_by(func.lower(Quiz.title), Quiz.id)
            .limit(_PER_TYPE)
        ).all()
        return [
            SearchHit(
                resource_type="quiz",
                resource_id=row.id,
                title=row.title,
                href=f"/quizzes.html?id={row.id}",
                subject_id=row.subject_id,
            )
            for row in rows
        ]

    def _decks(self, user_id: uuid.UUID, pattern: str) -> list[SearchHit]:
        rows = self._session.scalars(
            select(FlashcardDeck)
            .where(
                FlashcardDeck.user_id == user_id,
                FlashcardDeck.title.ilike(pattern, escape="\\"),
            )
            .order_by(func.lower(FlashcardDeck.title), FlashcardDeck.id)
            .limit(_PER_TYPE)
        ).all()
        return [
            SearchHit(
                resource_type="deck",
                resource_id=row.id,
                title=row.title,
                href=f"/flashcards.html?id={row.id}",
                subject_id=row.subject_id,
            )
            for row in rows
        ]
