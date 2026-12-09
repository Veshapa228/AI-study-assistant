"""Database engine (connection pool) and session factory."""

import logging

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)


class Database:
    """Owns the SQLAlchemy engine and creates database sessions.

    Creating a ``Database`` does not open a connection; connections are opened lazily from the
    pool when first needed, so the application can start even if the database is temporarily
    unavailable (readiness checks report it instead).
    """

    def __init__(
        self,
        url: str,
        *,
        connect_timeout_seconds: int = 3,
        pool_size: int = 5,
        max_overflow: int = 10,
    ) -> None:
        self.engine: Engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_size=pool_size,
            max_overflow=max_overflow,
            connect_args={"connect_timeout": connect_timeout_seconds},
        )
        self.session_factory: sessionmaker[Session] = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )

    def check_connection(self) -> bool:
        """Return ``True`` if a trivial query succeeds, ``False`` otherwise."""
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            # Only the exception type is logged: driver messages can contain host details.
            logger.warning("Database connectivity check failed: %s", type(exc).__name__)
            return False
        return True

    def dispose(self) -> None:
        """Close all pooled connections (called on application shutdown)."""
        self.engine.dispose()
