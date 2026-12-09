"""Database connectivity, sessions and readiness against a real PostgreSQL."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config.settings import Settings
from app.data.db import Database

pytestmark = pytest.mark.integration


@pytest.fixture
def database(integration_settings: Settings) -> Database:
    return Database(integration_settings.database_url.get_secret_value())


def test_check_connection_succeeds(database: Database) -> None:
    try:
        assert database.check_connection() is True
    finally:
        database.dispose()


def test_session_executes_queries(database: Database) -> None:
    try:
        with database.session_factory() as session:
            assert session.execute(text("SELECT 1 + 1")).scalar() == 2
    finally:
        database.dispose()


def test_session_round_trips_georgian_text(database: Database) -> None:
    georgian = "ფოტოსინთეზი"
    try:
        with database.session_factory() as session:
            result = session.execute(text("SELECT CAST(:value AS text)"), {"value": georgian})
            assert result.scalar() == georgian
    finally:
        database.dispose()


def test_readiness_reports_ok_with_real_database(integration_client: TestClient) -> None:
    response = integration_client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}
