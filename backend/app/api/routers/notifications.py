"""In-app notification endpoints (FR-NOTIF-1)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep
from app.application.notifications import NotificationService
from app.data.models.notification import Notification
from app.schemas.notifications import (
    MarkAllReadOut,
    NotificationListOut,
    NotificationOut,
    UnreadCountOut,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _out(row: Notification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        event_type=row.event_type,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        resource_title=row.resource_title,
        href=row.href,
        read_at=row.read_at,
        created_at=row.created_at,
        count=row.event_count,
    )


@router.get("", response_model=NotificationListOut)
def list_notifications(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationListOut:
    result = NotificationService(session).list_for_user(auth.user.id, limit=limit, offset=offset)
    return NotificationListOut(
        items=[_out(item) for item in result.items],
        total=result.total,
        unread_count=result.unread_count,
    )


@router.get("/unread-count", response_model=UnreadCountOut)
def unread_count(auth: CurrentAuthDep, session: DbSessionDep) -> UnreadCountOut:
    return UnreadCountOut(unread_count=NotificationService(session).unread_count(auth.user.id))


@router.post("/read-all", response_model=MarkAllReadOut)
def mark_all_read(auth: CurrentAuthDep, session: DbSessionDep) -> MarkAllReadOut:
    updated = NotificationService(session).mark_all_read(auth.user.id)
    session.commit()
    return MarkAllReadOut(updated=updated)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
) -> NotificationOut:
    row = NotificationService(session).mark_read(auth.user.id, notification_id)
    session.commit()
    return _out(row)


@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(
    notification_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
) -> None:
    NotificationService(session).delete(auth.user.id, notification_id)
    session.commit()
