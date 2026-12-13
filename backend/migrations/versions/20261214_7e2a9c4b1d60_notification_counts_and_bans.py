"""notification counts and timed bans

Adds notifications.event_count, so one bell entry per conversation can say how many messages
arrived, and users.banned_until for temporary bans set by an administrator. Older duplicate
"message received" entries for the same conversation are merged into the newest one.

Revision ID: 7e2a9c4b1d60
Revises: 51c3cf52d391
Create Date: 2026-12-14 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7e2a9c4b1d60"
down_revision: str | Sequence[str] | None = "51c3cf52d391"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "notifications",
        sa.Column("event_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column("users", sa.Column("banned_until", sa.DateTime(timezone=True), nullable=True))
    # Keep only the newest message entry per person and conversation; the count of the
    # unread duplicates (at least 1) becomes its event_count.
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY user_id, resource_id ORDER BY created_at DESC, id
                   ) AS rn,
                   count(*) FILTER (WHERE read_at IS NULL) OVER (
                       PARTITION BY user_id, resource_id
                   ) AS unread
            FROM notifications
            WHERE event_type = 'message_received' AND resource_id IS NOT NULL
        ),
        kept AS (
            UPDATE notifications n
            SET event_count = GREATEST(r.unread, 1)
            FROM ranked r
            WHERE n.id = r.id AND r.rn = 1
            RETURNING n.id
        )
        DELETE FROM notifications n
        USING ranked r
        WHERE n.id = r.id AND r.rn > 1
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "banned_until")
    op.drop_column("notifications", "event_count")
