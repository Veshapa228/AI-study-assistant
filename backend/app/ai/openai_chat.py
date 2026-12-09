"""OpenAI Chat Completions streaming client (ADR 0010).

Verified against OpenAI docs:
- Endpoint: ``POST https://api.openai.com/v1/chat/completions``
- Model: ``gpt-6-luna`` (streaming supported)
- ``stream: true`` yields SSE ``data:`` JSON chunks ending with ``data: [DONE]``
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx

from app.ai.chat import ChatMessage, ChatUsage
from app.domain.exceptions import ServiceUnavailableError

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIChatClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = 120.0,
        reasoning_effort: str = "none",
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._reasoning_effort = reasoning_effort

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "openai"

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
            "reasoning_effort": self._reasoning_effort,
        }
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
                    raise ServiceUnavailableError(
                        "The chat service is temporarily unavailable. Please try again later."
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
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if isinstance(text, str) and text:
                        yield text
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "The chat service is temporarily unavailable. Please try again later."
            ) from exc

    def complete(self, messages: list[ChatMessage]) -> tuple[str, ChatUsage]:
        parts: list[str] = []
        for delta in self.stream(messages):
            parts.append(delta)
        text = "".join(parts)
        return text, ChatUsage(
            input_tokens=sum(max(1, len(m.content.split())) for m in messages),
            output_tokens=max(1, len(text.split())),
            model=self._model,
            provider="openai",
        )
