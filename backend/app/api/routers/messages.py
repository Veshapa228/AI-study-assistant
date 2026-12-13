"""Direct messages between friends (social, stage 2)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep
from app.application.messages import MessageService, ThreadSummary
from app.data.models.social import DirectMessage
from app.data.models.user import User
from app.schemas.social import (
    MessageListOut,
    MessageOut,
    OpenThreadIn,
    PublicUserOut,
    ReportMessageIn,
    SendMessageIn,
    ThreadListOut,
    ThreadOut,
    UnreadMessagesOut,
)

router = APIRouter(prefix="/social/messages", tags=["messages"])


def message_out(message: DirectMessage) -> MessageOut:
    return MessageOut(
        id=message.id,
        sender_id=message.sender_id,
        body="" if message.deleted_at else message.body,
        deleted=message.deleted_at is not None,
        created_at=message.created_at,
    )


def public_user(user: User) -> PublicUserOut:
    return PublicUserOut(id=user.id, display_name=user.display_name, username=user.username)


def _thread(summary: ThreadSummary) -> ThreadOut:
    return ThreadOut(
        id=summary.thread.id,
        user=public_user(summary.other),
        last_message=message_out(summary.last_message) if summary.last_message else None,
        unread_count=summary.unread,
        can_send=summary.can_send,
    )


@router.get("/threads", response_model=ThreadListOut)
def list_threads(auth: CurrentAuthDep, session: DbSessionDep) -> ThreadListOut:
    return ThreadListOut(
        items=[_thread(s) for s in MessageService(session).list_threads(auth.user)]
    )


@router.post("/threads", response_model=ThreadOut)
def open_thread(body: OpenThreadIn, auth: CurrentAuthDep, session: DbSessionDep) -> ThreadOut:
    service = MessageService(session)
    thread = service.open_thread(auth.user, body.user_id)
    session.commit()
    return _thread(service.summary(auth.user, thread.id))


@router.get("/threads/{thread_id}", response_model=ThreadOut)
def get_thread(thread_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> ThreadOut:
    return _thread(MessageService(session).summary(auth.user, thread_id))


@router.get("/threads/{thread_id}/messages", response_model=MessageListOut)
def list_messages(
    thread_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    after: Annotated[int | None, Query(ge=0)] = None,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> MessageListOut:
    rows = MessageService(session).list_messages(auth.user, thread_id, after=after, before=before)
    return MessageListOut(items=[message_out(m) for m in rows])


@router.post(
    "/threads/{thread_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    thread_id: uuid.UUID, body: SendMessageIn, auth: CurrentAuthDep, session: DbSessionDep
) -> MessageOut:
    message = MessageService(session).send(auth.user, thread_id, body.body)
    session.commit()
    return message_out(message)


@router.post("/threads/{thread_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(thread_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    MessageService(session).mark_read(auth.user, thread_id)
    session.commit()


@router.get("/unread-count", response_model=UnreadMessagesOut)
def unread_count(auth: CurrentAuthDep, session: DbSessionDep) -> UnreadMessagesOut:
    return UnreadMessagesOut(unread_count=MessageService(session).unread_total(auth.user))


@router.delete("/{message_id}", response_model=MessageOut)
def delete_message(message_id: int, auth: CurrentAuthDep, session: DbSessionDep) -> MessageOut:
    message = MessageService(session).delete_message(auth.user, message_id)
    session.commit()
    return message_out(message)


@router.post("/{message_id}/report", status_code=status.HTTP_204_NO_CONTENT)
def report_message(
    message_id: int, body: ReportMessageIn, auth: CurrentAuthDep, session: DbSessionDep
) -> None:
    MessageService(session).report(auth.user, message_id, body.reason)
    session.commit()
