"""Embedding storage and owner-filtered similarity search (Phase 5)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.application.processing import DocumentProcessor
from app.application.retrieval import RetrievalService
from app.config.settings import Settings
from app.data.models.document import DocumentChunk
from app.data.models.usage import LlmUsage
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER
from tests.document_samples import build_pdf
from tests.integration.test_documents_api import UserClient, _create_subject, _email_token

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("embed-uploads")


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
        )
    )


@pytest.fixture
def user_a(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "embed-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "embed-b")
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


def _process(client: TestClient, document_id: str) -> dict[str, object]:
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
        assert isinstance(payload, dict)
        document: dict[str, object] = payload
        if document["status"] in ("ready", "failed"):
            return document
        if not processor.process_next():
            break
    pytest.fail(f"Document {document_id} was not processed")


def _upload_pdf(client: UserClient, *, text: str) -> str:
    subject = _create_subject(client, f"Subject {uuid.uuid4().hex[:6]}")
    response = client.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={"file": ("notes.pdf", build_pdf(text), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    document_id = response.json()["id"]
    assert isinstance(document_id, str)
    return document_id


def test_processing_stores_embeddings_and_usage(user_a: UserClient) -> None:
    document_id = _upload_pdf(user_a, text="Photosynthesis converts light into chemical energy.")
    assert _process(user_a, document_id)["status"] == "ready"

    app = user_a.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        chunks = list(
            session.scalars(
                select(DocumentChunk).where(DocumentChunk.document_id == uuid.UUID(document_id))
            )
        )
        assert chunks
        assert all(chunk.embedding is not None for chunk in chunks)
        assert all(chunk.embedding_model == "fake-embed-v1" for chunk in chunks)
        assert all(chunk.search_vector is not None for chunk in chunks)
        usage_count = session.scalar(
            select(func.count()).select_from(LlmUsage).where(LlmUsage.user_id == user_a.user_id)
        )
        assert int(usage_count or 0) >= 1


def test_retrieval_is_owner_scoped(user_a: UserClient, user_b: UserClient) -> None:
    secret = f"UNIQUE-SECRET-TOKEN-{uuid.uuid4().hex}"
    doc_a = _upload_pdf(user_a, text=f"User A private material about {secret}")
    doc_b = _upload_pdf(user_b, text=f"User B unrelated gardening tips {uuid.uuid4().hex}")
    assert _process(user_a, doc_a)["status"] == "ready"
    assert _process(user_b, doc_b)["status"] == "ready"

    app = user_a.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        service = RetrievalService(session, app.state.settings, app.state.embeddings)
        hits_a = service.search(user_a.user_id, secret, limit=5)
        hits_b = service.search(user_b.user_id, secret, limit=5)
        session.commit()

    assert hits_a
    assert all(hit.chunk.user_id == user_a.user_id for hit in hits_a)
    assert all(hit.chunk.document_id == uuid.UUID(doc_a) for hit in hits_a)
    assert all(hit.chunk.user_id == user_b.user_id for hit in hits_b)
    assert all(secret not in hit.chunk.content for hit in hits_b)
