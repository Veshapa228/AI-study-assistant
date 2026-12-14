"""group chats

A conversation can now be a group: direct_threads gets is_group, title and owner_id, the
two-person columns become optional for groups (a check keeps each kind consistent), and
group_members lists each group's people with how far they have read.

Revision ID: b650d0877293
Revises: 7f8da68ceb1e
Create Date: 2026-12-14 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b650d0877293"
down_revision: str | Sequence[str] | None = "7f8da68ceb1e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "direct_threads",
        sa.Column("is_group", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("direct_threads", sa.Column("title", sa.String(length=80), nullable=True))
    op.add_column("direct_threads", sa.Column("owner_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_direct_threads_owner_id_users",
        "direct_threads",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_direct_threads_owner_id", "direct_threads", ["owner_id"])
    op.alter_column("direct_threads", "user_low_id", existing_type=sa.Uuid(), nullable=True)
    op.alter_column("direct_threads", "user_high_id", existing_type=sa.Uuid(), nullable=True)
    op.create_check_constraint(
        "ck_direct_threads_direct_thread_kind",
        "direct_threads",
        "(is_group AND user_low_id IS NULL AND user_high_id IS NULL AND title IS NOT NULL)"
        " OR (NOT is_group AND user_low_id IS NOT NULL AND user_high_id IS NOT NULL)",
    )

    op.create_table(
        "group_members",
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("read_message_id", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["direct_threads.id"],
            name="fk_group_members_thread_id_direct_threads",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_group_members_user_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("thread_id", "user_id", name="pk_group_members"),
    )
    op.create_index("ix_group_members_user_id", "group_members", ["user_id"])


def downgrade() -> None:
    """Downgrade schema (group conversations and their messages are removed)."""
    op.drop_index("ix_group_members_user_id", table_name="group_members")
    op.drop_table("group_members")
    op.execute("DELETE FROM direct_threads WHERE is_group")
    op.drop_constraint("ck_direct_threads_direct_thread_kind", "direct_threads", type_="check")
    op.alter_column("direct_threads", "user_high_id", existing_type=sa.Uuid(), nullable=False)
    op.alter_column("direct_threads", "user_low_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_index("ix_direct_threads_owner_id", table_name="direct_threads")
    op.drop_constraint("fk_direct_threads_owner_id_users", "direct_threads", type_="foreignkey")
    op.drop_column("direct_threads", "owner_id")
    op.drop_column("direct_threads", "title")
    op.drop_column("direct_threads", "is_group")
