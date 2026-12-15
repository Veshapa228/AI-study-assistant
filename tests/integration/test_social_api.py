"""Friends, invite links, blocking and sharing (social, stage 1)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.config.settings import Settings
from app.main import create_app
from tests.integration.test_documents_api import UserClient
from tests.integration.test_study_tools_api import PASSWORD, _ready_subject_document, _sign_in

pytestmark = pytest.mark.integration

ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("social-uploads")


@pytest.fixture
def app(migrated_database: str, uploads_root: Path) -> FastAPI:
    return create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url=migrated_database,
            app_origin=ORIGIN,
            uploads_root=uploads_root,
            embedding_provider="fake",
            chat_provider="fake",
            web_search_provider="fake",
        )
    )


def _user(app: FastAPI, label: str) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, label)
        yield client


@pytest.fixture
def alice(app: FastAPI) -> Iterator[UserClient]:
    yield from _user(app, "alice")


@pytest.fixture
def bob(app: FastAPI) -> Iterator[UserClient]:
    yield from _user(app, "bob")


@pytest.fixture
def carol(app: FastAPI) -> Iterator[UserClient]:
    yield from _user(app, "carol")


def _username(client: UserClient, prefix: str) -> str:
    # Digits only after the prefix: hex suffixes can randomly contain banned substrings.
    name = f"{prefix}_{uuid.uuid4().int % 10**8:08d}"
    response = client.put("/api/v1/social/profile/username", json={"username": f"@{name.upper()}"})
    assert response.status_code == 200, response.text
    assert response.json()["username"] == name
    return name


def _befriend(a: UserClient, b: UserClient) -> None:
    b_name = _username(b, "fr")
    request = a.post("/api/v1/social/friend-requests", json={"username": b_name})
    assert request.status_code == 201, request.text
    accept = b.post(f"/api/v1/social/friend-requests/{request.json()['friendship_id']}/accept")
    assert accept.status_code == 200, accept.text


def test_username_rules(alice: UserClient, bob: UserClient) -> None:
    for bad in ("ab", "1abc", "has space", "admin", "x" * 31, "ümlaut"):
        response = alice.put("/api/v1/social/profile/username", json={"username": bad})
        assert response.status_code == 422, bad
        reason = response.json()["error"]["details"]["reason"]
        assert reason in ("username_format", "username_reserved"), bad
    name = _username(alice, "alice")
    taken = bob.put("/api/v1/social/profile/username", json={"username": name})
    assert taken.status_code == 409
    assert taken.json()["error"]["details"]["reason"] == "username_taken"


def test_search_never_exposes_email(alice: UserClient, bob: UserClient) -> None:
    bob_name = _username(bob, "searchme")
    results = alice.get("/api/v1/social/users/search", params={"q": bob_name[:10]})
    assert results.status_code == 200
    items = results.json()["items"]
    assert [item["username"] for item in items] == [bob_name]
    assert set(items[0]) == {"id", "display_name", "username", "avatar_url"}
    # The searcher never finds themself, and one letter is too short to search.
    alice_name = _username(alice, "searchme")
    names = [
        i["username"]
        for i in alice.get("/api/v1/social/users/search", params={"q": "searchme"}).json()["items"]
    ]
    assert alice_name not in names
    assert alice.get("/api/v1/social/users/search", params={"q": "s"}).json()["items"] == []


def test_friend_request_flow(alice: UserClient, bob: UserClient) -> None:
    bob_name = _username(bob, "bob")
    sent = alice.post("/api/v1/social/friend-requests", json={"username": bob_name})
    assert sent.status_code == 201
    again = alice.post("/api/v1/social/friend-requests", json={"username": bob_name})
    assert again.json()["error"]["details"]["reason"] == "request_pending"

    lists = bob.get("/api/v1/social/friends").json()
    assert len(lists["incoming"]) == 1 and lists["friends"] == []
    notifications = bob.get("/api/v1/notifications").json()["items"]
    assert notifications[0]["event_type"] == "friend_request"

    # Alice cannot accept her own request.
    friendship_id = sent.json()["friendship_id"]
    assert alice.post(f"/api/v1/social/friend-requests/{friendship_id}/accept").status_code == 404
    assert bob.post(f"/api/v1/social/friend-requests/{friendship_id}/accept").status_code == 200
    assert len(alice.get("/api/v1/social/friends").json()["friends"]) == 1
    assert alice.get("/api/v1/notifications").json()["items"][0]["event_type"] == (
        "friend_accepted"
    )

    # Unfriend from either side.
    assert alice.delete(f"/api/v1/social/friendships/{friendship_id}").status_code == 204
    assert bob.get("/api/v1/social/friends").json()["friends"] == []


def test_request_back_accepts(alice: UserClient, bob: UserClient) -> None:
    alice_name = _username(alice, "alice")
    bob_name = _username(bob, "bob")
    assert (
        alice.post("/api/v1/social/friend-requests", json={"username": bob_name}).status_code == 201
    )
    back = bob.post("/api/v1/social/friend-requests", json={"username": alice_name})
    assert back.status_code == 201
    assert len(bob.get("/api/v1/social/friends").json()["friends"]) == 1


def test_invite_link(alice: UserClient, bob: UserClient) -> None:
    code = alice.get("/api/v1/social/profile").json()["invite_code"]
    assert alice.get(f"/api/v1/social/invites/{code}").json()["relation"] == "self"
    assert (
        alice.post(f"/api/v1/social/invites/{code}/accept").json()["error"]["details"]["reason"]
        == "own_invite"
    )

    info = bob.get(f"/api/v1/social/invites/{code}")
    assert info.status_code == 200
    assert info.json()["relation"] == "none"
    assert "email" not in info.json()["user"]
    assert bob.post(f"/api/v1/social/invites/{code}/accept").status_code == 200
    assert bob.get(f"/api/v1/social/invites/{code}").json()["relation"] == "friends"

    # A new link replaces the old one.
    new_code = alice.post("/api/v1/social/profile/invite-code").json()["invite_code"]
    assert new_code != code
    assert bob.get(f"/api/v1/social/invites/{code}").status_code == 404


def test_block_hides_users(alice: UserClient, bob: UserClient) -> None:
    _befriend(alice, bob)
    bob_id = bob.user_id
    assert alice.post("/api/v1/social/blocks", json={"user_id": str(bob_id)}).status_code == 204
    assert alice.get("/api/v1/social/friends").json()["friends"] == []

    bob_profile = bob.get("/api/v1/social/profile").json()
    alice_code = alice.get("/api/v1/social/profile").json()["invite_code"]
    alice_name = _username(alice, "blocker")
    # Bob can no longer find, request or use Alice's link: it looks like she does not exist.
    assert bob.get("/api/v1/social/users/search", params={"q": alice_name}).json()["items"] == []
    assert (
        bob.post("/api/v1/social/friend-requests", json={"username": alice_name}).status_code == 404
    )
    assert bob.get(f"/api/v1/social/invites/{alice_code}").status_code == 404
    assert bob_profile["username"] in [
        u["username"] for u in alice.get("/api/v1/social/blocks").json()["items"]
    ]
    assert alice.delete(f"/api/v1/social/blocks/{bob_id}").status_code == 204
    assert alice.get("/api/v1/social/blocks").json()["items"] == []


def test_share_copies_and_isolation(alice: UserClient, bob: UserClient, carol: UserClient) -> None:
    _befriend(alice, bob)
    subject_id, document_id = _ready_subject_document(alice)
    quiz = alice.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 3},
    ).json()
    deck = alice.post(
        "/api/v1/decks",
        json={"subject_id": subject_id, "document_id": document_id, "card_count": 4},
    ).json()
    note = alice.post(
        "/api/v1/notes", json={"subject_id": subject_id, "document_id": document_id}
    ).json()

    # Only friends can receive, and only your own items can be shared.
    stranger = alice.post(
        "/api/v1/social/shares",
        json={"item_type": "quiz", "item_id": quiz["id"], "recipient_ids": [str(carol.user_id)]},
    )
    assert stranger.status_code == 404
    not_mine = bob.post(
        "/api/v1/social/shares",
        json={"item_type": "quiz", "item_id": quiz["id"], "recipient_ids": [str(alice.user_id)]},
    )
    assert not_mine.status_code == 404

    for item_type, item in (("quiz", quiz), ("deck", deck), ("note", note)):
        sent = alice.post(
            "/api/v1/social/shares",
            json={
                "item_type": item_type,
                "item_id": item["id"],
                "recipient_ids": [str(bob.user_id)],
                "message": "For Friday",
            },
        )
        assert sent.status_code == 201, sent.text
        assert sent.json()["sent"] == 1

    inbox = bob.get("/api/v1/social/shares").json()["items"]
    assert {i["item_type"] for i in inbox} == {"quiz", "deck", "note"}
    assert all(i["message"] == "For Friday" for i in inbox)
    quiz_share = next(i for i in inbox if i["item_type"] == "quiz")
    assert quiz_share["item_count"] == 3
    # Carol cannot see or accept Bob's shares.
    assert carol.post(f"/api/v1/social/shares/{quiz_share['id']}/accept").status_code == 404

    saved = {}
    for item in inbox:
        response = bob.post(f"/api/v1/social/shares/{item['id']}/accept")
        assert response.status_code == 200, response.text
        saved[item["item_type"]] = response.json()["item_id"]
    assert bob.get("/api/v1/social/shares").json()["items"] == []

    copy = bob.get(f"/api/v1/quizzes/{saved['quiz']}").json()
    assert len(copy["questions"]) == 3
    assert bob.get(f"/api/v1/decks/{saved['deck']}").json()["card_count"] == 4
    assert bob.get(f"/api/v1/notes/{saved['note']}").status_code == 200
    subjects = bob.get("/api/v1/subjects").json()["items"]
    assert [s["name"] for s in subjects] == ["Shared with me"]

    # The copy is Bob's own: deleting Alice's original does not touch it.
    assert alice.delete(f"/api/v1/quizzes/{quiz['id']}").status_code == 204
    assert bob.get(f"/api/v1/quizzes/{saved['quiz']}").status_code == 200

    # Dismissing removes a share without saving it.
    alice.post(
        "/api/v1/social/shares",
        json={"item_type": "deck", "item_id": deck["id"], "recipient_ids": [str(bob.user_id)]},
    )
    share_id = bob.get("/api/v1/social/shares").json()["items"][0]["id"]
    assert bob.delete(f"/api/v1/social/shares/{share_id}").status_code == 204
    assert bob.get("/api/v1/social/shares").json()["items"] == []

    # After switching to Georgian, new copies still go to the same "Shared with me" subject.
    assert bob.patch("/api/v1/account/profile", json={"ui_language": "ka"}).status_code == 200
    alice.post(
        "/api/v1/social/shares",
        json={"item_type": "note", "item_id": note["id"], "recipient_ids": [str(bob.user_id)]},
    )
    share_id = bob.get("/api/v1/social/shares").json()["items"][0]["id"]
    assert bob.post(f"/api/v1/social/shares/{share_id}/accept").status_code == 200
    subjects = bob.get("/api/v1/subjects").json()["items"]
    assert [s["name"] for s in subjects] == ["Shared with me"]


def test_username_can_be_chosen_when_registering(app: FastAPI, alice: UserClient) -> None:
    taken = _username(alice, "taken")
    with UserClient(app) as client:
        base = {"password": PASSWORD, "display_name": "New Person", "accept_terms": True}
        clash = client.post(
            "/api/v1/auth/register",
            json={**base, "email": f"a-{uuid.uuid4().hex[:8]}@example.com", "username": taken},
        )
        assert clash.status_code == 409
        assert clash.json()["error"]["details"]["reason"] == "username_taken"
        bad = client.post(
            "/api/v1/auth/register",
            json={**base, "email": f"b-{uuid.uuid4().hex[:8]}@example.com", "username": "1x"},
        )
        assert bad.status_code == 422
        assert bad.json()["error"]["details"]["field"] == "username"
        name = f"new_{uuid.uuid4().hex[:8]}"
        ok = client.post(
            "/api/v1/auth/register",
            json={**base, "email": f"c-{uuid.uuid4().hex[:8]}@example.com", "username": f"@{name}"},
        )
        assert ok.status_code == 201, ok.text
    found = alice.get("/api/v1/social/users/search", params={"q": name}).json()["items"]
    assert [u["username"] for u in found] == [name]


def test_registration_requires_terms_and_always_sets_a_username(app: FastAPI) -> None:
    with UserClient(app) as client:
        base = {"password": PASSWORD, "display_name": "Ana Kapanadze"}
        refused = client.post(
            "/api/v1/auth/register",
            json={**base, "email": f"t-{uuid.uuid4().hex[:8]}@example.com"},
        )
        assert refused.status_code == 422
        assert refused.json()["error"]["details"]["reason"] == "terms_required"

        # Without a chosen username, a free one is made from the display name.
        first = client.post(
            "/api/v1/auth/register",
            json={**base, "accept_terms": True, "email": f"u-{uuid.uuid4().hex[:8]}@example.com"},
        )
        second = client.post(
            "/api/v1/auth/register",
            json={**base, "accept_terms": True, "email": f"v-{uuid.uuid4().hex[:8]}@example.com"},
        )
        assert first.status_code == 201 and second.status_code == 201
        names = {first.json()["user"]["username"], second.json()["user"]["username"]}
        assert len(names) == 2
        assert all(name.startswith("ana_kapanadze") for name in names)


def test_username_availability_check(app: FastAPI, alice: UserClient) -> None:
    taken = _username(alice, "check")
    with UserClient(app) as client:
        url = "/api/v1/auth/username-available"
        busy = client.get(url, params={"username": taken.upper()}).json()
        assert busy == {"username": taken, "available": False, "reason": "username_taken"}
        free = client.get(url, params={"username": f"free_{uuid.uuid4().hex[:8]}"}).json()
        assert free["available"] is True
        assert client.get(url, params={"username": "9lives"}).json()["reason"] == "username_format"
        assert client.get(url, params={"username": "admin"}).json()["reason"] == "username_reserved"
