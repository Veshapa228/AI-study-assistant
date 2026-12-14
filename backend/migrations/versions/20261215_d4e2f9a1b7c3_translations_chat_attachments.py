"""Saved note translations; pictures and files on AI chat questions.

Revision ID: d4e2f9a1b7c3
Revises: c3d1e8f04a72
Create Date: 2026-12-15 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d4e2f9a1b7c3"
down_revision: str | Sequence[str] | None = "c3d1e8f04a72"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "notes",
        sa.Column("translations", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("messages", sa.Column("attachment_key", sa.String(length=200), nullable=True))
    op.add_column("messages", sa.Column("attachment_name", sa.String(length=150), nullable=True))
    op.add_column("messages", sa.Column("attachment_type", sa.String(length=100), nullable=True))
    op.add_column("messages", sa.Column("attachment_size", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("messages", "attachment_size")
    op.drop_column("messages", "attachment_type")
    op.drop_column("messages", "attachment_name")
    op.drop_column("messages", "attachment_key")
    op.drop_column("notes", "translations")
