"""Tavily Search client with domain allowlist (ADR 0011).

Verified against Tavily docs:
- Endpoint: ``POST https://api.tavily.com/search``
- ``include_domains`` + ``include_domains_mode: restrict`` hard-filters results
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.web_search import WebSearchHit
from app.domain.exceptions import ServiceUnavailableError

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


def _normalize_domain(value: str) -> str:
    host = value.strip().lower()
    if "://" in host:
        host = urlparse(host).hostname or host
    return host.removeprefix("www.")


class TavilyWebSearchClient:
    def __init__(self, *, api_key: str, timeout_seconds: float = 30.0) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds

    @property
    def provider(self) -> str:
        return "tavily"

    def search(
        self,
        query: str,
        *,
        allowlist: list[str],
        max_results: int,
    ) -> list[WebSearchHit]:
        domains = [_normalize_domain(item) for item in allowlist if item.strip()]
        domains = [item for item in domains if item]
        if not domains or max_results <= 0:
            return []

        payload: dict[str, Any] = {
            "query": query,
            "max_results": max_results,
            "include_domains": domains,
            "include_domains_mode": "restrict",
            "search_depth": "basic",
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(
                    TAVILY_SEARCH_URL,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "Web search is temporarily unavailable. Please try again later."
            ) from exc

        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "Web search is temporarily unavailable. Please try again later."
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "Web search is temporarily unavailable. Please try again later."
            ) from exc

        allowed = set(domains)
        hits: list[WebSearchHit] = []
        for item in body.get("results") or []:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if not isinstance(url, str) or not url.strip():
                continue
            cleaned_url = url.strip()
            # Only persist https links so citation hrefs cannot become javascript:/data: (SEC-10).
            if urlparse(cleaned_url).scheme.lower() != "https":
                continue
            domain = _normalize_domain(cleaned_url)
            if domain not in allowed and not any(
                domain == allowed_domain or domain.endswith(f".{allowed_domain}")
                for allowed_domain in allowed
            ):
                continue
            raw_title = item.get("title")
            title = raw_title.strip() if isinstance(raw_title, str) else ""
            raw_snippet = item.get("content")
            snippet = raw_snippet.strip() if isinstance(raw_snippet, str) else ""
            hits.append(
                WebSearchHit(
                    title=title or domain,
                    url=cleaned_url,
                    snippet=snippet[:1000],
                    domain=domain,
                )
            )
            if len(hits) >= max_results:
                break
        return hits
