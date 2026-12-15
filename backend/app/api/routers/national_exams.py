"""Georgian national exams: the last two years' tests (links to naec.ge) and private practice."""

from __future__ import annotations

import threading
from uuid import UUID

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from app.api.dependencies import CurrentAuthDep, DbSessionDep, DocumentServiceDep, SettingsDep
from app.application.national_exams import (
    PAST_EXAMS,
    SOURCE_PAGES,
    SUBJECTS,
    file_url,
    import_past_exam,
)
from app.domain.exceptions import RateLimitError
from app.schemas.documents import DocumentResponse

router = APIRouter(prefix="/national-exams", tags=["national-exams"])


class PastExamOut(BaseModel):
    id: str
    year: int
    subject: str
    variant: str
    test_url: str
    key_url: str | None
    audio_url: str | None


class SourcePageOut(BaseModel):
    year: int
    url: str


class PastExamCatalogOut(BaseModel):
    subjects: list[str]
    sources: list[SourcePageOut]
    items: list[PastExamOut]


class PastExamImport(BaseModel):
    subject_id: UUID
    # The file's name, in the student's language (sent by the page).
    title: str = Field(min_length=1, max_length=120)


@router.get("")
def list_past_exams(auth: CurrentAuthDep) -> PastExamCatalogOut:
    """The tests of the last two years, with links to them on naec.ge."""
    return PastExamCatalogOut(
        subjects=list(SUBJECTS),
        sources=[SourcePageOut(year=year, url=url) for year, url in SOURCE_PAGES.items()],
        items=[
            PastExamOut(
                id=exam.id,
                year=exam.year,
                subject=exam.subject,
                variant=exam.variant,
                test_url=file_url(exam.test),
                key_url=file_url(exam.key) if exam.key else None,
                audio_url=file_url(exam.audio) if exam.audio else None,
            )
            for exam in PAST_EXAMS
        ],
    )


@router.post(
    "/{exam_id}/import", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED
)
def import_past_exam_into_subject(
    exam_id: str,
    body: PastExamImport,
    request: Request,
    auth: CurrentAuthDep,
    document_service: DocumentServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DocumentResponse:
    """Load a test from naec.ge into one of the student's subjects (only they can see it)."""
    gate: threading.BoundedSemaphore = request.app.state.upload_gate
    if not gate.acquire(blocking=False):
        raise RateLimitError(
            "Too many uploads in progress. Please try again shortly.",
            details={"retry_after_seconds": 5},
        )
    try:
        document = import_past_exam(
            document_service,
            auth.user,
            exam_id=exam_id,
            subject_id=body.subject_id,
            title=body.title,
            max_bytes=settings.document_max_upload_bytes,
        )
        try:
            session.commit()
        except Exception:
            document_service.discard_files([document.storage_key])
            raise
        return DocumentResponse.model_validate(document)
    finally:
        gate.release()
