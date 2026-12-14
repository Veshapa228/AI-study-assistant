"""Document endpoints (FR-DOC-1..5). Every route is scoped to the signed-in user."""

from __future__ import annotations

import threading
from tempfile import SpooledTemporaryFile
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep, DocumentServiceDep, SettingsDep
from app.application.photo_study import PHOTO_MAX_BYTES, PHOTOS_MAX, PhotoStudyService, PhotoUpload
from app.application.progress import ProgressService
from app.documents.validation import validate_upload_size
from app.domain.enums import DocumentStatus, StudyEventType
from app.domain.exceptions import (
    ConflictError,
    DocumentLimitReachedError,
    FileTooLargeError,
    RateLimitError,
    ValidationError,
)
from app.schemas.documents import DocumentListResponse, DocumentResponse

router = APIRouter(prefix="/documents", tags=["documents"])

_READ_CHUNK = 64 * 1024


def _read_upload_streaming(upload: UploadFile, *, max_bytes: int) -> bytes:
    """Stream the upload into a spooled temp file; reject when over ``max_bytes``."""
    total = 0
    with SpooledTemporaryFile(max_size=min(max_bytes, 1024 * 1024)) as spool:
        while True:
            chunk = upload.file.read(_READ_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise FileTooLargeError(
                    f"File exceeds the maximum size of {max_bytes} bytes.",
                    details={"max_bytes": max_bytes},
                )
            spool.write(chunk)
        spool.seek(0)
        data = spool.read()
    validate_upload_size(len(data), max_bytes=max_bytes)
    return data


@router.get("", response_model=DocumentListResponse)
def list_documents(
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    subject_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DocumentListResponse:
    documents, total = document_service.list_documents(
        auth.user, subject_id=subject_id, limit=limit, offset=offset
    )
    return DocumentListResponse(
        items=[DocumentResponse.model_validate(document) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def upload_document(
    request: Request,
    subject_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DocumentResponse:
    gate: threading.BoundedSemaphore = request.app.state.upload_gate
    if not gate.acquire(blocking=False):
        raise RateLimitError(
            "Too many uploads in progress. Please try again shortly.",
            details={"retry_after_seconds": 5},
        )
    try:
        data = _read_upload_streaming(file, max_bytes=settings.document_max_upload_bytes)
        document = document_service.upload_document(
            auth.user,
            subject_id=subject_id,
            filename=file.filename,
            data=data,
        )
        try:
            session.commit()
        except Exception:
            document_service.discard_files([document.storage_key])
            raise
        return DocumentResponse.model_validate(document)
    finally:
        gate.release()


@router.post("/from-photos", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def create_from_photos(
    request: Request,
    subject_id: Annotated[UUID, Form()],
    files: Annotated[list[UploadFile], File()],
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
    title: Annotated[str, Form(max_length=120)] = "",
) -> DocumentResponse:
    """Photos of pages or notes → a new document of the subject (read by the AI)."""
    if len(files) > PHOTOS_MAX:
        raise ValidationError(
            f"Add up to {PHOTOS_MAX} photos at a time.",
            details={"field": "files", "reason": "too_many_photos", "max": PHOTOS_MAX},
        )
    photos = [
        PhotoUpload(
            name=upload.filename, data=_read_upload_streaming(upload, max_bytes=PHOTO_MAX_BYTES)
        )
        for upload in files
    ]
    service = PhotoStudyService(session, settings, request.app.state.chat, document_service)
    try:
        document = service.create_document(
            auth.user, subject_id=subject_id, photos=photos, title=title
        )
    except (ValidationError, ConflictError, DocumentLimitReachedError):
        # The photos may already have been read (and paid for): keep the usage row.
        session.commit()
        raise
    try:
        session.commit()
    except Exception:
        document_service.discard_files([document.storage_key])
        raise
    return DocumentResponse.model_validate(document)


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: UUID,
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
) -> DocumentResponse:
    document = document_service.get_document(auth.user, document_id)
    # Skip pending/processing polls so Continue studying is not flooded.
    if document.status == DocumentStatus.READY.value:
        ProgressService(session).record_event(
            auth.user.id,
            StudyEventType.DOCUMENT_OPENED,
            subject_id=document.subject_id,
            resource_type="document",
            resource_id=document.id,
            resource_title=document.original_filename,
        )
        session.commit()
    return DocumentResponse.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: UUID,
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
) -> None:
    storage_key = document_service.delete_document(auth.user, document_id)
    session.commit()
    document_service.discard_files([storage_key])


@router.post(
    "/{document_id}/retry",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_document(
    document_id: UUID,
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
) -> DocumentResponse:
    document = document_service.retry_document(auth.user, document_id)
    session.commit()
    return DocumentResponse.model_validate(document)
