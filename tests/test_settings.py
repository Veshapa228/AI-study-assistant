"""Tests for configuration loading."""

from collections.abc import Callable

import pytest
from pydantic import ValidationError

from app.config.settings import (
    ChatProvider,
    EmbeddingProvider,
    LogFormat,
    Settings,
    WebSearchProvider,
)
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_missing_database_url_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_values_are_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = Settings(_env_file=None)

    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"


def _production_settings(
    *,
    app_origin: str = "https://study.example.com",
    log_format: LogFormat = "json",
    smtp_use_tls: bool = True,
    embedding_provider: EmbeddingProvider = "cohere",
    chat_provider: ChatProvider = "openai",
    web_search_provider: WebSearchProvider = "tavily",
    cohere_api_key: str | None = "cohere-test-key",
    openai_api_key: str | None = "openai-test-key",
    tavily_api_key: str | None = "tavily-test-key",
    trust_proxy_headers: bool = True,
) -> Settings:
    return Settings(
        _env_file=None,
        database_url=UNREACHABLE_DATABASE_URL,
        app_env="production",
        app_origin=app_origin,
        log_format=log_format,
        smtp_use_tls=smtp_use_tls,
        embedding_provider=embedding_provider,
        chat_provider=chat_provider,
        web_search_provider=web_search_provider,
        cohere_api_key=cohere_api_key,
        openai_api_key=openai_api_key,
        tavily_api_key=tavily_api_key,
        trust_proxy_headers=trust_proxy_headers,
    )


def test_production_settings_accept_hardened_config() -> None:
    settings = _production_settings()
    assert settings.is_production
    assert settings.app_origin.startswith("https://")


@pytest.mark.parametrize(
    ("factory", "match"),
    [
        (lambda: _production_settings(app_origin="http://study.example.com"), "APP_ORIGIN"),
        (lambda: _production_settings(log_format="text"), "LOG_FORMAT"),
        (lambda: _production_settings(smtp_use_tls=False), "SMTP_USE_TLS"),
        (lambda: _production_settings(embedding_provider="fake"), "EMBEDDING_PROVIDER"),
        (lambda: _production_settings(chat_provider="fake"), "CHAT_PROVIDER"),
        (lambda: _production_settings(web_search_provider="fake"), "WEB_SEARCH_PROVIDER"),
        (lambda: _production_settings(cohere_api_key=None), "COHERE_API_KEY"),
        (lambda: _production_settings(openai_api_key="   "), "OPENAI_API_KEY"),
        (lambda: _production_settings(tavily_api_key=None), "TAVILY_API_KEY"),
        (lambda: _production_settings(tavily_api_key="  "), "TAVILY_API_KEY"),
        (lambda: _production_settings(trust_proxy_headers=False), "TRUST_PROXY_HEADERS"),
    ],
)
def test_production_settings_reject_insecure_config(
    factory: Callable[[], Settings], match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        factory()


def test_database_url_is_not_revealed_in_repr() -> None:
    settings = Settings(
        _env_file=None, database_url="postgresql+psycopg://user:topsecret@localhost/db"
    )

    assert "topsecret" not in repr(settings)
    assert "topsecret" not in str(settings.model_dump())


def test_invalid_environment_is_rejected() -> None:
    with pytest.raises(ValidationError, match="app_env"):
        Settings(_env_file=None, database_url=UNREACHABLE_DATABASE_URL, app_env="staging")


def test_chunk_overlap_must_be_smaller_than_chunk_size() -> None:
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        Settings(
            _env_file=None,
            database_url=UNREACHABLE_DATABASE_URL,
            document_chunk_size_chars=500,
            document_chunk_overlap_chars=500,
        )
