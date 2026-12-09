"""SQLAlchemy ORM models.

Every model module must be imported here so that ``Base.metadata`` knows all tables;
Alembic's autogenerate compares that metadata with the database.
"""

from app.data.models.base import Base

__all__ = ["Base"]
