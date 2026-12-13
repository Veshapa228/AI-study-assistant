"""Direct messages between friends and report moderation (social, stage 2)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from app.data.models.user import User
from app.domain.enums import UserRole
from tests.integration.test_documents_api import ORIGIN, UserClient
from tests.integration.test_social_api import _befriend, _user
from tests.integration.test_social_api import app as app  # noqa: F401  (fixture)
from tests.integration.test_social_api import uploads_root as uploads_root  # noqa: F401
from tests.integration.test_study_tools_api import PASSWORD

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
    assert notes[0]["count"] == 2
    assert message_notes(alice) == []  # your own messages never notify you

    # Reading the conversation clears the entry; the next message reuses it, counting from 1.
    assert bob.post(f"{API}/threads/{thread}/read").status_code == 204
    assert all(n["read_at"] is not None for n in message_notes(bob))
    alice.post(f"{API}/threads/{thread}/messages", json={"body": "ping"})
    notes = message_notes(bob)
    assert len(notes) == 1
    assert notes[0]["read_at"] is None
    assert notes[0]["count"] == 1


PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
    b"\x00\x00\x00IEND\xaeB`\x82"
)


def test_replies_quote_the_original_message(
    alice: UserClient, bob: UserClient, carol: UserClient
) -> None:
    _befriend(alice, bob)
    _befriend(alice, carol)
    thread_id = _thread(alice, bob)
    question = _send(alice, thread_id, "Did you finish the notes?")
    answer = bob.post(
        f"{API}/threads/{thread_id}/messages",
        json={"body": "Yes, sharing now", "reply_to_id": question["id"]},
    )
    assert answer.status_code == 201, answer.text
    assert answer.json()["reply_to"] == {
        "id": question["id"],
        "sender_id": str(alice.user_id),
        "body": "Did you finish the notes?",
        "deleted": False,
        "attachment_name": None,
    }
    # The quote follows the original: deleting it leaves only a placeholder.
    assert alice.delete(f"{API}/{question['id']}").status_code == 200
    listed = alice.get(f"{API}/threads/{thread_id}/messages").json()["items"]
    assert listed[-1]["reply_to"]["deleted"] is True
    assert listed[-1]["reply_to"]["body"] == ""
    # Deleting the reply itself drops the quote too.
    assert bob.delete(f"{API}/{answer.json()['id']}").json()["reply_to"] is None

    # A reply must point at a message of the same conversation.
    other_thread = _thread(alice, carol)
    stray = alice.post(
        f"{API}/threads/{other_thread}/messages",
        json={"body": "hm", "reply_to_id": answer.json()["id"]},
    )
    assert stray.status_code == 404


def test_photos_and_files_reach_only_the_conversation(
    alice: UserClient,
    bob: UserClient,
    carol: UserClient,
    uploads_root: Path,  # noqa: F811
) -> None:
    _befriend(alice, bob)
    _befriend(alice, carol)
    thread_id = _thread(alice, bob)
    sent = alice.post(
        f"{API}/threads/{thread_id}/attachments",
        files={"file": ("../../cells.png", PNG, "text/html")},  # name and claimed type ignored
        data={"body": "Diagram from class"},
    )
    assert sent.status_code == 201, sent.text
    message = sent.json()
    attachment = message["attachment"]
    assert message["body"] == "Diagram from class"
    assert attachment["name"] == "cells.png"
    assert attachment["content_type"] == "image/png"
    assert attachment["is_image"] is True
    assert attachment["size"] == len(PNG)

    download = bob.get(attachment["url"])
    assert download.status_code == 200
    assert download.content == PNG
    assert download.headers["content-type"] == "image/png"
    assert download.headers["content-disposition"].startswith("inline;")
    assert "sandbox" in download.headers["content-security-policy"]
    assert carol.get(attachment["url"]).status_code == 404  # not in the conversation

    # A file without a caption is fine; it is offered as a download, not shown.
    pdf = bob.post(
        f"{API}/threads/{thread_id}/attachments",
        files={"file": ("notes.pdf", b"%PDF-1.4\n%test\n", "application/pdf")},
    )
    assert pdf.status_code == 201, pdf.text
    pdf_url = pdf.json()["attachment"]["url"]
    assert alice.get(pdf_url).headers["content-disposition"].startswith("attachment;")

    # Web pages, SVG images and unknown files are refused whatever their name says.
    for name, data in (
        ("page.html", b"<html><script>alert(1)</script></html>"),
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>"),
        ("fake.png", b"MZ\x90\x00 not really a picture"),
    ):
        refused = alice.post(
            f"{API}/threads/{thread_id}/attachments", files={"file": (name, data, "image/png")}
        )
        assert refused.status_code == 422, name
        assert refused.json()["error"]["details"]["reason"] == "attachment_type"

    # Deleting the message removes the stored file as well.
    stored = list(uploads_root.rglob("attachments/*"))
    assert len(stored) == 2
    assert alice.delete(f"{API}/{message['id']}").json()["attachment"] is None
    assert bob.get(attachment["url"]).status_code == 404
    assert len(list(uploads_root.rglob("attachments/*"))) == 1


def test_daily_attachment_allowance(
    alice: UserClient, bob: UserClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.application import messages as messages_module

    monkeypatch.setattr(messages_module, "ATTACHMENT_BYTES_PER_DAY", len(PNG) + 10)
    _befriend(alice, bob)
    thread_id = _thread(alice, bob)
    url = f"{API}/threads/{thread_id}/attachments"
    assert alice.post(url, files={"file": ("a.png", PNG, "image/png")}).status_code == 201
    over = alice.post(url, files={"file": ("b.png", PNG, "image/png")})
    assert over.status_code == 429
    assert over.json()["error"]["details"]["reason"] == "attachment_quota"


def _make_admin(app: FastAPI, client: UserClient) -> None:  # noqa: F811
    with app.state.database.session_factory() as session:
        session.execute(
            update(User).where(User.id == client.user_id).values(role=UserRole.ADMIN.value)
        )
        session.commit()


def _report(alice: UserClient, bob: UserClient, body: str) -> str:
    """Alice sends Bob a message, Bob reports it; returns the report id (Bob is admin)."""
    thread_id = _thread(alice, bob)
    message = _send(alice, thread_id, body)
    assert bob.post(f"{API}/{message['id']}/report", json={}).status_code == 204
    reports = bob.get("/api/v1/admin/message-reports").json()["items"]
    return str(next(r["id"] for r in reports if r["message"]["id"] == message["id"]))


def _login(app: FastAPI, email: str) -> object:  # noqa: F811
    from fastapi.testclient import TestClient

    with TestClient(app) as fresh:
        return fresh.post(
            "/api/v1/auth/login",
            json={"email": email, "password": PASSWORD},
            headers={"Origin": ORIGIN},
        )


def test_ban_from_a_report_signs_the_sender_out(
    app: FastAPI,  # noqa: F811
    alice: UserClient,
    bob: UserClient,
) -> None:
    _befriend(alice, bob)
    _make_admin(app, bob)
    email = alice.get("/api/v1/auth/me").json()["user"]["email"]
    report_id = _report(alice, bob, "spam spam")

    banned = bob.post(
        f"/api/v1/admin/message-reports/{report_id}/resolve",
        json={"action": "ban_sender", "ban_days": 7},
    )
    assert banned.status_code == 204, banned.text
    assert bob.get("/api/v1/admin/message-reports").json()["items"] == []
    assert alice.get("/api/v1/auth/me").status_code == 401  # signed out at once

    login = _login(app, email)
    assert login.status_code == 401  # type: ignore[attr-defined]
    details = login.json()["error"]["details"]  # type: ignore[attr-defined]
    assert details["reason"] == "account_banned"
    assert details["banned_until"]

    # The admin list shows the ban; lifting it lets them back in.
    users = bob.get("/api/v1/admin/users?limit=100").json()["items"]
    row = next(u for u in users if u["id"] == str(alice.user_id))
    assert row["banned_until"] is not None and row["is_active"] is True
    lifted = bob.patch(f"/api/v1/admin/users/{alice.user_id}", json={"is_active": True})
    assert lifted.status_code == 200
    assert lifted.json()["banned_until"] is None
    assert _login(app, email).status_code == 200  # type: ignore[attr-defined]


def test_permanent_ban_and_ban_rules(
    app: FastAPI,  # noqa: F811
    alice: UserClient,
    bob: UserClient,
) -> None:
    _make_admin(app, bob)
    assert bob.post(f"/api/v1/admin/users/{bob.user_id}/ban", json={"days": 1}).status_code == 422
    assert bob.post(f"/api/v1/admin/users/{alice.user_id}/ban", json={"days": 3}).status_code == 422
    assert alice.post(f"/api/v1/admin/users/{bob.user_id}/ban", json={}).status_code == 403

    permanent = bob.post(f"/api/v1/admin/users/{alice.user_id}/ban", json={"days": None})
    assert permanent.status_code == 200
    assert permanent.json()["is_active"] is False
    assert alice.get("/api/v1/auth/me").status_code == 401

    _make_admin(app, alice)
    refused = bob.post(f"/api/v1/admin/users/{alice.user_id}/ban", json={"days": 1})
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["reason"] == "ban_admin"


def test_delete_account_from_a_report(
    app: FastAPI,  # noqa: F811
    alice: UserClient,
    bob: UserClient,
) -> None:
    _befriend(alice, bob)
    _make_admin(app, bob)
    report_id = _report(alice, bob, "very rude")
    deleted = bob.post(
        f"/api/v1/admin/message-reports/{report_id}/resolve", json={"action": "delete_account"}
    )
    assert deleted.status_code == 204, deleted.text
    assert alice.get("/api/v1/auth/me").status_code == 401
    assert bob.get("/api/v1/admin/message-reports").json()["items"] == []
    users = bob.get("/api/v1/admin/users?limit=100").json()["items"]
    assert all(u["id"] != str(alice.user_id) for u in users)
