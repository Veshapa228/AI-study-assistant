"""Request/response schemas for notes, quizzes and flashcards."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

# Language of generated text; omitted means the user's interface language.
OutputLanguage = Literal["en", "ka"]


class NoteCreate(BaseModel):
    subject_id: uuid.UUID
    document_id: uuid.UUID | None = None
    language: OutputLanguage | None = None


class NoteOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    document_id: uuid.UUID | None
    title: str
    content: str
    created_at: datetime
    updated_at: datetime
    # Secret part of the public link (/shared-note.html?t=...); null while not shared by link.
    share_token: str | None = None


class NoteTranslate(BaseModel):
    language: OutputLanguage


class NoteTranslationOut(BaseModel):
    note_id: uuid.UUID
    language: OutputLanguage
    content: str


class NoteListOut(BaseModel):
    items: list[NoteOut]
    total: int


class QuizCreate(BaseModel):
    subject_id: uuid.UUID
    document_id: uuid.UUID | None = None
    question_count: int = Field(default=5, ge=1, le=50)
    language: OutputLanguage | None = None


class QuizQuestionOut(BaseModel):
    id: uuid.UUID
    question_type: str
    question_text: str
    options: list[Any] | None
    topic: str | None
    position: int


class QuizQuestionReviewOut(QuizQuestionOut):
    correct_answer: str
    explanation: str
    source_chunk_id: uuid.UUID | None


class QuizOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    document_id: uuid.UUID | None
    title: str
    question_count: int
    created_at: datetime
    updated_at: datetime
    # Mock exams (exam prep) only: the exam and the time limit; null for ordinary quizzes.
    exam_id: uuid.UUID | None = None
    time_limit_minutes: int | None = None


class QuizDetailOut(QuizOut):
    questions: list[QuizQuestionOut]


class QuizListOut(BaseModel):
    items: list[QuizOut]
    total: int


class AttemptOut(BaseModel):
    id: uuid.UUID
    quiz_id: uuid.UUID
    started_at: datetime
    completed_at: datetime | None
    score: int | None
    max_score: int | None


class AttemptAnswerIn(BaseModel):
    question_id: uuid.UUID
    # May be empty only in a timed mock exam, for a question left open when time ran out.
    given_answer: str = Field(max_length=500)


class AttemptSubmit(BaseModel):
    answers: list[AttemptAnswerIn]


class AttemptAnswerOut(BaseModel):
    question_id: uuid.UUID
    given_answer: str
    is_correct: bool
    correct_answer: str
    explanation: str


class AttemptResultOut(BaseModel):
    attempt: AttemptOut
    answers: list[AttemptAnswerOut]


class DeckCreate(BaseModel):
    subject_id: uuid.UUID
    document_id: uuid.UUID | None = None
    card_count: int | None = Field(default=None, ge=4, le=40)
    language: OutputLanguage | None = None


class DeckOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    document_id: uuid.UUID | None
    title: str
    card_count: int
    unlearned_count: int
    created_at: datetime
    updated_at: datetime


class DeckListOut(BaseModel):
    items: list[DeckOut]
    total: int


class FlashcardOut(BaseModel):
    id: uuid.UUID
    front: str
    back: str
    topic: str | None
    status: str
    review_count: int
    last_reviewed_at: datetime | None


class DeckDetailOut(DeckOut):
    cards: list[FlashcardOut]


class FlashcardReviewIn(BaseModel):
    known: bool
