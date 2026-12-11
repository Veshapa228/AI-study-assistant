"""Unit tests for web search clients and prompt web blocks."""

from typing import Any

import httpx
import pytest

from app.ai.fake_web_search import FakeWebSearchClient
from app.ai.prompts import WEB_SECTION_HEADING, PromptExcerpt, PromptWebHit, build_system_prompt
from app.ai.tavily_web_search import TavilyWebSearchClient
from app.ai.web_search import create_web_search_client
from app.config.settings import Settings
from tests.conftest import UNREACHABLE_DATABASE_URL


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    original_client = httpx.Client

    def fake_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(handler)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", fake_client)


def test_fake_web_search_respects_allowlist_and_limit() -> None:
    client = FakeWebSearchClient()
    hits = client.search("photosynthesis", allowlist=["wikipedia.org"], max_results=1)
    assert len(hits) == 1
    assert hits[0].domain == "wikipedia.org"
    assert hits[0].url.startswith("https://wikipedia.org/")
    assert client.search("x", allowlist=[], max_results=3) == []


def test_prompt_includes_web_block_and_heading_instruction() -> None:
    prompt = build_system_prompt(
        [PromptExcerpt(index=1, label="notes.pdf", content="ATP stores energy.")],
        [
            PromptWebHit(
                index=1,
                title="ATP — Wikipedia",
                url="https://wikipedia.org/wiki/ATP",
                snippet="Adenosine triphosphate.",
            )
        ],
    )
    assert "<<<WEB_RESULTS>>>" in prompt
    assert "https://wikipedia.org/wiki/ATP" in prompt
    assert WEB_SECTION_HEADING in prompt


def test_create_web_search_client_uses_fake_in_test_env() -> None:
    settings = Settings(
        _env_file=None,
        database_url=UNREACHABLE_DATABASE_URL,
        app_env="test",
        web_search_provider="tavily",
    )
    client = create_web_search_client(settings)
    assert isinstance(client, FakeWebSearchClient)


def test_tavily_drops_non_https_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Safe",
                        "url": "https://wikipedia.org/wiki/Safe",
                        "content": "ok",
                    },
                    {
                        "title": "Evil",
                        "url": "javascript:alert(1)",
                        "content": "nope",
                    },
                    {
                        "title": "Http",
                        "url": "http://wikipedia.org/wiki/Http",
                        "content": "nope",
                    },
                ]
            },
        )

    _patch_httpx(monkeypatch, handler)
    hits = TavilyWebSearchClient(api_key="test-key").search(
        "q", allowlist=["wikipedia.org"], max_results=5
    )
    assert len(hits) == 1
    assert hits[0].url.startswith("https://")
