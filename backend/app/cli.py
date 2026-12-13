"""Command-line tools. First administrator bootstrap (FR-ADMIN-2).

PowerShell (project root):
    uv run python -m app.cli create-admin --email admin@example.com --password '...' --name Admin
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime

from app.application.usernames import pick_free_username
from app.config.settings import get_settings
from app.data.db import Database
from app.data.models.user import User
from app.data.repositories.users import UserRepository
from app.domain.enums import UiLanguage, UserRole
from app.security.emails import normalize_email
from app.security.passwords import hash_password, validate_password_strength


def create_admin(email: str, password: str, display_name: str) -> None:
    settings = get_settings()
    validate_password_strength(password, min_length=settings.password_min_length)
    database = Database(settings.database_url.get_secret_value())
    try:
        with database.session_factory() as session:
            users = UserRepository(session)
            existing = users.get_by_email(email)
            if existing is not None:
                if existing.role == UserRole.ADMIN.value:
                    print(f"Already an administrator: {existing.email}", file=sys.stderr)
                    return
                existing.role = UserRole.ADMIN.value
                if existing.email_verified_at is None:
                    existing.email_verified_at = datetime.now(UTC)
                session.commit()
                print(f"Promoted existing user to administrator: {existing.email}")
                return

            user = User(
                email=normalize_email(email),
                display_name=display_name.strip() or "Administrator",
                username=pick_free_username(session, display_name.strip() or "admin", email),
                password_hash=hash_password(password),
                role=UserRole.ADMIN.value,
                ui_language=UiLanguage.EN.value,
                is_active=True,
                email_verified_at=datetime.now(UTC),
            )
            users.add(user)
            session.commit()
            print(f"Created administrator: {user.email}")
    finally:
        database.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="StudyMint admin tools")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create-admin", help="Create or promote the first administrator")
    create.add_argument("--email", required=True)
    create.add_argument("--password", required=True)
    create.add_argument("--name", default="Administrator")

    args = parser.parse_args(argv)
    if args.command == "create-admin":
        create_admin(args.email, args.password, args.name)
        return 0
    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
