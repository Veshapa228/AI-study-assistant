"""Tests for configuration loading."""

import pytest
from pydantic import ValidationError

from app.config.settings import Settings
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


def _production_kwargs(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "_env_file": None,
        "database_url": UNREACHABLE_DATABASE_URL,
        "app_env": "production",
        "app_origin": "https://study.example.com",
        "log_format": "json",
        "smtp_use_tls": True,
        "embedding_provider": "cohere",
        "chat_provider": "openai",
        "web_search_provider": "tavily",
        "cohere_api_key": "cohere-test-key",
        "openai_api_key": "openai-test-key",
        "tavily_api_key": "tavily-test-key",
    }
    values.update(overrides)
    return values


def test_production_settings_accept_hardened_config() -> None:
    settings = Settings(**_production_kwargs())
    assert settings.is_production
    assert settings.app_origin.startswith("https://")


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"app_origin": "http://study.example.com"}, "APP_ORIGIN"),
        ({"log_format": "text"}, "LOG_FORMAT"),
        ({"smtp_use_tls": False}, "SMTP_USE_TLS"),
        ({"embedding_provider": "fake"}, "EMBEDDING_PROVIDER"),
        ({"chat_provider": "fake"}, "CHAT_PROVIDER"),
        ({"web_search_provider": "fake"}, "WEB_SEARCH_PROVIDER"),
        ({"cohere_api_key": None}, "COHERE_API_KEY"),
        ({"openai_api_key": "   "}, "OPENAI_API_KEY"),
    ],
)
def test_production_settings_reject_insecure_config(
    overrides: dict[str, object], match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        Settings(**_production_kwargs(**overrides))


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
