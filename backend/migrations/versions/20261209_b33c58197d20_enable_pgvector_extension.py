"""enable pgvector extension

Installs the pgvector extension, which adds the ``vector`` column type, distance operators
(e.g. ``<=>`` for cosine distance) and HNSW/IVFFlat indexes. No tables are created yet.

Revision ID: b33c58197d20
Revises:
Create Date: 2026-12-09 17:32:10.988610

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b33c58197d20"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP EXTENSION IF EXISTS vector")
