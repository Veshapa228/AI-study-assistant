"""message replies and attachments

Lets a direct message answer another one (``reply_to_id``) and carry one file or photo.

Revision ID: 7f8091a2b3c4
Revises: 6e7f8091a2b3
Create Date: 2026-12-13 19:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7f8091a2b3c4"
down_revision: str | Sequence[str] | None = "6e7f8091a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add reply and attachment columns to direct_messages."""
    op.add_column("direct_messages", sa.Column("reply_to_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_direct_messages_reply_to_id_direct_messages"),
        "direct_messages",
        "direct_messages",
        ["reply_to_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("direct_messages", sa.Column("attachment_key", sa.String(200), nullable=True))
    op.add_column("direct_messages", sa.Column("attachment_name", sa.String(150), nullable=True))
    op.add_column("direct_messages", sa.Column("attachment_type", sa.String(100), nullable=True))
    op.add_column("direct_messages", sa.Column("attachment_size", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Drop the reply and attachment columns (stored files stay on disk)."""
    for column in ("attachment_size", "attachment_type", "attachment_name", "attachment_key"):
        op.drop_column("direct_messages", column)
    op.drop_constraint(
        op.f("fk_direct_messages_reply_to_id_direct_messages"),
        "direct_messages",
        type_="foreignkey",
    )
    op.drop_column("direct_messages", "reply_to_id")
