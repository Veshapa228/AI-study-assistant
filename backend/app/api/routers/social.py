"""Friends, invite links, blocking and sharing study material (social, stage 1)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep
from app.application.social import FriendEntry, SocialService
from app.data.models.social import SharedItem
from app.data.models.user import User
from app.domain.enums import SharedItemType
from app.schemas.social import (
    BlockedListOut,
    BlockIn,
    FriendListsOut,
    FriendOut,
    FriendRequestIn,
    InviteInfoOut,
    PublicUserOut,
    SavedCopyOut,
    SharedInboxOut,
    SharedItemOut,
    ShareIn,
    ShareSentOut,
    SocialProfileOut,
    UsernameIn,
    UserSearchOut,
)

router = APIRouter(prefix="/social", tags=["social"])


def _user(user: User) -> PublicUserOut:
    return PublicUserOut(id=user.id, display_name=user.display_name, username=user.username)


def _friend(entry: FriendEntry) -> FriendOut:
    return FriendOut(friendship_id=entry.friendship_id, user=_user(entry.user), since=entry.since)


def _item_count(item: SharedItem) -> int:
    payload: dict[str, Any] = item.payload
    if item.item_type == SharedItemType.QUIZ.value:
        return len(payload.get("questions", []))
    if item.item_type == SharedItemType.DECK.value:
        return len(payload.get("cards", []))
    return 1


@router.get("/profile", response_model=SocialProfileOut)
def get_profile(auth: CurrentAuthDep, session: DbSessionDep) -> SocialProfileOut:
    code = SocialService(session).ensure_invite_code(auth.user)
    session.commit()
    return SocialProfileOut(username=auth.user.username, invite_code=code)


@router.put("/profile/username", response_model=SocialProfileOut)
def set_username(body: UsernameIn, auth: CurrentAuthDep, session: DbSessionDep) -> SocialProfileOut:
    service = SocialService(session)
    service.set_username(auth.user, body.username)
    code = service.ensure_invite_code(auth.user)
    session.commit()
    return SocialProfileOut(username=auth.user.username, invite_code=code)


@router.post("/profile/invite-code", response_model=SocialProfileOut)
def reset_invite_code(auth: CurrentAuthDep, session: DbSessionDep) -> SocialProfileOut:
    code = SocialService(session).reset_invite_code(auth.user)
    session.commit()
    return SocialProfileOut(username=auth.user.username, invite_code=code)


@router.get("/invites/{code}", response_model=InviteInfoOut)
def invite_info(code: str, auth: CurrentAuthDep, session: DbSessionDep) -> InviteInfoOut:
    info = SocialService(session).invite_info(auth.user, code[:64])
    return InviteInfoOut.model_validate({"user": _user(info.user), "relation": info.relation})


@router.post("/invites/{code}/accept", response_model=FriendOut)
def accept_invite(code: str, auth: CurrentAuthDep, session: DbSessionDep) -> FriendOut:
    entry = SocialService(session).accept_invite(auth.user, code[:64])
    session.commit()
    return _friend(entry)


@router.get("/users/search", response_model=UserSearchOut)
def search_users(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    q: Annotated[str, Query(max_length=40)] = "",
) -> UserSearchOut:
    return UserSearchOut(items=[_user(u) for u in SocialService(session).search(auth.user, q)])


@router.get("/friends", response_model=FriendListsOut)
def list_friends(auth: CurrentAuthDep, session: DbSessionDep) -> FriendListsOut:
    lists = SocialService(session).list_friends(auth.user)
    return FriendListsOut(
        friends=[_friend(e) for e in lists.friends],
        incoming=[_friend(e) for e in lists.incoming],
        outgoing=[_friend(e) for e in lists.outgoing],
    )


@router.post("/friend-requests", response_model=FriendOut, status_code=status.HTTP_201_CREATED)
def send_friend_request(
    body: FriendRequestIn, auth: CurrentAuthDep, session: DbSessionDep
) -> FriendOut:
    entry = SocialService(session).send_request(auth.user, body.username)
    session.commit()
    return _friend(entry)


@router.post("/friend-requests/{friendship_id}/accept", response_model=FriendOut)
def accept_friend_request(
    friendship_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep
) -> FriendOut:
    entry = SocialService(session).accept_request(auth.user, friendship_id)
    session.commit()
    return _friend(entry)


@router.delete("/friendships/{friendship_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_friendship(
    friendship_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep
) -> None:
    SocialService(session).remove_friendship(auth.user, friendship_id)
    session.commit()


@router.get("/blocks", response_model=BlockedListOut)
def list_blocked(auth: CurrentAuthDep, session: DbSessionDep) -> BlockedListOut:
    return BlockedListOut(items=[_user(u) for u in SocialService(session).list_blocked(auth.user)])


@router.post("/blocks", status_code=status.HTTP_204_NO_CONTENT)
def block_user(body: BlockIn, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    SocialService(session).block(auth.user, body.user_id)
    session.commit()


@router.delete("/blocks/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def unblock_user(user_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    SocialService(session).unblock(auth.user, user_id)
    session.commit()


@router.post("/shares", response_model=ShareSentOut, status_code=status.HTTP_201_CREATED)
def share_item(body: ShareIn, auth: CurrentAuthDep, session: DbSessionDep) -> ShareSentOut:
    sent = SocialService(session).share(
        auth.user,
        item_type=body.item_type,
        item_id=body.item_id,
        recipient_ids=body.recipient_ids,
        message=body.message,
    )
    session.commit()
    return ShareSentOut(sent=sent)


@router.get("/shares", response_model=SharedInboxOut)
def shared_inbox(auth: CurrentAuthDep, session: DbSessionDep) -> SharedInboxOut:
    return SharedInboxOut(
        items=[
            SharedItemOut(
                id=item.id,
                item_type=SharedItemType(item.item_type),
                title=item.title,
                message=item.message,
                item_count=_item_count(item),
                sender=_user(sender),
                created_at=item.created_at,
            )
            for item, sender in SocialService(session).inbox(auth.user)
        ]
    )


@router.post("/shares/{share_id}/accept", response_model=SavedCopyOut)
def accept_share(share_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> SavedCopyOut:
    saved = SocialService(session).accept_share(auth.user, share_id)
    session.commit()
    return SavedCopyOut(
        item_type=SharedItemType(saved.item_type), item_id=saved.item_id, href=saved.href
    )


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def dismiss_share(share_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep) -> None:
    SocialService(session).dismiss_share(auth.user, share_id)
    session.commit()
