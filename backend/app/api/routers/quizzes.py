"""Quiz generation and attempts (FR-QUIZ-1, FR-QUIZ-2)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy.orm import Session

from app.ai.study_prompts import language_name
from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.study_tools import StudyToolsService
from app.data.models.study import Quiz, QuizQuestion
from app.schemas.study import (
    AttemptAnswerOut,
    AttemptOut,
    AttemptResultOut,
    AttemptSubmit,
    QuizCreate,
    QuizDetailOut,
    QuizListOut,
    QuizOut,
    QuizQuestionOut,
    QuizQuestionReviewOut,
)

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


def _service(request: Request, session: Session, settings: SettingsDep) -> StudyToolsService:
    return StudyToolsService(
        session, settings, request.app.state.embeddings, request.app.state.chat
    )


def _quiz_out(quiz: Quiz, question_count: int) -> QuizOut:
    return QuizOut(
        id=quiz.id,
        subject_id=quiz.subject_id,
        document_id=quiz.document_id,
        title=quiz.title,
        question_count=question_count,
        created_at=quiz.created_at,
        updated_at=quiz.updated_at,
        exam_id=quiz.exam_id,
        time_limit_minutes=quiz.time_limit_minutes,
    )


def _question_out(question: QuizQuestion, *, reveal: bool = False) -> QuizQuestionOut:
    if reveal:
        return QuizQuestionReviewOut(
            id=question.id,
            question_type=question.question_type,
            question_text=question.question_text,
            options=question.options if isinstance(question.options, list) else None,
            topic=question.topic,
            position=question.position,
            correct_answer=question.correct_answer,
            explanation=question.explanation,
            source_chunk_id=question.source_chunk_id,
        )
    return QuizQuestionOut(
        id=question.id,
        question_type=question.question_type,
        question_text=question.question_text,
        options=question.options if isinstance(question.options, list) else None,
        topic=question.topic,
        position=question.position,
    )


@router.get("")
def list_quizzes(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QuizListOut:
    service = _service(request, session, settings)
    items, total = service.list_quizzes(auth.user.id, limit=limit, offset=offset)
    counts = service.question_counts([item.id for item in items])
    return QuizListOut(
        items=[_quiz_out(item, counts.get(item.id, 0)) for item in items],
        total=total,
    )


@router.post("", status_code=201)
def create_quiz(
    body: QuizCreate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> QuizDetailOut:
    language = language_name(body.language or auth.user.ui_language)
    quiz, questions = _service(request, session, settings).generate_quiz(
        auth.user.id,
        subject_id=body.subject_id,
        document_id=body.document_id,
        question_count=body.question_count,
        language_hint=language,
    )
    session.commit()
    return QuizDetailOut(
        **_quiz_out(quiz, len(questions)).model_dump(),
        questions=[_question_out(question) for question in questions],
    )


@router.get("/{quiz_id}")
def get_quiz(
    quiz_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> QuizDetailOut:
    service = _service(request, session, settings)
    quiz = service.get_quiz(auth.user.id, quiz_id, record_open=True)
    questions = service.quiz_questions(quiz.id)
    session.commit()
    return QuizDetailOut(
        **_quiz_out(quiz, len(questions)).model_dump(),
        questions=[_question_out(question) for question in questions],
    )


@router.delete("/{quiz_id}", status_code=204)
def delete_quiz(
    quiz_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> None:
    _service(request, session, settings).delete_quiz(auth.user.id, quiz_id)
    session.commit()


@router.post("/{quiz_id}/attempts", status_code=201)
def start_attempt(
    quiz_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> AttemptOut:
    attempt = _service(request, session, settings).start_attempt(auth.user.id, quiz_id)
    session.commit()
    return AttemptOut(
        id=attempt.id,
        quiz_id=attempt.quiz_id,
        started_at=attempt.started_at,
        completed_at=attempt.completed_at,
        score=attempt.score,
        max_score=attempt.max_score,
    )


@router.post("/{quiz_id}/attempts/{attempt_id}/submit")
def submit_attempt(
    quiz_id: uuid.UUID,
    attempt_id: uuid.UUID,
    body: AttemptSubmit,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> AttemptResultOut:
    service = _service(request, session, settings)
    # Ensure attempt belongs to this quiz via ownership checks inside the service.
    service.get_quiz(auth.user.id, quiz_id)
    attempt, answers, questions = service.submit_attempt(
        auth.user.id,
        attempt_id,
        answers=[
            {"question_id": str(item.question_id), "given_answer": item.given_answer}
            for item in body.answers
        ],
    )
    if attempt.quiz_id != quiz_id:
        from app.domain.exceptions import NotFoundError

        raise NotFoundError("Quiz attempt not found.")
    session.commit()
    by_question = {question.id: question for question in questions}
    return AttemptResultOut(
        attempt=AttemptOut(
            id=attempt.id,
            quiz_id=attempt.quiz_id,
            started_at=attempt.started_at,
            completed_at=attempt.completed_at,
            score=attempt.score,
            max_score=attempt.max_score,
        ),
        answers=[
            AttemptAnswerOut(
                question_id=answer.question_id,
                given_answer=answer.given_answer,
                is_correct=answer.is_correct,
                correct_answer=by_question[answer.question_id].correct_answer,
                explanation=by_question[answer.question_id].explanation,
            )
            for answer in answers
        ],
    )
