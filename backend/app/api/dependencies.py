"""Reusable FastAPI dependencies.

Route handlers declare what they need (e.g. ``session: DbSessionDep``) and FastAPI provides it.
Tests replace dependencies through ``app.dependency_overrides``.
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.data.db import Database


def get_database(request: Request) -> Database:
    """Return the application's ``Database`` created in ``create_app``."""
    database: Database = request.app.state.database
    return database


DatabaseDep = Annotated[Database, Depends(get_database)]


def get_db_session(database: DatabaseDep) -> Iterator[Session]:
    """Provide one database session per request and always close it afterwards.

    Uncommitted changes are rolled back when the session closes, so a failed request never
    leaves a half-finished transaction behind.
    """
    with database.session_factory() as session:
        yield session


DbSessionDep = Annotated[Session, Depends(get_db_session)]
