"""Exam prep: exams with a date, timed mock exams, score history and a plan for today.

Mock exams are quizzes with ``exam_id`` and a time limit (made by StudyToolsService). The plan
is worked out from simple rules (no AI call), so opening the page costs nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.progress import ProgressService
from app.data.models.document import Document, Subject
from app.data.models.study import Exam, Flashcard, FlashcardDeck, Quiz, QuizAttempt, QuizQuestion
from app.domain.enums import DocumentStatus, FlashcardStatus
from app.domain.exceptions import NotFoundError, ValidationError

EXAMS_MAX = 20
TITLE_MAX = 120
TOPICS_MAX = 500
# How far ahead an exam date may be.
DATE_HORIZON = timedelta(days=2 * 366)


@dataclass(frozen=True, slots=True)
class PlanItem:
    """One suggestion for today. ``kind`` picks the wording on the page."""

    kind: str
    topic: str | None = None
    count: int | None = None


@dataclass(frozen=True, slots=True)
class MockSummary:
    quiz: Quiz
    question_count: int
    best_percent: int | None
    attempts: int


@dataclass(frozen=True, slots=True)
class ScorePoint:
    completed_at: datetime
    score: int
    max_score: int


@dataclass(frozen=True, slots=True)
class ExamSummary:
    exam: Exam
    subject_name: str
    days_left: int
    mock_count: int
    last_percent: int | None


@dataclass(slots=True)
class ExamOverview:
    summary: ExamSummary
    mocks: list[MockSummary] = field(default_factory=list)
    history: list[ScorePoint] = field(default_factory=list)
    weak_topics: list[dict[str, object]] = field(default_factory=list)
    plan: list[PlanItem] = field(default_factory=list)
    has_documents: bool = False


def mock_interval_days(days_left: int) -> int:
    """How often to take a mock exam: weekly when far away, daily in the last week."""
    if days_left <= 7:
        return 1
    if days_left <= 30:
        return 3
    return 7


def daily_plan(
    *,
    days_left: int,
    days_since_mock: int | None,
    has_documents: bool,
    weak_topics: list[str],
    unlearned_cards: int,
) -> list[PlanItem]:
    """Today's suggestions for one exam, most important first."""
    if days_left < 0:
        return [PlanItem("exam_over")]
    plan: list[PlanItem] = []
    if days_left == 0:
        return [PlanItem("exam_today")]
    if not has_documents:
        plan.append(PlanItem("add_material"))
    if days_since_mock is None or days_since_mock >= mock_interval_days(days_left):
        plan.append(PlanItem("mock_exam"))
    for topic in weak_topics[:2]:
        plan.append(PlanItem("weak_topic", topic=topic))
    if unlearned_cards:
        plan.append(PlanItem("flashcards", count=min(unlearned_cards, 20)))
    if days_left == 1:
        plan.append(PlanItem("rest"))
    if not plan:
        plan.append(PlanItem("on_track"))
    return plan


