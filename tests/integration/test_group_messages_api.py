"""Group conversations and the word filter on messages."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI

from tests.integration.test_documents_api import UserClient
from tests.integration.test_social_api import _befriend, _user
from tests.integration.test_social_api import app as app  # noqa: F401  (fixture)
from tests.integration.test_social_api import uploads_root as uploads_root  # noqa: F401

pytestmark = pytest.mark.integration

API = "/api/v1/social/messages"


@pytest.fixture
def alice(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "alice")


@pytest.fixture
def bob(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "bob")


@pytest.fixture
def carol(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "carol")


@pytest.fixture
def dave(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "dave")


def _group(owner: UserClient, title: str, *members: UserClient) -> dict[str, object]:
    response = owner.post(
        f"{API}/groups",
        json={"title": title, "member_ids": [str(m.user_id) for m in members]},
    )
    assert response.status_code == 201, response.text
    data: dict[str, object] = response.json()
    return data


def _send(client: UserClient, thread_id: str, body: str) -> dict[str, object]:
    response = client.post(f"{API}/threads/{thread_id}/messages", json={"body": body})
    assert response.status_code == 201, response.text
    data: dict[str, object] = response.json()
    return data


def _member_ids(thread: dict[str, object]) -> set[str]:
    members = thread["members"]
    assert isinstance(members, list)
    return {m["id"] for m in members}


def test_group_conversation_flow(
    alice: UserClient, bob: UserClient, carol: UserClient, dave: UserClient
) -> None:
    _befriend(alice, bob)
    _befriend(alice, carol)

    # Only friends can be added.
    refused = alice.post(
        f"{API}/groups", json={"title": "Study", "member_ids": [str(dave.user_id)]}
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["reason"] == "not_friends"

    group = _group(alice, "  Biology   finals ", bob, carol)
    thread_id = str(group["id"])
    assert group["is_group"] is True
    assert group["title"] == "Biology finals"
    assert group["user"] is None
    assert group["owner_id"] == str(alice.user_id)
    assert _member_ids(group) == {str(alice.user_id), str(bob.user_id), str(carol.user_id)}

    # Everyone sees it in their list, even before the first message.
    for client in (bob, carol):
        threads = client.get(f"{API}/threads").json()["items"]
        assert threads[0]["id"] == thread_id
        assert threads[0]["is_group"] is True

    _send(bob, thread_id, "Hi all")
    _send(carol, thread_id, "Hello!")
    assert alice.get(f"{API}/unread-count").json()["unread_count"] == 2
    assert bob.get(f"{API}/unread-count").json()["unread_count"] == 1
    listed = alice.get(f"{API}/threads").json()["items"][0]
    assert listed["unread_count"] == 2
    assert listed["last_message"]["body"] == "Hello!"
    assert alice.post(f"{API}/threads/{thread_id}/read").status_code == 204
    assert alice.get(f"{API}/unread-count").json()["unread_count"] == 0

    # The bell names the group.
    bell = carol.get("/api/v1/notifications").json()["items"]
    assert any(n["resource_id"] == thread_id for n in bell)

    # Outsiders cannot read or post.
    assert dave.get(f"{API}/threads/{thread_id}/messages").status_code == 404
    assert dave.post(f"{API}/threads/{thread_id}/messages", json={"body": "x"}).status_code == 404

    # Any member may add their own friends; new members see none of the old history as unread.
    _befriend(bob, dave)
    added = bob.post(f"{API}/groups/{thread_id}/members", json={"user_ids": [str(dave.user_id)]})
    assert added.status_code == 200, added.text
    assert str(dave.user_id) in _member_ids(added.json())
    assert len(dave.get(f"{API}/threads/{thread_id}/messages").json()["items"]) == 2
    assert dave.get(f"{API}/threads/{thread_id}").json()["unread_count"] == 0

    # Only the owner renames and removes people.
    assert bob.patch(f"{API}/groups/{thread_id}", json={"title": "Mine"}).status_code == 403
    renamed = alice.patch(f"{API}/groups/{thread_id}", json={"title": "Bio crew"})
    assert renamed.json()["title"] == "Bio crew"
    assert bob.delete(f"{API}/groups/{thread_id}/members/{carol.user_id}").status_code == 403
    assert alice.delete(f"{API}/groups/{thread_id}/members/{carol.user_id}").status_code == 204
    assert carol.get(f"{API}/threads/{thread_id}/messages").status_code == 404
    assert all(t["id"] != thread_id for t in carol.get(f"{API}/threads").json()["items"])

    # When the owner leaves, the longest-standing member takes over.
    assert alice.delete(f"{API}/groups/{thread_id}/members/{alice.user_id}").status_code == 204
    assert bob.get(f"{API}/threads/{thread_id}").json()["owner_id"] == str(bob.user_id)

    # The owner can delete the group for everyone.
    assert bob.delete(f"{API}/groups/{thread_id}").status_code == 204
    assert dave.get(f"{API}/threads/{thread_id}").status_code == 404


def test_group_replies_files_and_reports_work(alice: UserClient, bob: UserClient) -> None:
    _befriend(alice, bob)
    thread_id = str(_group(alice, "Pair group", bob)["id"])
    original = _send(bob, thread_id, "Question about chapter 3")
    reply = alice.post(
        f"{API}/threads/{thread_id}/messages",
        json={"body": "Sure", "reply_to_id": original["id"]},
    )
    assert reply.status_code == 201
    assert reply.json()["reply_to"]["id"] == original["id"]
    report = alice.post(f"{API}/{original['id']}/report", json={"reason": "test"})
    assert report.status_code == 204
    # Deleting the group removes its messages and their reports (other tests count reports).
    assert alice.delete(f"{API}/groups/{thread_id}").status_code == 204


def test_blocked_words_are_refused(alice: UserClient, bob: UserClient) -> None:
    _befriend(alice, bob)
    thread = alice.post(f"{API}/threads", json={"user_id": str(bob.user_id)}).json()
    for text in ("you are a b1tch", "f u c k this", "შე ნაბიჭვარო"):
        response = alice.post(f"{API}/threads/{thread['id']}/messages", json={"body": text})
        assert response.status_code == 422, text
        assert response.json()["error"]["details"]["reason"] == "inappropriate_language"
    # Ordinary words that contain a blocked word still go through.
    _send(alice, str(thread["id"]), "Our class assessment is in Scunthorpe, summa cum laude!")

    bad_group = alice.post(
        f"{API}/groups", json={"title": "shit squad", "member_ids": [str(bob.user_id)]}
    )
    assert bad_group.status_code == 422
    bad_bio = alice.patch("/api/v1/profiles/me", json={"bio": "I am a bastard"})
    assert bad_bio.status_code == 422
