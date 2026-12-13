"""google login

Links users to a Google account (``google_sub``), records whether an account has a password
of its own, and holds Google sign-ups that are waiting for a username and the Terms.

Revision ID: 8091a2b3c4d5
Revises: 7f8091a2b3c4
Create Date: 2026-12-13 21:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8091a2b3c4d5"
down_revision: str | Sequence[str] | None = "7f8091a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the Google link, the has-password flag and pending Google sign-ups."""
    op.add_column("users", sa.Column("google_sub", sa.String(length=255), nullable=True))
    op.add_column(
        "users",
        sa.Column("has_password", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_index("ix_users_google_sub", "users", ["google_sub"], unique=True)
    op.create_table(
        "pending_oauth_signups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("next_path", sa.String(length=300), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_oauth_signups")),
    )
    op.create_index(
        "ix_pending_oauth_signups_token_hash", "pending_oauth_signups", ["token_hash"], unique=True
    )


def downgrade() -> None:
    """Remove Google login data (linked accounts keep working with their passwords)."""
    op.drop_index("ix_pending_oauth_signups_token_hash", table_name="pending_oauth_signups")
    op.drop_table("pending_oauth_signups")
    op.drop_index("ix_users_google_sub", table_name="users")
    op.drop_column("users", "has_password")
    op.drop_column("users", "google_sub")
