"""Concept diagrams stored on assistant chat messages (ADR 0013).

Revision ID: c3d1e8f04a72
Revises: b9afb5cf5a2e
Create Date: 2026-12-14 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c3d1e8f04a72"
down_revision: str | Sequence[str] | None = "b9afb5cf5a2e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "messages",
        sa.Column("diagram", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("messages", "diagram")
