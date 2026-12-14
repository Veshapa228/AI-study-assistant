"""How a user is shown to other people in API responses."""

from __future__ import annotations

from app.data.models.user import User
from app.schemas.social import PublicUserOut

API_PREFIX = "/api/v1"


def avatar_url(user: User) -> str | None:
    """The profile picture's address; it changes whenever a new picture is uploaded."""
    if user.avatar_id is None:
        return None
    return f"{API_PREFIX}/profiles/{user.id}/avatar/{user.avatar_id}"


def public_user(user: User) -> PublicUserOut:
    return PublicUserOut(
        id=user.id,
        display_name=user.display_name,
        username=user.username,
        avatar_url=avatar_url(user),
    )
