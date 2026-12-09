"""Subject management use cases (FR-SUBJ-1)."""

from __future__ import annotations

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models.document import Subject
from app.data.models.user import User
from app.data.repositories.documents import DocumentRepository
from app.data.repositories.subjects import SubjectRepository
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError

SUBJECT_NAME_MAX_LENGTH = 100
SUBJECT_DESCRIPTION_MAX_LENGTH = 500


class SubjectService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._subjects = SubjectRepository(session)
        self._documents = DocumentRepository(session)

    def list_subjects(
        self, user: User, *, limit: int, offset: int
    ) -> tuple[list[tuple[Subject, int]], int]:
        return self._subjects.list_for_user(user.id, limit=limit, offset=offset)

    def get_subject(self, user: User, subject_id: uuid.UUID) -> tuple[Subject, int]:
        subject = self.require_subject(user, subject_id)
        return subject, self._subjects.document_count(subject)

    def create_subject(self, user: User, *, name: str, description: str | None = None) -> Subject:
        cleaned = _clean_name(name)
        self._ensure_name_available(user, cleaned)
        subject = Subject(
            user_id=user.id, name=cleaned, description=_clean_description(description)
        )
        self._session.add(subject)
        self._flush_unique_name()
        return subject

    def update_subject(
        self,
        user: User,
        subject_id: uuid.UUID,
        *,
        name: str | None = None,
        description: str | None = None,
        change_description: bool = False,
    ) -> tuple[Subject, int]:
        """Rename the subject and/or change its description (``None`` or blank removes it)."""
        subject = self.require_subject(user, subject_id)
        if name is not None:
            cleaned = _clean_name(name)
            if cleaned.lower() != subject.name.lower():
                self._ensure_name_available(user, cleaned)
            subject.name = cleaned
        if change_description:
            subject.description = _clean_description(description)
        self._flush_unique_name()
        return subject, self._subjects.document_count(subject)

    def delete_subject(self, user: User, subject_id: uuid.UUID) -> list[str]:
        """Delete the subject and its documents; returns storage keys to remove after commit."""
        subject = self.require_subject(user, subject_id)
        storage_keys = self._documents.storage_keys_for_subject(user.id, subject.id)
        self._subjects.delete(subject)
        return storage_keys

    def require_subject(self, user: User, subject_id: uuid.UUID) -> Subject:
        """Return the user's subject; another user's subject is reported as not found."""
        subject = self._subjects.get_for_user(user.id, subject_id)
        if subject is None:
            raise NotFoundError("Subject not found.")
        return subject

    def _ensure_name_available(self, user: User, name: str) -> None:
        if self._subjects.get_by_name(user.id, name) is not None:
            raise _duplicate_name_error()

    def _flush_unique_name(self) -> None:
        # The unique index still decides when two requests save the same name concurrently;
        # the request's session is rolled back when it closes.
        try:
            self._session.flush()
        except IntegrityError as exc:
            raise _duplicate_name_error() from exc


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned or len(cleaned) > SUBJECT_NAME_MAX_LENGTH:
        raise ValidationError(
            f"Subject name must be between 1 and {SUBJECT_NAME_MAX_LENGTH} characters.",
            details={"field": "name"},
        )
    return cleaned


def _clean_description(description: str | None) -> str | None:
    if description is None:
        return None
    cleaned = description.strip()
    if len(cleaned) > SUBJECT_DESCRIPTION_MAX_LENGTH:
        raise ValidationError(
            f"Description must be at most {SUBJECT_DESCRIPTION_MAX_LENGTH} characters.",
            details={"field": "description"},
        )
    return cleaned or None


def _duplicate_name_error() -> ConflictError:
    return ConflictError("You already have a subject with this name.", details={"field": "name"})
