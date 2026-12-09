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
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = Settings(_env_file=None)

    assert settings.is_production
    assert settings.log_level == "DEBUG"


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
