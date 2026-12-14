"""Chat LLM protocol and factory (ADR 0010)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal, Protocol

from app.config.settings import Settings

ChatRole = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class ChatImage:
    """A picture sent with a user message (PNG, JPEG, GIF or WebP bytes)."""

    content_type: str
    data: bytes


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: ChatRole
    content: str
    # Pictures the model should look at together with the text (user messages only).
    images: tuple[ChatImage, ...] = ()


@dataclass(frozen=True, slots=True)
class ChatUsage:
    """Token usage for one completion.

    ``output_tokens`` is OpenAI ``completion_tokens`` (includes reasoning tokens).
    """

    input_tokens: int
    output_tokens: int
    model: str
    provider: str
    reasoning_tokens: int = 0
    finish_reason: str | None = None

    @property
    def truncated(self) -> bool:
        return self.finish_reason == "length"


@dataclass
class ChatStream:
    """Iterable text deltas; ``usage`` is set after the iterator is exhausted."""

    _deltas: Iterator[str]
    usage: ChatUsage | None = field(default=None, init=False)

    def __iter__(self) -> Iterator[str]:
        yield from self._deltas


class ChatClient(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def provider(self) -> str: ...

    def stream(
        self, messages: list[ChatMessage], *, max_completion_tokens: int | None = None
    ) -> ChatStream:
        """Yield text deltas; attach final ``usage`` (incl. finish_reason) on the stream.

        ``max_completion_tokens`` overrides the client's default output budget for one call.
        """

    def complete(
        self, messages: list[ChatMessage], *, max_completion_tokens: int | None = None
    ) -> tuple[str, ChatUsage]:
        """Non-streaming completion used by study tools and tests."""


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
            max_completion_tokens=settings.chat_max_completion_tokens,
        )
    raise ValueError(f"Unknown chat provider: {settings.chat_provider}")
