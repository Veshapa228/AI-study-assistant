"""Direct messages between friends and report moderation (social, stage 2)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from app.data.models.user import User
from app.domain.enums import UserRole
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


def _thread(a: UserClient, b: UserClient) -> str:
    response = a.post(f"{API}/threads", json={"user_id": str(b.user_id)})
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def _send(client: UserClient, thread_id: str, body: str) -> dict[str, object]:
    response = client.post(f"{API}/threads/{thread_id}/messages", json={"body": body})
    assert response.status_code == 201, response.text
    data: dict[str, object] = response.json()
    return data


def test_only_friends_can_message(alice: UserClient, carol: UserClient) -> None:
    response = alice.post(f"{API}/threads", json={"user_id": str(carol.user_id)})
    assert response.status_code == 404


def test_conversation_flow(alice: UserClient, bob: UserClient, carol: UserClient) -> None:
    _befriend(alice, bob)
    thread_id = _thread(alice, bob)
    assert _thread(bob, alice) == thread_id  # one thread per pair

    first = _send(alice, thread_id, "  Hi Bob!  ")
    assert first["body"] == "Hi Bob!"
    _send(alice, thread_id, "Ready for the test?")

    assert bob.get(f"{API}/unread-count").json()["unread_count"] == 2
    assert alice.get(f"{API}/unread-count").json()["unread_count"] == 0
    threads = bob.get(f"{API}/threads").json()["items"]
    assert threads[0]["unread_count"] == 2
    assert threads[0]["last_message"]["body"] == "Ready for the test?"
    assert threads[0]["user"]["id"] == str(alice.user_id)

    # Polling with `after` returns only newer messages.
    all_messages = bob.get(f"{API}/threads/{thread_id}/messages").json()["items"]
    assert [m["body"] for m in all_messages] == ["Hi Bob!", "Ready for the test?"]
    newer = bob.get(
        f"{API}/threads/{thread_id}/messages", params={"after": all_messages[0]["id"]}
    ).json()["items"]
    assert [m["body"] for m in newer] == ["Ready for the test?"]

    assert bob.post(f"{API}/threads/{thread_id}/read").status_code == 204
    assert bob.get(f"{API}/unread-count").json()["unread_count"] == 0

    # Outsiders cannot read the thread.
    assert carol.get(f"{API}/threads/{thread_id}/messages").status_code == 404
    assert carol.post(f"{API}/threads/{thread_id}/messages", json={"body": "x"}).status_code == 404

    # Empty and over-long messages are refused.
    blank = alice.post(f"{API}/threads/{thread_id}/messages", json={"body": "   "})
    assert blank.json()["error"]["details"]["reason"] == "empty_message"
    long = alice.post(f"{API}/threads/{thread_id}/messages", json={"body": "x" * 2001})
    assert long.json()["error"]["details"]["reason"] == "message_too_long"


def test_delete_unfriend_and_block(alice: UserClient, bob: UserClient) -> None:
    _befriend(alice, bob)
    thread_id = _thread(alice, bob)
    message = _send(alice, thread_id, "oops")
    assert bob.delete(f"{API}/{message['id']}").status_code == 404  # not Bob's message
    deleted = alice.delete(f"{API}/{message['id']}")
    assert deleted.json()["deleted"] is True and deleted.json()["body"] == ""
    assert bob.get(f"{API}/threads/{thread_id}/messages").json()["items"][0]["body"] == ""

    _send(alice, thread_id, "still here")
    friendship_id = alice.get("/api/v1/social/friends").json()["friends"][0]["friendship_id"]
    alice.delete(f"/api/v1/social/friendships/{friendship_id}")
    # History stays, but nobody can send.
    assert len(bob.get(f"{API}/threads/{thread_id}/messages").json()["items"]) == 2
    assert bob.get(f"{API}/threads/{thread_id}").json()["can_send"] is False
    refused = bob.post(f"{API}/threads/{thread_id}/messages", json={"body": "hello?"})
    assert refused.json()["error"]["details"]["reason"] == "not_friends"

    # A block hides the thread from both sides.
    alice.post("/api/v1/social/blocks", json={"user_id": str(bob.user_id)})
    assert bob.get(f"{API}/threads/{thread_id}/messages").status_code == 404
    assert alice.get(f"{API}/threads").json()["items"] == []


def test_report_and_admin_review(app: FastAPI, alice: UserClient, bob: UserClient) -> None:  # noqa: F811
    _befriend(alice, bob)
    thread_id = _thread(alice, bob)
    message = _send(alice, thread_id, "something rude")
    assert alice.post(f"{API}/{message['id']}/report", json={}).status_code == 404  # own message
    assert bob.post(f"{API}/{message['id']}/report", json={"reason": "Rude"}).status_code == 204
    assert bob.post(f"{API}/{message['id']}/report", json={}).status_code == 204  # idempotent

    assert bob.get("/api/v1/admin/message-reports").status_code == 403
    with app.state.database.session_factory() as session:
        session.execute(
            update(User).where(User.id == bob.user_id).values(role=UserRole.ADMIN.value)
        )
        session.commit()
    reports = bob.get("/api/v1/admin/message-reports").json()["items"]
    assert len(reports) == 1
    assert reports[0]["message"]["body"] == "something rude"
    assert reports[0]["reason"] == "Rude"
    assert reports[0]["sender"]["id"] == str(alice.user_id)

    resolved = bob.post(
        f"/api/v1/admin/message-reports/{reports[0]['id']}/resolve",
        json={"action": "delete_message"},
    )
    assert resolved.status_code == 204
    assert bob.get("/api/v1/admin/message-reports").json()["items"] == []
    assert alice.get(f"{API}/threads/{thread_id}/messages").json()["items"][0]["deleted"] is True


def test_messages_show_in_the_bell_once_per_conversation(
    alice: UserClient, bob: UserClient
) -> None:
    _befriend(alice, bob)
    thread = _thread(alice, bob)
    for body in ("hi", "are you there?"):
        assert (
            alice.post(f"{API}/threads/{thread}/messages", json={"body": body}).status_code == 201
        )

    def message_notes(client: UserClient) -> list[dict]:  # type: ignore[type-arg]
        items = client.get("/api/v1/notifications").json()["items"]
        return [i for i in items if i["event_type"] == "message_received"]

    notes = message_notes(bob)
    assert len(notes) == 1  # two messages, one entry
    assert notes[0]["href"] == f"/messages.html?thread={thread}"
    assert notes[0]["read_at"] is None
    assert message_notes(alice) == []  # your own messages never notify you

    # Reading the conversation clears the entry; the next message makes a fresh one.
    assert bob.post(f"{API}/threads/{thread}/read").status_code == 204
    assert all(n["read_at"] is not None for n in message_notes(bob))
    alice.post(f"{API}/threads/{thread}/messages", json={"body": "ping"})
    assert sum(n["read_at"] is None for n in message_notes(bob)) == 1
