"""Static checks on the migration scripts (no database needed)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_migrations_have_a_single_head() -> None:
    """Two heads means two branches created migrations in parallel and must be merged."""
    script = ScriptDirectory.from_config(Config(str(PROJECT_ROOT / "alembic.ini")))

    assert len(script.get_heads()) == 1
