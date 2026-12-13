"""In-app notifications API (Phase 11 / FR-NOTIF-1)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.application.processing import DocumentProcessor
from app.config.settings import Settings
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER
from tests.document_samples import build_docx, build_pdf
from tests.integration.test_documents_api import UserClient, _create_subject, _email_token

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("notif-uploads")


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


@pytest.fixture
def user_a(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "notif-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "notif-b")
        yield client


def _sign_in(client: UserClient, label: str) -> None:
    email = f"{label}-{uuid.uuid4().hex[:10]}@example.com"
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": PASSWORD,
                "accept_terms": True,
                "display_name": label,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/auth/verify-email",
            json={"token": _email_token(client, email)},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert login.status_code == 200
    client.user_id = uuid.UUID(login.json()["user"]["id"])
    client.headers["Origin"] = ORIGIN
    client.headers[CSRF_HEADER] = client.cookies[CSRF_COOKIE]


def test_document_ready_notification_and_isolation(user_a: UserClient, user_b: UserClient) -> None:
    subject = _create_subject(user_a, f"Chem {uuid.uuid4().hex[:6]}")
    upload = user_a.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={
            "file": (
                "atoms.pdf",
                build_pdf("Atoms bond to form molecules."),
                "application/pdf",
            )
        },
    )
    assert upload.status_code == 201, upload.text
    document_id = upload.json()["id"]
    app = user_a.app
    assert isinstance(app, FastAPI)
    processor = DocumentProcessor(
        app.state.database.session_factory,
        app.state.settings,
        app.state.storage,
        app.state.embeddings,
    )
    for _ in range(100):
        payload = user_a.get(f"/api/v1/documents/{document_id}").json()
        if payload["status"] in ("ready", "failed"):
            assert payload["status"] == "ready"
            break
        if not processor.process_next():
            break
    else:
        pytest.fail("document not processed")

    listed = user_a.get("/api/v1/notifications")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["unread_count"] >= 1
    assert any(item["event_type"] == "document_ready" for item in body["items"])
    note_item = next(item for item in body["items"] if item["event_type"] == "document_ready")
    assert note_item["resource_title"] == "atoms.pdf"
    assert note_item["read_at"] is None

    unread = user_a.get("/api/v1/notifications/unread-count")
    assert unread.status_code == 200
    assert unread.json()["unread_count"] >= 1

    marked = user_a.post(f"/api/v1/notifications/{note_item['id']}/read")
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None

    assert user_b.get("/api/v1/notifications").json()["items"] == []
    assert user_b.get("/api/v1/notifications/unread-count").json()["unread_count"] == 0
    assert user_b.post(f"/api/v1/notifications/{note_item['id']}/read").status_code == 404
    assert user_b.delete(f"/api/v1/notifications/{note_item['id']}").status_code == 404

    note = user_a.post(
        "/api/v1/notes",
        json={"subject_id": subject["id"], "document_id": document_id},
    )
    assert note.status_code == 201, note.text
    after_note = user_a.get("/api/v1/notifications").json()
    assert any(item["event_type"] == "note_ready" for item in after_note["items"])

    cleared = user_a.post("/api/v1/notifications/read-all")
    assert cleared.status_code == 200
    assert user_a.get("/api/v1/notifications/unread-count").json()["unread_count"] == 0

    deleted = user_a.delete(f"/api/v1/notifications/{note_item['id']}")
    assert deleted.status_code == 204
    remaining_ids = {item["id"] for item in user_a.get("/api/v1/notifications").json()["items"]}
    assert note_item["id"] not in remaining_ids


def test_document_failed_emits_notification(user_a: UserClient) -> None:
    subject = _create_subject(user_a, f"Empty {uuid.uuid4().hex[:6]}")
    upload = user_a.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={
            "file": (
                "empty.docx",
                build_docx(""),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert upload.status_code == 201, upload.text
    document_id = upload.json()["id"]
    app = user_a.app
    assert isinstance(app, FastAPI)
    processor = DocumentProcessor(
        app.state.database.session_factory,
        app.state.settings,
        app.state.storage,
        app.state.embeddings,
    )
    for _ in range(100):
        payload = user_a.get(f"/api/v1/documents/{document_id}").json()
        if payload["status"] in ("ready", "failed"):
            assert payload["status"] == "failed"
            break
        if not processor.process_next():
            break
    else:
        pytest.fail("document not processed")

    listed = user_a.get("/api/v1/notifications").json()
    assert any(item["event_type"] == "document_failed" for item in listed["items"])
    failed = next(item for item in listed["items"] if item["event_type"] == "document_failed")
    assert failed["resource_id"] == document_id
    assert failed["resource_title"] == "empty.docx"
