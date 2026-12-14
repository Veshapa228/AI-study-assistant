"""Live quiz competitions between friends (social, stage 3)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, status

from app.ai.study_prompts import language_name
from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.api.routers.messages import public_user
from app.application.competitions import (
    CompetitionService,
    CompetitionSummary,
    CompetitionView,
)
from app.application.study_tools import StudyToolsService
from app.domain.enums import CompetitionSource
from app.schemas.competition import (
    CompetitionAnsweredOut,
    CompetitionAnswerIn,
    CompetitionCreatedOut,
    CompetitionCreateIn,
    CompetitionInvitedOut,
    CompetitionInviteIn,
    CompetitionListOut,
    CompetitionPlayerOut,
    CompetitionQuestionOut,
    CompetitionQuestionReviewOut,
    CompetitionStateOut,
    CompetitionSummaryOut,
)

router = APIRouter(prefix="/competitions", tags=["competitions"])


def _summary(summary: CompetitionSummary, user_id: uuid.UUID) -> CompetitionSummaryOut:
    competition = summary.competition
    return CompetitionSummaryOut(
        id=competition.id,
        title=competition.title,
        status=competition.status,
        join_code=competition.join_code,
        host=public_user(summary.host),
        is_host=competition.host_id == user_id,
        my_status=summary.my_status,
        player_count=summary.player_count,
        question_count=summary.question_count,
        created_at=competition.created_at,
    )


def _state(view: CompetitionView) -> CompetitionStateOut:
    competition = view.competition
    question = view.question
    return CompetitionStateOut(
        id=competition.id,
        title=competition.title,
        status=competition.status,
        phase=view.phase.name,
        phase_remaining_ms=max(0, int(view.phase.remaining.total_seconds() * 1000)),
        join_code=competition.join_code,
        host=public_user(view.host),
        is_host=view.is_host,
        my_status=view.me.status if view.me else None,
        question_seconds=competition.question_seconds,
        question_count=view.question_count,
        current_index=competition.current_index,
        players=[
            CompetitionPlayerOut(
                user=public_user(p.user),
                status=p.player.status,
                score=p.player.score,
                correct_count=p.player.correct_count,
                answered=p.answered,
                last_points=p.last_points,
                last_correct=p.last_correct,
            )
            for p in view.players
        ],
        answered_count=view.answered_count,
        question=(
            CompetitionQuestionOut(
                position=question.position,
                question_text=question.question_text,
                options=[str(option) for option in question.options],
            )
            if question
            else None
        ),
        my_answer=view.my_answer.answer if view.my_answer else None,
        my_points=view.my_answer.points if (view.my_answer and view.reveal) else None,
        correct_answer=question.correct_answer if (question and view.reveal) else None,
        explanation=question.explanation if (question and view.reveal) else None,
        questions=[
            CompetitionQuestionReviewOut(
                position=q.position,
                question_text=q.question_text,
                options=[str(option) for option in q.options],
                correct_answer=q.correct_answer,
                explanation=q.explanation,
            )
            for q in view.questions
        ],
        rematch_id=view.rematch_id,
        champion_ids=view.champion_ids,
    )


@router.get("", response_model=CompetitionListOut)
def list_competitions(auth: CurrentAuthDep, session: DbSessionDep) -> CompetitionListOut:
    items = CompetitionService(session).list_for_user(auth.user)
    session.commit()
    return CompetitionListOut(items=[_summary(item, auth.user.id) for item in items])


@router.post("", response_model=CompetitionCreatedOut, status_code=status.HTTP_201_CREATED)
def create_competition(
    body: CompetitionCreateIn,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> CompetitionCreatedOut:
    tools = StudyToolsService(
        session, settings, request.app.state.embeddings, request.app.state.chat
    )
    competition = CompetitionService(session).create(
        auth.user,
        source=CompetitionSource(body.source),
        question_count=body.question_count,
        question_seconds=body.question_seconds,
        study_tools=tools,
        subject_id=body.subject_id,
        document_id=body.document_id,
        topic=body.topic,
        quiz_id=body.quiz_id,
        language_hint=language_name(body.language or auth.user.ui_language),
    )
    session.commit()
    return CompetitionCreatedOut(id=competition.id)


@router.get("/code/{code}", response_model=CompetitionSummaryOut)
def find_by_code(code: str, auth: CurrentAuthDep, session: DbSessionDep) -> CompetitionSummaryOut:
    summary = CompetitionService(session).find_by_code(auth.user, code[:20])
    return _summary(summary, auth.user.id)


@router.get("/{competition_id}", response_model=CompetitionStateOut)
def get_state(
    competition_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep
) -> CompetitionStateOut:
    view = CompetitionService(session).view(auth.user, competition_id)
    out = _state(view)
    session.commit()
    return out


@router.post("/{competition_id}/invites", response_model=CompetitionInvitedOut)
def invite(
    competition_id: uuid.UUID,
    body: CompetitionInviteIn,
    auth: CurrentAuthDep,
    session: DbSessionDep,
) -> CompetitionInvitedOut:
    count = CompetitionService(session).invite(auth.user, competition_id, body.user_ids)
    session.commit()
    return CompetitionInvitedOut(invited=count)


@router.post("/{competition_id}/join", status_code=status.HTTP_204_NO_CONTENT)
def join(competition_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    CompetitionService(session).join(auth.user, competition_id)
    session.commit()


@router.post("/{competition_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave(competition_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    CompetitionService(session).leave(auth.user, competition_id)
    session.commit()


@router.post("/{competition_id}/start", status_code=status.HTTP_204_NO_CONTENT)
def start(competition_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    CompetitionService(session).start(auth.user, competition_id)
    session.commit()


@router.post("/{competition_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel(competition_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    CompetitionService(session).cancel(auth.user, competition_id)
    session.commit()


@router.delete("/{competition_id}/questions/{position}", status_code=status.HTTP_204_NO_CONTENT)
def remove_question(
    competition_id: uuid.UUID, position: int, auth: CurrentAuthDep, session: DbSessionDep
) -> None:
    CompetitionService(session).remove_question(auth.user, competition_id, position)
    session.commit()


@router.post("/{competition_id}/answers", response_model=CompetitionAnsweredOut)
def answer(
    competition_id: uuid.UUID,
    body: CompetitionAnswerIn,
    auth: CurrentAuthDep,
    session: DbSessionDep,
) -> CompetitionAnsweredOut:
    row = CompetitionService(session).answer(
        auth.user, competition_id, position=body.position, answer=body.answer
    )
    out = CompetitionAnsweredOut(is_correct=row.is_correct, points=row.points)
    session.commit()
    return out


@router.post(
    "/{competition_id}/rematch",
    response_model=CompetitionCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
def rematch(
    competition_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep
) -> CompetitionCreatedOut:
    competition = CompetitionService(session).rematch(auth.user, competition_id)
    session.commit()
    return CompetitionCreatedOut(id=competition.id)
