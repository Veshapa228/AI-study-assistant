"""Progress summary, weak topics and Continue studying (FR-PROG-1, FR-PROG-2)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models.document import Document, Subject
from app.data.models.study import (
    Flashcard,
    FlashcardDeck,
    Note,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
    StudyEvent,
)
from app.domain.enums import FlashcardStatus, StudyEventType


@dataclass(frozen=True, slots=True)
class ContinueStudying:
    resource_type: str
    resource_id: uuid.UUID
    title: str
    href: str
    suggested_action: str
    subject_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class ProgressSummary:
    streak_days: int
    quiz_scores: list[dict[str, object]]
    flashcards: dict[str, int]
    activity_last_7_days: list[dict[str, object]]
    continue_studying: ContinueStudying | None


class ProgressService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record_event(
        self,
        user_id: uuid.UUID,
        event_type: StudyEventType,
        *,
        subject_id: uuid.UUID | None = None,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
        resource_title: str | None = None,
    ) -> StudyEvent:
        event = StudyEvent(
            user_id=user_id,
            event_type=event_type.value,
            subject_id=subject_id,
            resource_type=resource_type,
            resource_id=resource_id,
            resource_title=resource_title[:200] if resource_title else None,
        )
        self._session.add(event)
        self._session.flush()
        return event

    def summary(self, user_id: uuid.UUID) -> ProgressSummary:
        return ProgressSummary(
            streak_days=self._streak_days(user_id),
            quiz_scores=self._quiz_scores(user_id),
            flashcards=self._flashcard_stats(user_id),
            activity_last_7_days=self._activity_last_7_days(user_id),
            continue_studying=self._continue_studying(user_id),
        )

    def weak_topics(self, user_id: uuid.UUID, *, limit: int = 10) -> list[dict[str, object]]:
        rows = self._session.execute(
            select(
                QuizQuestion.topic,
                func.count().label("wrong_count"),
            )
            .join(QuizAnswer, QuizAnswer.question_id == QuizQuestion.id)
            .join(QuizAttempt, QuizAttempt.id == QuizAnswer.attempt_id)
            .where(
                QuizAttempt.user_id == user_id,
                QuizAnswer.is_correct.is_(False),
                QuizQuestion.topic.is_not(None),
                QuizQuestion.topic != "",
            )
            .group_by(QuizQuestion.topic)
            .order_by(func.count().desc(), QuizQuestion.topic)
            .limit(limit)
        ).all()
        return [
            {"topic": topic, "wrong_count": int(wrong_count)}
            for topic, wrong_count in rows
            if topic
        ]

    def _streak_days(self, user_id: uuid.UUID) -> int:
        days = {
            row.date()
            for row in self._session.scalars(
                select(StudyEvent.created_at).where(StudyEvent.user_id == user_id)
            )
        }
        # Also count completed quiz attempts and flashcard reviews as activity days.
        for value in self._session.scalars(
            select(QuizAttempt.completed_at).where(
                QuizAttempt.user_id == user_id,
                QuizAttempt.completed_at.is_not(None),
            )
        ):
            if value is not None:
                days.add(value.astimezone(UTC).date())
        for value in self._session.scalars(
            select(Flashcard.last_reviewed_at)
            .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
            .where(
                FlashcardDeck.user_id == user_id,
                Flashcard.last_reviewed_at.is_not(None),
            )
        ):
            if value is not None:
                days.add(value.astimezone(UTC).date())
        if not days:
            return 0
        today = datetime.now(UTC).date()
        cursor = today if today in days else today - timedelta(days=1)
        if cursor not in days:
            return 0
        streak = 0
        while cursor in days:
            streak += 1
            cursor -= timedelta(days=1)
        return streak

    def _quiz_scores(self, user_id: uuid.UUID) -> list[dict[str, object]]:
        rows = self._session.execute(
            select(
                QuizAttempt.id,
                QuizAttempt.completed_at,
                QuizAttempt.score,
                QuizAttempt.max_score,
                Quiz.title,
                Quiz.subject_id,
                Subject.name,
            )
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(Subject, Subject.id == Quiz.subject_id)
            .where(
                QuizAttempt.user_id == user_id,
                QuizAttempt.completed_at.is_not(None),
            )
            .order_by(QuizAttempt.completed_at.desc())
            .limit(20)
        ).all()
        return [
            {
                "attempt_id": attempt_id,
                "completed_at": completed_at,
                "score": score,
                "max_score": max_score,
                "quiz_title": quiz_title,
                "subject_id": subject_id,
                "subject_name": subject_name,
            }
            for (
                attempt_id,
                completed_at,
                score,
                max_score,
                quiz_title,
                subject_id,
                subject_name,
            ) in rows
        ]

    def _flashcard_stats(self, user_id: uuid.UUID) -> dict[str, int]:
        now = datetime.now(UTC)
        total = int(
            self._session.scalar(
                select(func.count())
                .select_from(Flashcard)
                .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
                .where(FlashcardDeck.user_id == user_id)
            )
            or 0
        )
        known = int(
            self._session.scalar(
                select(func.count())
                .select_from(Flashcard)
                .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
                .where(
                    FlashcardDeck.user_id == user_id,
                    Flashcard.status == FlashcardStatus.KNOWN.value,
                )
            )
            or 0
        )
        due = int(
            self._session.scalar(
                select(func.count())
                .select_from(Flashcard)
                .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
                .where(FlashcardDeck.user_id == user_id, Flashcard.due_at <= now)
            )
            or 0
        )
        return {
            "total": total,
            "known": known,
            "learning": max(0, total - known),
            "due": due,
        }

    def _activity_last_7_days(self, user_id: uuid.UUID) -> list[dict[str, object]]:
        start = datetime.now(UTC) - timedelta(days=6)
        start = datetime(start.year, start.month, start.day, tzinfo=UTC)
        counts: dict[date, int] = defaultdict(int)
        for created_at in self._session.scalars(
            select(StudyEvent.created_at).where(
                StudyEvent.user_id == user_id,
                StudyEvent.created_at >= start,
            )
        ):
            counts[created_at.astimezone(UTC).date()] += 1
        today = datetime.now(UTC).date()
        return [
            {
                "date": (today - timedelta(days=offset)).isoformat(),
                "count": counts.get(today - timedelta(days=offset), 0),
            }
            for offset in range(6, -1, -1)
        ]

    def _continue_studying(self, user_id: uuid.UUID) -> ContinueStudying | None:
        latest_event = self._session.scalars(
            select(StudyEvent)
            .where(
                StudyEvent.user_id == user_id,
                StudyEvent.resource_id.is_not(None),
                StudyEvent.resource_type.is_not(None),
            )
            .order_by(StudyEvent.created_at.desc())
            .limit(1)
        ).first()
        if latest_event is not None and latest_event.resource_id and latest_event.resource_type:
            return self._continue_from_event(latest_event)

        candidates: list[tuple[datetime, ContinueStudying]] = []
        for note in self._session.scalars(
            select(Note).where(Note.user_id == user_id).order_by(Note.updated_at.desc()).limit(1)
        ):
            candidates.append(
                (
                    note.updated_at,
                    ContinueStudying(
                        resource_type="note",
                        resource_id=note.id,
                        title=note.title,
                        href=f"/notes.html?id={note.id}",
                        suggested_action="Open your latest notes",
                        subject_id=note.subject_id,
                    ),
                )
            )
        for quiz in self._session.scalars(
            select(Quiz).where(Quiz.user_id == user_id).order_by(Quiz.updated_at.desc()).limit(1)
        ):
            candidates.append(
                (
                    quiz.updated_at,
                    ContinueStudying(
                        resource_type="quiz",
                        resource_id=quiz.id,
                        title=quiz.title,
                        href="/quizzes.html",
                        suggested_action="Take this quiz again",
                        subject_id=quiz.subject_id,
                    ),
                )
            )
        for deck in self._session.scalars(
            select(FlashcardDeck)
            .where(FlashcardDeck.user_id == user_id)
            .order_by(FlashcardDeck.updated_at.desc())
            .limit(1)
        ):
            candidates.append(
                (
                    deck.updated_at,
                    ContinueStudying(
                        resource_type="deck",
                        resource_id=deck.id,
                        title=deck.title,
                        href="/flashcards.html",
                        suggested_action="Review due flashcards",
                        subject_id=deck.subject_id,
                    ),
                )
            )
        for subject in self._session.scalars(
            select(Subject)
            .where(Subject.user_id == user_id)
            .order_by(Subject.updated_at.desc())
            .limit(1)
        ):
            candidates.append(
                (
                    subject.updated_at,
                    ContinueStudying(
                        resource_type="subject",
                        resource_id=subject.id,
                        title=subject.name,
                        href=f"/subject.html?id={subject.id}",
                        suggested_action="Continue with this subject",
                        subject_id=subject.id,
                    ),
                )
            )
        for document in self._session.scalars(
            select(Document)
            .where(Document.user_id == user_id)
            .order_by(Document.updated_at.desc())
            .limit(1)
        ):
            candidates.append(
                (
                    document.updated_at,
                    ContinueStudying(
                        resource_type="document",
                        resource_id=document.id,
                        title=document.original_filename,
                        href=f"/subject.html?id={document.subject_id}",
                        suggested_action="Open this document's subject",
                        subject_id=document.subject_id,
                    ),
                )
            )
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _continue_from_event(self, event: StudyEvent) -> ContinueStudying | None:
        resource_id = event.resource_id
        resource_type = event.resource_type
        if resource_id is None or resource_type is None:
            return None
        href_map = {
            "note": f"/notes.html?id={resource_id}",
            "quiz": "/quizzes.html",
            "deck": "/flashcards.html",
            "subject": f"/subject.html?id={resource_id}",
            "document": (
                f"/subject.html?id={event.subject_id}" if event.subject_id else "/subjects.html"
            ),
        }
        action_map = {
            "note": "Open your notes",
            "quiz": "Continue with this quiz",
            "deck": "Review flashcards",
            "subject": "Continue with this subject",
            "document": "Open this document's subject",
        }
        if resource_type not in href_map:
            return None
        return ContinueStudying(
            resource_type=resource_type,
            resource_id=resource_id,
            title=event.resource_title or resource_type.title(),
            href=href_map[resource_type],
            suggested_action=action_map[resource_type],
            subject_id=event.subject_id,
        )
