"""Deterministic web search client for tests and offline development."""

from __future__ import annotations

from urllib.parse import urlparse

from app.ai.web_search import WebSearchHit


class FakeWebSearchClient:
    @property
    def provider(self) -> str:
        return "fake"

    def search(
        self,
        query: str,
        *,
        allowlist: list[str],
        max_results: int,
    ) -> list[WebSearchHit]:
        if not allowlist or max_results <= 0:
            return []
        domain = allowlist[0]
        slug = "-".join(query.lower().split()[:6]) or "topic"
        url = f"https://{domain}/wiki/{slug}"
        return [
            WebSearchHit(
                title=f"Reference: {query[:80]}",
                url=url,
                snippet=(
                    f"Educational overview of {query[:120]} from an allowlisted reference site."
                ),
                domain=domain,
            )
        ][:max_results]


def domain_of(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host.removeprefix("www.")
