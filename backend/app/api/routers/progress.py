"""Progress summary and weak topics (FR-PROG-1, FR-PROG-2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentAuthDep, DbSessionDep
from app.application.progress import ProgressService
from app.schemas.progress import (
    ActivityDayOut,
    ContinueStudyingOut,
    FlashcardStatsOut,
    ProgressSummaryOut,
    QuizScoreOut,
    WeakTopicOut,
    WeakTopicsOut,
)

router = APIRouter(prefix="/progress", tags=["progress"])


@router.get("/summary", response_model=ProgressSummaryOut)
def get_summary(auth: CurrentAuthDep, session: DbSessionDep) -> ProgressSummaryOut:
    summary = ProgressService(session).summary(auth.user.id)
    continue_studying = None
    if summary.continue_studying is not None:
        item = summary.continue_studying
        continue_studying = ContinueStudyingOut(
            resource_type=item.resource_type,
            resource_id=item.resource_id,
            title=item.title,
            href=item.href,
            suggested_action=item.suggested_action,
            subject_id=item.subject_id,
        )
    return ProgressSummaryOut(
        streak_days=summary.streak_days,
        quiz_scores=[QuizScoreOut.model_validate(row) for row in summary.quiz_scores],
        flashcards=FlashcardStatsOut.model_validate(summary.flashcards),
        activity_last_7_days=[
            ActivityDayOut.model_validate(row) for row in summary.activity_last_7_days
        ],
        continue_studying=continue_studying,
    )


@router.get("/weak-topics", response_model=WeakTopicsOut)
def get_weak_topics(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> WeakTopicsOut:
    items = ProgressService(session).weak_topics(auth.user.id, limit=limit)
    return WeakTopicsOut(items=[WeakTopicOut.model_validate(item) for item in items])
