"""Shared database fixtures for integration and E2E tests.

Loaded via ``pytest_plugins`` from ``tests/conftest.py`` so Playwright E2E
(under ``tests/e2e/``) can use ``migrated_database`` without a nested
``pytest_plugins`` declaration (unsupported by modern pytest).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine

from app.config.settings import Settings
from app.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class IntegrationTestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    test_database_url: SecretStr | None = None


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Resolve the PostgreSQL URL used by integration and E2E tests."""
    url = IntegrationTestSettings().test_database_url
    if url is None or not url.get_secret_value():
        if os.environ.get("CI") == "true":
            pytest.fail("TEST_DATABASE_URL must be set in CI; integration tests may not be skipped")
        pytest.skip("TEST_DATABASE_URL is not set; start the database and configure .env")
    return url.get_secret_value()


@pytest.fixture(scope="session")
def alembic_config(test_database_url: str) -> Config:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.attributes["database_url"] = test_database_url
    config.attributes["skip_logging_config"] = True
    return config


@pytest.fixture(scope="session")
def migrated_database(alembic_config: Config, test_database_url: str) -> str:
    """Start every test session from an empty database at the latest schema.

    Tests register fixed e-mail addresses, so rows left by an earlier run (a single test file,
    an interrupted run) made them fail with conflicts. Downgrading to the base first removes all
    tables and data; it also exercises every migration's downgrade.
    """
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    return test_database_url


@pytest.fixture
def engine(migrated_database: str) -> Iterator[Engine]:
    engine = create_engine(migrated_database)
    yield engine
    engine.dispose()


@pytest.fixture
def integration_settings(migrated_database: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=migrated_database,
        # Retries run immediately so tests can drive the worker loop without waiting.
        processing_retry_backoff_seconds=0,
    )


@pytest.fixture
def integration_client(integration_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(integration_settings)) as client:
        yield client