class ExamService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_exams(self, user_id: uuid.UUID, *, today: date) -> list[ExamSummary]:
        exams = list(
            self._session.scalars(
                select(Exam).where(Exam.user_id == user_id).order_by(Exam.exam_date, Exam.title)
            )
        )
        return [self._summary(exam, today=today) for exam in exams]

    def get_exam(self, user_id: uuid.UUID, exam_id: uuid.UUID) -> Exam:
        exam = self._session.get(Exam, exam_id)
        if exam is None or exam.user_id != user_id:
            raise NotFoundError("Exam not found.")
        return exam

    def create_exam(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        title: str,
        exam_date: date,
        topics: str | None,
        today: date,
    ) -> Exam:
        self._require_subject(user_id, subject_id)
        count = self._session.scalar(
            select(func.count()).select_from(Exam).where(Exam.user_id == user_id)
        )
        if int(count or 0) >= EXAMS_MAX:
            raise ValidationError(
                f"You can plan up to {EXAMS_MAX} exams.", details={"reason": "too_many_exams"}
            )
        exam = Exam(
            user_id=user_id,
            subject_id=subject_id,
            title=_clean_title(title),
            exam_date=_check_date(exam_date, today=today),
            topics=_clean_topics(topics),
        )
        self._session.add(exam)
        self._session.flush()
        return exam

    def update_exam(
        self,
        user_id: uuid.UUID,
        exam_id: uuid.UUID,
        *,
        title: str | None,
        exam_date: date | None,
        topics: str | None,
        today: date,
    ) -> Exam:
        exam = self.get_exam(user_id, exam_id)
        if title is not None:
            exam.title = _clean_title(title)
        if exam_date is not None:
            exam.exam_date = _check_date(exam_date, today=today)
        if topics is not None:
            exam.topics = _clean_topics(topics)
        return exam

    def delete_exam(self, user_id: uuid.UUID, exam_id: uuid.UUID) -> None:
        """Delete the exam; its mock exams go with it (foreign key cascade)."""
        self._session.delete(self.get_exam(user_id, exam_id))

    def summary(self, exam: Exam, *, today: date) -> ExamSummary:
        return self._summary(exam, today=today)

    def overview(self, user_id: uuid.UUID, exam_id: uuid.UUID, *, today: date) -> ExamOverview:
        exam = self.get_exam(user_id, exam_id)
        summary = self._summary(exam, today=today)
        quizzes = list(
            self._session.scalars(
                select(Quiz).where(Quiz.exam_id == exam.id).order_by(Quiz.created_at.desc())
            )
        )
        quiz_ids = [quiz.id for quiz in quizzes]
        counts = dict(
            self._session.execute(
                select(QuizQuestion.quiz_id, func.count())
                .where(QuizQuestion.quiz_id.in_(quiz_ids))
                .group_by(QuizQuestion.quiz_id)
            ).all()
        )
        attempts = list(
            self._session.scalars(
                select(QuizAttempt)
                .where(
                    QuizAttempt.quiz_id.in_(quiz_ids),
                    QuizAttempt.user_id == user_id,
                    QuizAttempt.completed_at.is_not(None),
                )
                .order_by(QuizAttempt.completed_at)
            )
        )
        mocks = []
        for quiz in quizzes:
            mine = [a for a in attempts if a.quiz_id == quiz.id and a.max_score]
            best = max((_percent(a.score or 0, a.max_score or 0) for a in mine), default=None)
            mocks.append(
                MockSummary(
                    quiz=quiz,
                    question_count=int(counts.get(quiz.id, 0)),
                    best_percent=best,
                    attempts=len(mine),
                )
            )
        history = [
            ScorePoint(completed_at=a.completed_at, score=a.score or 0, max_score=a.max_score or 0)
            for a in attempts
            if a.completed_at is not None and a.max_score
        ]
        weak = ProgressService(self._session).weak_topics(
            user_id, limit=5, subject_id=exam.subject_id
        )
        has_documents = bool(
            self._session.scalar(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.user_id == user_id,
                    Document.subject_id == exam.subject_id,
                    Document.status == DocumentStatus.READY.value,
                )
            )
        )
        unlearned = int(
            self._session.scalar(
                select(func.count())
                .select_from(Flashcard)
                .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
                .where(
                    FlashcardDeck.user_id == user_id,
                    FlashcardDeck.subject_id == exam.subject_id,
                    Flashcard.status != FlashcardStatus.KNOWN.value,
                )
            )
            or 0
        )
        # Counted from the last mock exam actually taken.
        days_since = (today - history[-1].completed_at.date()).days if history else None
        plan = daily_plan(
            days_left=summary.days_left,
            days_since_mock=days_since,
            has_documents=has_documents,
            weak_topics=[str(item["topic"]) for item in weak],
            unlearned_cards=unlearned,
        )
        return ExamOverview(
            summary=summary,
            mocks=mocks,
            history=history,
            weak_topics=weak,
            plan=plan,
            has_documents=has_documents,
        )

    def _summary(self, exam: Exam, *, today: date) -> ExamSummary:
        subject = self._session.get(Subject, exam.subject_id)
        mock_count = int(
            self._session.scalar(
                select(func.count()).select_from(Quiz).where(Quiz.exam_id == exam.id)
            )
            or 0
        )
        last = self._session.execute(
            select(QuizAttempt.score, QuizAttempt.max_score)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .where(Quiz.exam_id == exam.id, QuizAttempt.completed_at.is_not(None))
            .order_by(QuizAttempt.completed_at.desc())
            .limit(1)
        ).first()
        last_percent = None
        if last is not None and last.max_score:
            last_percent = _percent(last.score or 0, last.max_score)
        return ExamSummary(
            exam=exam,
            subject_name=subject.name if subject else "",
            days_left=(exam.exam_date - today).days,
            mock_count=mock_count,
            last_percent=last_percent,
        )

    def _require_subject(self, user_id: uuid.UUID, subject_id: uuid.UUID) -> Subject:
        subject = self._session.get(Subject, subject_id)
        if subject is None or subject.user_id != user_id:
            raise NotFoundError("Subject not found.")
        return subject


def check_today(value: date | None) -> date:
    """The student's own date (sent by the browser) when it is within a day of UTC."""
    utc_today = _today_utc()
    if value is None or abs((value - utc_today).days) > 1:
        return utc_today
    return value


def _today_utc() -> date:
    return datetime.now(UTC).date()


def _percent(score: int, max_score: int) -> int:
    return round(score * 100 / max_score) if max_score else 0


def _clean_title(title: str) -> str:
    clean = " ".join(title.split())
    if not clean or len(clean) > TITLE_MAX:
        raise ValidationError(
            f"The exam name must be 1-{TITLE_MAX} characters.", details={"field": "title"}
        )
    return clean


def _clean_topics(topics: str | None) -> str | None:
    clean = " ".join((topics or "").split())
    if len(clean) > TOPICS_MAX:
        raise ValidationError(
            f"Topics can be up to {TOPICS_MAX} characters.", details={"field": "topics"}
        )
    return clean or None


def _check_date(exam_date: date, *, today: date) -> date:
    if exam_date < today:
        raise ValidationError(
            "The exam date cannot be in the past.",
            details={"field": "exam_date", "reason": "exam_date_past"},
        )
    if exam_date > today + DATE_HORIZON:
        raise ValidationError(
            "The exam date is too far ahead.",
            details={"field": "exam_date", "reason": "exam_date_far"},
        )
    return exam_date
