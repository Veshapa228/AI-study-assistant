"""Clear only subject_id when a subject with study events is deleted.

The composite foreign key (subject_id, user_id) used ON DELETE SET NULL, which nulls both
columns. user_id is NOT NULL, so deleting any subject that had study activity failed.

Revision ID: 0718293a4b5c
Revises: f60718293a4b
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0718293a4b5c"
down_revision: str | Sequence[str] | None = "f60718293a4b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "fk_study_events_subject_user"


def _recreate(on_delete: str) -> None:
    op.drop_constraint(CONSTRAINT, "study_events", type_="foreignkey")
    op.create_foreign_key(
        CONSTRAINT,
        "study_events",
        "subjects",
        ["subject_id", "user_id"],
        ["id", "user_id"],
        ondelete=on_delete,
    )


def upgrade() -> None:
    _recreate("SET NULL (subject_id)")


def downgrade() -> None:
    _recreate("SET NULL")
