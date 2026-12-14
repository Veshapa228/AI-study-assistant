"""Conversation management and grounded chat answers (FR-CHAT-1…6)."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.chat import ChatClient, ChatImage, ChatMessage
from app.ai.diagram_prompts import build_diagram_prompt
from app.ai.embeddings import EmbeddingClient
from app.ai.prompts import (
    TUTOR_RULE,
    PromptExcerpt,
    PromptWebHit,
    build_context_blocks,
    limit_excerpts_by_chars,
    static_system_instructions,
)
from app.ai.web_search import WebSearchClient
from app.application.chat_attachments import (
    ATTACHMENT_RULE,
    ChatAttachment,
    StoredChatAttachment,
    attachment_prompt,
    load_stored_attachment,
)
from app.application.retrieval import RetrievalService
from app.application.usage_quotas import WEB_SEARCH_OPERATION, UsageQuotaService
from app.config.settings import Settings
from app.data.models.conversation import Conversation, Message, MessageSource
from app.data.models.document import Document
from app.data.models.usage import LlmUsage
from app.data.models.user import User
from app.data.repositories.conversations import ConversationRepository, MessageRepository
from app.data.repositories.documents import DocumentRepository
from app.data.repositories.subjects import SubjectRepository
from app.documents.storage import FileStorage
from app.domain.enums import ConversationScope, MessageRole, SourceType, UiLanguage
from app.domain.exceptions import (
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.schemas.diagram import Diagram

logger = logging.getLogger(__name__)

_TRUNCATED_EN = (
    "The answer was cut off because it reached the length limit. "
    "Please ask a shorter or more focused question and try again."
)
_TRUNCATED_KA = (
    "პასუხი შეწყდა სიგრძის ლიმიტის გამო. "
    "გთხოვთ, დასვათ უფრო მოკლე ან უფრო კონკრეტული კითხვა და სცადოთ თავიდან."
)


def parse_diagram(raw: str) -> dict[str, Any]:
    """Check the model's diagram JSON and return the stored shape, or raise ValidationError."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        diagram = Diagram.model_validate(json.loads(cleaned))
    except (json.JSONDecodeError, PydanticValidationError) as exc:
        logger.warning("Model returned an unusable diagram: %s", exc)
        raise ValidationError(
            "The assistant could not draw a diagram for this answer. Please try again.",
            details={"reason": "generation_failed"},
        ) from exc
    return diagram.to_storage()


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
    truncated: bool = False
    reasoning_tokens: int = 0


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

    def delete_conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> list[str]:
        """Delete the conversation; return the storage keys of its files, to remove after commit."""
        conversation = self.get_conversation(user_id, conversation_id)
        keys = list(
            self._session.scalars(
                select(Message.attachment_key).where(
                    Message.conversation_id == conversation.id,
                    Message.attachment_key.is_not(None),
                )
            )
        )
        self._conversations.delete(conversation)
        return [key for key in keys if key]

    def attachment_message(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
    ) -> Message:
        """A message of the user's own conversation that has a picture or file."""
        conversation = self.get_conversation(user_id, conversation_id)
        message = self._session.get(Message, message_id)
        if (
            message is None
            or message.conversation_id != conversation.id
            or not message.attachment_key
        ):
            raise NotFoundError("File not found.")
        return message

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
        tutor: bool = False,
        attachment: StoredChatAttachment | None = None,
        storage: FileStorage | None = None,
    ) -> Iterator[str | StreamedAnswer | CitationView | Exception]:
        """Yield token strings, then citation views, then a final ``StreamedAnswer``.

        ``tutor`` turns on tutor mode: hints and guiding questions instead of answers.
        ``attachment`` is a picture or file the student sent with the question (already saved
        in ``storage``); ``storage`` also lets earlier attachments of the chat be read again.
        On failure after the user message was saved, yields an Exception instance.
        """
        question = content.strip()
        if not question and attachment is None:
            raise ValidationError("Message must not be empty.", details={"field": "content"})
        if len(question) > 8000:
            raise ValidationError(
                "Message must be at most 8000 characters.",
                details={"field": "content"},
            )

        conversation = self.get_conversation(user_id, conversation_id)
        allowlist = self._settings.web_search_allowlist_domains
        if web_search and (self._settings.web_search_provider == "disabled" or not allowlist):
            raise ValidationError(
                "Web search is disabled.",
                details={"field": "web_search"},
            )

        quotas = UsageQuotaService(self._session, self._settings)
        quotas.ensure_chat_quota(user_id)
        quotas.ensure_embedding_quota(user_id)
        if web_search:
            quotas.ensure_web_search_quota(user_id)

        user_message = Message(
            conversation_id=conversation.id,
            role=MessageRole.USER.value,
            content=question,
            web_search_used=web_search,
        )
        if attachment is not None:
            user_message.attachment_key = attachment.key
            user_message.attachment_name = attachment.file.name
            user_message.attachment_type = attachment.file.content_type
            user_message.attachment_size = len(attachment.file.data)
        self._messages.add(user_message)
        if conversation.title == "New chat":
            title = question or (attachment.file.name if attachment else "")
            conversation.title = title[:80] or "New chat"
        conversation.updated_at = datetime.now(UTC)

        ui_language = self._ui_language(user_id)

        # Search the student's materials with the question, or what the file is about.
        search_text = question
        if not search_text and attachment is not None:
            search_text = (attachment.file.text or attachment.file.name)[:1000]

        try:
            hits = self._retrieval.search(
                user_id,
                search_text,
                limit=self._settings.retrieval_default_limit,
                document_id=conversation.scope_document_id,
                subject_id=conversation.scope_subject_id,
            )
            max_distance = self._settings.retrieval_max_cosine_distance
            relevant = [hit for hit in hits if hit.distance <= max_distance]
            raw_excerpts: list[PromptExcerpt] = []
            for rank, hit in enumerate(relevant, start=1):
                label = self._source_label(hit.chunk.document_id, hit.chunk.page_start)
                raw_excerpts.append(
                    PromptExcerpt(index=rank, label=label, content=hit.chunk.content)
                )
            excerpts = limit_excerpts_by_chars(
                raw_excerpts, self._settings.retrieval_max_excerpt_chars
            )
            label_to_chunk = {
                self._source_label(hit.chunk.document_id, hit.chunk.page_start): hit.chunk.id
                for hit in relevant
            }
            citations = [
                CitationView(
                    rank=item.index,
                    source_type=SourceType.DOCUMENT.value,
                    source_label=item.label,
                    chunk_id=label_to_chunk.get(item.label),
                    url=None,
                )
                for item in excerpts
            ]

            web_prompt_hits: list[PromptWebHit] = []
            if web_search:
                web_hits = self._web_search.search(
                    search_text,
                    allowlist=allowlist,
                    max_results=self._settings.web_search_max_results,
                )
                # One row per paid search call; the web search limits count these rows.
                self._session.add(
                    LlmUsage(
                        user_id=user_id,
                        operation=WEB_SEARCH_OPERATION,
                        provider=self._settings.web_search_provider,
                        model="search",
                    )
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
                conversation.id, limit=self._settings.chat_history_messages
            )
            # Static system first (prompt caching), then variable RAG context.
            chat_messages = [
                ChatMessage(
                    role="system",
                    content=static_system_instructions(ui_language=ui_language),
                ),
                ChatMessage(
                    role="system",
                    content=build_context_blocks(excerpts, web_prompt_hits or None),
                ),
            ]
            # So follow-up questions still see it, the latest earlier picture or file of this
            # chat is shown again (only one, to keep the prompt small).
            earlier_with_file = None
            shows_attachment = attachment is not None
            if attachment is None and storage is not None:
                earlier_with_file = next(
                    (m for m in reversed(history) if m.id != user_message.id and m.attachment_key),
                    None,
                )
            for message in history:
                if message.id == user_message.id:
                    continue
                role: Literal["user", "assistant"] = (
                    "user" if message.role == MessageRole.USER.value else "assistant"
                )
                if message is earlier_with_file and storage is not None:
                    earlier = load_stored_attachment(storage, message)
                    if earlier is not None:
                        chat_messages.append(self._with_attachment(message.content, earlier))
                        shows_attachment = True
                        continue
                if role == "user" and message.attachment_name:
                    text = f"{message.content}\n\n[Attached: {message.attachment_name}]".strip()
                    chat_messages.append(ChatMessage(role=role, content=text))
                    continue
                chat_messages.append(ChatMessage(role=role, content=message.content))
            if attachment is not None:
                chat_messages.append(self._with_attachment(question, attachment.file))
            else:
                chat_messages.append(ChatMessage(role="user", content=question))
            if shows_attachment:
                # After the static prefix, so prompt caching still hits.
                chat_messages.insert(2, ChatMessage(role="system", content=ATTACHMENT_RULE))
            if tutor:
                chat_messages.insert(2, ChatMessage(role="system", content=TUTOR_RULE))

            stream = self._chat.stream(chat_messages)
            parts: list[str] = []
            for delta in stream:
                parts.append(delta)
                yield delta
            usage = stream.usage
            truncated = bool(usage and usage.truncated)
            if truncated:
                # Persist/display a clear notice instead of a partial answer.
                answer_text = _TRUNCATED_KA if ui_language == UiLanguage.KA.value else _TRUNCATED_EN
            else:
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
            input_tokens = usage.input_tokens if usage else 0
            output_tokens = usage.output_tokens if usage else 0
            reasoning_tokens = usage.reasoning_tokens if usage else 0
            if input_tokens == 0 and output_tokens == 0:
                # Fake / missing usage fallback (still count something for quotas in tests).
                input_tokens = sum(max(1, len(m.content.split())) for m in chat_messages)
                output_tokens = max(1, len(answer_text.split()))
            logger.info(
                "chat usage user=%s model=%s prompt=%s completion=%s reasoning=%s finish=%s",
                user_id,
                self._chat.model,
                input_tokens,
                output_tokens,
                reasoning_tokens,
                usage.finish_reason if usage else None,
            )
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
                truncated=truncated,
                reasoning_tokens=reasoning_tokens,
            )
        except DomainError as exc:
            yield exc
        except Exception as exc:
            logger.exception("Chat generation failed for conversation %s", conversation_id)
            yield exc

    @staticmethod
    def _with_attachment(question: str, file: ChatAttachment) -> ChatMessage:
        """The student's question with their picture (as an image) or file (as quoted text)."""
        text = attachment_prompt(question, file)
        if file.is_image:
            return ChatMessage(
                role="user",
                content=text,
                images=(ChatImage(content_type=file.content_type, data=file.data),),
            )
        return ChatMessage(role="user", content=text)

    def visualize_message(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
    ) -> dict[str, Any]:
        """Draw a concept diagram for one assistant answer (ADR 0013).

        The diagram is stored on the message, so asking again (or reopening the chat) costs
        nothing. The caller commits.
        """
        conversation = self.get_conversation(user_id, conversation_id)
        message = self._messages.get_in_conversation(conversation.id, message_id)
        if message is None or message.role != MessageRole.ASSISTANT.value:
            raise NotFoundError("Message not found.")
        if message.diagram is not None:
            return message.diagram

        UsageQuotaService(self._session, self._settings).ensure_chat_quota(user_id)
        question = self._messages.question_before(message)
        language_hint = (
            "Georgian" if self._ui_language(user_id) == UiLanguage.KA.value else "English"
        )
        prompt = build_diagram_prompt(
            question.content if question is not None else "",
            message.content,
            language_hint=language_hint,
        )
        try:
            raw, usage = self._chat.complete(
                [
                    ChatMessage(role="system", content=prompt),
                    ChatMessage(role="user", content="Draw the diagram now."),
                ],
                max_completion_tokens=self._settings.diagram_max_completion_tokens,
            )
        except ServiceUnavailableError:
            raise
        except Exception as exc:
            logger.exception("Diagram generation failed for message %s", message_id)
            raise ServiceUnavailableError(
                "The study assistant is temporarily unavailable. Please try again later."
            ) from exc

        # Tokens are spent even when the result cannot be used, so record usage first.
        self._session.add(
            LlmUsage(
                user_id=user_id,
                operation="diagram",
                provider=usage.provider,
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
            )
        )
        diagram = parse_diagram(raw)
        message.diagram = diagram
        return diagram

    def _ui_language(self, user_id: uuid.UUID) -> str:
        user = self._session.get(User, user_id)
        if user is None:
            return UiLanguage.EN.value
        return user.ui_language or UiLanguage.EN.value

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
