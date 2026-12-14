"""Exam prep: exams, timed mock exams and today's plan."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.ai.study_prompts import language_name
from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.exams import ExamOverview, ExamService, ExamSummary, check_today
from app.application.study_tools import StudyToolsService
from app.schemas.exams import (
    ExamCreate,
    ExamDetailOut,
    ExamListOut,
    ExamOut,
    ExamUpdate,
    MockExamCreate,
    MockExamOut,
    PlanItemOut,
    ScorePointOut,
    WeakTopicOut,
)

router = APIRouter(prefix="/exams", tags=["exams"])

# The browser sends the student's own date, so "days left" changes at their midnight.
TodayQuery = Annotated[date | None, Query()]


def _exam_out(summary: ExamSummary) -> ExamOut:
    exam = summary.exam
    return ExamOut(
        id=exam.id,
        subject_id=exam.subject_id,
        subject_name=summary.subject_name,
        title=exam.title,
        exam_date=exam.exam_date,
        topics=exam.topics,
        days_left=summary.days_left,
        mock_count=summary.mock_count,
        last_score_percent=summary.last_percent,
    )


def _detail_out(overview: ExamOverview) -> ExamDetailOut:
    return ExamDetailOut(
        **_exam_out(overview.summary).model_dump(),
        has_documents=overview.has_documents,
        mocks=[
            MockExamOut(
                quiz_id=mock.quiz.id,
                title=mock.quiz.title,
                question_count=mock.question_count,
                time_limit_minutes=mock.quiz.time_limit_minutes,
                created_at=mock.quiz.created_at,
                best_score_percent=mock.best_percent,
                attempts=mock.attempts,
            )
            for mock in overview.mocks
        ],
        history=[
            ScorePointOut(
                completed_at=point.completed_at,
                score=point.score,
                max_score=point.max_score,
                percent=round(point.score * 100 / point.max_score),
            )
            for point in overview.history
        ],
        weak_topics=[
            WeakTopicOut(topic=str(item["topic"]), wrong_count=int(str(item["wrong_count"])))
            for item in overview.weak_topics
        ],
        plan=[
            PlanItemOut(kind=item.kind, topic=item.topic, count=item.count)
            for item in overview.plan
        ],
    )


@router.get("")
def list_exams(
    auth: CurrentAuthDep, session: DbSessionDep, today: TodayQuery = None
) -> ExamListOut:
    summaries = ExamService(session).list_exams(auth.user.id, today=check_today(today))
    return ExamListOut(items=[_exam_out(summary) for summary in summaries])


@router.post("", status_code=201)
def create_exam(
    body: ExamCreate, auth: CurrentAuthDep, session: DbSessionDep, today: TodayQuery = None
) -> ExamOut:
    service = ExamService(session)
    day = check_today(today)
    exam = service.create_exam(
        auth.user.id,
        subject_id=body.subject_id,
        title=body.title,
        exam_date=body.exam_date,
        topics=body.topics,
        today=day,
    )
    session.commit()
    return _exam_out(service.summary(exam, today=day))


@router.get("/{exam_id}")
def get_exam(
    exam_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep, today: TodayQuery = None
) -> ExamDetailOut:
    return _detail_out(
        ExamService(session).overview(auth.user.id, exam_id, today=check_today(today))
    )


@router.patch("/{exam_id}")
def update_exam(
    exam_id: uuid.UUID,
    body: ExamUpdate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    today: TodayQuery = None,
) -> ExamOut:
    service = ExamService(session)
    day = check_today(today)
    exam = service.update_exam(
        auth.user.id,
        exam_id,
        title=body.title,
        exam_date=body.exam_date,
        topics=body.topics,
        today=day,
    )
    session.commit()
    return _exam_out(service.summary(exam, today=day))


@router.delete("/{exam_id}", status_code=204)
def delete_exam(exam_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    ExamService(session).delete_exam(auth.user.id, exam_id)
    session.commit()


@router.post("/{exam_id}/mocks", status_code=201)
def create_mock_exam(
    exam_id: uuid.UUID,
    body: MockExamCreate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> MockExamOut:
    """Generate a new timed mock exam for the exam (an AI call)."""
    exam = ExamService(session).get_exam(auth.user.id, exam_id)
    tools = StudyToolsService(
        session, settings, request.app.state.embeddings, request.app.state.chat
    )
    quiz, questions = tools.generate_mock_exam(
        auth.user.id,
        exam,
        question_count=body.question_count,
        language_hint=language_name(body.language or auth.user.ui_language),
    )
    session.commit()
    return MockExamOut(
        quiz_id=quiz.id,
        title=quiz.title,
        question_count=len(questions),
        time_limit_minutes=quiz.time_limit_minutes,
        created_at=quiz.created_at,
        best_score_percent=None,
        attempts=0,
    )
