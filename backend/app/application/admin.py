"""Administrator account management (FR-ADMIN-1, FR-ADMIN-2)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.data.models.user import AdminRoleChange, User
from app.data.repositories.sessions import SessionRepository
from app.data.repositories.users import UserFilter, UserRepository
from app.domain.enums import UserRole
from app.domain.exceptions import NotFoundError, PermissionDeniedError, ValidationError


class AdminService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)

    def list_users(
        self,
        *,
        limit: int,
        offset: int,
        query: str | None = None,
        user_filter: UserFilter = "all",
    ) -> tuple[list[User], int]:
        return self._users.list_users(
            limit=limit, offset=offset, query=query, user_filter=user_filter
        )

    def usage_summary(self) -> dict[str, int]:
        return self._users.usage_summary()

    def set_active(self, *, actor: User, target_id: uuid.UUID, is_active: bool) -> User:
        target = self._require_target(target_id)
        if target.id == actor.id and not is_active:
            raise ValidationError(
                "You cannot disable your own account.", details={"reason": "own_account"}
            )
        target.is_active = is_active
        if is_active:
            target.banned_until = None  # enabling also lifts a temporary ban
        else:
            self._sessions.delete_all_for_user(target.id)
        return target

    def ban(self, *, actor: User, target_id: uuid.UUID, days: int | None) -> User:
        """Ban for a number of days, or permanently (days=None), and sign the person out."""
        target = self._require_target(target_id)
        if target.id == actor.id:
            raise ValidationError("You cannot ban yourself.", details={"reason": "own_account"})
        if target.role == UserRole.ADMIN.value:
            raise ValidationError(
                "Remove administrator access before banning this account.",
                details={"reason": "ban_admin"},
            )
        if days is None:
            target.is_active = False
            target.banned_until = None
        else:
            target.banned_until = datetime.now(UTC) + timedelta(days=days)
        self._sessions.delete_all_for_user(target.id)
        return target

    def delete_user(self, *, actor: User, target_id: uuid.UUID) -> None:
        target = self._require_target(target_id)
        if target.id == actor.id:
            raise ValidationError(
                "You cannot delete your own account from the admin panel.",
                details={"reason": "own_account"},
            )
        if target.role == UserRole.ADMIN.value and self._users.count_admins() <= 1:
            raise ValidationError(
                "Cannot delete the last remaining administrator.",
                details={"reason": "last_admin_target"},
            )
        self._users.delete(target)

    def set_role(
        self,
        *,
        actor: User,
        target_id: uuid.UUID,
        role: UserRole,
    ) -> User:
        target = self._require_target(target_id)
        if target.id == actor.id:
            raise ValidationError(
                "You cannot change your own role.", details={"reason": "own_account"}
            )
        old_role = UserRole(target.role)
        if old_role is role:
            return target
        if old_role is UserRole.ADMIN and role is UserRole.USER and self._users.count_admins() <= 1:
            raise ValidationError(
                "Cannot demote the last remaining administrator.",
                details={"reason": "last_admin_target"},
            )
        self._users.set_role(target, role=role)
        self._session.add(
            AdminRoleChange(
                actor_user_id=actor.id,
                target_user_id=target.id,
                old_role=old_role.value,
                new_role=role.value,
            )
        )
        return target

    def _require_target(self, target_id: uuid.UUID) -> User:
        target = self._users.get_by_id(target_id)
        if target is None:
            raise NotFoundError("User not found.")
        return target


def require_admin(user: User) -> None:
    if user.role != UserRole.ADMIN.value:
        raise PermissionDeniedError("Administrator access required.")
