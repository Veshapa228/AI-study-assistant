"""add message notifications

Revision ID: 5d6e7f8091a2
Revises: 4c5d6e7f8091
Create Date: 2026-12-13 16:30:00

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy.sql.elements import conv

# revision identifiers, used by Alembic.
revision: str = "5d6e7f8091a2"
down_revision: str | Sequence[str] | None = "4c5d6e7f8091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENT_CHECK = conv("ck_notifications_notification_event_type_values")
_OLD_EVENTS = (
    "'document_ready', 'document_failed', 'note_ready', 'note_failed', 'quiz_ready', "
    "'quiz_failed', 'deck_ready', 'deck_failed', 'friend_request', 'friend_accepted', "
    "'item_shared', 'competition_invite'"
)
_NEW_EVENTS = _OLD_EVENTS + ", 'message_received'"


def upgrade() -> None:
    """Allow a notification for new direct messages."""
    op.drop_constraint(_EVENT_CHECK, "notifications", type_="check")
    op.create_check_constraint(_EVENT_CHECK, "notifications", f"event_type IN ({_NEW_EVENTS})")


def downgrade() -> None:
    """Remove message notifications."""
    op.execute("DELETE FROM notifications WHERE event_type = 'message_received'")
    op.drop_constraint(_EVENT_CHECK, "notifications", type_="check")
    op.create_check_constraint(_EVENT_CHECK, "notifications", f"event_type IN ({_OLD_EVENTS})")
