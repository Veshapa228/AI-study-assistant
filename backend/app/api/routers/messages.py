"""Direct messages between friends (social, stage 2)."""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep, StorageDep
from app.api.routers.documents import _read_upload_streaming
from app.api.users_http import public_user as shared_public_user
from app.application.messages import AttachmentUpload, MessageService, ThreadSummary
from app.data.models.social import DirectMessage
from app.data.models.user import User
from app.domain.attachments import ATTACHMENT_MAX_BYTES, IMAGE_TYPES
from app.domain.exceptions import NotFoundError
from app.schemas.social import (
    AddGroupMembersIn,
    AttachmentOut,
    CreateGroupIn,
    MessageListOut,
    MessageOut,
    OpenThreadIn,
    PublicUserOut,
    RenameGroupIn,
    ReplyPreviewOut,
    ReportMessageIn,
    SendMessageIn,
    ThreadListOut,
    ThreadOut,
    UnreadMessagesOut,
)

router = APIRouter(prefix="/social/messages", tags=["messages"])


REPLY_QUOTE_CHARS = 140


def _reply_preview(original: DirectMessage | None) -> ReplyPreviewOut | None:
    if original is None:
        return None
    deleted = original.deleted_at is not None
    return ReplyPreviewOut(
        id=original.id,
        sender_id=original.sender_id,
        body="" if deleted else original.body[:REPLY_QUOTE_CHARS],
        deleted=deleted,
        attachment_name=None if deleted else original.attachment_name,
    )


def _attachment(message: DirectMessage) -> AttachmentOut | None:
    if message.deleted_at is not None or not message.attachment_key:
        return None
    content_type = message.attachment_type or "application/octet-stream"
    return AttachmentOut(
        name=message.attachment_name or "file",
        content_type=content_type,
        size=message.attachment_size or 0,
        is_image=content_type in IMAGE_TYPES,
        url=f"/api/v1/social/messages/{message.id}/attachment",
    )


def message_out(message: DirectMessage) -> MessageOut:
    return MessageOut(
        id=message.id,
        sender_id=message.sender_id,
        body="" if message.deleted_at else message.body,
        deleted=message.deleted_at is not None,
        created_at=message.created_at,
        # A deleted message keeps no trace of what it answered.
        reply_to=(
            _reply_preview(message.reply_to)
            if message.reply_to_id and message.deleted_at is None
            else None
        ),
        attachment=_attachment(message),
    )


def public_user(user: User) -> PublicUserOut:
    return shared_public_user(user)


