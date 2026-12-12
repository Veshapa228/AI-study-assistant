"""Web search protocol and factory (ADR 0011)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.config.settings import Settings


@dataclass(frozen=True, slots=True)
class WebSearchHit:
    title: str
    url: str
    snippet: str
    domain: str


class WebSearchClient(Protocol):
    @property
    def provider(self) -> str: ...

    def search(
        self,
        query: str,
        *,
        allowlist: list[str],
        max_results: int,
    ) -> list[WebSearchHit]:
        """Return allowlisted hits; may raise ServiceUnavailableError."""


def create_web_search_client(settings: Settings) -> WebSearchClient:
    from app.ai.disabled_web_search import DisabledWebSearchClient
    from app.ai.fake_web_search import FakeWebSearchClient
    from app.ai.tavily_web_search import TavilyWebSearchClient

    if settings.web_search_provider == "disabled":
        return DisabledWebSearchClient()
    if settings.app_env == "test" or settings.web_search_provider == "fake":
        return FakeWebSearchClient()
    if settings.web_search_provider == "tavily":
        api_key = settings.tavily_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            if settings.app_env == "production":
                raise RuntimeError("TAVILY_API_KEY is required when WEB_SEARCH_PROVIDER=tavily")
            return FakeWebSearchClient()
        return TavilyWebSearchClient(
            api_key=api_key.get_secret_value(),
            timeout_seconds=settings.web_search_timeout_seconds,
        )
    raise ValueError(f"Unknown web search provider: {settings.web_search_provider}")
