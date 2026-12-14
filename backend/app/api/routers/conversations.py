"""Conversation CRUD and streaming chat messages (FR-CHAT-*)."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.chat import ChatService, CitationView, StreamedAnswer
from app.application.usage_quotas import UsageQuotaService
from app.data.models.conversation import Conversation
from app.domain.exceptions import DomainError, ValidationError
from app.schemas.chat import (
    ConversationCreate,
    ConversationListOut,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    MessageListOut,
    MessageOut,
    MessageSourceOut,
)
from app.schemas.diagram import DiagramOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _chat_service(request: Request, session: Session, settings: SettingsDep) -> ChatService:
    return ChatService(
        session,
        settings,
        request.app.state.embeddings,
        request.app.state.chat,
        request.app.state.web_search,
    )


def _conversation_out(conversation: Conversation) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        scope_type=conversation.scope_type,
        scope_document_id=conversation.scope_document_id,
        scope_subject_id=conversation.scope_subject_id,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.get("")
def list_conversations(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationListOut:
    items, total = _chat_service(request, session, settings).list_conversations(
        auth.user.id, limit=limit, offset=offset
    )
    return ConversationListOut(items=[_conversation_out(item) for item in items], total=total)


@router.post("", status_code=201)
def create_conversation(
    body: ConversationCreate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> ConversationOut:
    conversation = _chat_service(request, session, settings).create_conversation(
        auth.user.id,
        scope_type=body.scope_type,
        scope_document_id=body.scope_document_id,
        scope_subject_id=body.scope_subject_id,
        title=body.title,
    )
    session.commit()
    return _conversation_out(conversation)


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> ConversationOut:
    conversation = _chat_service(request, session, settings).get_conversation(
        auth.user.id, conversation_id
    )
    return _conversation_out(conversation)


@router.patch("/{conversation_id}")
def rename_conversation(
    conversation_id: uuid.UUID,
    body: ConversationUpdate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> ConversationOut:
    conversation = _chat_service(request, session, settings).rename_conversation(
        auth.user.id, conversation_id, title=body.title
    )
    session.commit()
    return _conversation_out(conversation)


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> None:
    _chat_service(request, session, settings).delete_conversation(auth.user.id, conversation_id)
    session.commit()


@router.get("/{conversation_id}/messages")
def list_messages(
    conversation_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MessageListOut:
    messages, sources, total = _chat_service(request, session, settings).list_messages(
        auth.user.id, conversation_id, limit=limit, offset=offset
    )
    by_message: dict[uuid.UUID, list[MessageSourceOut]] = {message.id: [] for message in messages}
    for source in sources:
        by_message.setdefault(source.message_id, []).append(
            MessageSourceOut(
                rank=source.rank,
                source_type=source.source_type,
                source_label=source.source_label,
                chunk_id=source.chunk_id,
                url=source.url,
            )
        )
    items = [
        MessageOut(
            id=message.id,
            role=message.role,
            content=message.content,
            web_search_used=message.web_search_used,
            created_at=message.created_at,
            diagram=message.diagram,
            sources=by_message.get(message.id, []),
        )
        for message in messages
    ]
    return MessageListOut(items=items, total=total)


@router.post("/{conversation_id}/messages/{message_id}/diagram")
def visualize_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> DiagramOut:
    """Draw (or return the saved) concept diagram for one assistant answer (ADR 0013)."""
    service = _chat_service(request, session, settings)
    try:
        diagram = service.visualize_message(auth.user.id, conversation_id, message_id)
    except ValidationError:
        # The model's tokens were spent even though its diagram was unusable: keep the usage row.
        session.commit()
        raise
    session.commit()
    return DiagramOut(message_id=str(message_id), diagram=diagram)


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post("/{conversation_id}/messages")
def post_message(
    conversation_id: uuid.UUID,
    body: MessageCreate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> StreamingResponse:
    service = _chat_service(request, session, settings)
    # Ownership check before streaming so missing conversations return HTTP 404,
    # not a 200 SSE payload with an error event.
    service.get_conversation(auth.user.id, conversation_id)
    # Quotas before StreamingResponse so FR-USAGE-1 returns HTTP 429, not SSE error.
    quotas = UsageQuotaService(session, settings)
    quotas.ensure_chat_quota(auth.user.id)
    quotas.ensure_embedding_quota(auth.user.id)
    if body.web_search:
        quotas.ensure_web_search_quota(auth.user.id)

    def event_stream() -> Iterator[str]:
        citations: list[dict[str, object]] = []
        try:
            for item in service.stream_answer(
                auth.user.id,
                conversation_id,
                content=body.content,
                web_search=body.web_search,
            ):
                if isinstance(item, str):
                    yield _sse("token", {"text": item})
                elif isinstance(item, CitationView):
                    citations.append(
                        {
                            "rank": item.rank,
                            "source_type": item.source_type,
                            "source_label": item.source_label,
                            "chunk_id": str(item.chunk_id) if item.chunk_id else None,
                            "url": item.url,
                        }
                    )
                elif isinstance(item, StreamedAnswer):
                    session.commit()
                    yield _sse("sources", {"items": citations})
                    yield _sse(
                        "done",
                        {
                            "message_id": str(item.message_id),
                            "content": item.content,
                            "truncated": item.truncated,
                            "usage": {
                                "input_tokens": item.input_tokens,
                                "output_tokens": item.output_tokens,
                                "reasoning_tokens": item.reasoning_tokens,
                            },
                        },
                    )
                elif isinstance(item, DomainError):
                    # Includes ServiceUnavailableError and ValidationError yielded mid-stream.
                    session.commit()
                    yield _sse(
                        "error",
                        {
                            "code": item.code,
                            "message": item.message,
                            "details": item.details,
                        },
                    )
                elif isinstance(item, Exception):
                    session.rollback()
                    yield _sse(
                        "error",
                        {
                            "code": "INTERNAL_ERROR",
                            "message": "An unexpected error occurred. Please try again later.",
                            "details": {},
                        },
                    )
        except DomainError as exc:
            session.rollback()
            yield _sse(
                "error",
                {"code": exc.code, "message": exc.message, "details": exc.details},
            )
        except Exception:
            # The HTTP status (200) is already sent, so the exception handlers cannot answer;
            # e.g. the final commit failed because the database went away. Without this the
            # stream is cut mid-response and the browser shows a spinner that never ends.
            logger.exception("Chat stream failed for conversation %s", conversation_id)
            session.rollback()
            yield _sse(
                "error",
                {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected error occurred. Please try again later.",
                    "details": {},
                },
            )

    return StreamingResponse(event_stream(), media_type="text/event-stream")
