"""Admin role must not read another user's study materials (FR-ADMIN-1)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.application.processing import DocumentProcessor
from app.config.settings import Settings
from app.data.repositories.users import UserRepository
from app.domain.enums import UserRole
from app.main import create_app
from tests.document_samples import build_pdf
from tests.integration.test_documents_api import (
    ORIGIN,
    PASSWORD,
    UserClient,
    _create_subject,
    _email_token,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def app(migrated_database: str, tmp_path_factory: pytest.TempPathFactory) -> FastAPI:
    return create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url=migrated_database,
            app_origin=ORIGIN,
            uploads_root=tmp_path_factory.mktemp("admin-iso-uploads"),
            embedding_provider="fake",
            chat_provider="fake",
            web_search_provider="fake",
        )
    )


@pytest.fixture
def member(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "member")
        yield client


@pytest.fixture
def admin(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "admin")
        _promote(client)
        yield client


def _sign_in(client: UserClient, label: str) -> None:
    email = f"{label}-{uuid.uuid4().hex[:10]}@example.com"
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "accept_terms": True, "display_name": label},
    )
    assert registered.status_code == 201, registered.text
    verified = client.post("/api/v1/auth/verify-email", json={"token": _email_token(client, email)})
    assert verified.status_code == 200, verified.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert login.status_code == 200, login.text
    from app.security.cookies import CSRF_COOKIE, CSRF_HEADER

    csrf = client.cookies.get(CSRF_COOKIE)
    assert csrf
    client.headers.update({"Origin": ORIGIN, CSRF_HEADER: csrf})
    client.user_id = uuid.UUID(login.json()["user"]["id"])


def _promote(client: UserClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        assert isinstance(session, Session)
        users = UserRepository(session)
        user = users.get_by_id(client.user_id)
        assert user is not None
        user.role = UserRole.ADMIN.value
        session.commit()


def _ready_document(client: UserClient) -> tuple[str, str]:
    subject = _create_subject(client, f"Private {uuid.uuid4().hex[:6]}")
    response = client.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={
            "file": (
                "secret.pdf",
                build_pdf("Member-only mitochondria facts."),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 201, response.text
    document_id = response.json()["id"]
    app = client.app
    assert isinstance(app, FastAPI)
    processor = DocumentProcessor(
        app.state.database.session_factory,
        app.state.settings,
        app.state.storage,
        app.state.embeddings,
    )
    for _ in range(100):
        payload = client.get(f"/api/v1/documents/{document_id}").json()
        if payload["status"] in ("ready", "failed"):
            assert payload["status"] == "ready"
            break
        if not processor.process_next():
            break
    else:
        pytest.fail("document not processed")
    return subject["id"], document_id


def test_admin_cannot_read_member_documents_or_chat(member: UserClient, admin: UserClient) -> None:
    subject_id, document_id = _ready_document(member)

    conversation = member.post("/api/v1/conversations", json={"scope_type": "all"})
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]

    note = member.post(
        "/api/v1/notes",
        json={"subject_id": subject_id, "document_id": document_id},
    )
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]

    # Admin can manage accounts…
    assert admin.get("/api/v1/admin/users").status_code == 200

    # …but must not read the member's study materials (same 404 as any other user).
    for path in (
        f"/api/v1/subjects/{subject_id}",
        f"/api/v1/documents/{document_id}",
        f"/api/v1/conversations/{conversation_id}",
        f"/api/v1/notes/{note_id}",
    ):
        response = admin.get(path)
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "NOT_FOUND"

    for path in ("/api/v1/documents", "/api/v1/conversations", "/api/v1/notes"):
        listed = admin.get(path)
        assert listed.status_code == 200, listed.text
        assert listed.json()["items"] == []


def test_admin_can_search_and_filter_users(member: UserClient, admin: UserClient) -> None:
    def ids(params: str) -> set[str]:
        response = admin.get(f"/api/v1/admin/users?limit=100&{params}")
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["total"] == len(payload["items"])
        return {item["id"] for item in payload["items"]}

    member_id, admin_id = str(member.user_id), str(admin.user_id)
    member_email = member.get("/api/v1/auth/me").json()["user"]["email"]

    # Search matches part of the email, any case; % and _ are matched literally.
    assert ids(f"q={member_email[:15].upper()}") == {member_id}
    assert ids("q=%25") == set()
    assert member_id not in ids("q=no-such-person")

    assert admin_id in ids("filter=admins")
    assert member_id not in ids("filter=admins")
    assert member_id not in ids("filter=banned")

    banned = admin.post(f"/api/v1/admin/users/{member_id}/ban", json={"days": 7})
    assert banned.status_code == 200, banned.text
    assert member_id in ids("filter=banned")
    assert member_id in ids(f"filter=banned&q={member_email}")
    assert admin.get("/api/v1/admin/users?filter=everyone").status_code == 422
