"""Public profiles, profile pictures, note PDFs and public note links."""

from __future__ import annotations

import io
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from tests.integration.test_documents_api import UserClient
from tests.integration.test_social_api import _befriend, _user, _username
from tests.integration.test_social_api import app as app  # noqa: F401  (fixture)
from tests.integration.test_social_api import uploads_root as uploads_root  # noqa: F401
from tests.integration.test_study_tools_api import _ready_subject_document

pytestmark = pytest.mark.integration


@pytest.fixture
def alice(app: FastAPI) -> Iterator[UserClient]:
    yield from _user(app, "alice")


@pytest.fixture
def bob(app: FastAPI) -> Iterator[UserClient]:
    yield from _user(app, "bob")


@pytest.fixture
def carol(app: FastAPI) -> Iterator[UserClient]:
    yield from _user(app, "carol")


def _png(width: int = 640, height: int = 480) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (20, 160, 110)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_profile_page_shows_bio_subjects_and_respects_visibility(
    alice: UserClient, bob: UserClient, carol: UserClient
) -> None:
    alice_name = _username(alice, "pa")
    subject_id, _ = _ready_subject_document(alice)
    hidden = alice.post("/api/v1/subjects", json={"name": "Private hobby"}).json()["id"]

    mine = alice.get("/api/v1/profiles/me")
    assert mine.status_code == 200, mine.text
    assert mine.json()["visibility"] == "everyone"
    assert {s["id"] for s in mine.json()["subjects"]} == {subject_id, hidden}
    assert not any(s["shown"] for s in mine.json()["subjects"])

    updated = alice.patch(
        "/api/v1/profiles/me",
        json={"bio": "  Biology student  ", "shown_subject_ids": [subject_id]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["bio"] == "Biology student"

    seen = bob.get(f"/api/v1/profiles/{alice_name}")
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert body["visible"] is True
    assert body["relation"] == "none"
    assert body["bio"] == "Biology student"
    assert [s["id"] for s in body["subjects"]] == [subject_id]
    assert body["subjects"][0]["document_count"] == 1
    assert body["stats"]["streak_days"] >= 0
    assert "email" not in body["user"]

    # Someone else's subject cannot be put on your profile.
    foreign = bob.patch("/api/v1/profiles/me", json={"shown_subject_ids": [subject_id]})
    assert foreign.status_code == 404

    # Friends only: strangers see the name but not the details; friends see everything.
    assert alice.patch("/api/v1/profiles/me", json={"visibility": "friends"}).status_code == 200
    stranger = carol.get(f"/api/v1/profiles/{alice_name}").json()
    assert stranger["visible"] is False
    assert stranger["bio"] is None and stranger["subjects"] == [] and stranger["stats"] is None
    _befriend(bob, alice)  # gives alice a new username
    alice_name = alice.get("/api/v1/social/profile").json()["username"]
    friend = bob.get(f"/api/v1/profiles/{alice_name}").json()
    assert friend["visible"] is True and friend["relation"] == "friends"

    # Blocking hides the profile both ways.
    assert carol.post(
        "/api/v1/social/blocks", json={"user_id": str(alice.user_id)}
    ).status_code in (
        200,
        201,
        204,
    )
    assert carol.get(f"/api/v1/profiles/{alice_name}").status_code == 404

    assert bob.get("/api/v1/profiles/nobody_here_123").status_code == 404


def test_profile_picture_upload_is_cropped_served_and_replaced(
    app: FastAPI, alice: UserClient, bob: UserClient
) -> None:
    alice_name = _username(alice, "pp")
    upload = alice.put(
        "/api/v1/profiles/me/avatar", files={"file": ("me.png", _png(), "image/png")}
    )
    assert upload.status_code == 200, upload.text
    url = upload.json()["user"]["avatar_url"]
    assert url and url.startswith(f"/api/v1/profiles/{alice.user_id}/avatar/")
    assert alice.get("/api/v1/auth/me").json()["user"]["avatar_url"] == url
    assert bob.get(f"/api/v1/profiles/{alice_name}").json()["user"]["avatar_url"] == url

    picture = bob.get(url)
    assert picture.status_code == 200
    assert picture.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(picture.content)) as image:
        assert image.size == (400, 400)

    # Signed-out visitors cannot fetch pictures.
    with TestClient(app) as anonymous:
        assert anonymous.get(url).status_code == 401

    replaced = alice.put(
        "/api/v1/profiles/me/avatar", files={"file": ("new.png", _png(300, 900), "image/png")}
    )
    new_url = replaced.json()["user"]["avatar_url"]
    assert new_url != url
    assert bob.get(url).status_code == 404
    assert bob.get(new_url).status_code == 200

    not_image = alice.put(
        "/api/v1/profiles/me/avatar", files={"file": ("x.png", b"not an image", "image/png")}
    )
    assert not_image.status_code == 415, not_image.text

    removed = alice.delete("/api/v1/profiles/me/avatar")
    assert removed.status_code == 200
    assert removed.json()["user"]["avatar_url"] is None
    assert bob.get(new_url).status_code == 404


def test_note_pdf_and_public_link(app: FastAPI, alice: UserClient, bob: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(alice)
    note = alice.post("/api/v1/notes", json={"subject_id": subject_id, "document_id": document_id})
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    assert note.json()["share_token"] is None

    pdf = alice.get(f"/api/v1/notes/{note_id}/pdf")
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("attachment;")
    text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.content)).pages)
    assert note.json()["title"].split()[0] in text
    assert bob.get(f"/api/v1/notes/{note_id}/pdf").status_code == 404

    assert bob.post(f"/api/v1/notes/{note_id}/link").status_code == 404
    link = alice.post(f"/api/v1/notes/{note_id}/link")
    assert link.status_code == 200, link.text
    token = link.json()["share_token"]
    assert alice.post(f"/api/v1/notes/{note_id}/link").json()["share_token"] == token
    assert alice.get(f"/api/v1/notes/{note_id}").json()["share_token"] == token

    with TestClient(app) as anonymous:
        shared = anonymous.get(f"/api/v1/public/notes/{token}")
        assert shared.status_code == 200, shared.text
        assert shared.json()["title"] == note.json()["title"]
        assert shared.json()["author"] == "alice"
        assert "user_id" not in shared.json()
        shared_pdf = anonymous.get(f"/api/v1/public/notes/{token}/pdf?lang=ka")
        assert shared_pdf.status_code == 200
        assert shared_pdf.content.startswith(b"%PDF")

        assert alice.delete(f"/api/v1/notes/{note_id}/link").status_code == 204
        assert anonymous.get(f"/api/v1/public/notes/{token}").status_code == 404
        assert anonymous.get("/api/v1/public/notes/short").status_code == 422
