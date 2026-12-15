"""Notes, quizzes and flashcards ORM models (Phase 8)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin, TimestampMixin
from app.domain.enums import FlashcardStatus, QuestionType, StudyEventType


def _values(enum: type[FlashcardStatus | QuestionType | StudyEventType]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Note(TimestampMixin, Base):
    """Generated study notes for a subject or document (FR-NOTE-1)."""

    __tablename__ = "notes"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_notes_document_id", "document_id"),
        Index("ix_notes_subject_id", "subject_id"),
        Index("ix_notes_share_token", "share_token", unique=True),
        ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            ondelete="CASCADE",
            name="fk_notes_subject_user",
        ),
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            ondelete="CASCADE",
            name="fk_notes_document_user",
        ),
        CheckConstraint(
            "(document_id IS NULL) OR (subject_id IS NOT NULL)",
            name="note_document_requires_subject",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Secret part of the note's public link; null while the note is not shared by link.
    share_token: Mapped[str | None] = mapped_column(String(64))
    # Translations made on request, by language code ("en", "ka"). Notes never change after
    # they are made, so a translation is made once and reused.
    translations: Mapped[dict[str, str] | None] = mapped_column(JSONB)


class Quiz(TimestampMixin, Base):
    """A generated quiz owned by one user (FR-QUIZ-1)."""

    __tablename__ = "quizzes"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_quizzes_document_id", "document_id"),
        Index("ix_quizzes_subject_id", "subject_id"),
        ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            ondelete="CASCADE",
            name="fk_quizzes_subject_user",
        ),
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            ondelete="CASCADE",
            name="fk_quizzes_document_user",
        ),
        UniqueConstraint("id", "user_id", name="uq_quizzes_id_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Mock exams (exam prep): the exam they belong to and their time limit; null otherwise.
    exam_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("exams.id", ondelete="CASCADE"), index=True
    )
    time_limit_minutes: Mapped[int | None] = mapped_column(Integer)


class Exam(TimestampMixin, Base):
    """An exam the student is preparing for: its date and the subject that holds its material."""

    __tablename__ = "exams"
    __table_args__ = (
        Index("ix_exams_subject_id", "subject_id"),
        ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            ondelete="CASCADE",
            name="fk_exams_subject_user",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    exam_date: Mapped[date] = mapped_column(Date, nullable=False)
    # What the exam covers, in the student's words; used for mock exams when the subject has
    # no ready documents.
    topics: Mapped[str | None] = mapped_column(String(500))


class QuizQuestion(CreatedAtMixin, Base):
    """One question belonging to a quiz."""

    __tablename__ = "quiz_questions"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_quiz_questions_source_chunk_id", "source_chunk_id"),
        CheckConstraint(
            f"question_type IN ({_values(QuestionType)})",
            name="quiz_question_type_values",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("quizzes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_type: Mapped[str] = mapped_column(String(20), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSONB)
    correct_answer: Mapped[str] = mapped_column(String(500), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    topic: Mapped[str | None] = mapped_column(String(200))
    source_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("document_chunks.id", ondelete="SET NULL"),
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class QuizAttempt(CreatedAtMixin, Base):
    """One sitting of a quiz (FR-QUIZ-2)."""

    __tablename__ = "quiz_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["quiz_id", "user_id"],
            ["quizzes.id", "quizzes.user_id"],
            ondelete="CASCADE",
            name="fk_quiz_attempts_quiz_user",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quiz_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    score: Mapped[int | None] = mapped_column(Integer)
    max_score: Mapped[int | None] = mapped_column(Integer)


class QuizAnswer(CreatedAtMixin, Base):
    """A submitted answer inside an attempt."""

    __tablename__ = "quiz_answers"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_quiz_answers_question_id", "question_id"),
        UniqueConstraint("attempt_id", "question_id", name="uq_quiz_answers_attempt_question"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("quiz_attempts.id", ondelete="CASCADE"),
        nullable=False,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("quiz_questions.id", ondelete="CASCADE"),
        nullable=False,
    )
    given_answer: Mapped[str] = mapped_column(String(500), nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)


class FlashcardDeck(TimestampMixin, Base):
    """A deck of flashcards (FR-FLASH-1)."""

    __tablename__ = "flashcard_decks"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_flashcard_decks_document_id", "document_id"),
        Index("ix_flashcard_decks_subject_id", "subject_id"),
        ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            ondelete="CASCADE",
            name="fk_flashcard_decks_subject_user",
        ),
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            ondelete="CASCADE",
            name="fk_flashcard_decks_document_user",
        ),
        UniqueConstraint("id", "user_id", name="uq_flashcard_decks_id_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)


class Flashcard(TimestampMixin, Base):
    """One Leitner flashcard (FR-FLASH-1, FR-FLASH-2)."""

    __tablename__ = "flashcards"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_values(FlashcardStatus)})",
            name="flashcard_status_values",
        ),
        CheckConstraint("leitner_box BETWEEN 1 AND 5", name="flashcard_leitner_box_range"),
        ForeignKeyConstraint(
            ["deck_id"],
            ["flashcard_decks.id"],
            ondelete="CASCADE",
            name="fk_flashcards_deck",
        ),
        Index("ix_flashcards_deck_id_due_at", "deck_id", "due_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    deck_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    front: Mapped[str] = mapped_column(Text, nullable=False)
    back: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=FlashcardStatus.LEARNING.value,
    )
    leitner_box: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StudyEvent(CreatedAtMixin, Base):
    """User study activity for streaks and Continue studying (FR-PROG-1/2)."""

    __tablename__ = "study_events"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_study_events_subject_id", "subject_id"),
        CheckConstraint(
            f"event_type IN ({_values(StudyEventType)})",
            name="study_event_type_values",
        ),
        Index("ix_study_events_user_id_created_at", "user_id", "created_at"),
        ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            # Only subject_id: a plain SET NULL would also null user_id (NOT NULL) and make
            # deleting a studied subject fail.
            ondelete="SET NULL (subject_id)",
            name="fk_study_events_subject_user",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    resource_type: Mapped[str | None] = mapped_column(String(40))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    resource_title: Mapped[str | None] = mapped_column(String(200))


class NationalExamPaper(CreatedAtMixin, Base):
    """A Georgian national exam test read once from naec.ge, for answer sheets and grading.

    The texts are used on the server only and never sent to students: students see the test on
    naec.ge. ``sheet`` holds the tasks, their points and the multiple-choice key.
    """

    __tablename__ = "national_exam_papers"

    exam_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    test_text: Mapped[str] = mapped_column(Text, nullable=False)
    key_text: Mapped[str] = mapped_column(Text, nullable=False)
    sheet: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class NationalExamAttempt(TimestampMixin, Base):
    """A student's go at a national exam test: the official one, or a similar generated one."""

    __tablename__ = "national_exam_attempts"
    __table_args__ = (
        Index("ix_national_exam_attempts_user_created", "user_id", "created_at"),
        CheckConstraint("kind IN ('official', 'generated')", name="kind_values"),
        CheckConstraint("status IN ('in_progress', 'graded')", name="status_values"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    exam_id: Mapped[str] = mapped_column(String(40), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(40), nullable=False)
    variant: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="in_progress")
    # The tasks: number, points, kind, options; for generated tests also text, answer, rubric.
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    time_limit_minutes: Mapped[int | None] = mapped_column(Integer)
    answers: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    # Per task: number, earned, points, feedback, correct answer.
    results: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    score: Mapped[int | None] = mapped_column(Integer)
    max_score: Mapped[int] = mapped_column(Integer, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Photos of written answers: id, number (the task), key (file storage), content_type.
    photos: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
