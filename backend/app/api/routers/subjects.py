"""Subject endpoints (FR-SUBJ-1). Every route is scoped to the signed-in user."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.dependencies import (
    CurrentAuthDep,
    DbSessionDep,
    DocumentServiceDep,
    SubjectServiceDep,
)
from app.application.progress import ProgressService
from app.data.models.document import Subject
from app.domain.enums import StudyEventType
from app.schemas.documents import (
    SubjectCreateRequest,
    SubjectListResponse,
    SubjectResponse,
    SubjectUpdateRequest,
)

router = APIRouter(prefix="/subjects", tags=["subjects"])


def subject_response(subject: Subject, document_count: int) -> SubjectResponse:
    return SubjectResponse(
        id=subject.id,
        name=subject.name,
        description=subject.description,
        document_count=document_count,
        created_at=subject.created_at,
        updated_at=subject.updated_at,
    )


@router.get("", response_model=SubjectListResponse)
def list_subjects(
    auth: CurrentAuthDep,
    subject_service: SubjectServiceDep,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> SubjectListResponse:
    rows, total = subject_service.list_subjects(auth.user, limit=limit, offset=offset)
    return SubjectListResponse(
        items=[subject_response(subject, count) for subject, count in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=SubjectResponse, status_code=status.HTTP_201_CREATED)
def create_subject(
    body: SubjectCreateRequest,
    auth: CurrentAuthDep,
    subject_service: SubjectServiceDep,
    session: DbSessionDep,
) -> SubjectResponse:
    subject = subject_service.create_subject(
        auth.user, name=body.name, description=body.description
    )
    session.commit()
    return subject_response(subject, 0)


@router.get("/{subject_id}", response_model=SubjectResponse)
def get_subject(
    subject_id: UUID,
    auth: CurrentAuthDep,
    subject_service: SubjectServiceDep,
    session: DbSessionDep,
) -> SubjectResponse:
    subject, document_count = subject_service.get_subject(auth.user, subject_id)
    ProgressService(session).record_event(
        auth.user.id,
        StudyEventType.SUBJECT_OPENED,
        subject_id=subject.id,
        resource_type="subject",
        resource_id=subject.id,
        resource_title=subject.name,
    )
    session.commit()
    return subject_response(subject, document_count)


@router.patch("/{subject_id}", response_model=SubjectResponse)
def update_subject(
    subject_id: UUID,
    body: SubjectUpdateRequest,
    auth: CurrentAuthDep,
    subject_service: SubjectServiceDep,
    session: DbSessionDep,
) -> SubjectResponse:
    subject, document_count = subject_service.update_subject(
        auth.user,
        subject_id,
        name=body.name,
        description=body.description,
        change_description="description" in body.model_fields_set,
    )
    session.commit()
    return subject_response(subject, document_count)


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(
    subject_id: UUID,
    auth: CurrentAuthDep,
    subject_service: SubjectServiceDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
) -> None:
    storage_keys = subject_service.delete_subject(auth.user, subject_id)
    session.commit()
    document_service.discard_files(storage_keys)
