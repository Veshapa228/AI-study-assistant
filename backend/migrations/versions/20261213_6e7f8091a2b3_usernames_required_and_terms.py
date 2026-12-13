"""usernames required and terms acceptance

Gives every account that has no username one generated from its display name (or email),
then makes usernames required. Adds ``users.terms_accepted_at``.

Revision ID: 6e7f8091a2b3
Revises: 5d6e7f8091a2
Create Date: 2026-12-13 17:00:00

"""

import re
import secrets
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.sql.elements import conv

# revision identifiers, used by Alembic.
revision: str = "6e7f8091a2b3"
down_revision: str | Sequence[str] | None = "5d6e7f8091a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK = conv("ck_users_username_format")
_PATTERN = "^[a-z][a-z0-9_]{2,29}$"
# Frozen copy of the rules at the time of this migration (app code may change later).
_RESERVED = {
    "admin", "administrator", "moderator", "root", "studymint", "support", "system", "staff",
}  # fmt: skip


def _base(display_name: str, email: str) -> str:
    for source in (display_name, email.split("@", 1)[0]):
        slug = re.sub(r"[^a-z0-9]+", "_", source.lower()).strip("_")
        slug = re.sub(r"^[^a-z]+", "", slug)[:24].rstrip("_")
        if len(slug) >= 3 and slug not in _RESERVED:
            return slug
    return "student"


def upgrade() -> None:
    """Fill in missing usernames, require them, and record terms acceptance."""
    bind = op.get_bind()
    taken = {
        row[0]
        for row in bind.execute(sa.text("SELECT username FROM users WHERE username IS NOT NULL"))
    }
    missing = bind.execute(
        sa.text(
            "SELECT id, display_name, email FROM users WHERE username IS NULL ORDER BY created_at"
        )
    ).all()
    for user_id, display_name, email in missing:
        candidate = _base(display_name or "", email or "")
        while candidate in taken:
            candidate = (
                f"{_base(display_name or '', email or '')[:24]}_{secrets.randbelow(10_000):04d}"
            )
        taken.add(candidate)
        bind.execute(
            sa.text("UPDATE users SET username = :u WHERE id = :id"),
            {"u": candidate, "id": user_id},
        )
    op.alter_column("users", "username", existing_type=sa.String(length=30), nullable=False)
    op.drop_constraint(_CHECK, "users", type_="check")
    op.create_check_constraint(_CHECK, "users", f"username ~ '{_PATTERN}'")
    op.add_column(
        "users", sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    """Make usernames optional again (generated names are kept) and drop terms acceptance."""
    op.drop_column("users", "terms_accepted_at")
    op.drop_constraint(_CHECK, "users", type_="check")
    op.create_check_constraint(_CHECK, "users", f"username IS NULL OR username ~ '{_PATTERN}'")
    op.alter_column("users", "username", existing_type=sa.String(length=30), nullable=True)
