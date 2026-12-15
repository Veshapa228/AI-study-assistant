"""Notes, quizzes and Leitner flashcards generated from user documents (Phase 8)."""

from __future__ import annotations

import json
import logging
import math
import re
import uuid
from datetime import UTC, datetime
from typing import Any  # noqa: TC003 — used at runtime in quiz JSON validation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.chat import ChatClient, ChatMessage
from app.ai.embeddings import EmbeddingClient
from app.ai.prompts import PromptExcerpt, limit_excerpts_by_chars
from app.ai.study_prompts import (
    ENGLISH,
    build_flashcards_prompt,
    build_notes_prompt,
    build_quiz_prompt,
    build_topic_quiz_prompt,
    build_translate_prompt,
    language_name,
    true_false_options,
    wrap_note_for_translation,
)
from app.application.notifications import NotificationService
from app.application.progress import ProgressService
from app.application.retrieval import RetrievalService
from app.application.usage_quotas import UsageQuotaService
from app.config.settings import Settings
from app.data.models.document import Document, DocumentChunk, Subject
from app.data.models.study import (
    Exam,
    Flashcard,
    FlashcardDeck,
    Note,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
)
from app.data.models.usage import LlmUsage
from app.data.repositories.documents import DocumentRepository
from app.data.repositories.study import FlashcardRepository, NoteRepository, QuizRepository
from app.data.repositories.subjects import SubjectRepository
from app.domain.enums import (
    DocumentStatus,
    FlashcardStatus,
    NotificationEventType,
    QuestionType,
    StudyEventType,
)
from app.domain.exceptions import NotFoundError, ServiceUnavailableError, ValidationError
from app.domain.quiz_grading import answers_match

logger = logging.getLogger(__name__)

# Answers the model may give for a true/false question, in either language.
_TRUE_FALSE_WORDS: dict[str, bool] = {
    "true": True,
    "false": False,
    "მართალია": True,
    "მართალი": True,
    "ჭეშმარიტი": True,
    "ჭეშმარიტია": True,
    "სწორია": True,
    "მცდარია": False,
    "მცდარი": False,
    "არასწორია": False,
    "ტყუილია": False,
    "ტყუილი": False,
}

OPTIONS_MAX = 6
OPTION_MAX_LENGTH = 500  # same cap as quiz_answers.given_answer


# Question counts offered for mock exams (exam prep).
MOCK_EXAM_SIZES = (10, 15, 20)


