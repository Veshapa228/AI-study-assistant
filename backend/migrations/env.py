"""Alembic migration environment.

The database URL comes from, in order of priority:
1. ``config.attributes["database_url"]`` — set by tests that run migrations programmatically;
2. the application settings (``DATABASE_URL`` from the environment or ``.env``).
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.config.settings import get_settings
from app.data.models import Base

config = context.config

if config.config_file_name is not None and not config.attributes.get("skip_logging_config"):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    url = config.attributes.get("database_url")
    if isinstance(url, str) and url:
        return url
    return get_settings().database_url.get_secret_value()


def run_migrations_offline() -> None:
    """Generate SQL scripts without connecting (``alembic upgrade head --sql``)."""
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Apply migrations to the database over a real connection."""
    engine = create_engine(get_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
