"""Friends and sharing request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.enums import SharedItemType


class PublicUserOut(BaseModel):
    """What other people may see about a user: never the email address."""

    id: uuid.UUID
    display_name: str
    username: str | None
    avatar_url: str | None = None


class SocialProfileOut(BaseModel):
    username: str | None
    invite_code: str


class UsernameIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)


class InviteInfoOut(BaseModel):
    user: PublicUserOut
    relation: Literal["self", "friends", "pending", "none"]


class FriendOut(BaseModel):
    friendship_id: uuid.UUID
    user: PublicUserOut
    since: datetime


class FriendListsOut(BaseModel):
    friends: list[FriendOut]
    incoming: list[FriendOut]
    outgoing: list[FriendOut]


class FriendRequestIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)


class UserSearchOut(BaseModel):
    items: list[PublicUserOut]


class BlockIn(BaseModel):
    user_id: uuid.UUID


class BlockedListOut(BaseModel):
    items: list[PublicUserOut]


class ShareIn(BaseModel):
    item_type: SharedItemType
    item_id: uuid.UUID
    recipient_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)
    message: str | None = Field(default=None, max_length=500)


class ShareSentOut(BaseModel):
    sent: int


class SharedItemOut(BaseModel):
    id: uuid.UUID
    item_type: SharedItemType
    title: str
    message: str | None
    item_count: int
    sender: PublicUserOut
    created_at: datetime


class SharedInboxOut(BaseModel):
    items: list[SharedItemOut]


class SavedCopyOut(BaseModel):
    item_type: SharedItemType
    item_id: uuid.UUID
    href: str


class AttachmentOut(BaseModel):
    name: str
    content_type: str
    size: int
    is_image: bool
    url: str


class ReplyPreviewOut(BaseModel):
    """A short quote of the message being answered."""

    id: int
    sender_id: uuid.UUID
    body: str
    deleted: bool
    attachment_name: str | None = None


class MessageOut(BaseModel):
    id: int
    sender_id: uuid.UUID
    body: str
    deleted: bool
    created_at: datetime
    reply_to: ReplyPreviewOut | None = None
    attachment: AttachmentOut | None = None


class ThreadOut(BaseModel):
    id: uuid.UUID
    # The other person in a one-to-one conversation; null for a group.
    user: PublicUserOut | None
    last_message: MessageOut | None
    unread_count: int
    can_send: bool
    is_group: bool = False
    # Groups only: name, owner and everyone in it (you included), oldest member first.
    title: str | None = None
    owner_id: uuid.UUID | None = None
    members: list[PublicUserOut] = Field(default_factory=list)


class ThreadListOut(BaseModel):
    items: list[ThreadOut]


class OpenThreadIn(BaseModel):
    user_id: uuid.UUID


class CreateGroupIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    member_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class RenameGroupIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class AddGroupMembersIn(BaseModel):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class MessageListOut(BaseModel):
    items: list[MessageOut]


class SendMessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    reply_to_id: int | None = None


class ReportMessageIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class UnreadMessagesOut(BaseModel):
    unread_count: int


class MessageReportOut(BaseModel):
    id: uuid.UUID
    message: MessageOut
    sender: PublicUserOut
    reporter: PublicUserOut
    reason: str | None
    report_count: int
    created_at: datetime


class MessageReportListOut(BaseModel):
    items: list[MessageReportOut]


class ResolveReportIn(BaseModel):
    action: Literal["dismiss", "delete_message", "ban_sender", "delete_account"]
    # For ban_sender: 1, 7 or 30 days; leave out for a permanent ban.
    ban_days: Literal[1, 7, 30] | None = None
