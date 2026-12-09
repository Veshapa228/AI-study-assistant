"""Shared pytest fixtures."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app

# Database fixtures for integration + E2E (must be top-level; nested pytest_plugins
# are rejected by modern pytest).
pytest_plugins = ["tests.db"]

# Port 1 is never a PostgreSQL server, so nothing here can touch a real database.
UNREACHABLE_DATABASE_URL = "postgresql+psycopg://test:test@127.0.0.1:1/test"


@pytest.fixture
def settings() -> Settings:
    """Test settings that ignore the developer's local ``.env`` file."""
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=UNREACHABLE_DATABASE_URL,
        database_connect_timeout_seconds=1,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


class FakeDatabase:
    """Stand-in for ``Database`` with a controllable connectivity result."""

    def __init__(self, *, healthy: bool) -> None:
        self.healthy = healthy

    def check_connection(self) -> bool:
        return self.healthy
