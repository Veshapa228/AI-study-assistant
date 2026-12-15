"""Exam prep request and response models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.study import OutputLanguage


class ExamCreate(BaseModel):
    subject_id: uuid.UUID
    title: str = Field(min_length=1, max_length=120)
    exam_date: date
    topics: str | None = Field(default=None, max_length=500)


class ExamUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    exam_date: date | None = None
    topics: str | None = Field(default=None, max_length=500)


class MockExamCreate(BaseModel):
    question_count: Literal[10, 15, 20] = 10
    language: OutputLanguage | None = None


class ExamOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    subject_name: str
    title: str
    exam_date: date
    topics: str | None
    days_left: int
    mock_count: int
    last_score_percent: int | None


class ExamListOut(BaseModel):
    items: list[ExamOut]


class MockExamOut(BaseModel):
    quiz_id: uuid.UUID
    title: str
    question_count: int
    time_limit_minutes: int | None
    created_at: datetime
    best_score_percent: int | None
    attempts: int


class ScorePointOut(BaseModel):
    completed_at: datetime
    score: int
    max_score: int
    percent: int


class WeakTopicOut(BaseModel):
    topic: str
    wrong_count: int


class PlanItemOut(BaseModel):
    kind: str
    topic: str | None = None
    count: int | None = None


class ExamDetailOut(ExamOut):
    has_documents: bool
    mocks: list[MockExamOut]
    history: list[ScorePointOut]
    weak_topics: list[WeakTopicOut]
    plan: list[PlanItemOut]
