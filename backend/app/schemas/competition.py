"""Request and response bodies for live quiz competitions."""

from __future__ import annotations

import uuid
from datetime import datetime  # noqa: TC003 — pydantic needs it at runtime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.social import PublicUserOut  # noqa: TC001 — pydantic needs it at runtime


class CompetitionCreateIn(BaseModel):
    source: Literal["documents", "topic", "quiz"]
    question_count: int = Field(default=8, ge=1, le=50)
    question_seconds: int = Field(default=20, ge=1, le=120)
    subject_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    topic: str | None = Field(default=None, max_length=400)
    quiz_id: uuid.UUID | None = None
    # Language of generated questions; omitted means the user's interface language.
    language: Literal["en", "ka"] | None = None


class CompetitionInviteIn(BaseModel):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class CompetitionAnswerIn(BaseModel):
    position: int = Field(ge=0)
    answer: str = Field(min_length=1, max_length=600)


class CompetitionSummaryOut(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    join_code: str
    host: PublicUserOut
    is_host: bool
    my_status: str | None
    player_count: int
    question_count: int
    created_at: datetime


class CompetitionListOut(BaseModel):
    items: list[CompetitionSummaryOut]


class CompetitionPlayerOut(BaseModel):
    user: PublicUserOut
    status: str
    score: int
    correct_count: int
    answered: bool
    last_points: int | None = None
    last_correct: bool | None = None


class CompetitionQuestionOut(BaseModel):
    position: int
    question_text: str
    options: list[str]


class CompetitionQuestionReviewOut(CompetitionQuestionOut):
    correct_answer: str
    explanation: str


class CompetitionStateOut(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    phase: str
    phase_remaining_ms: int
    join_code: str
    host: PublicUserOut
    is_host: bool
    my_status: str | None
    question_seconds: int
    question_count: int
    current_index: int
    players: list[CompetitionPlayerOut]
    answered_count: int
    question: CompetitionQuestionOut | None = None
    my_answer: str | None = None
    my_points: int | None = None
    correct_answer: str | None = None
    explanation: str | None = None
    questions: list[CompetitionQuestionReviewOut] = Field(default_factory=list)
    rematch_id: uuid.UUID | None = None
    champion_ids: list[uuid.UUID] = Field(default_factory=list)


class CompetitionCreatedOut(BaseModel):
    id: uuid.UUID


class CompetitionInvitedOut(BaseModel):
    invited: int


class CompetitionAnsweredOut(BaseModel):
    is_correct: bool
    points: int
