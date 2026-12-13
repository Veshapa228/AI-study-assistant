"""Notification request/response schemas (FR-NOTIF-1)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: uuid.UUID
    event_type: str
    resource_type: str | None
    resource_id: uuid.UUID | None
    resource_title: str | None
    href: str | None
    read_at: datetime | None
    created_at: datetime
    count: int = 1


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    total: int
    unread_count: int


class UnreadCountOut(BaseModel):
    unread_count: int


class MarkAllReadOut(BaseModel):
    updated: int
