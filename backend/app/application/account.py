"""Account self-service use cases (FR-AUTH-6, FR-I18N-1)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.data.models.user import User
from app.data.repositories.sessions import SessionRepository
from app.data.repositories.users import UserRepository
from app.domain.enums import UiLanguage, UserRole
from app.domain.exceptions import ConflictError, InvalidCurrentPasswordError, ValidationError
from app.domain.word_filter import ensure_clean
from app.security.passwords import hash_password, validate_password_strength, verify_password


class AccountService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)

    def change_password(self, user: User, *, current_password: str, new_password: str) -> None:
        # Accounts created with Google have no password of their own yet: they set one here
        # without a "current password", since they are already signed in.
        if user.has_password and not verify_password(user.password_hash, current_password):
            raise InvalidCurrentPasswordError("Current password is incorrect.")
        validate_password_strength(new_password, min_length=self._settings.password_min_length)
        if user.has_password and current_password == new_password:
            raise ValidationError(
                "The new password must be different from the current password.",
                details={"field": "new_password"},
            )
        self._users.set_password_hash(user, hash_password(new_password))
        self._sessions.delete_all_for_user(user.id)

    def update_profile(
        self,
        user: User,
        *,
        display_name: str | None = None,
        ui_language: UiLanguage | None = None,
    ) -> User:
        cleaned_name = None
        if display_name is not None:
            cleaned_name = display_name.strip()
            if not cleaned_name or len(cleaned_name) > 100:
                raise ValidationError(
                    "Display name must be between 1 and 100 characters.",
                    details={"field": "display_name"},
                )
            ensure_clean(cleaned_name, field="display_name")
        self._users.update_profile(
            user,
            display_name=cleaned_name,
            ui_language=ui_language.value if ui_language is not None else None,
        )
        return user

    def delete_account(self, user: User, *, password: str) -> None:
        if user.has_password and not verify_password(user.password_hash, password):
            raise InvalidCurrentPasswordError("Current password is incorrect.")
        # The admin panel refuses to delete the last administrator; self-deletion must too,
        # or the installation is left without anyone who can manage it.
        if user.role == UserRole.ADMIN.value and self._users.count_admins() <= 1:
            raise ConflictError(
                "You are the only administrator. Make another user an administrator "
                "before deleting your account.",
                details={"reason": "last_admin"},
            )
        # Cascades remove sessions, tokens, and (later) user-owned content.
        self._users.delete(user)
