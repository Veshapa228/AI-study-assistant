"""Georgian national exams: the last two years' tests, taken and graded in GiLu."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status
from pydantic import BaseModel, Field

from app.ai.study_prompts import language_name
from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.national_exams import (
    PAST_EXAMS,
    SOURCE_PAGES,
    SUBJECTS,
    NationalExamService,
    file_url,
    find_past_exam,
    percent,
    public_questions,
)
from app.data.models.study import NationalExamAttempt

router = APIRouter(prefix="/national-exams", tags=["national-exams"])

# Subject names for the AI that writes similar tests (the tests are in Georgian).
_SUBJECT_NAMES = {
    "georgian": "Georgian language and literature",
    "english": "English",
    "german": "German",
    "french": "French",
    "russian": "Russian",
    "math": "Mathematics",
    "history": "History",
    "geography": "Geography",
    "biology": "Biology",
    "chemistry": "Chemistry",
    "physics": "Physics",
    "literature": "Literature",
    "civics": "Civic education",
    "art": "Fine and applied arts",
    "skills": "General skills",
    "ossetian": "Ossetian",
}


class PastExamOut(BaseModel):
    id: str
    year: int
    subject: str
    variant: str
    test_url: str
    has_audio: bool


class SourcePageOut(BaseModel):
    year: int
    url: str


class PastExamCatalogOut(BaseModel):
    subjects: list[str]
    sources: list[SourcePageOut]
    items: list[PastExamOut]


class AttemptCreate(BaseModel):
    kind: Literal["official", "generated"] = "official"


class AttemptSubmit(BaseModel):
    answers: dict[Annotated[str, Field(max_length=12)], Annotated[str, Field(max_length=6000)]] = (
        Field(default_factory=dict, max_length=150)
    )
    language: str | None = Field(default=None, max_length=8)


class AttemptSummaryOut(BaseModel):
    id: UUID
    exam_id: str
    year: int
    subject: str
    variant: str
    kind: str
    status: str
    score: int | None
    max_score: int
    percent: int | None
    question_count: int
    time_limit_minutes: int | None
    created_at: datetime
    submitted_at: datetime | None


class AttemptOut(AttemptSummaryOut):
    questions: list[dict[str, Any]]
    answers: dict[str, str] | None
    results: list[dict[str, Any]] | None
    # The official files, for reading the test (and, once graded, the answer key).
    test_url: str | None
    audio_url: str | None
    key_url: str | None


class AttemptListOut(BaseModel):
    items: list[AttemptSummaryOut]


class SubjectProgressOut(BaseModel):
    subject: str
    attempts: int
    best_percent: int
    last_percent: int


class ProgressOut(BaseModel):
    graded: int
    average_percent: int | None
    subjects: list[SubjectProgressOut]
    recent: list[AttemptSummaryOut]
    in_progress: list[AttemptSummaryOut]


def _summary(attempt: NationalExamAttempt) -> AttemptSummaryOut:
    return AttemptSummaryOut(
        id=attempt.id,
        exam_id=attempt.exam_id,
        year=attempt.year,
        subject=attempt.subject,
        variant=attempt.variant,
        kind=attempt.kind,
        status=attempt.status,
        score=attempt.score,
        max_score=attempt.max_score,
        percent=percent(attempt) if attempt.status == "graded" else None,
        question_count=len(attempt.questions),
        time_limit_minutes=attempt.time_limit_minutes,
        created_at=attempt.created_at,
        submitted_at=attempt.submitted_at,
    )


def _attempt_out(attempt: NationalExamAttempt) -> AttemptOut:
    exam = find_past_exam(attempt.exam_id)
    official = attempt.kind == "official"
    graded = attempt.status == "graded"
    return AttemptOut(
        **_summary(attempt).model_dump(),
        questions=public_questions(attempt),
        answers=attempt.answers,
        results=attempt.results if graded else None,
        test_url=file_url(exam.test) if official else None,
        audio_url=file_url(exam.audio) if official and exam.audio else None,
        key_url=file_url(exam.key) if official and graded and exam.key else None,
    )


def _service(request: Request, session: DbSessionDep, settings: SettingsDep) -> NationalExamService:
    return NationalExamService(session, settings, request.app.state.chat)


@router.get("")
def list_past_exams(auth: CurrentAuthDep) -> PastExamCatalogOut:
    """The tests of the last two years."""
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
                has_audio=exam.audio is not None,
            )
            for exam in PAST_EXAMS
        ],
    )


@router.post("/{exam_id}/attempts", status_code=status.HTTP_201_CREATED)
def start_attempt(
    exam_id: str,
    body: AttemptCreate,
    request: Request,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AttemptOut:
    """Start the official test, or a similar one the AI writes in its style."""
    exam = find_past_exam(exam_id)
    attempt = _service(request, session, settings).start(
        auth.user.id, exam_id, kind=body.kind, subject_name=_SUBJECT_NAMES[exam.subject]
    )
    session.commit()
    return _attempt_out(attempt)


@router.get("/attempts")
def list_attempts(
    request: Request,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AttemptListOut:
    attempts = _service(request, session, settings).list_attempts(auth.user.id, limit=limit)
    return AttemptListOut(items=[_summary(a) for a in attempts])


@router.get("/progress")
def progress(
    request: Request, auth: CurrentAuthDep, session: DbSessionDep, settings: SettingsDep
) -> ProgressOut:
    """Scores per subject and the latest tests, for the dashboard."""
    data = _service(request, session, settings).progress(auth.user.id)
    return ProgressOut(
        graded=data.graded,
        average_percent=data.average_percent,
        subjects=[
            SubjectProgressOut(
                subject=s.subject,
                attempts=s.attempts,
                best_percent=s.best_percent,
                last_percent=s.last_percent,
            )
            for s in data.subjects
        ],
        recent=[_summary(a) for a in data.recent],
        in_progress=[_summary(a) for a in data.in_progress],
    )


@router.get("/attempts/{attempt_id}")
def get_attempt(
    attempt_id: UUID,
    request: Request,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AttemptOut:
    return _attempt_out(_service(request, session, settings).get(auth.user.id, attempt_id))


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(
    attempt_id: UUID,
    body: AttemptSubmit,
    request: Request,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AttemptOut:
    """Grade the answers: choices against the official key, written answers by the AI."""
    attempt = _service(request, session, settings).submit(
        auth.user.id,
        attempt_id,
        body.answers,
        feedback_language=language_name(body.language),
    )
    session.commit()
    return _attempt_out(attempt)


@router.delete("/attempts/{attempt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attempt(
    attempt_id: UUID,
    request: Request,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    _service(request, session, settings).delete(auth.user.id, attempt_id)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