def _thread(summary: ThreadSummary) -> ThreadOut:
    thread = summary.thread
    return ThreadOut(
        id=thread.id,
        user=public_user(summary.other) if summary.other is not None else None,
        last_message=message_out(summary.last_message) if summary.last_message else None,
        unread_count=summary.unread,
        can_send=summary.can_send,
        is_group=thread.is_group,
        title=thread.title,
        owner_id=thread.owner_id,
        members=[public_user(member) for member in summary.members],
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


@router.post("/groups", response_model=ThreadOut, status_code=status.HTTP_201_CREATED)
def create_group(body: CreateGroupIn, auth: CurrentAuthDep, session: DbSessionDep) -> ThreadOut:
    """Start a group conversation with some of your friends."""
    service = MessageService(session)
    thread = service.create_group(auth.user, body.title, body.member_ids)
    session.commit()
    return _thread(service.summary(auth.user, thread.id))


@router.patch("/groups/{thread_id}", response_model=ThreadOut)
def rename_group(
    thread_id: uuid.UUID, body: RenameGroupIn, auth: CurrentAuthDep, session: DbSessionDep
) -> ThreadOut:
    service = MessageService(session)
    service.rename_group(auth.user, thread_id, body.title)
    session.commit()
    return _thread(service.summary(auth.user, thread_id))


@router.post("/groups/{thread_id}/members", response_model=ThreadOut)
def add_group_members(
    thread_id: uuid.UUID, body: AddGroupMembersIn, auth: CurrentAuthDep, session: DbSessionDep
) -> ThreadOut:
    service = MessageService(session)
    service.add_members(auth.user, thread_id, body.user_ids)
    session.commit()
    return _thread(service.summary(auth.user, thread_id))


@router.delete("/groups/{thread_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_group_member(
    thread_id: uuid.UUID, user_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep
) -> None:
    """Leave the group (your own id) or, as its owner, remove someone."""
    MessageService(session).remove_member(auth.user, thread_id, user_id)
    session.commit()


@router.delete("/groups/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(
    thread_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep, storage: StorageDep
) -> None:
    """The owner deletes the group and all its messages."""
    keys = MessageService(session).delete_group(auth.user, thread_id)
    session.commit()
    for key in keys:
        storage.delete(key)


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
    message = MessageService(session).send(
        auth.user, thread_id, body.body, reply_to_id=body.reply_to_id
    )
    session.commit()
    return message_out(message)


@router.post(
    "/threads/{thread_id}/attachments",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
def send_attachment(
    thread_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    auth: CurrentAuthDep,
    session: DbSessionDep,
    storage: StorageDep,
    body: Annotated[str, Form(max_length=4000)] = "",
    reply_to_id: Annotated[int | None, Form()] = None,
) -> MessageOut:
    """Send one file or photo (with an optional caption) to a friend."""
    data = _read_upload_streaming(file, max_bytes=ATTACHMENT_MAX_BYTES)
    message = MessageService(session).send(
        auth.user,
        thread_id,
        body,
        reply_to_id=reply_to_id,
        attachment=AttachmentUpload(name=file.filename or "file", data=data),
        storage=storage,
    )
    try:
        session.commit()
    except Exception:
        if message.attachment_key:
            storage.delete(message.attachment_key)
        raise
    return message_out(message)


def _content_disposition(kind: str, name: str) -> str:
    fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in name)
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


@router.get("/{message_id}/attachment")
def download_attachment(
    message_id: int, auth: CurrentAuthDep, session: DbSessionDep, storage: StorageDep
) -> Response:
    """The file of a message, for the two people in its conversation only."""
    message = MessageService(session).attachment_of(auth.user, message_id)
    try:
        data = storage.read(message.attachment_key or "")
    except FileNotFoundError as exc:
        raise NotFoundError("File not found.") from exc
    content_type = message.attachment_type or "application/octet-stream"
    inline = content_type in IMAGE_TYPES
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Content-Disposition": _content_disposition(
                "inline" if inline else "attachment", message.attachment_name or "file"
            ),
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
            # Even if a browser renders the file, it cannot run scripts or reach the app.
            "Content-Security-Policy": "default-src 'none'; img-src 'self'; sandbox",
        },
    )


@router.post("/threads/{thread_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(thread_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    MessageService(session).mark_read(auth.user, thread_id)
    session.commit()


@router.get("/unread-count", response_model=UnreadMessagesOut)
def unread_count(auth: CurrentAuthDep, session: DbSessionDep) -> UnreadMessagesOut:
    return UnreadMessagesOut(unread_count=MessageService(session).unread_total(auth.user))


@router.delete("/{message_id}", response_model=MessageOut)
def delete_message(
    message_id: int, auth: CurrentAuthDep, session: DbSessionDep, storage: StorageDep
) -> MessageOut:
    message = MessageService(session).delete_message(auth.user, message_id)
    removed = MessageService.forget_attachment(message)
    session.commit()
    if removed:
        storage.delete(removed)
    return message_out(message)


@router.post("/{message_id}/report", status_code=status.HTTP_204_NO_CONTENT)
def report_message(
    message_id: int, body: ReportMessageIn, auth: CurrentAuthDep, session: DbSessionDep
) -> None:
    MessageService(session).report(auth.user, message_id, body.reason)
    session.commit()
