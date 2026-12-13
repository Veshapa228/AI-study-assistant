"""Per-user monthly AI quotas (FR-USAGE-1, Phase 12)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.application.processing import QUOTA_FAILED_CODE, SITE_LIMIT_FAILED_CODE, DocumentProcessor
from app.config.settings import Settings
from app.data.models.usage import LlmUsage
from app.data.models.user import User
from app.domain.enums import UserRole
from app.main import create_app
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER
from tests.document_samples import build_pdf
from tests.integration.test_documents_api import UserClient, _create_subject, _email_token

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("usage-uploads")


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
            chat_monthly_token_quota=1000,
            embedding_monthly_token_quota=1000,
        )
    )


@pytest.fixture
def user_a(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "usage-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "usage-b")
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


def _add_usage(
    app: FastAPI,
    user_id: uuid.UUID,
    *,
    operation: str,
    tokens: int,
) -> None:
    factory = app.state.database.session_factory
    with factory() as session:
        assert isinstance(session, Session)
        session.add(
            LlmUsage(
                user_id=user_id,
                operation=operation,
                provider="fake",
                model="fake",
                input_tokens=tokens,
                output_tokens=0,
            )
        )
        session.commit()


def _process(client: UserClient, document_id: str) -> dict[str, object]:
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


def test_account_usage_endpoint(user_a: UserClient, app: FastAPI) -> None:
    assert user_a.user_id is not None
    _add_usage(app, user_a.user_id, operation="chat", tokens=250)
    _add_usage(app, user_a.user_id, operation="embed", tokens=400)

    response = user_a.get("/api/v1/account/usage")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chat"]["used"] == 250
    assert body["chat"]["limit"] == 1000
    assert body["chat"]["remaining"] == 750
    assert body["embedding"]["used"] == 400
    assert body["embedding"]["remaining"] == 600


def test_chat_quota_returns_http_429(user_a: UserClient, app: FastAPI) -> None:
    assert user_a.user_id is not None
    _add_usage(app, user_a.user_id, operation="chat", tokens=1000)

    created = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    assert created.status_code == 201
    conversation_id = created.json()["id"]

    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "What is photosynthesis?"},
    )
    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "USAGE_QUOTA_EXCEEDED"
    assert error["details"]["quota"] == "chat"


def test_chat_quota_does_not_block_other_user(
    user_a: UserClient, user_b: UserClient, app: FastAPI
) -> None:
    assert user_a.user_id is not None
    _add_usage(app, user_a.user_id, operation="chat", tokens=1000)

    created = user_b.post("/api/v1/conversations", json={"scope_type": "all"})
    assert created.status_code == 201
    conversation_id = created.json()["id"]

    response = user_b.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "Hello"},
    )
    # May stream without document context; must not be blocked by user_a's quota.
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")


def _ready_subject(user: UserClient, label: str) -> str:
    subject = _create_subject(user, f"{label} {uuid.uuid4().hex[:6]}")
    upload = user.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={"file": ("notes.pdf", build_pdf("Quota topic alpha."), "application/pdf")},
    )
    assert upload.status_code == 201
    assert _process(user, upload.json()["id"])["status"] == "ready"
    return str(subject["id"])


@pytest.mark.parametrize(
    ("operation", "path", "payload"),
    [
        ("notes", "/api/v1/notes", {"language_hint": "English"}),
        ("quiz", "/api/v1/quizzes", {"question_count": 3, "language_hint": "English"}),
        ("flashcards", "/api/v1/decks", {"card_count": 4, "language_hint": "English"}),
    ],
)
def test_study_tools_blocked_when_chat_quota_exhausted(
    user_a: UserClient,
    app: FastAPI,
    operation: str,
    path: str,
    payload: dict[str, object],
) -> None:
    assert user_a.user_id is not None
    subject_id = _ready_subject(user_a, "Quota")
    _add_usage(app, user_a.user_id, operation=operation, tokens=1000)

    response = user_a.post(path, json={"subject_id": subject_id, **payload})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "USAGE_QUOTA_EXCEEDED"


def test_document_processing_fails_when_embedding_quota_exhausted(
    user_a: UserClient, app: FastAPI
) -> None:
    assert user_a.user_id is not None
    _add_usage(app, user_a.user_id, operation="embed", tokens=1000)

    subject = _create_subject(user_a, f"EmbedQuota {uuid.uuid4().hex[:6]}")
    upload = user_a.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={"file": ("over.pdf", build_pdf("Cannot index this."), "application/pdf")},
    )
    assert upload.status_code == 201
    document = _process(user_a, upload.json()["id"])
    assert document["status"] == "failed"
    assert document["error_code"] == QUOTA_FAILED_CODE


def _used_today(app: FastAPI, operation: str) -> int:
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    with app.state.database.session_factory() as session:
        return int(
            session.scalar(
                select(
                    func.coalesce(func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens), 0)
                ).where(LlmUsage.operation == operation, LlmUsage.created_at >= day)
            )
            or 0
        )


def test_site_wide_daily_document_limit(
    user_a: UserClient, user_b: UserClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once everyone together reaches today's cap, nobody's documents are processed."""
    assert user_b.user_id is not None
    limit = _used_today(app, "embed") + 500
    monkeypatch.setattr(
        app.state,
        "settings",
        app.state.settings.model_copy(update={"embedding_global_daily_token_limit": limit}),
    )
    _add_usage(app, user_b.user_id, operation="embed", tokens=500)  # someone else's usage

    subject = _create_subject(user_a, f"SiteCap {uuid.uuid4().hex[:6]}")
    upload = user_a.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={"file": ("cap.pdf", build_pdf("Site cap topic."), "application/pdf")},
    )
    assert upload.status_code == 201
    document = _process(user_a, upload.json()["id"])
    assert document["status"] == "failed"
    assert document["error_code"] == SITE_LIMIT_FAILED_CODE


