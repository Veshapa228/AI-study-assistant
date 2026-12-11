"""No-op web search when WEB_SEARCH_PROVIDER=disabled (zero Tavily spend)."""

from __future__ import annotations

from app.ai.web_search import WebSearchHit


class DisabledWebSearchClient:
    @property
    def provider(self) -> str:
        return "disabled"

    def search(
        self,
        query: str,
        *,
        allowlist: list[str],
        max_results: int,
    ) -> list[WebSearchHit]:
        return []
