"""Progress summary, weak topics and Continue studying (FR-PROG-1, FR-PROG-2)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, cast, func, select, union
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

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
    ) -> StudyEvent | None:
        # Debounce repeated "opened" events for the same resource (dashboard refreshes).
        if event_type.value.endswith("_opened") and resource_id is not None:
            cutoff = datetime.now(UTC) - timedelta(minutes=10)
            recent = self._session.scalars(
                select(StudyEvent.id)
                .where(
                    StudyEvent.user_id == user_id,
                    StudyEvent.event_type == event_type.value,
                    StudyEvent.resource_id == resource_id,
                    StudyEvent.created_at >= cutoff,
                )
                .limit(1)
            ).first()
            if recent is not None:
                return None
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

    def streak_days(self, user_id: uuid.UUID) -> int:
        return self._streak_days(user_id)

    def _streak_days(self, user_id: uuid.UUID) -> int:
        """Consecutive UTC days with any study activity, ending today (or yesterday).

        The database returns only the distinct activity days, newest first, so the work is
        proportional to the number of days the user studied, not to how many events they
        created, and counting stops at the first gap. All sources are normalised to UTC.
        Completed quizzes and flashcard reviews are also recorded as study events; their own
        timestamps are included for activity recorded before study events existed.
        """
        days_query = union(
            select(_utc_day(StudyEvent.created_at).label("day")).where(
                StudyEvent.user_id == user_id
            ),
            select(_utc_day(QuizAttempt.completed_at).label("day")).where(
                QuizAttempt.user_id == user_id,
                QuizAttempt.completed_at.is_not(None),
            ),
            select(_utc_day(Flashcard.last_reviewed_at).label("day"))
            .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
            .where(
                FlashcardDeck.user_id == user_id,
                Flashcard.last_reviewed_at.is_not(None),
            ),
        ).subquery()
        active_days = self._session.scalars(
            select(days_query.c.day).order_by(days_query.c.day.desc())
        )
        return count_streak(active_days, today=datetime.now(UTC).date())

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
        # The newest event can point at something deleted since (a note, a whole subject).
        # Skip those, or the dashboard offers a "Continue" link to a page that says not found.
        recent_events = self._session.scalars(
            select(StudyEvent)
            .where(
                StudyEvent.user_id == user_id,
                StudyEvent.resource_id.is_not(None),
                StudyEvent.resource_type.is_not(None),
            )
            .order_by(StudyEvent.created_at.desc())
            .limit(CONTINUE_EVENT_LOOKBACK)
        )
        for event in recent_events:
            if event.resource_id is None or event.resource_type is None:
                continue
            if not self._resource_exists(user_id, event.resource_type, event.resource_id):
                continue
            item = self._continue_from_event(event)
            if item is not None:
                return item

        candidates: list[tuple[datetime, ContinueStudying]] = []

        def add_candidate(
            when: datetime,
            resource_type: str,
            resource_id: uuid.UUID,
            title: str,
            *,
            subject_id: uuid.UUID | None,
        ) -> None:
            item = self._continue_item(resource_type, resource_id, title, subject_id=subject_id)
            if item is not None:
                candidates.append((when, item))

        for note in self._session.scalars(
            select(Note).where(Note.user_id == user_id).order_by(Note.updated_at.desc()).limit(1)
        ):
            add_candidate(note.updated_at, "note", note.id, note.title, subject_id=note.subject_id)
        for quiz in self._session.scalars(
            select(Quiz).where(Quiz.user_id == user_id).order_by(Quiz.updated_at.desc()).limit(1)
        ):
            add_candidate(quiz.updated_at, "quiz", quiz.id, quiz.title, subject_id=quiz.subject_id)
        for deck in self._session.scalars(
            select(FlashcardDeck)
            .where(FlashcardDeck.user_id == user_id)
            .order_by(FlashcardDeck.updated_at.desc())
            .limit(1)
        ):
            add_candidate(deck.updated_at, "deck", deck.id, deck.title, subject_id=deck.subject_id)
        for subject in self._session.scalars(
            select(Subject)
            .where(Subject.user_id == user_id)
            .order_by(Subject.updated_at.desc())
            .limit(1)
        ):
            add_candidate(
                subject.updated_at, "subject", subject.id, subject.name, subject_id=subject.id
            )
        for document in self._session.scalars(
            select(Document)
            .where(Document.user_id == user_id)
            .order_by(Document.updated_at.desc())
            .limit(1)
        ):
            add_candidate(
                document.updated_at,
                "document",
                document.id,
                document.original_filename,
                subject_id=document.subject_id,
            )
        if not candidates:
            return None
        candidates.sort(key=lambda row: row[0], reverse=True)
        return candidates[0][1]

    def _resource_exists(
        self, user_id: uuid.UUID, resource_type: str, resource_id: uuid.UUID
    ) -> bool:
        model = _RESOURCE_MODELS.get(resource_type)
        if model is None:
            return False
        return (
            self._session.scalar(
                select(model.id).where(model.id == resource_id, model.user_id == user_id)
            )
            is not None
        )

    def _continue_from_event(self, event: StudyEvent) -> ContinueStudying | None:
        resource_id = event.resource_id
        resource_type = event.resource_type
        if resource_id is None or resource_type is None:
            return None
        return self._continue_item(
            resource_type,
            resource_id,
            event.resource_title or resource_type.title(),
            subject_id=event.subject_id,
        )

    def _continue_item(
        self,
        resource_type: str,
        resource_id: uuid.UUID,
        title: str,
        *,
        subject_id: uuid.UUID | None,
    ) -> ContinueStudying | None:
        # suggested_action is an i18n key; the frontend translates it (FR-I18N-1).
        href_map = {
            "note": f"/notes.html?id={resource_id}",
            "quiz": f"/quizzes.html?id={resource_id}",
            "deck": f"/flashcards.html?id={resource_id}",
            "subject": f"/subject.html?id={resource_id}",
            "document": (
                f"/subject.html?id={subject_id}" if subject_id is not None else "/subjects.html"
            ),
        }
        action_map = {
            "note": "progress.action.note",
            "quiz": "progress.action.quiz",
            "deck": "progress.action.deck",
            "subject": "progress.action.subject",
            "document": "progress.action.document",
        }
        if resource_type not in href_map:
            return None
        return ContinueStudying(
            resource_type=resource_type,
            resource_id=resource_id,
            title=title,
            href=href_map[resource_type],
            suggested_action=action_map[resource_type],
            subject_id=subject_id,
        )


# How many recent events to try before falling back to the newest notes, quizzes, etc.
CONTINUE_EVENT_LOOKBACK = 25

_RESOURCE_MODELS: dict[str, Any] = {
    "note": Note,
    "quiz": Quiz,
    "deck": FlashcardDeck,
    "subject": Subject,
    "document": Document,
}


def _utc_day(column: Any) -> ColumnElement[date]:
    """Calendar day of a ``timestamptz`` column in UTC, independent of the session time zone."""
    return cast(func.timezone("UTC", column), Date)


def count_streak(days_newest_first: Iterable[date], *, today: date) -> int:
    """Length of the run of consecutive days ending today, or yesterday if today has no activity
    yet (the streak is still alive until the day is over).

    ``days_newest_first`` must be distinct and sorted newest first; iteration stops at the first
    gap, so only the days in the current streak are read.
    """
    expected: date | None = None
    streak = 0
    for day in days_newest_first:
        if day > today:
            continue  # clock skew: ignore activity "in the future"
        if expected is None:
            if day < today - timedelta(days=1):
                return 0
            expected = day
        if day != expected:
            break
        streak += 1
        expected = day - timedelta(days=1)
    return streak
