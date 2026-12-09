"""Embedding client protocol and factory (ADR 0009)."""

from __future__ import annotations

from typing import Protocol

from app.ai.cohere_embeddings import CohereEmbeddingClient
from app.ai.fake import FakeEmbeddingClient
from app.ai.types import EmbeddingInputType, EmbeddingResult
from app.config.settings import Settings


class EmbeddingClient(Protocol):
    """Provider-independent embedding interface used by the worker and retrieval."""

    @property
    def model(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed(self, texts: list[str], *, input_type: EmbeddingInputType) -> EmbeddingResult: ...


def create_embedding_client(settings: Settings) -> EmbeddingClient:
    """Return the configured embedder; never call a real API from the test environment."""
    if settings.app_env == "test" or settings.embedding_provider == "fake":
        return FakeEmbeddingClient(dimensions=settings.embedding_dimensions)
    if settings.embedding_provider == "cohere":
        api_key = settings.cohere_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            if settings.app_env == "production":
                raise RuntimeError("COHERE_API_KEY is required when EMBEDDING_PROVIDER=cohere")
            return FakeEmbeddingClient(dimensions=settings.embedding_dimensions)
        return CohereEmbeddingClient(
            api_key=api_key.get_secret_value(),
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            timeout_seconds=settings.embedding_timeout_seconds,
            batch_size=settings.embedding_batch_size,
        )
    raise ValueError(f"Unknown embedding provider: {settings.embedding_provider}")
