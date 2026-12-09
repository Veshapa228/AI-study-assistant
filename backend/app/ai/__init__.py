"""AI service layer: embeddings now; LLM chat in Phase 6."""

from app.ai.embeddings import EmbeddingClient, create_embedding_client
from app.ai.fake import FakeEmbeddingClient
from app.ai.types import EmbeddingInputType, EmbeddingResult

__all__ = [
    "EmbeddingClient",
    "EmbeddingInputType",
    "EmbeddingResult",
    "FakeEmbeddingClient",
    "create_embedding_client",
]
