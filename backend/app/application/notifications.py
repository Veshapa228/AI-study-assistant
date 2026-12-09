"""In-app notifications for document processing and study tools (FR-NOTIF-1)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.data.models.notification import Notification
from app.domain.enums import NotificationEventType
from app.domain.exceptions import NotFoundError


@dataclass(frozen=True, slots=True)
class NotificationList:
    items: list[Notification]
    total: int
    unread_count: int


class NotificationService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        user_id: uuid.UUID,
        event_type: NotificationEventType,
        *,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
        resource_title: str | None = None,
        href: str | None = None,
    ) -> Notification:
        row = Notification(
            user_id=user_id,
            event_type=event_type.value,
            resource_type=resource_type,
            resource_id=resource_id,
            resource_title=resource_title[:200] if resource_title else None,
            href=href[:300] if href else None,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def create_committed(
        self,
        user_id: uuid.UUID,
        event_type: NotificationEventType,
        *,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
        resource_title: str | None = None,
        href: str | None = None,
    ) -> None:
        """Persist a notification in its own transaction (survives request rollback)."""
        bind = self._session.get_bind()
        with Session(bind) as notify_session:
            NotificationService(notify_session).create(
                user_id,
                event_type,
                resource_type=resource_type,
                resource_id=resource_id,
                resource_title=resource_title,
                href=href,
            )
            notify_session.commit()

    def purge_expired(self, *, retention_days: int) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)
        result = self._session.execute(delete(Notification).where(Notification.created_at < cutoff))
        return int(getattr(result, "rowcount", 0) or 0)

    def list_for_user(self, user_id: uuid.UUID, *, limit: int, offset: int) -> NotificationList:
        items = list(
            self._session.scalars(
                select(Notification)
                .where(Notification.user_id == user_id)
                .order_by(Notification.created_at.desc(), Notification.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        total = int(
            self._session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == user_id)
            )
            or 0
        )
        return NotificationList(items=items, total=total, unread_count=self.unread_count(user_id))

    def unread_count(self, user_id: uuid.UUID) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            )
            or 0
        )

    def mark_read(self, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification:
        row = self._session.scalars(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        ).first()
        if row is None:
            raise NotFoundError("Notification not found.")
        if row.read_at is None:
            row.read_at = datetime.now(UTC)
        return row

    def mark_all_read(self, user_id: uuid.UUID) -> int:
        result = self._session.execute(
            update(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            .values(read_at=datetime.now(UTC))
        )
        return int(getattr(result, "rowcount", 0) or 0)

    def delete(self, user_id: uuid.UUID, notification_id: uuid.UUID) -> None:
        row = self._session.scalars(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        ).first()
        if row is None:
            raise NotFoundError("Notification not found.")
        self._session.delete(row)
