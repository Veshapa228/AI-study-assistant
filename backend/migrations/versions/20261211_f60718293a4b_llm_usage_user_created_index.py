"""add llm_usage (user_id, created_at) index

Composite index for monthly quota SUM queries (FR-USAGE-1).

Revision ID: f60718293a4b
Revises: e5f60718293a
Create Date: 2026-12-11 19:40:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "f60718293a4b"
down_revision: str | Sequence[str] | None = "e5f60718293a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_llm_usage_user_id_created_at",
        "llm_usage",
        ["user_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_llm_usage_user_id_created_at", table_name="llm_usage")
