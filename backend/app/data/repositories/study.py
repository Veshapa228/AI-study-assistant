"""Persistence for notes, quizzes and flashcards."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models.study import (
    Flashcard,
    FlashcardDeck,
    Note,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
)


class NoteRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Note], int]:
        conditions = [Note.user_id == user_id]
        total = int(
            self._session.scalar(select(func.count()).select_from(Note).where(*conditions)) or 0
        )
        rows = list(
            self._session.scalars(
                select(Note)
                .where(*conditions)
                .order_by(Note.updated_at.desc(), Note.id)
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def get_for_user(self, user_id: uuid.UUID, note_id: uuid.UUID) -> Note | None:
        return self._session.scalars(
            select(Note).where(Note.id == note_id, Note.user_id == user_id)
        ).one_or_none()

    def add(self, note: Note) -> Note:
        self._session.add(note)
        self._session.flush()
        return note

    def delete(self, note: Note) -> None:
        self._session.delete(note)
        self._session.flush()


class QuizRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Quiz], int]:
        conditions = [Quiz.user_id == user_id]
        total = int(
            self._session.scalar(select(func.count()).select_from(Quiz).where(*conditions)) or 0
        )
        rows = list(
            self._session.scalars(
                select(Quiz)
                .where(*conditions)
                .order_by(Quiz.updated_at.desc(), Quiz.id)
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def get_for_user(self, user_id: uuid.UUID, quiz_id: uuid.UUID) -> Quiz | None:
        return self._session.scalars(
            select(Quiz).where(Quiz.id == quiz_id, Quiz.user_id == user_id)
        ).one_or_none()

    def add(self, quiz: Quiz) -> Quiz:
        self._session.add(quiz)
        self._session.flush()
        return quiz

    def add_questions(self, questions: Sequence[QuizQuestion]) -> None:
        self._session.add_all(questions)
        self._session.flush()

    def questions_for_quiz(self, quiz_id: uuid.UUID) -> list[QuizQuestion]:
        return list(
            self._session.scalars(
                select(QuizQuestion)
                .where(QuizQuestion.quiz_id == quiz_id)
                .order_by(QuizQuestion.position, QuizQuestion.id)
            )
        )

    def delete(self, quiz: Quiz) -> None:
        self._session.delete(quiz)
        self._session.flush()

    def add_attempt(self, attempt: QuizAttempt) -> QuizAttempt:
        self._session.add(attempt)
        self._session.flush()
        return attempt

    def question_counts(self, quiz_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not quiz_ids:
            return {}
        rows = self._session.execute(
            select(QuizQuestion.quiz_id, func.count())
            .where(QuizQuestion.quiz_id.in_(quiz_ids))
            .group_by(QuizQuestion.quiz_id)
        ).all()
        return {quiz_id: int(count) for quiz_id, count in rows}

    def get_attempt_for_user(
        self, user_id: uuid.UUID, attempt_id: uuid.UUID, *, for_update: bool = False
    ) -> QuizAttempt | None:
        statement = select(QuizAttempt).where(
            QuizAttempt.id == attempt_id,
            QuizAttempt.user_id == user_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalars(statement).one_or_none()

    def add_answers(self, answers: Sequence[QuizAnswer]) -> None:
        self._session.add_all(answers)
        self._session.flush()

    def answers_for_attempt(self, attempt_id: uuid.UUID) -> list[QuizAnswer]:
        return list(
            self._session.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt_id))
        )


class FlashcardRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_decks_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[FlashcardDeck], int]:
        conditions = [FlashcardDeck.user_id == user_id]
        total = int(
            self._session.scalar(select(func.count()).select_from(FlashcardDeck).where(*conditions))
            or 0
        )
        rows = list(
            self._session.scalars(
                select(FlashcardDeck)
                .where(*conditions)
                .order_by(FlashcardDeck.updated_at.desc(), FlashcardDeck.id)
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def get_deck_for_user(self, user_id: uuid.UUID, deck_id: uuid.UUID) -> FlashcardDeck | None:
        return self._session.scalars(
            select(FlashcardDeck).where(
                FlashcardDeck.id == deck_id,
                FlashcardDeck.user_id == user_id,
            )
        ).one_or_none()

    def add_deck(self, deck: FlashcardDeck) -> FlashcardDeck:
        self._session.add(deck)
        self._session.flush()
        return deck

    def add_cards(self, cards: Sequence[Flashcard]) -> None:
        self._session.add_all(cards)
        self._session.flush()

    def cards_for_deck(self, deck_id: uuid.UUID) -> list[Flashcard]:
        return list(
            self._session.scalars(
                select(Flashcard)
                .where(Flashcard.deck_id == deck_id)
                .order_by(Flashcard.created_at, Flashcard.id)
            )
        )

    def due_cards_for_deck(
        self,
        deck_id: uuid.UUID,
        *,
        now: datetime,
        include_not_due: bool,
        limit: int,
    ) -> list[Flashcard]:
        query = select(Flashcard).where(Flashcard.deck_id == deck_id)
        if not include_not_due:
            query = query.where(Flashcard.due_at <= now)
        return list(
            self._session.scalars(query.order_by(Flashcard.due_at, Flashcard.id).limit(limit))
        )

    def get_card_for_user(
        self, user_id: uuid.UUID, card_id: uuid.UUID, *, for_update: bool = False
    ) -> Flashcard | None:
        statement = (
            select(Flashcard)
            .join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
            .where(Flashcard.id == card_id, FlashcardDeck.user_id == user_id)
        )
        if for_update:
            statement = statement.with_for_update(of=Flashcard)
        return self._session.scalars(statement).one_or_none()

    def card_counts(
        self, deck_ids: Sequence[uuid.UUID], *, now: datetime
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """``(cards, due cards)`` per deck; decks without cards are missing from the result."""
        if not deck_ids:
            return {}
        rows = self._session.execute(
            select(
                Flashcard.deck_id,
                func.count(),
                func.count().filter(Flashcard.due_at <= now),
            )
            .where(Flashcard.deck_id.in_(deck_ids))
            .group_by(Flashcard.deck_id)
        ).all()
        return {deck_id: (int(total), int(due)) for deck_id, total, due in rows}

    def count_due(self, deck_id: uuid.UUID, *, now: datetime) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(Flashcard)
                .where(Flashcard.deck_id == deck_id, Flashcard.due_at <= now)
            )
            or 0
        )

    def delete_deck(self, deck: FlashcardDeck) -> None:
        self._session.delete(deck)
        self._session.flush()
