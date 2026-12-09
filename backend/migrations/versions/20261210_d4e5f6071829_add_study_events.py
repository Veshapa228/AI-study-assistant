"""add study_events

Activity log for progress streaks and Continue studying (Phase 9).

Revision ID: d4e5f6071829
Revises: c3d4e5f60718
Create Date: 2026-12-10 00:35:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6071829"
down_revision: str | Sequence[str] | None = "c3d4e5f60718"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "study_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=True),
        sa.Column("resource_type", sa.String(length=40), nullable=True),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("resource_title", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ("
            "'note_created', 'note_opened', 'quiz_created', 'quiz_opened', "
            "'quiz_completed', 'deck_created', 'deck_opened', 'flashcard_reviewed', "
            "'subject_opened', 'document_opened')",
            name="ck_study_events_study_event_type_values",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_study_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            name="fk_study_events_subject_user",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_study_events")),
    )
    op.create_index(op.f("ix_study_events_user_id"), "study_events", ["user_id"], unique=False)
    op.create_index(
        "ix_study_events_user_id_created_at",
        "study_events",
        ["user_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_study_events_user_id_created_at", table_name="study_events")
    op.drop_index(op.f("ix_study_events_user_id"), table_name="study_events")
    op.drop_table("study_events")
