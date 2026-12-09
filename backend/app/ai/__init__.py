"""AI service layer: embeddings, chat LLM, and web search clients."""

from app.ai.chat import ChatClient, ChatMessage, create_chat_client
from app.ai.embeddings import EmbeddingClient, create_embedding_client
from app.ai.fake import FakeEmbeddingClient
from app.ai.fake_chat import FakeChatClient
from app.ai.fake_web_search import FakeWebSearchClient
from app.ai.types import EmbeddingInputType, EmbeddingResult
from app.ai.web_search import WebSearchClient, WebSearchHit, create_web_search_client

__all__ = [
    "ChatClient",
    "ChatMessage",
    "EmbeddingClient",
    "EmbeddingInputType",
    "EmbeddingResult",
    "FakeChatClient",
    "FakeEmbeddingClient",
    "FakeWebSearchClient",
    "WebSearchClient",
    "WebSearchHit",
    "create_chat_client",
    "create_embedding_client",
    "create_web_search_client",
]
