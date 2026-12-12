"""Chat LLM protocol and factory (ADR 0010)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal, Protocol

from app.config.settings import Settings

ChatRole = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: ChatRole
    content: str


@dataclass(frozen=True, slots=True)
class TokenCounts:
    """Token usage reported by the provider for one request."""

    input_tokens: int
    output_tokens: int


UsageCallback = Callable[[TokenCounts], None]


def estimate_tokens(messages: list[ChatMessage], answer: str) -> TokenCounts:
    """Rough fallback (one token per word) when the provider reports no usage."""
    return TokenCounts(
        input_tokens=sum(max(1, len(m.content.split())) for m in messages),
        output_tokens=max(1, len(answer.split())),
    )


@dataclass(frozen=True, slots=True)
class ChatUsage:
    input_tokens: int
    output_tokens: int
    model: str
    provider: str


class ChatClient(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def provider(self) -> str: ...

    def stream(
        self, messages: list[ChatMessage], *, on_usage: UsageCallback | None = None
    ) -> Iterator[str]:
        """Yield text deltas; may raise ServiceUnavailableError.

        If the provider reports token usage, ``on_usage`` is called with it once, after the
        last delta. Clients that cannot report usage never call it.
        """

    def complete(self, messages: list[ChatMessage]) -> tuple[str, ChatUsage]:
        """Non-streaming completion used by the fake and for simple tests."""


def create_chat_client(settings: Settings) -> ChatClient:
    # Lazy imports keep ChatMessage available to client modules without circular imports.
    from app.ai.fake_chat import FakeChatClient
    from app.ai.openai_chat import OpenAIChatClient

    if settings.app_env == "test" or settings.chat_provider == "fake":
        return FakeChatClient(model=settings.chat_model)
    if settings.chat_provider == "openai":
        api_key = settings.openai_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            if settings.app_env == "production":
                raise RuntimeError("OPENAI_API_KEY is required when CHAT_PROVIDER=openai")
            return FakeChatClient(model=settings.chat_model)
        return OpenAIChatClient(
            api_key=api_key.get_secret_value(),
            model=settings.chat_model,
            timeout_seconds=settings.chat_timeout_seconds,
            reasoning_effort=settings.chat_reasoning_effort,
        )
    raise ValueError(f"Unknown chat provider: {settings.chat_provider}")
