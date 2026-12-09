"""Progress dashboard response schemas (FR-PROG-1, FR-PROG-2)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ContinueStudyingOut(BaseModel):
    resource_type: str
    resource_id: uuid.UUID
    title: str
    href: str
    suggested_action: str
    subject_id: uuid.UUID | None = None


class QuizScoreOut(BaseModel):
    attempt_id: uuid.UUID
    completed_at: datetime | None
    score: int | None
    max_score: int | None
    quiz_title: str
    subject_id: uuid.UUID
    subject_name: str


class FlashcardStatsOut(BaseModel):
    total: int
    known: int
    learning: int
    due: int


class ActivityDayOut(BaseModel):
    date: str
    count: int = Field(ge=0)


class ProgressSummaryOut(BaseModel):
    streak_days: int
    quiz_scores: list[QuizScoreOut]
    flashcards: FlashcardStatsOut
    activity_last_7_days: list[ActivityDayOut]
    continue_studying: ContinueStudyingOut | None


class WeakTopicOut(BaseModel):
    topic: str
    wrong_count: int


class WeakTopicsOut(BaseModel):
    items: list[WeakTopicOut]
