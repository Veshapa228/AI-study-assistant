"""In-app notification ORM model (FR-NOTIF-1)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin
from app.domain.enums import NotificationEventType


def _values(enum: type[NotificationEventType]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Notification(CreatedAtMixin, Base):
    """Private per-user notification for document/study-tool outcomes."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            f"event_type IN ({_values(NotificationEventType)})",
            name="notification_event_type_values",
        ),
        Index("ix_notifications_user_id_created_at", "user_id", "created_at"),
        Index(
            "ix_notifications_user_id_unread",
            "user_id",
            postgresql_where=text("read_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(40))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    resource_title: Mapped[str | None] = mapped_column(String(200))
    href: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # How many events this entry stands for (messages from one person since it was read).
    event_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
