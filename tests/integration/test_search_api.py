"""Global search API (Phase 10 / FR-SEARCH-1)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.application.processing import DocumentProcessor
from app.config.settings import Settings
from app.data.models.study import FlashcardDeck, Note, Quiz
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER
from tests.document_samples import build_pdf
from tests.integration.test_documents_api import UserClient, _create_subject, _email_token

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("search-uploads")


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
        _sign_in(client, "search-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "search-b")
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


def _ready_document(client: UserClient, subject_id: str, filename: str) -> str:
    response = client.post(
        "/api/v1/documents",
        data={"subject_id": subject_id},
        files={
            "file": (
                filename,
                build_pdf("Searchable study content about photosynthesis."),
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
    return str(document_id)


def _groups(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    return {group["resource_type"]: group["items"] for group in payload["groups"]}


def test_search_matches_own_subjects_and_isolates(user_a: UserClient, user_b: UserClient) -> None:
    unique = uuid.uuid4().hex[:8]
    subject_a = _create_subject(user_a, f"Algebra {unique}")
    _create_subject(user_b, f"Algebra {unique}")

    response = user_a.get(f"/api/v1/search?q=Algebra%20{unique}")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["query"] == f"Algebra {unique}"
    groups = _groups(payload)
    assert "subject" in groups
    assert len(groups["subject"]) == 1
    assert groups["subject"][0]["resource_id"] == subject_a["id"]
    assert groups["subject"][0]["href"].endswith(subject_a["id"])

    other = user_b.get(f"/api/v1/search?q=Algebra%20{unique}")
    assert other.status_code == 200
    other_groups = _groups(other.json())
    assert len(other_groups.get("subject", [])) == 1
    assert other_groups["subject"][0]["resource_id"] != subject_a["id"]

    empty = user_a.get("/api/v1/search?q=zzznomatch999")
    assert empty.status_code == 200
    assert empty.json()["groups"] == []

    assert user_a.get("/api/v1/search?q=").status_code == 422


def test_search_georgian_and_all_resource_types(user_a: UserClient, user_b: UserClient) -> None:
    marker = uuid.uuid4().hex[:6]
    georgian_name = f"ბიოლოგია {marker}"
    subject = _create_subject(user_a, georgian_name)
    # Description-only text must not match (FR-SEARCH-1 names/titles only).
    user_a.patch(
        f"/api/v1/subjects/{subject['id']}",
        json={"description": f"secret-desc-{marker}"},
    )
    document_id = _ready_document(user_a, subject["id"], f"photo-{marker}.pdf")

    app = user_a.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        assert isinstance(session, Session)
        note = Note(
            user_id=user_a.user_id,
            subject_id=uuid.UUID(subject["id"]),
            document_id=uuid.UUID(document_id),
            title=f"Notes marker {marker}",
            content="body",
        )
        quiz = Quiz(
            user_id=user_a.user_id,
            subject_id=uuid.UUID(subject["id"]),
            document_id=uuid.UUID(document_id),
            title=f"Quiz marker {marker}",
        )
        deck = FlashcardDeck(
            user_id=user_a.user_id,
            subject_id=uuid.UUID(subject["id"]),
            document_id=uuid.UUID(document_id),
            title=f"Deck marker {marker}",
        )
        session.add_all([note, quiz, deck])
        session.commit()
        note_id, quiz_id, deck_id = str(note.id), str(quiz.id), str(deck.id)

    georgian = user_a.get(f"/api/v1/search?q={georgian_name}")
    assert georgian.status_code == 200, georgian.text
    georgian_groups = _groups(georgian.json())
    assert len(georgian_groups.get("subject", [])) == 1
    assert georgian_groups["subject"][0]["title"] == georgian_name

    assert _groups(user_a.get(f"/api/v1/search?q=secret-desc-{marker}").json()) == {}

    by_marker = _groups(user_a.get(f"/api/v1/search?q={marker}").json())
    assert {item["resource_id"] for item in by_marker.get("document", [])} == {document_id}
    assert {item["resource_id"] for item in by_marker.get("note", [])} == {note_id}
    assert {item["resource_id"] for item in by_marker.get("quiz", [])} == {quiz_id}
    assert {item["resource_id"] for item in by_marker.get("deck", [])} == {deck_id}

    # User B must not see any of User A's typed resources for the same marker.
    foreign = _groups(user_b.get(f"/api/v1/search?q={marker}").json())
    assert foreign == {}
