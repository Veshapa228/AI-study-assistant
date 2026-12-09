"""Document endpoints (FR-DOC-1..5). Every route is scoped to the signed-in user."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep, DocumentServiceDep, SettingsDep
from app.application.progress import ProgressService
from app.documents.validation import validate_upload_size
from app.domain.enums import DocumentStatus, StudyEventType
from app.schemas.documents import DocumentListResponse, DocumentResponse

router = APIRouter(prefix="/documents", tags=["documents"])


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
    subject_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DocumentResponse:
    max_bytes = settings.document_max_upload_bytes
    # Read one byte more than allowed, so an oversized file is detected without reading it all.
    data = file.file.read(max_bytes + 1)
    validate_upload_size(len(data), max_bytes=max_bytes)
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
