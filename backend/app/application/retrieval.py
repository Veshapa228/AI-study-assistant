"""Owner-filtered vector retrieval for RAG (Phase 5 foundation; chat in Phase 6)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.usage import record_embedding_usage
from app.application.usage_quotas import UsageQuotaService
from app.config.settings import Settings
from app.data.models.document import DocumentChunk
from app.data.repositories.documents import DocumentChunkRepository
from app.domain.exceptions import ValidationError


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    chunk: DocumentChunk
    distance: float


class RetrievalService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        embeddings: EmbeddingClient,
    ) -> None:
        self._session = session
        self._settings = settings
        self._embeddings = embeddings
        self._chunks = DocumentChunkRepository(session)

    def search(
        self,
        user_id: uuid.UUID,
        query: str,
        *,
        limit: int | None = None,
        document_id: uuid.UUID | None = None,
        subject_id: uuid.UUID | None = None,
    ) -> list[RetrievedChunk]:
        cleaned = query.strip()
        if not cleaned:
            raise ValidationError("Query must not be empty.", details={"field": "query"})
        if document_id is not None and subject_id is not None:
            raise ValidationError(
                "Provide at most one of document_id or subject_id.",
                details={"field": "scope"},
            )
        top_k = limit if limit is not None else self._settings.retrieval_default_limit
        if top_k < 1 or top_k > 50:
            raise ValidationError(
                "limit must be between 1 and 50.",
                details={"field": "limit"},
            )

        UsageQuotaService(self._session, self._settings).ensure_embedding_quota(user_id)
        embedded = self._embeddings.embed([cleaned], input_type="search_query")
        record_embedding_usage(
            self._session,
            user_id=user_id,
            provider=embedded.provider,
            model=embedded.model,
            input_tokens=embedded.input_tokens,
        )
        rows = self._chunks.similarity_search(
            user_id,
            embedded.vectors[0],
            limit=top_k,
            document_id=document_id,
            subject_id=subject_id,
        )
        return [RetrievedChunk(chunk=chunk, distance=distance) for chunk, distance in rows]
