"""add friends and sharing

Usernames and invite links on users; friendships, blocks and shared study material; three
new notification kinds (friend_request, friend_accepted, item_shared).

Revision ID: 2a3b4c5d6e7f
Revises: 0718293a4b5c
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.elements import conv

revision: str = "2a3b4c5d6e7f"
down_revision: str | Sequence[str] | None = "0718293a4b5c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_EVENTS = (
    "'document_ready', 'document_failed', 'note_ready', 'note_failed', "
    "'quiz_ready', 'quiz_failed', 'deck_ready', 'deck_failed'"
)
_NEW_EVENTS = _OLD_EVENTS + ", 'friend_request', 'friend_accepted', 'item_shared'"
# The add_notifications migration let the naming convention prefix its explicit name a second
# time, and PostgreSQL shortened the result; this is the name that exists in real databases.
_OLD_EVENT_CHECK = conv("ck_notifications_ck_notifications_notification_event_ty_578a")
_EVENT_CHECK = conv("ck_notifications_notification_event_type_values")


def _created_at() -> sa.Column[object]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.add_column("users", sa.Column("username", sa.String(length=30), nullable=True))
    op.add_column("users", sa.Column("invite_code", sa.String(length=32), nullable=True))
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_invite_code", "users", ["invite_code"], unique=True)
    op.create_check_constraint(
        op.f("ck_users_username_format"),
        "users",
        "username IS NULL OR username ~ '^[a-z][a-z0-9_]{2,29}$'",
    )

    op.create_table(
        "friendships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_low_id", sa.Uuid(), nullable=False),
        sa.Column("user_high_id", sa.Uuid(), nullable=False),
        sa.Column("requester_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "user_low_id < user_high_id", name=op.f("ck_friendships_friendship_pair_ordered")
        ),
        sa.CheckConstraint(
            "requester_id IN (user_low_id, user_high_id)",
            name=op.f("ck_friendships_friendship_requester_in_pair"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted')", name=op.f("ck_friendships_friendship_status")
        ),
        sa.ForeignKeyConstraint(
            ["user_low_id"],
            ["users.id"],
            name=op.f("fk_friendships_user_low_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_high_id"],
            ["users.id"],
            name=op.f("fk_friendships_user_high_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friendships")),
        sa.UniqueConstraint("user_low_id", "user_high_id", name="uq_friendships_pair"),
    )
    op.create_index("ix_friendships_user_high_id", "friendships", ["user_high_id"], unique=False)

    op.create_table(
        "user_blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("blocker_id", sa.Uuid(), nullable=False),
        sa.Column("blocked_id", sa.Uuid(), nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "blocker_id <> blocked_id", name=op.f("ck_user_blocks_user_block_not_self")
        ),
        sa.ForeignKeyConstraint(
            ["blocker_id"],
            ["users.id"],
            name=op.f("fk_user_blocks_blocker_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["blocked_id"],
            ["users.id"],
            name=op.f("fk_user_blocks_blocked_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_blocks")),
        sa.UniqueConstraint("blocker_id", "blocked_id", name="uq_user_blocks_pair"),
    )
    op.create_index("ix_user_blocks_blocked_id", "user_blocks", ["blocked_id"], unique=False)

    op.create_table(
        "shared_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("sender_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("item_type", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "item_type IN ('note', 'quiz', 'deck')", name=op.f("ck_shared_items_shared_item_type")
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"],
            ["users.id"],
            name=op.f("fk_shared_items_sender_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_id"],
            ["users.id"],
            name=op.f("fk_shared_items_recipient_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_items")),
    )
    op.create_index(
        "ix_shared_items_recipient_id_created_at",
        "shared_items",
        ["recipient_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_shared_items_sender_id_created_at",
        "shared_items",
        ["sender_id", "created_at"],
        unique=False,
    )

    op.drop_constraint(_OLD_EVENT_CHECK, "notifications", type_="check")
    op.create_check_constraint(_EVENT_CHECK, "notifications", f"event_type IN ({_NEW_EVENTS})")


def downgrade() -> None:
    op.execute(
        "DELETE FROM notifications "
        "WHERE event_type IN ('friend_request', 'friend_accepted', 'item_shared')"
    )
    op.drop_constraint(_EVENT_CHECK, "notifications", type_="check")
    op.create_check_constraint(_OLD_EVENT_CHECK, "notifications", f"event_type IN ({_OLD_EVENTS})")

    op.drop_index("ix_shared_items_sender_id_created_at", table_name="shared_items")
    op.drop_index("ix_shared_items_recipient_id_created_at", table_name="shared_items")
    op.drop_table("shared_items")
    op.drop_index("ix_user_blocks_blocked_id", table_name="user_blocks")
    op.drop_table("user_blocks")
    op.drop_index("ix_friendships_user_high_id", table_name="friendships")
    op.drop_table("friendships")

    op.drop_constraint(op.f("ck_users_username_format"), "users", type_="check")
    op.drop_index("ix_users_invite_code", table_name="users")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "invite_code")
    op.drop_column("users", "username")
