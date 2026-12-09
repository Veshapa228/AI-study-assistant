"""Deterministic chat client for tests and offline development."""

from __future__ import annotations

from collections.abc import Iterator

from app.ai.chat import ChatMessage, ChatUsage

_NOT_FOUND = (
    "I could not find that in your uploaded materials. "
    "Try asking about a topic that appears in your documents."
)


class FakeChatClient:
    def __init__(self, *, model: str = "fake-chat-v1") -> None:
        self._model = model

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "fake"

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        text, _usage = self.complete(messages)
        # Yield in small pieces so the SSE path is exercised.
        for index in range(0, len(text), 24):
            yield text[index : index + 24]

    def complete(self, messages: list[ChatMessage]) -> tuple[str, ChatUsage]:
        user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        context = next((m.content for m in messages if m.role == "system"), "")
        from app.ai.prompts import (
            EXCERPT_END,
            EXCERPT_START,
            WEB_END,
            WEB_SECTION_HEADING,
            WEB_START,
        )

        if EXCERPT_START in context and EXCERPT_END in context:
            body = context.split(EXCERPT_START, 1)[1].split(EXCERPT_END, 1)[0]
            if "[no relevant excerpts]" in body.lower() or not body.strip():
                answer = _NOT_FOUND
            else:
                answer = (
                    f"Based on your materials: {body.strip()[:400]}\n\n"
                    f"(Fake answer to: {user[:120]})"
                )
        else:
            answer = _NOT_FOUND

        if WEB_START in context and WEB_END in context:
            web_body = context.split(WEB_START, 1)[1].split(WEB_END, 1)[0].strip()
            if web_body:
                answer = f"{answer}\n\n{WEB_SECTION_HEADING}\n{web_body[:500]}"

        usage = ChatUsage(
            input_tokens=sum(max(1, len(m.content.split())) for m in messages),
            output_tokens=max(1, len(answer.split())),
            model=self._model,
            provider="fake",
        )
        return answer, usage
