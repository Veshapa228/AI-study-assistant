"""Migrations apply, roll back and re-apply cleanly on a real database."""

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration


def _vector_extension_installed(engine: Engine) -> bool:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
        return result.scalar() is not None


def test_database_is_at_latest_revision(engine: Engine, alembic_config: Config) -> None:
    head = ScriptDirectory.from_config(alembic_config).get_current_head()

    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()

    assert current == head


def test_pgvector_extension_supports_cosine_distance(engine: Engine) -> None:
    assert _vector_extension_installed(engine)

    with engine.connect() as connection:
        distance = connection.execute(
            text("SELECT CAST('[1,0]' AS vector) <=> CAST('[0,1]' AS vector)")
        ).scalar()

    # Orthogonal vectors: cosine similarity 0, so cosine distance 1.
    assert distance == pytest.approx(1.0)


def test_downgrade_to_base_and_upgrade_again(engine: Engine, alembic_config: Config) -> None:
    try:
        command.downgrade(alembic_config, "base")
        assert not _vector_extension_installed(engine)
    finally:
        command.upgrade(alembic_config, "head")

    assert _vector_extension_installed(engine)
