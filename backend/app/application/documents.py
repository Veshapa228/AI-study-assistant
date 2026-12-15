"""Document upload, listing, deletion and retry use cases (FR-DOC-1..5)."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Iterable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.subjects import SubjectService
from app.config.settings import Settings
from app.data.models.document import Document, ProcessingJob
from app.data.models.user import User
from app.data.repositories.documents import DocumentRepository, ProcessingJobRepository
from app.documents.storage import FileStorage
from app.documents.types import DocumentFormat
from app.documents.validation import compute_content_hash, validate_upload_bytes
from app.domain.enums import DocumentStatus, JobStatus
from app.domain.exceptions import (
    ConflictError,
    DocumentLimitReachedError,
    DuplicateDocumentError,
    NotFoundError,
)

logger = logging.getLogger(__name__)

FILENAME_MAX_LENGTH = 255
DUPLICATE_CONSTRAINT = "uq_documents_user_id_sha256"
_UNSAFE_FILENAME_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


class DocumentService:
    def __init__(self, session: Session, settings: Settings, storage: FileStorage) -> None:
        self._session = session
        self._settings = settings
        self._storage = storage
        self._documents = DocumentRepository(session)
        self._jobs = ProcessingJobRepository(session)
        self._subjects = SubjectService(session)

    def list_documents(
        self,
        user: User,
        *,
        subject_id: uuid.UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Document], int]:
        if subject_id is not None:
            self._subjects.require_subject(user, subject_id)
        return self._documents.list_for_user(
            user.id, subject_id=subject_id, limit=limit, offset=offset
        )

    def get_document(self, user: User, document_id: uuid.UUID) -> Document:
        """Return the user's document; another user's document is reported as not found."""
        document = self._documents.get_for_user(user.id, document_id)
        if document is None:
            raise NotFoundError("Document not found.")
        return document

    def require_subject(self, user: User, subject_id: uuid.UUID) -> None:
        """Raise NotFoundError unless the subject is the user's own."""
        self._subjects.require_subject(user, subject_id)

    def upload_document(
        self,
        user: User,
        *,
        subject_id: uuid.UUID,
        filename: str | None,
        data: bytes,
    ) -> Document:
        """Validate and store an upload and queue it for processing.

        The file is written before the database rows; if the rows cannot be saved, the file is
        deleted again. The caller must commit, and call :meth:`discard_files` if the commit fails.
        """
        document_format = validate_upload_bytes(
            data,
            max_bytes=self._settings.document_max_upload_bytes,
            max_uncompressed_bytes=self._settings.document_max_uncompressed_bytes,
        )
        subject = self._subjects.require_subject(user, subject_id)
        sha256 = compute_content_hash(data)
        self._ensure_not_duplicate(user, sha256)
        if self._documents.count_for_user(user.id) >= self._settings.document_max_per_user:
            raise DocumentLimitReachedError(
                f"You can store up to {self._settings.document_max_per_user} documents. "
                "Delete some documents before uploading more.",
                details={"limit": self._settings.document_max_per_user},
            )

        document_id = uuid.uuid4()
        storage_key = self._storage.save(
            user_id=user.id,
            document_id=document_id,
            document_format=document_format,
            data=data,
        )
        document = Document(
            id=document_id,
            user_id=user.id,
            subject_id=subject.id,
            original_filename=clean_filename(filename, fallback=f"document.{document_format}"),
            file_type=document_format.value,
            size_bytes=len(data),
            sha256=sha256,
            storage_key=storage_key,
            status=DocumentStatus.PENDING.value,
        )
        try:
            self._documents.add(document)
            self._jobs.add(ProcessingJob(document_id=document.id))
        except Exception as exc:
            self.discard_files([storage_key])
            # A concurrent upload of the same file passed the check above but lost the race
            # for the unique constraint.
            if _violated_constraint(exc) == DUPLICATE_CONSTRAINT:
                raise DuplicateDocumentError("You have already uploaded this file.") from exc
            raise
        return document

    def add_text_document(
        self, user: User, *, subject_id: uuid.UUID, filename: str, text: str
    ) -> Document:
        """Store Markdown that GiLu wrote (e.g. photos read by the AI) and queue it like an upload.

        Same rules as :meth:`upload_document` (duplicates, document limit, commit and cleanup).
        """
        data = text.encode("utf-8")
        subject = self._subjects.require_subject(user, subject_id)
        sha256 = compute_content_hash(data)
        self._ensure_not_duplicate(user, sha256)
        if self._documents.count_for_user(user.id) >= self._settings.document_max_per_user:
            raise DocumentLimitReachedError(
                f"You can store up to {self._settings.document_max_per_user} documents. "
                "Delete some documents before uploading more.",
                details={"limit": self._settings.document_max_per_user},
            )
        document_id = uuid.uuid4()
        storage_key = self._storage.save(
            user_id=user.id, document_id=document_id, document_format=DocumentFormat.MD, data=data
        )
        document = Document(
            id=document_id,
            user_id=user.id,
            subject_id=subject.id,
            original_filename=clean_filename(filename, fallback="photos.md"),
            file_type=DocumentFormat.MD.value,
            size_bytes=len(data),
            sha256=sha256,
            storage_key=storage_key,
            status=DocumentStatus.PENDING.value,
        )
        try:
            self._documents.add(document)
            self._jobs.add(ProcessingJob(document_id=document.id))
        except Exception:
            self.discard_files([storage_key])
            raise
        return document

    def delete_document(self, user: User, document_id: uuid.UUID) -> str:
        """Delete the document with its chunks and job; returns the storage key to remove."""
        document = self.get_document(user, document_id)
        storage_key = document.storage_key
        self._documents.delete(document)
        return storage_key

    def retry_document(self, user: User, document_id: uuid.UUID) -> Document:
        """Queue a failed document for processing again (FR-DOC-3)."""
        document = self.get_document(user, document_id)
        if document.status != DocumentStatus.FAILED.value:
            raise ConflictError("Only documents that failed processing can be retried.")
        job = self._jobs.get_for_document(document.id)
        if job is None:
            job = self._jobs.add(ProcessingJob(document_id=document.id))
        job.status = JobStatus.PENDING.value
        job.attempts = 0
        job.locked_at = None
        job.run_after = None
        job.last_error = None
        document.status = DocumentStatus.PENDING.value
        document.error_code = None
        document.error_message = None
        self._session.flush()
        return document

    def discard_files(self, storage_keys: Iterable[str]) -> None:
        """Delete stored files after their rows are gone. Failures are logged, not raised."""
        for storage_key in storage_keys:
            try:
                self._storage.delete(storage_key)
            except OSError as exc:
                logger.warning("Could not delete stored file: %s", type(exc).__name__)

    def _ensure_not_duplicate(self, user: User, sha256: str) -> None:
        existing = self._documents.get_by_hash(user.id, sha256)
        if existing is not None:
            raise DuplicateDocumentError(
                "You have already uploaded this file.",
                details={"existing_document_id": str(existing.id)},
            )


def _violated_constraint(exc: Exception) -> str | None:
    if not isinstance(exc, IntegrityError):
        return None
    diagnostics = getattr(exc.orig, "diag", None)
    name = getattr(diagnostics, "constraint_name", None)
    return name if isinstance(name, str) else None


def clean_filename(filename: str | None, *, fallback: str) -> str:
    """Return a display name: no folders, no control characters, at most 255 characters.

    The name is only shown to its owner (rendered as text, never as HTML) and never used to
    build a file path; stored files are named after the document ID.
    """
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_FILENAME_CHARACTERS.sub("", name).strip()
    if not name:
        return fallback
    if len(name) <= FILENAME_MAX_LENGTH:
        return name
    stem, dot, extension = name.rpartition(".")
    if dot and 0 < len(extension) <= 10:
        return f"{stem[: FILENAME_MAX_LENGTH - len(extension) - 1]}.{extension}"
    return name[:FILENAME_MAX_LENGTH]
