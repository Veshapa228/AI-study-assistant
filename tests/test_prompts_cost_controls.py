"""Unit tests for prompt helpers and cost-related defaults."""

from app.ai.prompts import PromptExcerpt, build_system_prompt, limit_excerpts_by_chars
from app.config.settings import Settings
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_limit_excerpts_by_chars_keeps_prefix() -> None:
    excerpts = [
        PromptExcerpt(index=1, label="a.pdf", content="AAAA"),
        PromptExcerpt(index=2, label="b.pdf", content="BBBBBB"),
        PromptExcerpt(index=3, label="c.pdf", content="CCCC"),
    ]
    limited = limit_excerpts_by_chars(excerpts, max_chars=8)
    assert len(limited) == 2
    assert limited[0].content == "AAAA"
    assert limited[1].content.startswith("BBBB")
    assert limited[0].index == 1
    assert limited[1].index == 2


def test_system_prompt_ka_prefers_georgian_instructions() -> None:
    prompt = build_system_prompt([], ui_language="ka")
    assert "UI language is Georgian" in prompt
    assert "<<<DOCUMENT_EXCERPTS>>>" in prompt


def test_cost_control_defaults() -> None:
    settings = Settings(_env_file=None, database_url=UNREACHABLE_DATABASE_URL, app_env="test")
    assert settings.chat_model == "gpt-5.6-luna"
    assert settings.chat_reasoning_effort == "low"
    assert settings.chat_max_completion_tokens == 1200
    assert settings.chat_history_messages == 6
    assert settings.retrieval_default_limit == 6
    assert settings.retrieval_max_excerpt_chars == 6000
    assert settings.chat_global_daily_token_limit == 300_000
    assert settings.chat_monthly_token_quota == 150_000
    assert settings.embedding_monthly_token_quota == 500_000
    assert settings.embedding_global_daily_token_limit == 1_000_000
