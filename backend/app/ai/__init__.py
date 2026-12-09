"""AI service layer: embeddings and chat LLM clients."""

from app.ai.chat import ChatClient, ChatMessage, create_chat_client
from app.ai.embeddings import EmbeddingClient, create_embedding_client
from app.ai.fake import FakeEmbeddingClient
from app.ai.fake_chat import FakeChatClient
from app.ai.types import EmbeddingInputType, EmbeddingResult

__all__ = [
    "ChatClient",
    "ChatMessage",
    "EmbeddingClient",
    "EmbeddingInputType",
    "EmbeddingResult",
    "FakeChatClient",
    "FakeEmbeddingClient",
    "create_chat_client",
    "create_embedding_client",
]