def _chat(client: UserClient, *, web_search: bool) -> object:
    created = client.post("/api/v1/conversations", json={"scope_type": "all"})
    assert created.status_code == 201
    return client.post(
        f"/api/v1/conversations/{created.json()['id']}/messages",
        json={"content": "What is chlorophyll?", "web_search": web_search},
    )


def test_web_searches_are_counted_and_limited(
    user_a: UserClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert user_a.user_id is not None
    monkeypatch.setattr(
        app.state,
        "settings",
        app.state.settings.model_copy(
            update={"web_search_monthly_quota": 2, "web_search_global_daily_limit": 0}
        ),
    )
    first = _chat(user_a, web_search=True)
    assert first.status_code == 200, first.text  # type: ignore[attr-defined]
    usage = user_a.get("/api/v1/account/usage").json()["web_search"]
    assert (usage["used"], usage["limit"]) == (1, 2)

    _add_usage(app, user_a.user_id, operation="web_search", tokens=0)  # second search
    refused = _chat(user_a, web_search=True)
    assert refused.status_code == 429  # type: ignore[attr-defined]
    details = refused.json()["error"]["details"]  # type: ignore[attr-defined]
    assert details["reason"] == "web_search_limit"

    # Without web search the same person can keep chatting.
    assert _chat(user_a, web_search=False).status_code == 200  # type: ignore[attr-defined]


def test_site_wide_daily_web_search_limit(
    user_a: UserClient, user_b: UserClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert user_b.user_id is not None
    limit = _used_today_count(app, "web_search") + 1
    monkeypatch.setattr(
        app.state,
        "settings",
        app.state.settings.model_copy(update={"web_search_global_daily_limit": limit}),
    )
    _add_usage(app, user_b.user_id, operation="web_search", tokens=0)  # someone else's search
    refused = _chat(user_a, web_search=True)
    assert refused.status_code == 429  # type: ignore[attr-defined]
    details = refused.json()["error"]["details"]  # type: ignore[attr-defined]
    assert details["reason"] == "web_search_site_daily_limit"


def _used_today_count(app: FastAPI, operation: str) -> int:
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    with app.state.database.session_factory() as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(LlmUsage)
                .where(LlmUsage.operation == operation, LlmUsage.created_at >= day)
            )
            or 0
        )


def test_admins_have_no_limits(
    user_a: UserClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert user_a.user_id is not None
    with app.state.database.session_factory() as session:
        session.execute(
            update(User).where(User.id == user_a.user_id).values(role=UserRole.ADMIN.value)
        )
        session.commit()
    # Over every personal limit, and the site-wide daily caps are already used up.
    _add_usage(app, user_a.user_id, operation="chat", tokens=5000)
    _add_usage(app, user_a.user_id, operation="embed", tokens=5000)
    monkeypatch.setattr(
        app.state,
        "settings",
        app.state.settings.model_copy(
            update={
                "web_search_monthly_quota": 0,
                "web_search_global_daily_limit": 1,
                "chat_global_daily_token_limit": 1,
                "embedding_global_daily_token_limit": 1,
            }
        ),
    )
    _add_usage(app, user_a.user_id, operation="web_search", tokens=0)

    answer = _chat(user_a, web_search=True)
    assert answer.status_code == 200, answer.text  # type: ignore[attr-defined]

    subject = _create_subject(user_a, f"AdminDoc {uuid.uuid4().hex[:6]}")
    upload = user_a.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={"file": ("admin.pdf", build_pdf("Admin topic."), "application/pdf")},
    )
    assert upload.status_code == 201
    assert _process(user_a, upload.json()["id"])["status"] == "ready"

    usage = user_a.get("/api/v1/account/usage").json()
    assert all(usage[k]["unlimited"] for k in ("chat", "embedding", "web_search"))
    assert usage["chat"]["used"] >= 5000  # still recorded
