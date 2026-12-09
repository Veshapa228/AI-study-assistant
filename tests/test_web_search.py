"""Unit tests for web search clients and prompt web blocks."""

from app.ai.fake_web_search import FakeWebSearchClient
from app.ai.prompts import WEB_SECTION_HEADING, PromptExcerpt, PromptWebHit, build_system_prompt
from app.ai.web_search import create_web_search_client
from app.config.settings import Settings
from tests.conftest import UNREACHABLE_DATABASE_URL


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
