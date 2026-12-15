"""OpenAI Chat Completions streaming client (ADR 0010).

Verified against OpenAI docs:
- Endpoint: ``POST https://api.openai.com/v1/chat/completions``
- Model: ``gpt-6-luna`` (streaming supported)
- ``max_completion_tokens`` caps reasoning + visible output
- ``stream: true`` + ``stream_options.include_usage`` yields a final usage chunk
- ``completion_tokens`` includes ``completion_tokens_details.reasoning_tokens``
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx

from app.ai.chat import ChatMessage, ChatStream, ChatUsage
from app.domain.exceptions import ServiceUnavailableError

logger = logging.getLogger(__name__)

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


def _message_payload(message: ChatMessage) -> dict[str, Any]:
    """One Chat Completions message; pictures go in as base64 data URLs next to the text."""
    if not message.images:
        return {"role": message.role, "content": message.content}
    parts: list[dict[str, Any]] = [{"type": "text", "text": message.content}]
    for image in message.images:
        encoded = base64.b64encode(image.data).decode("ascii")
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{image.content_type};base64,{encoded}"},
            }
        )
    return {"role": message.role, "content": parts}


class OpenAIChatClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = 120.0,
        reasoning_effort: str = "low",
        max_completion_tokens: int = 1200,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._reasoning_effort = reasoning_effort
        self._max_completion_tokens = max_completion_tokens

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "openai"

    def stream(
        self, messages: list[ChatMessage], *, max_completion_tokens: int | None = None
    ) -> ChatStream:
        stream = ChatStream(_deltas=iter(()))

        def deltas() -> Iterator[str]:
            payload: dict[str, Any] = {
                "model": self._model,
                "messages": [_message_payload(m) for m in messages],
                "stream": True,
                "stream_options": {"include_usage": True},
                "reasoning_effort": self._reasoning_effort,
                "max_completion_tokens": max_completion_tokens or self._max_completion_tokens,
            }
            input_tokens = 0
            output_tokens = 0
            reasoning_tokens = 0
            finish_reason: str | None = None
            try:
                with (
                    httpx.Client(timeout=self._timeout) as client,
                    client.stream(
                        "POST",
                        OPENAI_CHAT_URL,
                        headers={
                            "Authorization": f"Bearer {self._api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    ) as response,
                ):
                    if response.status_code >= 400:
                        body = ""
                        try:
                            body = response.read().decode("utf-8", errors="replace")[:500]
                        except Exception:
                            body = ""
                        logger.error(
                            "OpenAI chat error status=%s model=%s body=%s",
                            response.status_code,
                            self._model,
                            body,
                        )
                        raise ServiceUnavailableError(
                            "The chat service is temporarily unavailable. Please try again later.",
                            details={
                                "provider": "openai",
                                "model": self._model,
                                "status_code": response.status_code,
                                # The OpenAI account's rate or usage limit was reached.
                                **(
                                    {"reason": "ai_rate_limited"}
                                    if response.status_code == 429
                                    else {}
                                ),
                            },
                        )
                    for line in response.iter_lines():
                        if not line:
                            continue
                        if line.startswith("data: "):
                            data = line[6:].strip()
                        elif line.startswith("data:"):
                            data = line[5:].strip()
                        else:
                            continue
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        usage_obj = chunk.get("usage")
                        if isinstance(usage_obj, dict):
                            input_tokens = int(usage_obj.get("prompt_tokens") or 0)
                            output_tokens = int(usage_obj.get("completion_tokens") or 0)
                            details = usage_obj.get("completion_tokens_details") or {}
                            if isinstance(details, dict):
                                reasoning_tokens = int(details.get("reasoning_tokens") or 0)
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0] or {}
                        reason = choice.get("finish_reason")
                        if isinstance(reason, str) and reason:
                            finish_reason = reason
                        delta = choice.get("delta") or {}
                        text = delta.get("content")
                        if isinstance(text, str) and text:
                            yield text
            except httpx.HTTPError as exc:
                logger.error(
                    "OpenAI chat transport error model=%s: %s", self._model, exc.__class__.__name__
                )
                raise ServiceUnavailableError(
                    "The chat service is temporarily unavailable. Please try again later.",
                    details={"provider": "openai", "model": self._model},
                ) from exc
            finally:
                stream.usage = ChatUsage(
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    model=self._model,
                    provider="openai",
                    reasoning_tokens=reasoning_tokens,
                    finish_reason=finish_reason,
                )

        stream._deltas = deltas()  # noqa: SLF001 — wire generator after stream exists
        return stream

    def complete(
        self, messages: list[ChatMessage], *, max_completion_tokens: int | None = None
    ) -> tuple[str, ChatUsage]:
        stream = self.stream(messages, max_completion_tokens=max_completion_tokens)
        parts = list(stream)
        text = "".join(parts)
        usage = stream.usage or ChatUsage(
            input_tokens=0,
            output_tokens=0,
            model=self._model,
            provider="openai",
        )
        return text, usage