class StudyToolsService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        embeddings: EmbeddingClient,
        chat: ChatClient,
    ) -> None:
        self._session = session
        self._settings = settings
        self._chat = chat
        self._notes = NoteRepository(session)
        self._quizzes = QuizRepository(session)
        self._flashcards = FlashcardRepository(session)
        self._documents = DocumentRepository(session)
        self._subjects = SubjectRepository(session)
        self._retrieval = RetrievalService(session, settings, embeddings)
        self._progress = ProgressService(session)
        self._notifications = NotificationService(session)
        self._quotas = UsageQuotaService(session, settings)

    # --- Notes (FR-NOTE-1) -------------------------------------------------

    def list_notes(self, user_id: uuid.UUID, *, limit: int, offset: int) -> tuple[list[Note], int]:
        return self._notes.list_for_user(user_id, limit=limit, offset=offset)

    def get_note(
        self, user_id: uuid.UUID, note_id: uuid.UUID, *, record_open: bool = False
    ) -> Note:
        note = self._notes.get_for_user(user_id, note_id)
        if note is None:
            raise NotFoundError("Note not found.")
        if record_open:
            self._progress.record_event(
                user_id,
                StudyEventType.NOTE_OPENED,
                subject_id=note.subject_id,
                resource_type="note",
                resource_id=note.id,
                resource_title=note.title,
            )
        return note

    def delete_note(self, user_id: uuid.UUID, note_id: uuid.UUID) -> None:
        self._notes.delete(self.get_note(user_id, note_id))

    def translate_note(self, user_id: uuid.UUID, note_id: uuid.UUID, *, language: str) -> str:
        """The note's Markdown in ``language`` ("en" or "ka"), translated once and then reused.

        Notes never change after they are made, so a saved translation stays correct.
        """
        note = self.get_note(user_id, note_id)
        saved = (note.translations or {}).get(language)
        if saved:
            return saved
        self._quotas.ensure_chat_quota(user_id)
        try:
            text, chat_usage = self._chat.complete(
                [
                    ChatMessage(
                        role="system",
                        content=build_translate_prompt(language_hint=language_name(language)),
                    ),
                    ChatMessage(role="user", content=wrap_note_for_translation(note.content)),
                ],
                max_completion_tokens=self._settings.notes_max_completion_tokens,
            )
        except ServiceUnavailableError:
            raise
        except Exception as exc:
            logger.exception("Note translation failed")
            raise ServiceUnavailableError(
                "The study assistant is temporarily unavailable. Please try again later."
            ) from exc
        self._session.add(
            LlmUsage(
                user_id=user_id,
                operation="note_translation",
                provider=chat_usage.provider,
                model=chat_usage.model,
                input_tokens=chat_usage.input_tokens,
                output_tokens=chat_usage.output_tokens,
            )
        )
        translated = text.strip()
        if not translated or chat_usage.truncated:
            # A cut-off translation would silently drop the end of the note: do not keep it.
            raise ServiceUnavailableError(
                "The translation could not be finished. Please try again."
            )
        # A new dict so SQLAlchemy sees the JSONB value change.
        note.translations = {**(note.translations or {}), language: translated}
        return translated

    def generate_note(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        document_id: uuid.UUID | None,
        language_hint: str = "English",
    ) -> Note:
        self._quotas.ensure_chat_quota(user_id)
        self._quotas.ensure_embedding_quota(user_id)
        subject, document = self._resolve_scope(user_id, subject_id, document_id)
        excerpts = self._gather_note_excerpts(
            user_id, subject_id=subject.id, document_id=document.id if document else None
        )
        if not excerpts:
            # Without excerpts the model would write notes from its own knowledge, not from the
            # user's materials (quizzes and flashcards already refuse this case).
            raise ValidationError(
                "No ready document text was found to build notes.",
                details={"field": "subject_id", "reason": "no_document_text"},
            )
        text, usage = self._complete(
            build_notes_prompt(excerpts, language_hint=language_hint),
            operation="notes",
            user_id=user_id,
            subject_id=subject.id,
            subject_name=subject.name,
            max_completion_tokens=self._settings.notes_max_completion_tokens,
        )
        title = self._title_from_markdown(text) or f"Notes — {_source_name(subject, document)}"
        note = Note(
            user_id=user_id,
            subject_id=subject.id,
            document_id=document.id if document else None,
            title=title[:200],
            content=text.strip(),
        )
        self._notes.add(note)
        self._session.add(usage)
        self._progress.record_event(
            user_id,
            StudyEventType.NOTE_CREATED,
            subject_id=note.subject_id,
            resource_type="note",
            resource_id=note.id,
            resource_title=note.title,
        )
        self._notifications.create(
            user_id,
            NotificationEventType.NOTE_READY,
            resource_type="note",
            resource_id=note.id,
            resource_title=note.title,
            href=f"/notes.html?id={note.id}",
        )
        return note

    def create_note(
        self, user_id: uuid.UUID, *, subject_id: uuid.UUID, title: str, content: str
    ) -> Note:
        """Save a note written elsewhere (for example by an app connected through MCP)."""
        subject = self._subjects.get_for_user(user_id, subject_id)
        if subject is None:
            raise NotFoundError("Subject not found.")
        clean_title, clean_content = " ".join(title.split()), content.strip()
        if not clean_title or len(clean_title) > 200:
            raise ValidationError("Title must be 1-200 characters.", details={"field": "title"})
        if not clean_content or len(clean_content) > 100_000:
            raise ValidationError(
                "Content must be 1-100000 characters.", details={"field": "content"}
            )
        note = Note(
            user_id=user_id, subject_id=subject.id, title=clean_title, content=clean_content
        )
        self._notes.add(note)
        self._progress.record_event(
            user_id,
            StudyEventType.NOTE_CREATED,
            subject_id=note.subject_id,
            resource_type="note",
            resource_id=note.id,
            resource_title=note.title,
        )
        return note

    # --- Quizzes (FR-QUIZ-1 / FR-QUIZ-2) ------------------------------------

    def list_quizzes(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Quiz], int]:
        return self._quizzes.list_for_user(user_id, limit=limit, offset=offset)

    def get_quiz(
        self, user_id: uuid.UUID, quiz_id: uuid.UUID, *, record_open: bool = False
    ) -> Quiz:
        quiz = self._quizzes.get_for_user(user_id, quiz_id)
        if quiz is None:
            raise NotFoundError("Quiz not found.")
        if record_open:
            self._progress.record_event(
                user_id,
                StudyEventType.QUIZ_OPENED,
                subject_id=quiz.subject_id,
                resource_type="quiz",
                resource_id=quiz.id,
                resource_title=quiz.title,
            )
        return quiz

    def quiz_questions(self, quiz_id: uuid.UUID) -> list[QuizQuestion]:
        return self._quizzes.questions_for_quiz(quiz_id)

    def question_counts(self, quiz_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        return self._quizzes.question_counts(quiz_ids)

    def delete_quiz(self, user_id: uuid.UUID, quiz_id: uuid.UUID) -> None:
        self._quizzes.delete(self.get_quiz(user_id, quiz_id))

    def generate_quiz(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        document_id: uuid.UUID | None,
        question_count: int,
        language_hint: str = "English",
    ) -> tuple[Quiz, list[QuizQuestion]]:
        self._quotas.ensure_chat_quota(user_id)
        self._quotas.ensure_embedding_quota(user_id)
        minimum = self._settings.study_quiz_question_min
        maximum = self._settings.study_quiz_question_max
        if question_count < minimum or question_count > maximum:
            raise ValidationError(
                f"Question count must be between {minimum} and {maximum}.",
                details={"field": "question_count"},
            )
        subject, document = self._resolve_scope(user_id, subject_id, document_id)
        excerpts, chunk_ids = self._gather_excerpts(
            user_id, subject_id=subject.id, document_id=document.id if document else None
        )
        if not excerpts:
            raise ValidationError(
                "No ready document text was found to build a quiz.",
                details={"field": "subject_id", "reason": "no_document_text"},
            )
        raw, usage = self._complete(
            build_quiz_prompt(excerpts, question_count=question_count, language_hint=language_hint),
            operation="quiz",
            max_completion_tokens=self._settings.study_max_completion_tokens,
            user_id=user_id,
            subject_id=subject.id,
            subject_name=subject.name,
        )
        parsed = self._parse_json_array(raw)
        questions_data = self._validate_quiz_items(
            parsed, chunk_ids, question_count, language_hint=language_hint
        )
        quiz = Quiz(
            user_id=user_id,
            subject_id=subject.id,
            document_id=document.id if document else None,
            title=f"Quiz — {_source_name(subject, document)}"[:200],
        )
        self._quizzes.add(quiz)
        questions: list[QuizQuestion] = []
        for position, item in enumerate(questions_data):
            question = QuizQuestion(
                quiz_id=quiz.id,
                question_type=item["question_type"],
                question_text=item["question_text"],
                options=item["options"],
                correct_answer=item["correct_answer"],
                explanation=item["explanation"],
                topic=item.get("topic"),
                source_chunk_id=item.get("source_chunk_id"),
                position=position,
            )
            questions.append(question)
        self._quizzes.add_questions(questions)
        self._session.add(usage)
        self._progress.record_event(
            user_id,
            StudyEventType.QUIZ_CREATED,
            subject_id=quiz.subject_id,
            resource_type="quiz",
            resource_id=quiz.id,
            resource_title=quiz.title,
        )
        self._notifications.create(
            user_id,
            NotificationEventType.QUIZ_READY,
            resource_type="quiz",
            resource_id=quiz.id,
            resource_title=quiz.title,
            href=f"/quizzes.html?id={quiz.id}",
        )
        return quiz, questions

    def generate_mock_exam(
        self,
        user_id: uuid.UUID,
        exam: Exam,
        *,
        question_count: int,
        language_hint: str = "English",
    ) -> tuple[Quiz, list[QuizQuestion]]:
        """A timed, exam-level quiz for an exam: from the subject's materials, or its topics.

        The time limit is a minute and a half per question.
        """
        if question_count not in MOCK_EXAM_SIZES:
            raise ValidationError(
                "A mock exam has 10, 15 or 20 questions.", details={"field": "question_count"}
            )
        self._quotas.ensure_chat_quota(user_id)
        subject, _document = self._resolve_scope(user_id, exam.subject_id, None)
        excerpts: list[PromptExcerpt] = []
        chunk_ids: list[uuid.UUID] = []
        if self._documents.count_ready_for_subject(user_id, subject.id):
            self._quotas.ensure_embedding_quota(user_id)
            excerpts, chunk_ids = self._gather_excerpts(
                user_id, subject_id=subject.id, document_id=None
            )
        if excerpts:
            prompt = build_quiz_prompt(
                excerpts,
                question_count=question_count,
                language_hint=language_hint,
                exam_style=True,
            )
        else:
            topic = re.sub(r"<<<|>>>", "", exam.topics or "").strip()
            topic = topic or f"{exam.title} ({subject.name})"
            prompt = build_topic_quiz_prompt(
                topic, question_count=question_count, language_hint=language_hint, exam_style=True
            )
        raw, usage = self._complete(
            prompt,
            operation="exam",
            max_completion_tokens=self._settings.study_max_completion_tokens,
            user_id=user_id,
            subject_id=subject.id,
            subject_name=subject.name,
        )
        questions_data = self._validate_quiz_items(
            self._parse_json_array(raw), chunk_ids, question_count, language_hint=language_hint
        )
        quiz = Quiz(
            user_id=user_id,
            subject_id=subject.id,
            title=f"Mock exam — {exam.title}"[:200],
            exam_id=exam.id,
            time_limit_minutes=math.ceil(question_count * 1.5),
        )
        self._quizzes.add(quiz)
        questions = [
            QuizQuestion(
                quiz_id=quiz.id,
                question_type=item["question_type"],
                question_text=item["question_text"],
                options=item["options"],
                correct_answer=item["correct_answer"],
                explanation=item["explanation"],
                topic=item.get("topic"),
                source_chunk_id=item.get("source_chunk_id"),
                position=position,
            )
            for position, item in enumerate(questions_data)
        ]
        self._quizzes.add_questions(questions)
        self._session.add(usage)
        self._progress.record_event(
            user_id,
            StudyEventType.QUIZ_CREATED,
            subject_id=quiz.subject_id,
            resource_type="quiz",
            resource_id=quiz.id,
            resource_title=quiz.title,
        )
        return quiz, questions

    def generate_competition_questions(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID | None,
        document_id: uuid.UUID | None,
        topic: str | None,
        question_count: int,
        language_hint: str,
    ) -> list[dict[str, Any]]:
        """Validated questions for a live competition: from the user's documents or a topic.

        Nothing is saved to the user's quizzes; only the AI usage is recorded.
        """
        self._quotas.ensure_chat_quota(user_id)
        if subject_id is not None:
            self._quotas.ensure_embedding_quota(user_id)
            subject, document = self._resolve_scope(user_id, subject_id, document_id)
            excerpts, chunk_ids = self._gather_excerpts(
                user_id, subject_id=subject.id, document_id=document.id if document else None
            )
            if not excerpts:
                raise ValidationError(
                    "No ready document text was found to build a quiz.",
                    details={"field": "subject_id", "reason": "no_document_text"},
                )
            prompt = build_quiz_prompt(
                excerpts, question_count=question_count, language_hint=language_hint
            )
        else:
            clean_topic = re.sub(r"<<<|>>>", "", topic or "").strip()
            if not clean_topic:
                raise ValidationError("Describe a topic for the quiz.", details={"field": "topic"})
            chunk_ids = []
            prompt = build_topic_quiz_prompt(
                clean_topic, question_count=question_count, language_hint=language_hint
            )
        raw, usage = self._complete(
            prompt,
            operation="competition",
            user_id=user_id,
            max_completion_tokens=self._settings.study_max_completion_tokens,
        )
        items = self._validate_quiz_items(
            self._parse_json_array(raw), chunk_ids, question_count, language_hint=language_hint
        )
        self._session.add(usage)
        return items

    def start_attempt(self, user_id: uuid.UUID, quiz_id: uuid.UUID) -> QuizAttempt:
        self.get_quiz(user_id, quiz_id)
        attempt = QuizAttempt(
            quiz_id=quiz_id,
            user_id=user_id,
            started_at=datetime.now(UTC),
        )
        return self._quizzes.add_attempt(attempt)

    def submit_attempt(
        self,
        user_id: uuid.UUID,
        attempt_id: uuid.UUID,
        *,
        answers: list[dict[str, str]],
    ) -> tuple[QuizAttempt, list[QuizAnswer], list[QuizQuestion]]:
        # Row lock: a double-clicked submit waits here and then sees the attempt as completed,
        # instead of both requests inserting answers and one failing on the unique constraint.
        attempt = self._quizzes.get_attempt_for_user(user_id, attempt_id, for_update=True)
        if attempt is None:
            raise NotFoundError("Quiz attempt not found.")
        if attempt.completed_at is not None:
            raise ValidationError(
                "This attempt is already completed.", details={"reason": "attempt_completed"}
            )
        quiz = self.get_quiz(user_id, attempt.quiz_id)
        questions = self._quizzes.questions_for_quiz(quiz.id)
        by_id = {question.id: question for question in questions}
        if len(answers) != len(questions):
            raise ValidationError("Submit exactly one answer per question.")
        rows: list[QuizAnswer] = []
        score = 0
        seen: set[uuid.UUID] = set()
        for item in answers:
            try:
                question_id = uuid.UUID(str(item["question_id"]))
            except (KeyError, ValueError) as exc:
                raise ValidationError("Invalid question_id in answers.") from exc
            if question_id in seen:
                raise ValidationError("Duplicate answers are not allowed.")
            seen.add(question_id)
            question = by_id.get(question_id)
            if question is None:
                raise ValidationError("Answer refers to an unknown question.")
            given = str(item.get("given_answer", "")).strip()
            if not given and quiz.time_limit_minutes is None:
                raise ValidationError("Answers must not be empty.")
            # In a timed mock exam, a question left open when time ran out counts as wrong.
            is_correct = bool(given) and answers_match(given, question.correct_answer)
            if is_correct:
                score += 1
            rows.append(
                QuizAnswer(
                    attempt_id=attempt.id,
                    question_id=question.id,
                    given_answer=given[:500],
                    is_correct=is_correct,
                )
            )
        self._quizzes.add_answers(rows)
        attempt.completed_at = datetime.now(UTC)
        attempt.score = score
        attempt.max_score = len(questions)
        self._progress.record_event(
            user_id,
            StudyEventType.QUIZ_COMPLETED,
            subject_id=quiz.subject_id,
            resource_type="quiz",
            resource_id=quiz.id,
            resource_title=quiz.title,
        )
        return attempt, rows, questions

    # --- Flashcards (FR-FLASH-1 / FR-FLASH-2) -------------------------------

    def list_decks(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[FlashcardDeck], int]:
        return self._flashcards.list_decks_for_user(user_id, limit=limit, offset=offset)

    def get_deck(
        self, user_id: uuid.UUID, deck_id: uuid.UUID, *, record_open: bool = False
    ) -> FlashcardDeck:
        deck = self._flashcards.get_deck_for_user(user_id, deck_id)
        if deck is None:
            raise NotFoundError("Flashcard deck not found.")
        if record_open:
            self._progress.record_event(
                user_id,
                StudyEventType.DECK_OPENED,
                subject_id=deck.subject_id,
                resource_type="deck",
                resource_id=deck.id,
                resource_title=deck.title,
            )
        return deck

    def delete_deck(self, user_id: uuid.UUID, deck_id: uuid.UUID) -> None:
        self._flashcards.delete_deck(self.get_deck(user_id, deck_id))

    def deck_cards(self, deck_id: uuid.UUID) -> list[Flashcard]:
        return self._flashcards.cards_for_deck(deck_id)

    def deck_card_counts(self, deck_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
        """``(cards, not-yet-learned cards)`` per deck, in one query."""
        return self._flashcards.card_counts(deck_ids)

    def create_deck(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        title: str,
        cards: list[tuple[str, str]],
    ) -> tuple[FlashcardDeck, list[Flashcard]]:
        """Save a deck written elsewhere (for example by an app connected through MCP)."""
        subject = self._subjects.get_for_user(user_id, subject_id)
        if subject is None:
            raise NotFoundError("Subject not found.")
        clean_title = " ".join(title.split())
        if not clean_title or len(clean_title) > 200:
            raise ValidationError("Title must be 1-200 characters.", details={"field": "title"})
        pairs = [(front.strip(), back.strip()) for front, back in cards]
        pairs = [(front, back) for front, back in pairs if front and back]
        if not pairs or len(pairs) > 200:
            raise ValidationError("A deck needs 1-200 cards.", details={"field": "cards"})
        deck = FlashcardDeck(user_id=user_id, subject_id=subject.id, title=clean_title)
        self._flashcards.add_deck(deck)
        now = datetime.now(UTC)
        new_cards = [
            Flashcard(
                deck_id=deck.id,
                front=front[:2000],
                back=back[:4000],
                status=FlashcardStatus.LEARNING.value,
                leitner_box=1,
                due_at=now,
                review_count=0,
            )
            for front, back in pairs
        ]
        self._flashcards.add_cards(new_cards)
        self._progress.record_event(
            user_id,
            StudyEventType.DECK_CREATED,
            subject_id=deck.subject_id,
            resource_type="deck",
            resource_id=deck.id,
            resource_title=deck.title,
        )
        return deck, new_cards

    def generate_deck(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        document_id: uuid.UUID | None,
        card_count: int | None = None,
        language_hint: str = "English",
    ) -> tuple[FlashcardDeck, list[Flashcard]]:
        self._quotas.ensure_chat_quota(user_id)
        self._quotas.ensure_embedding_quota(user_id)
        count = card_count or self._settings.study_flashcard_count_default
        if count < 4 or count > 40:
            raise ValidationError(
                "Card count must be between 4 and 40.",
                details={"field": "card_count"},
            )
        subject, document = self._resolve_scope(user_id, subject_id, document_id)
        excerpts, _chunk_ids = self._gather_excerpts(
            user_id, subject_id=subject.id, document_id=document.id if document else None
        )
        if not excerpts:
            raise ValidationError(
                "No ready document text was found to build flashcards.",
                details={"field": "subject_id", "reason": "no_document_text"},
            )
        raw, usage = self._complete(
            build_flashcards_prompt(excerpts, card_count=count, language_hint=language_hint),
            operation="flashcards",
            max_completion_tokens=self._settings.study_max_completion_tokens,
            user_id=user_id,
            subject_id=subject.id,
            subject_name=subject.name,
        )
        items = self._parse_json_array(raw)
        if len(items) < 1:
            raise ValidationError(
                "The model returned no flashcards.", details={"reason": "generation_failed"}
            )
        deck = FlashcardDeck(
            user_id=user_id,
            subject_id=subject.id,
            document_id=document.id if document else None,
            title=f"Deck — {_source_name(subject, document)}"[:200],
        )
        self._flashcards.add_deck(deck)
        now = datetime.now(UTC)
        cards: list[Flashcard] = []
        for item in items[:count]:
            if not isinstance(item, dict):
                continue
            front = str(item.get("front", "")).strip()
            back = str(item.get("back", "")).strip()
            if not front or not back:
                continue
            topic = item.get("topic")
            cards.append(
                Flashcard(
                    deck_id=deck.id,
                    front=front[:2000],
                    back=back[:4000],
                    topic=str(topic)[:200] if topic else None,
                    status=FlashcardStatus.LEARNING.value,
                    leitner_box=1,
                    due_at=now,
                    review_count=0,
                )
            )
        if not cards:
            raise ValidationError(
                "The model returned no usable flashcards.", details={"reason": "generation_failed"}
            )
        self._flashcards.add_cards(cards)
        self._session.add(usage)
        self._progress.record_event(
            user_id,
            StudyEventType.DECK_CREATED,
            subject_id=deck.subject_id,
            resource_type="deck",
            resource_id=deck.id,
            resource_title=deck.title,
        )
        self._notifications.create(
            user_id,
            NotificationEventType.DECK_READY,
            resource_type="deck",
            resource_id=deck.id,
            resource_title=deck.title,
            href=f"/flashcards.html?id={deck.id}",
        )
        return deck, cards

    def review_session(
        self, user_id: uuid.UUID, deck_id: uuid.UUID, *, only_unlearned: bool = False
    ) -> list[Flashcard]:
        """All cards of the deck, or only those not yet marked known (FR-FLASH-2)."""
        self.get_deck(user_id, deck_id, record_open=True)
        return self._flashcards.review_cards_for_deck(
            deck_id, only_unlearned=only_unlearned, limit=200
        )

    def review_card(self, user_id: uuid.UUID, card_id: uuid.UUID, *, known: bool) -> Flashcard:
        # Row lock so two quick answers for the same card cannot overwrite each other's box.
        card = self._flashcards.get_card_for_user(user_id, card_id, for_update=True)
        if card is None:
            raise NotFoundError("Flashcard not found.")
        now = datetime.now(UTC)
        # FR-FLASH-1: the card's status follows the button the learner pressed.
        card.status = (FlashcardStatus.KNOWN if known else FlashcardStatus.LEARNING).value
        card.review_count += 1
        card.last_reviewed_at = now
        deck = self._flashcards.get_deck_for_user(user_id, card.deck_id)
        if deck is not None:
            self._progress.record_event(
                user_id,
                StudyEventType.FLASHCARD_REVIEWED,
                subject_id=deck.subject_id,
                resource_type="deck",
                resource_id=deck.id,
                resource_title=deck.title,
            )
        return card

    # --- Shared helpers ----------------------------------------------------

    def _resolve_scope(
        self,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
        document_id: uuid.UUID | None,
    ) -> tuple[Subject, Document | None]:
        subject = self._subjects.get_for_user(user_id, subject_id)
        if subject is None:
            raise NotFoundError("Subject not found.")
        document: Document | None = None
        if document_id is not None:
            document = self._documents.get_for_user(user_id, document_id)
            if document is None:
                raise NotFoundError("Document not found.")
            if document.subject_id != subject_id:
                raise ValidationError("Document does not belong to the given subject.")
            if document.status != DocumentStatus.READY.value:
                raise ValidationError(
                    "Document must be ready before generating study tools.",
                    details={"field": "document_id", "reason": "document_not_ready"},
                )
        return subject, document

    def _gather_excerpts(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        document_id: uuid.UUID | None,
    ) -> tuple[list[PromptExcerpt], list[uuid.UUID]]:
        query = "Summarise the key study concepts, definitions and facts."
        hits = self._retrieval.search(
            user_id,
            query,
            limit=self._settings.retrieval_default_limit,
            document_id=document_id,
            subject_id=subject_id if document_id is None else None,
        )
        max_distance = self._settings.retrieval_max_cosine_distance
        raw: list[PromptExcerpt] = []
        raw_ids: list[uuid.UUID] = []
        for rank, hit in enumerate(
            [item for item in hits if item.distance <= max_distance], start=1
        ):
            document = self._session.get(Document, hit.chunk.document_id)
            label = document.original_filename if document else "Document"
            if hit.chunk.page_start is not None:
                label = f"{label} · p.{hit.chunk.page_start}"
            raw.append(PromptExcerpt(index=rank, label=label, content=hit.chunk.content))
            raw_ids.append(hit.chunk.id)
        excerpts = limit_excerpts_by_chars(raw, self._settings.retrieval_max_excerpt_chars)
        # Keep chunk ids aligned with the (possibly truncated) excerpt list by label order.
        label_to_id = {item.label: chunk_id for item, chunk_id in zip(raw, raw_ids, strict=True)}
        chunk_ids = [label_to_id[item.label] for item in excerpts if item.label in label_to_id]
        return excerpts, chunk_ids

    def _gather_note_excerpts(
        self,
        user_id: uuid.UUID,
        *,
        subject_id: uuid.UUID,
        document_id: uuid.UUID | None,
    ) -> list[PromptExcerpt]:
        """Much more of the material than chat gets, so notes can cover it in depth.

        Notes for one document read it in order from the start; notes for a whole subject
        use the passages most related to its key concepts.
        """
        budget = self._settings.notes_max_excerpt_chars
        if document_id is None:
            hits = self._retrieval.search(
                user_id,
                "Key concepts, definitions, formulas, theorems, methods and examples.",
                limit=min(50, max(self._settings.retrieval_default_limit, budget // 1200)),
                subject_id=subject_id,
            )
            max_distance = self._settings.retrieval_max_cosine_distance
            raw = []
            for rank, hit in enumerate(
                [item for item in hits if item.distance <= max_distance], start=1
            ):
                document = self._session.get(Document, hit.chunk.document_id)
                label = document.original_filename if document else "Document"
                if hit.chunk.page_start is not None:
                    label = f"{label} · p.{hit.chunk.page_start}"
                raw.append(PromptExcerpt(index=rank, label=label, content=hit.chunk.content))
            return limit_excerpts_by_chars(raw, budget)

        document = self._session.get(Document, document_id)
        name = document.original_filename if document else "Document"
        chunks = self._session.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id, DocumentChunk.user_id == user_id)
            .order_by(DocumentChunk.chunk_index)
        )
        ordered = [
            PromptExcerpt(
                index=number,
                label=f"{name} · p.{chunk.page_start}" if chunk.page_start is not None else name,
                content=chunk.content,
            )
            for number, chunk in enumerate(chunks, start=1)
        ]
        return limit_excerpts_by_chars(ordered, budget)

    def _complete(
        self,
        system_prompt: str,
        *,
        operation: str,
        user_id: uuid.UUID,
        subject_id: uuid.UUID | None = None,
        subject_name: str | None = None,
        max_completion_tokens: int | None = None,
    ) -> tuple[str, LlmUsage]:
        try:
            text, chat_usage = self._chat.complete(
                [
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content="Generate now."),
                ],
                max_completion_tokens=max_completion_tokens,
            )
        except Exception as exc:
            fail_type = {
                "notes": NotificationEventType.NOTE_FAILED,
                "quiz": NotificationEventType.QUIZ_FAILED,
                "flashcards": NotificationEventType.DECK_FAILED,
            }.get(operation)
            if fail_type is not None:
                try:
                    self._notifications.create_committed(
                        user_id,
                        fail_type,
                        resource_type="subject" if subject_id else None,
                        resource_id=subject_id,
                        resource_title=subject_name,
                        href=(f"/subject.html?id={subject_id}" if subject_id else "/subjects.html"),
                    )
                except Exception:
                    logger.exception("Failed to record study-tool failure notification")
            if isinstance(exc, ServiceUnavailableError):
                raise
            logger.exception("Study tool generation failed (%s)", operation)
            raise ServiceUnavailableError(
                "The study assistant is temporarily unavailable. Please try again later."
            ) from exc
        if chat_usage.truncated:
            logger.warning(
                "Study tool answer was cut off at the token limit (%s, %d tokens)",
                operation,
                chat_usage.output_tokens,
            )
        usage = LlmUsage(
            user_id=user_id,
            operation=operation,
            provider=chat_usage.provider,
            model=chat_usage.model,
            input_tokens=chat_usage.input_tokens,
            output_tokens=chat_usage.output_tokens,
        )
        return text, usage

    def _parse_json_array(self, raw: str) -> list[Any]:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            salvaged = self._complete_items(cleaned)
            if salvaged:
                return salvaged
            raise ValidationError(
                "Generated study content was not valid JSON.",
                details={"reason": "generation_failed"},
            ) from exc
        if not isinstance(data, list):
            raise ValidationError(
                "Generated study content must be a JSON array.",
                details={"reason": "generation_failed"},
            )
        return data

    @staticmethod
    def _complete_items(text: str) -> list[Any]:
        """Read the whole items at the start of a JSON array that was cut off part-way."""
        start = text.find("[")
        if start < 0:
            return []
        decoder = json.JSONDecoder()
        items: list[Any] = []
        pos = start + 1
        while True:
            while pos < len(text) and text[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(text) or text[pos] == "]":
                return items
            try:
                item, pos = decoder.raw_decode(text, pos)
            except json.JSONDecodeError:
                return items
            items.append(item)

    def _validate_quiz_items(
        self,
        items: list[Any],
        chunk_ids: list[uuid.UUID],
        expected: int,
        *,
        language_hint: str = ENGLISH,
    ) -> list[dict[str, Any]]:
        true_label, false_label = true_false_options(language_hint)
        validated: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            qtype = str(item.get("question_type", "")).strip()
            if qtype not in {QuestionType.MCQ.value, QuestionType.TRUE_FALSE.value}:
                continue
            question_text = str(item.get("question_text", "")).strip()
            correct = str(item.get("correct_answer", "")).strip()
            options = item.get("options")
            if not question_text or not correct or not isinstance(options, list):
                continue
            # Trim, de-duplicate and cap the options *before* checking the answer, so the correct
            # answer can never be cut off (or truncated differently from its option).
            option_texts = list(
                dict.fromkeys(
                    str(option).strip()[:OPTION_MAX_LENGTH]
                    for option in options
                    if str(option).strip()
                )
            )[:OPTIONS_MAX]
            correct = correct[:OPTION_MAX_LENGTH]
            if qtype == QuestionType.MCQ.value and len(option_texts) < 2:
                continue
            if qtype == QuestionType.TRUE_FALSE.value:
                option_texts = [true_label, false_label]
                truth = _TRUE_FALSE_WORDS.get(correct.casefold())
                if truth is not None:
                    correct = true_label if truth else false_label
            if correct not in option_texts:
                continue
            source_index = item.get("source_index", 1)
            try:
                source_index_int = int(source_index)
            except (TypeError, ValueError):
                source_index_int = 1
            chunk_id = None
            if 1 <= source_index_int <= len(chunk_ids):
                chunk_id = chunk_ids[source_index_int - 1]
            validated.append(
                {
                    "question_type": qtype,
                    "question_text": question_text[:2000],
                    "options": option_texts,
                    "correct_answer": correct,
                    "explanation": str(item.get("explanation", ""))[:2000],
                    "topic": str(item.get("topic", "")).strip()[:200] or None,
                    "source_chunk_id": chunk_id,
                }
            )
            if len(validated) >= expected:
                break
        if len(validated) < min(expected, 1):
            raise ValidationError(
                "Generated quiz did not contain enough valid questions.",
                details={"reason": "generation_failed"},
            )
        return validated

    def _title_from_markdown(self, text: str) -> str | None:
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                return stripped[2:].strip()[:200] or None
        return None


def _source_name(subject: Subject, document: Document | None) -> str:
    """What a generated item was made from: the file's name (without its extension) when one
    file was chosen, otherwise the subject's name."""
    if document is None:
        return subject.name
    name = document.original_filename
    stem, dot, _extension = name.rpartition(".")
    return stem if dot and stem else name
