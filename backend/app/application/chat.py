"""Conversation management and grounded chat answers (FR-CHAT-1…6)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.orm import Session

from app.ai.chat import ChatClient, ChatMessage, TokenCounts, estimate_tokens
from app.ai.embeddings import EmbeddingClient
from app.ai.prompts import PromptExcerpt, PromptWebHit, build_system_prompt
from app.ai.web_search import WebSearchClient
from app.application.retrieval import RetrievalService
from app.application.usage_quotas import UsageQuotaService
from app.config.settings import Settings
from app.data.models.conversation import Conversation, Message, MessageSource
from app.data.models.document import Document
from app.data.models.usage import LlmUsage
from app.data.repositories.conversations import ConversationRepository, MessageRepository
from app.data.repositories.documents import DocumentRepository
from app.data.repositories.subjects import SubjectRepository
from app.domain.enums import ConversationScope, MessageRole, SourceType
from app.domain.exceptions import (
    DomainError,
    NotFoundError,
    ValidationError,
)

logger = logging.getLogger(__name__)

MAX_HISTORY_MESSAGES = 12


@dataclass(frozen=True, slots=True)
class CitationView:
    rank: int
    source_type: str
    source_label: str
    chunk_id: uuid.UUID | None
    url: str | None


@dataclass(frozen=True, slots=True)
class StreamedAnswer:
    message_id: uuid.UUID
    content: str
    citations: list[CitationView]
    input_tokens: int
    output_tokens: int


class ChatService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        embeddings: EmbeddingClient,
        chat: ChatClient,
        web_search: WebSearchClient,
    ) -> None:
        self._session = session
        self._settings = settings
        self._embeddings = embeddings
        self._chat = chat
        self._web_search = web_search
        self._conversations = ConversationRepository(session)
        self._messages = MessageRepository(session)
        self._documents = DocumentRepository(session)
        self._subjects = SubjectRepository(session)
        self._retrieval = RetrievalService(session, settings, embeddings)

    def list_conversations(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Conversation], int]:
        return self._conversations.list_for_user(user_id, limit=limit, offset=offset)

    def get_conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
        conversation = self._conversations.get_for_user(user_id, conversation_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        return conversation

    def create_conversation(
        self,
        user_id: uuid.UUID,
        *,
        scope_type: ConversationScope,
        scope_document_id: uuid.UUID | None,
        scope_subject_id: uuid.UUID | None,
        title: str | None,
    ) -> Conversation:
        self._validate_scope(user_id, scope_type, scope_document_id, scope_subject_id)
        cleaned_title = (title or "New chat").strip() or "New chat"
        if len(cleaned_title) > 200:
            raise ValidationError(
                "Title must be at most 200 characters.", details={"field": "title"}
            )
        conversation = Conversation(
            user_id=user_id,
            title=cleaned_title[:200],
            scope_type=scope_type.value,
            scope_document_id=scope_document_id,
            scope_subject_id=scope_subject_id,
        )
        return self._conversations.add(conversation)

    def rename_conversation(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, *, title: str
    ) -> Conversation:
        conversation = self.get_conversation(user_id, conversation_id)
        cleaned = title.strip()
        if not cleaned or len(cleaned) > 200:
            raise ValidationError(
                "Title must be between 1 and 200 characters.",
                details={"field": "title"},
            )
        conversation.title = cleaned
        return conversation

    def delete_conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        conversation = self.get_conversation(user_id, conversation_id)
        self._conversations.delete(conversation)

    def list_messages(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Message], list[MessageSource], int]:
        self.get_conversation(user_id, conversation_id)
        messages, total = self._messages.list_for_conversation(
            conversation_id, limit=limit, offset=offset
        )
        sources = self._messages.sources_for_messages([message.id for message in messages])
        return messages, sources, total

    def stream_answer(
        self,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        *,
        content: str,
        web_search: bool = False,
    ) -> Iterator[str | StreamedAnswer | CitationView | Exception]:
        """Yield token strings, then citation views, then a final ``StreamedAnswer``.

        On failure after the user message was saved, yields an Exception instance.
        """
        question = content.strip()
        if not question:
            raise ValidationError("Message must not be empty.", details={"field": "content"})
        if len(question) > 8000:
            raise ValidationError(
                "Message must be at most 8000 characters.",
                details={"field": "content"},
            )

        conversation = self.get_conversation(user_id, conversation_id)
        allowlist = self._settings.web_search_allowlist_domains
        # Fail closed before persisting the turn so VALIDATION_ERROR is not swallowed
        # by the soft-fail Exception handler below (PR review / ADR 0011).
        if web_search and not allowlist:
            raise ValidationError(
                "Web search is disabled because no allowlisted domains are configured.",
                details={"field": "web_search"},
            )

        quotas = UsageQuotaService(self._session, self._settings)
        # Fail before persisting the turn so a blocked request does not create orphan messages.
        quotas.ensure_chat_quota(user_id)
        quotas.ensure_embedding_quota(user_id)

        user_message = Message(
            conversation_id=conversation.id,
            role=MessageRole.USER.value,
            content=question,
            web_search_used=web_search,
        )
        self._messages.add(user_message)
        if conversation.title == "New chat":
            conversation.title = question[:80]
        conversation.updated_at = datetime.now(UTC)

        try:
            hits = self._retrieval.search(
                user_id,
                question,
                limit=self._settings.retrieval_default_limit,
                document_id=conversation.scope_document_id,
                subject_id=conversation.scope_subject_id,
            )
            max_distance = self._settings.retrieval_max_cosine_distance
            relevant = [hit for hit in hits if hit.distance <= max_distance]
            excerpts: list[PromptExcerpt] = []
            citations: list[CitationView] = []
            for rank, hit in enumerate(relevant, start=1):
                label = self._source_label(hit.chunk.document_id, hit.chunk.page_start)
                excerpts.append(PromptExcerpt(index=rank, label=label, content=hit.chunk.content))
                citations.append(
                    CitationView(
                        rank=rank,
                        source_type=SourceType.DOCUMENT.value,
                        source_label=label,
                        chunk_id=hit.chunk.id,
                        url=None,
                    )
                )

            web_prompt_hits: list[PromptWebHit] = []
            if web_search:
                web_hits = self._web_search.search(
                    question,
                    allowlist=allowlist,
                    max_results=self._settings.web_search_max_results,
                )
                next_rank = len(citations) + 1
                for index, web_hit in enumerate(web_hits, start=1):
                    web_prompt_hits.append(
                        PromptWebHit(
                            index=index,
                            title=web_hit.title,
                            url=web_hit.url,
                            snippet=web_hit.snippet,
                        )
                    )
                    citations.append(
                        CitationView(
                            rank=next_rank,
                            source_type=SourceType.WEB.value,
                            source_label=web_hit.title,
                            chunk_id=None,
                            url=web_hit.url,
                        )
                    )
                    next_rank += 1

            history = self._messages.recent_for_conversation(
                conversation.id, limit=MAX_HISTORY_MESSAGES
            )
            chat_messages = [
                ChatMessage(
                    role="system",
                    content=build_system_prompt(excerpts, web_prompt_hits or None),
                ),
            ]
            for message in history:
                if message.id == user_message.id:
                    continue
                role: Literal["user", "assistant"] = (
                    "user" if message.role == MessageRole.USER.value else "assistant"
                )
                chat_messages.append(ChatMessage(role=role, content=message.content))
            chat_messages.append(ChatMessage(role="user", content=question))

            parts: list[str] = []
            reported: list[TokenCounts] = []
            for delta in self._chat.stream(chat_messages, on_usage=reported.append):
                parts.append(delta)
                yield delta
            answer_text = "".join(parts).strip()
            if not answer_text:
                answer_text = (
                    "I could not find that in your uploaded materials. "
                    "Try asking about a topic that appears in your documents."
                )
                yield answer_text

            assistant = Message(
                conversation_id=conversation.id,
                role=MessageRole.ASSISTANT.value,
                content=answer_text,
                web_search_used=web_search,
            )
            self._messages.add(assistant)
            source_rows = [
                MessageSource(
                    message_id=assistant.id,
                    source_type=citation.source_type,
                    chunk_id=citation.chunk_id,
                    source_label=citation.source_label,
                    url=citation.url,
                    rank=citation.rank,
                )
                for citation in citations
            ]
            self._messages.add_sources(source_rows)
            # Real provider counts when available; the word estimate undercounts (Georgian
            # text especially), which would let users exceed their monthly quota.
            counts = reported[-1] if reported else estimate_tokens(chat_messages, answer_text)
            input_tokens = counts.input_tokens
            output_tokens = counts.output_tokens
            self._session.add(
                LlmUsage(
                    user_id=user_id,
                    operation="chat",
                    provider=self._chat.provider,
                    model=self._chat.model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
            )
            yield from citations
            yield StreamedAnswer(
                message_id=assistant.id,
                content=answer_text,
                citations=citations,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except DomainError as exc:
            yield exc
        except Exception as exc:
            logger.exception("Chat generation failed for conversation %s", conversation_id)
            yield exc

    def _validate_scope(
        self,
        user_id: uuid.UUID,
        scope_type: ConversationScope,
        scope_document_id: uuid.UUID | None,
        scope_subject_id: uuid.UUID | None,
    ) -> None:
        if scope_type is ConversationScope.ALL:
            if scope_document_id is not None or scope_subject_id is not None:
                raise ValidationError("all scope must not set document or subject ids.")
            return
        if scope_type is ConversationScope.DOCUMENT:
            if scope_document_id is None or scope_subject_id is not None:
                raise ValidationError("document scope requires scope_document_id only.")
            document = self._documents.get_for_user(user_id, scope_document_id)
            if document is None:
                raise NotFoundError("Document not found.")
            return
        if scope_subject_id is None or scope_document_id is not None:
            raise ValidationError("subject scope requires scope_subject_id only.")
        subject = self._subjects.get_for_user(user_id, scope_subject_id)
        if subject is None:
            raise NotFoundError("Subject not found.")

    def _source_label(self, document_id: uuid.UUID, page_start: int | None) -> str:
        document = self._session.get(Document, document_id)
        name = document.original_filename if document is not None else "Document"
        if page_start is None:
            return name
        return f"{name} · p.{page_start}"
