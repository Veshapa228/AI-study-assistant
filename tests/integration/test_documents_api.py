"""Subject and document API tests, including the mandatory multi-user isolation tests."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.processing import DocumentProcessor
from app.config.settings import Settings
from app.data.models.document import Document, DocumentChunk, ProcessingJob
from app.documents.storage import FileStorage, LocalFileStorage
from app.domain.enums import JobStatus
from app.email.sender import MemoryEmailSender
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER
from tests.document_samples import build_docx, build_pdf

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"
MAX_UPLOAD_BYTES = 64 * 1024
MAX_DOCUMENTS = 3


@pytest.fixture(scope="module")
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # Shared by the module, so jobs left pending by one test can still be processed by another.
    return tmp_path_factory.mktemp("uploads")


@pytest.fixture
def app(migrated_database: str, uploads_root: Path) -> FastAPI:
    return create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url=migrated_database,
            app_origin=ORIGIN,
            uploads_root=uploads_root,
            document_max_upload_bytes=MAX_UPLOAD_BYTES,
            document_max_per_user=MAX_DOCUMENTS,
            # Retries run immediately so _process() can drive the worker loop without waiting;
            # test_transient_failures_wait_before_the_next_attempt covers the backoff itself.
            processing_retry_backoff_seconds=0,
        )
    )


@pytest.fixture
def anonymous(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


class UserClient(TestClient):
    """A test client signed in as its own user."""

    user_id: uuid.UUID


@pytest.fixture
def user_a(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client)
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client)
        yield client


def _sign_in(client: UserClient) -> None:
    """Register, verify and log in a new user; later requests send Origin and CSRF headers."""
    email = f"docs-{uuid.uuid4().hex[:12]}@example.com"
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "accept_terms": True,
            "display_name": "Document Tester",
        },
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
    csrf = client.cookies.get(CSRF_COOKIE)
    assert csrf
    client.headers.update({"Origin": ORIGIN, CSRF_HEADER: csrf})
    client.user_id = uuid.UUID(login.json()["user"]["id"])


def _email_token(client: TestClient, email: str) -> str:
    mailer = _app(client).state.mailer
    assert isinstance(mailer, MemoryEmailSender)
    message = next(m for m in reversed(mailer.messages) if m.to_address == email)
    match = re.search(r"https?://\S+", message.text_body)
    assert match is not None
    return parse_qs(urlparse(match.group(0)).query)["token"][0]


def _app(client: TestClient) -> FastAPI:
    app = client.app
    assert isinstance(app, FastAPI)
    return app


def _db(client: TestClient) -> Session:
    session: Session = _app(client).state.database.session_factory()
    return session


def _create_subject(client: TestClient, name: str = "Algorithms") -> dict[str, Any]:
    response = client.post("/api/v1/subjects", json={"name": name})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _upload(
    client: TestClient,
    subject_id: str,
    data: bytes,
    filename: str = "lecture.pdf",
) -> Any:
    return client.post(
        "/api/v1/documents",
        data={"subject_id": subject_id},
        files={"file": (filename, data, "application/octet-stream")},
    )


def _uploaded(client: TestClient, subject_id: str, data: bytes, filename: str = "a.pdf") -> str:
    response = _upload(client, subject_id, data, filename)
    assert response.status_code == 201, response.text
    document_id: str = response.json()["id"]
    return document_id


def _process(
    client: TestClient, document_id: str, *, storage: FileStorage | None = None
) -> dict[str, Any]:
    """Run the worker until the document has left the queue; return the document."""
    app = _app(client)
    processor = DocumentProcessor(
        app.state.database.session_factory,
        app.state.settings,
        storage or app.state.storage,
        app.state.embeddings,
    )
    for _ in range(100):
        document: dict[str, Any] = client.get(f"/api/v1/documents/{document_id}").json()
        if document["status"] in ("ready", "failed"):
            return document
        if not processor.process_next():
            break
    pytest.fail(f"Document {document_id} was not processed")


# --- Authentication and CSRF -------------------------------------------------------------------

PROTECTED_ENDPOINTS = [
    ("GET", "/api/v1/subjects"),
    ("POST", "/api/v1/subjects"),
    ("GET", f"/api/v1/subjects/{uuid.uuid4()}"),
    ("PATCH", f"/api/v1/subjects/{uuid.uuid4()}"),
    ("DELETE", f"/api/v1/subjects/{uuid.uuid4()}"),
    ("GET", "/api/v1/documents"),
    ("POST", "/api/v1/documents"),
    ("GET", f"/api/v1/documents/{uuid.uuid4()}"),
    ("DELETE", f"/api/v1/documents/{uuid.uuid4()}"),
    ("POST", f"/api/v1/documents/{uuid.uuid4()}/retry"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED_ENDPOINTS)
def test_unauthenticated_requests_are_rejected(
    anonymous: TestClient, method: str, path: str
) -> None:
    response = anonymous.request(method, path, headers={"Origin": ORIGIN})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_state_changing_requests_require_csrf(user_a: UserClient) -> None:
    response = user_a.post(
        "/api/v1/subjects", json={"name": "No CSRF"}, headers={CSRF_HEADER: "wrong"}
    )

    assert response.status_code == 403


# --- Subjects ----------------------------------------------------------------------------------


def test_subject_lifecycle(user_a: UserClient) -> None:
    subject = _create_subject(user_a, "  Discrete   Mathematics ")
    assert subject["name"] == "Discrete Mathematics"
    assert subject["description"] is None
    assert subject["document_count"] == 0

    duplicate = user_a.post("/api/v1/subjects", json={"name": "discrete mathematics"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "CONFLICT"
    assert user_a.post("/api/v1/subjects", json={"name": "   "}).status_code == 422

    renamed = user_a.patch(f"/api/v1/subjects/{subject['id']}", json={"name": "Discrete Math"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Discrete Math"
    recased = user_a.patch(f"/api/v1/subjects/{subject['id']}", json={"name": "discrete math"})
    assert recased.status_code == 200

    described = user_a.patch(
        f"/api/v1/subjects/{subject['id']}", json={"description": "  Graphs and logic  "}
    )
    assert described.json()["description"] == "Graphs and logic"
    assert described.json()["name"] == "discrete math"
    cleared = user_a.patch(f"/api/v1/subjects/{subject['id']}", json={"description": ""})
    assert cleared.json()["description"] is None

    listing = user_a.get("/api/v1/subjects").json()
    assert [item["name"] for item in listing["items"]] == ["discrete math"]
    assert listing["total"] == 1

    assert user_a.delete(f"/api/v1/subjects/{subject['id']}").status_code == 204
    assert user_a.get(f"/api/v1/subjects/{subject['id']}").status_code == 404


# --- Documents ---------------------------------------------------------------------------------


def test_upload_process_and_delete_document(user_a: UserClient, uploads_root: Path) -> None:
    subject = _create_subject(user_a)
    pdf = build_pdf("Binary search halves the interval.", "", "Merge sort divides and merges.")

    response = _upload(user_a, subject["id"], pdf, "C:\\fakepath\\Lecture 1.pdf")

    assert response.status_code == 201, response.text
    document = response.json()
    assert document["status"] == "pending"
    assert document["original_filename"] == "Lecture 1.pdf"
    assert document["file_type"] == "pdf"
    assert document["size_bytes"] == len(pdf)
    assert "sha256" not in document
    assert "storage_key" not in document
    stored_file = uploads_root / str(user_a.user_id) / f"{document['id']}.pdf"
    assert stored_file.read_bytes() == pdf

    processed = _process(user_a, document["id"])

    assert processed["status"] == "ready"
    assert processed["page_count"] == 3
    assert processed["processed_at"] is not None
    assert processed["error_code"] is None
    with _db(user_a) as session:
        chunks = session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == uuid.UUID(document["id"]))
        ).all()
    assert chunks
    assert {chunk.user_id for chunk in chunks} == {user_a.user_id}
    assert "Binary search" in chunks[0].content
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 3

    assert user_a.get(f"/api/v1/subjects/{subject['id']}").json()["document_count"] == 1
    listing = user_a.get("/api/v1/documents", params={"subject_id": subject["id"]}).json()
    assert [item["id"] for item in listing["items"]] == [document["id"]]

    assert user_a.delete(f"/api/v1/documents/{document['id']}").status_code == 204
    assert user_a.get(f"/api/v1/documents/{document['id']}").status_code == 404
    assert not stored_file.exists()
    with _db(user_a) as session:
        remaining = session.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == uuid.UUID(document["id"]))
        )
    assert remaining == 0


def test_upload_validation(user_a: UserClient) -> None:
    subject = _create_subject(user_a)

    renamed_executable = _upload(user_a, subject["id"], b"MZ\x90\x00" + b"\x00" * 200, "x.pdf")
    assert renamed_executable.status_code == 415
    assert renamed_executable.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    too_large = _upload(user_a, subject["id"], b"%PDF-1.4\n" + b"0" * MAX_UPLOAD_BYTES)
    assert too_large.status_code == 413

    unknown_subject = _upload(user_a, str(uuid.uuid4()), build_pdf("Unknown subject"))
    assert unknown_subject.status_code == 404

    first_id = _uploaded(user_a, subject["id"], build_pdf("Document 1"))
    duplicate = _upload(user_a, subject["id"], build_pdf("Document 1"), "copy.pdf")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert duplicate.json()["error"]["details"]["existing_document_id"] == first_id

    for number in range(2, MAX_DOCUMENTS + 1):
        _uploaded(user_a, subject["id"], build_pdf(f"Document {number}"))
    over_limit = _upload(user_a, subject["id"], build_pdf("One too many"))
    assert over_limit.status_code == 409
    assert over_limit.json()["error"]["code"] == "DOCUMENT_LIMIT_REACHED"


def test_failed_document_can_be_retried(user_a: UserClient) -> None:
    subject = _create_subject(user_a)
    empty_id = _uploaded(user_a, subject["id"], build_docx(""), "empty.docx")

    failed = _process(user_a, empty_id)

    assert failed["status"] == "failed"
    assert failed["error_code"] == "EMPTY_DOCUMENT"
    assert failed["error_message"]

    retried = user_a.post(f"/api/v1/documents/{empty_id}/retry")
    assert retried.status_code == 202
    assert retried.json()["status"] == "pending"
    assert retried.json()["error_code"] is None
    not_failed = user_a.post(f"/api/v1/documents/{empty_id}/retry")
    assert not_failed.status_code == 409
    assert _process(user_a, empty_id)["status"] == "failed"


def test_interrupted_job_is_claimed_again(user_a: UserClient) -> None:
    subject = _create_subject(user_a)
    document_id = _uploaded(user_a, subject["id"], build_pdf("Survives restarts"))
    with _db(user_a) as session:
        job = session.scalars(
            select(ProcessingJob).where(ProcessingJob.document_id == uuid.UUID(document_id))
        ).one()
        # As if a worker claimed the job an hour ago and then crashed.
        job.status = JobStatus.RUNNING.value
        job.attempts = 1
        job.locked_at = datetime.now(UTC) - timedelta(hours=1)
        session.commit()

    assert _process(user_a, document_id)["status"] == "ready"


class _BrokenStorage(LocalFileStorage):
    def read(self, storage_key: str) -> bytes:
        raise OSError("disk unavailable")


def test_unexpected_errors_are_retried_then_reported(user_a: UserClient, tmp_path: Path) -> None:
    subject = _create_subject(user_a)
    document_id = _uploaded(user_a, subject["id"], build_pdf("Broken disk"))

    failed = _process(user_a, document_id, storage=_BrokenStorage(tmp_path))

    assert failed["status"] == "failed"
    assert failed["error_code"] == "PROCESSING_FAILED"
    with _db(user_a) as session:
        job = session.scalars(
            select(ProcessingJob).where(ProcessingJob.document_id == uuid.UUID(document_id))
        ).one()
    assert job.attempts == _app(user_a).state.settings.processing_max_attempts
    assert job.status == JobStatus.FAILED.value


def test_transient_failures_wait_before_the_next_attempt(
    user_a: UserClient, tmp_path: Path
) -> None:
    """A requeued job is not claimed again until its backoff passes (no burst of retries)."""
    subject = _create_subject(user_a)
    document_id = _uploaded(user_a, subject["id"], build_pdf("Flaky disk"))
    app = _app(user_a)
    settings = app.state.settings.model_copy(update={"processing_retry_backoff_seconds": 60})
    processor = DocumentProcessor(
        app.state.database.session_factory,
        settings,
        _BrokenStorage(tmp_path),
        app.state.embeddings,
    )

    assert processor.process_next() is True  # first attempt fails and is requeued
    assert processor.process_next() is False  # backoff: nothing runnable yet

    with _db(user_a) as session:
        job = session.scalars(
            select(ProcessingJob).where(ProcessingJob.document_id == uuid.UUID(document_id))
        ).one()
        assert job.status == JobStatus.PENDING.value
        assert job.attempts == 1
        assert job.run_after is not None
        assert job.run_after > datetime.now(UTC) + timedelta(seconds=30)
        # Time passes: the job becomes runnable again and succeeds with working storage.
        job.run_after = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()

    assert _process(user_a, document_id)["status"] == "ready"


def test_deleting_a_subject_removes_its_documents_and_files(
    user_a: UserClient, uploads_root: Path
) -> None:
    subject = _create_subject(user_a)
    document_id = _uploaded(user_a, subject["id"], build_pdf("Deleted with subject"))
    stored_file = uploads_root / str(user_a.user_id) / f"{document_id}.pdf"
    assert stored_file.exists()

    assert user_a.delete(f"/api/v1/subjects/{subject['id']}").status_code == 204

    assert user_a.get(f"/api/v1/documents/{document_id}").status_code == 404
    assert not stored_file.exists()


def test_account_deletion_removes_documents_and_files(
    user_a: UserClient, uploads_root: Path
) -> None:
    subject = _create_subject(user_a)
    document_id = _uploaded(user_a, subject["id"], build_pdf("Deleted with account"))
    user_folder = uploads_root / str(user_a.user_id)
    assert user_folder.exists()

    response = user_a.request("DELETE", "/api/v1/account", json={"password": PASSWORD})

    assert response.status_code == 204, response.text
    assert not user_folder.exists()
    with _db(user_a) as session:
        assert session.get(Document, uuid.UUID(document_id)) is None


# --- Multi-user isolation (mandatory) ----------------------------------------------------------


def test_users_cannot_access_each_others_subjects_and_documents(
    user_a: UserClient, user_b: UserClient
) -> None:
    subject = _create_subject(user_a, "Private subject")
    pdf = build_pdf("User A private notes")
    document_id = _uploaded(user_a, subject["id"], pdf)
    assert _process(user_a, document_id)["status"] == "ready"
    subject_url = f"/api/v1/subjects/{subject['id']}"
    document_url = f"/api/v1/documents/{document_id}"

    assert user_b.get("/api/v1/subjects").json()["items"] == []
    assert user_b.get("/api/v1/documents").json()["items"] == []
    for response in (
        user_b.get(subject_url),
        user_b.patch(subject_url, json={"name": "Taken over"}),
        user_b.delete(subject_url),
        user_b.get("/api/v1/documents", params={"subject_id": subject["id"]}),
        _upload(user_b, subject["id"], build_pdf("Into A's subject")),
        user_b.get(document_url),
        user_b.delete(document_url),
        user_b.post(f"{document_url}/retry"),
    ):
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "NOT_FOUND"

    # Nothing of user A changed.
    assert user_a.get(subject_url).json()["name"] == "Private subject"
    assert user_a.get(document_url).json()["status"] == "ready"

    # Names and duplicate detection are per user: B may use the same name and the same file.
    own_subject = _create_subject(user_b, "Private subject")
    assert _upload(user_b, own_subject["id"], pdf).status_code == 201

    # Owner-filtered chunk queries (used by retrieval in Phase 5) never return A's chunks to B.
    with _db(user_a) as session:
        b_chunks = session.scalars(
            select(DocumentChunk).where(DocumentChunk.user_id == user_b.user_id)
        ).all()
    assert all(chunk.document_id != uuid.UUID(document_id) for chunk in b_chunks)


def test_database_rejects_documents_in_another_users_subject(
    user_a: UserClient, user_b: UserClient
) -> None:
    subject = _create_subject(user_a)

    with _db(user_a) as session:
        session.add(
            Document(
                user_id=user_b.user_id,
                subject_id=uuid.UUID(subject["id"]),
                original_filename="sneaky.pdf",
                file_type="pdf",
                size_bytes=1,
                sha256="0" * 64,
                storage_key="none",
            )
        )
        with pytest.raises(IntegrityError, match="fk_documents_subject_id_subjects"):
            session.flush()
