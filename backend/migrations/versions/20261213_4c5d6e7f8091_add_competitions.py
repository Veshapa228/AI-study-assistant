"""add live quiz competitions

Revision ID: 4c5d6e7f8091
Revises: 3b4c5d6e7f80
Create Date: 2026-12-13 18:34:22.034751

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.elements import conv

# revision identifiers, used by Alembic.
revision: str = "4c5d6e7f8091"
down_revision: str | Sequence[str] | None = "3b4c5d6e7f80"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENT_CHECK = conv("ck_notifications_notification_event_type_values")
_OLD_EVENTS = (
    "'document_ready', 'document_failed', 'note_ready', 'note_failed', 'quiz_ready', "
    "'quiz_failed', 'deck_ready', 'deck_failed', 'friend_request', 'friend_accepted', "
    "'item_shared'"
)
_NEW_EVENTS = _OLD_EVENTS + ", 'competition_invite'"


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "competitions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("join_code", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("question_seconds", sa.Integer(), nullable=False),
        sa.Column("current_index", sa.Integer(), server_default="-1", nullable=False),
        sa.Column("question_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("question_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rematch_of_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('documents', 'topic', 'quiz')",
            name=op.f("ck_competitions_competition_source"),
        ),
        sa.CheckConstraint(
            "status IN ('lobby', 'running', 'finished', 'cancelled')",
            name=op.f("ck_competitions_competition_status"),
        ),
        sa.CheckConstraint(
            "question_seconds BETWEEN 5 AND 120",
            name=op.f("ck_competitions_competition_question_seconds"),
        ),
        sa.ForeignKeyConstraint(
            ["host_id"],
            ["users.id"],
            name=op.f("fk_competitions_host_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rematch_of_id"],
            ["competitions.id"],
            name=op.f("fk_competitions_rematch_of_id_competitions"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_competitions")),
        sa.UniqueConstraint("join_code", name=op.f("uq_competitions_join_code")),
    )
    op.create_index(
        "ix_competitions_host_id_status", "competitions", ["host_id", "status"], unique=False
    )
    op.create_table(
        "competition_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("competition_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "points >= 0", name=op.f("ck_competition_answers_competition_answer_points")
        ),
        sa.ForeignKeyConstraint(
            ["competition_id"],
            ["competitions.id"],
            name=op.f("fk_competition_answers_competition_id_competitions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_competition_answers_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_competition_answers")),
        sa.UniqueConstraint(
            "competition_id", "position", "user_id", name="uq_competition_answers_once"
        ),
    )
    op.create_table(
        "competition_players",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("competition_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("score", sa.Integer(), server_default="0", nullable=False),
        sa.Column("correct_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('invited', 'joined', 'left')",
            name=op.f("ck_competition_players_competition_player_status"),
        ),
        sa.ForeignKeyConstraint(
            ["competition_id"],
            ["competitions.id"],
            name=op.f("fk_competition_players_competition_id_competitions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_competition_players_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_competition_players")),
        sa.UniqueConstraint("competition_id", "user_id", name="uq_competition_players_user"),
    )
    op.create_index(
        "ix_competition_players_user_id", "competition_players", ["user_id"], unique=False
    )
    op.create_table(
        "competition_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("competition_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("correct_answer", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), server_default="", nullable=False),
        sa.ForeignKeyConstraint(
            ["competition_id"],
            ["competitions.id"],
            name=op.f("fk_competition_questions_competition_id_competitions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_competition_questions")),
        sa.UniqueConstraint("competition_id", "position", name="uq_competition_questions_position"),
    )
    op.drop_constraint(_EVENT_CHECK, "notifications", type_="check")
    op.create_check_constraint(_EVENT_CHECK, "notifications", f"event_type IN ({_NEW_EVENTS})")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM notifications WHERE event_type = 'competition_invite'")
    op.drop_constraint(_EVENT_CHECK, "notifications", type_="check")
    op.create_check_constraint(_EVENT_CHECK, "notifications", f"event_type IN ({_OLD_EVENTS})")
    op.drop_table("competition_questions")
    op.drop_index("ix_competition_players_user_id", table_name="competition_players")
    op.drop_table("competition_players")
    op.drop_table("competition_answers")
    op.drop_index("ix_competitions_host_id_status", table_name="competitions")
    op.drop_table("competitions")
