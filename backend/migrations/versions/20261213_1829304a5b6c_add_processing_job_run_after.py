"""add processing job run_after

Retry backoff for background document processing: a job requeued after a transient error
(e.g. the embedding provider was unavailable) is not claimed again before ``run_after``.

Revision ID: 1829304a5b6c
Revises: f60718293a4b
Create Date: 2026-12-13 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1829304a5b6c"
down_revision: str | Sequence[str] | None = "f60718293a4b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "processing_jobs",
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("processing_jobs", "run_after")
