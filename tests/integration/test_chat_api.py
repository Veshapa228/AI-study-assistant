"""Conversation CRUD, streaming answers, and multi-user isolation (Phase 6)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.application.processing import DocumentProcessor
from app.config.settings import Settings
from app.data.models.conversation import Conversation, Message, MessageSource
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
    return tmp_path_factory.mktemp("chat-uploads")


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
        _sign_in(client, "chat-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "chat-b")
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


def _upload_ready_pdf(client: UserClient, *, text: str) -> str:
    subject = _create_subject(client, f"Subject {uuid.uuid4().hex[:6]}")
    response = client.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={"file": ("notes.pdf", build_pdf(text), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    document_id = response.json()["id"]
    assert isinstance(document_id, str)
    assert _process(client, document_id)["status"] == "ready"
    return document_id


def _parse_sse(body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        payload = json.loads("\n".join(data_lines))
        assert isinstance(payload, dict)
        events.append((event_name, payload))
    return events


def test_unauthenticated_conversations_are_rejected(app: FastAPI) -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/conversations").status_code == 401


def test_conversation_crud_and_isolation(user_a: UserClient, user_b: UserClient) -> None:
    create = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    assert create.status_code == 201, create.text
    conversation = create.json()
    conversation_id = conversation["id"]

    listed = user_a.get("/api/v1/conversations")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == conversation_id

    assert user_b.get(f"/api/v1/conversations/{conversation_id}").status_code == 404
    assert user_b.delete(f"/api/v1/conversations/{conversation_id}").status_code == 404

    renamed = user_a.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"title": "Exam prep"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Exam prep"

    assert user_a.delete(f"/api/v1/conversations/{conversation_id}").status_code == 204
    assert user_a.get(f"/api/v1/conversations/{conversation_id}").status_code == 404


def test_stream_answer_with_citations_and_history(user_a: UserClient) -> None:
    secret = f"CHLOROPHYLL-{uuid.uuid4().hex}"
    _upload_ready_pdf(user_a, text=f"Plants use {secret} to capture light energy.")

    created = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    assert created.status_code == 201
    conversation_id = created.json()["id"]

    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": f"What uses {secret}?"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse(response.text)
    names = [name for name, _payload in events]
    assert "token" in names
    assert "sources" in names
    assert "done" in names
    assert "error" not in names

    tokens = "".join(
        str(payload["text"]) for name, payload in events if name == "token" and "text" in payload
    )
    assert secret in tokens or "Based on your materials" in tokens

    sources_event = next(payload for name, payload in events if name == "sources")
    source_items = sources_event["items"]
    assert isinstance(source_items, list)
    assert source_items
    first_source = source_items[0]
    assert isinstance(first_source, dict)
    assert first_source["source_type"] == "document"

    done = next(payload for name, payload in events if name == "done")
    assert done["message_id"]

    history = user_a.get(f"/api/v1/conversations/{conversation_id}/messages")
    assert history.status_code == 200
    messages = history.json()["items"]
    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[1]["role"] == "assistant"
    assert messages[1]["sources"]

    app = user_a.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        usage = session.scalar(
            select(func.count())
            .select_from(LlmUsage)
            .where(LlmUsage.user_id == user_a.user_id, LlmUsage.operation == "chat")
        )
        assert int(usage or 0) >= 1
        source_count = session.scalar(select(func.count()).select_from(MessageSource))
        assert int(source_count or 0) >= 1


def test_user_cannot_read_another_users_messages(user_a: UserClient, user_b: UserClient) -> None:
    created = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    conversation_id = created.json()["id"]
    stream = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "Hello from A"},
    )
    assert stream.status_code == 200
    assert "error" not in stream.text

    assert user_b.get(f"/api/v1/conversations/{conversation_id}/messages").status_code == 404
    assert (
        user_b.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": "Intruder"},
        ).status_code
        == 404
    )


def test_refuse_when_no_relevant_material(user_a: UserClient) -> None:
    created = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    conversation_id = created.json()["id"]
    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "Explain quantum chromodynamics lattice gauge theory deeply"},
    )
    assert response.status_code == 200
    events = _parse_sse(response.text)
    tokens = "".join(
        str(payload["text"]) for name, payload in events if name == "token" and "text" in payload
    )
    assert "could not find" in tokens.lower()


def test_document_scope_rejects_foreign_document(user_a: UserClient, user_b: UserClient) -> None:
    document_id = _upload_ready_pdf(user_b, text="User B only notes about orchids.")
    response = user_a.post(
        "/api/v1/conversations",
        json={"scope_type": "document", "scope_document_id": document_id},
    )
    assert response.status_code == 404


def test_deleting_conversation_removes_messages(user_a: UserClient) -> None:
    created = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    conversation_id = created.json()["id"]
    assert (
        user_a.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": "Temporary question"},
        ).status_code
        == 200
    )
    assert user_a.delete(f"/api/v1/conversations/{conversation_id}").status_code == 204

    app = user_a.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        remaining = session.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.id == uuid.UUID(conversation_id))
        )
        assert int(remaining or 0) == 0
        message_count = session.scalar(
            select(func.count())
            .select_from(Message)
            .where(Message.conversation_id == uuid.UUID(conversation_id))
        )
        assert int(message_count or 0) == 0


def test_empty_allowlist_returns_validation_error_sse(
    migrated_database: str, uploads_root: Path
) -> None:
    """Regression: empty allowlist must stay VALIDATION_ERROR, not INTERNAL_ERROR."""
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url=migrated_database,
            app_origin=ORIGIN,
            uploads_root=uploads_root,
            embedding_provider="fake",
            chat_provider="fake",
            web_search_provider="fake",
            web_search_allowlist="",
        )
    )
    with UserClient(app) as client:
        _sign_in(client, "chat-allowlist")
        created = client.post("/api/v1/conversations", json={"scope_type": "all"})
        assert created.status_code == 201
        conversation_id = created.json()["id"]
        response = client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": "What is chlorophyll?", "web_search": True},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        error_events = [payload for name, payload in events if name == "error"]
        assert error_events
        assert error_events[0]["code"] == "VALIDATION_ERROR"
        assert "INTERNAL_ERROR" not in [payload.get("code") for _, payload in events]


def test_web_search_toggle_adds_web_sources(user_a: UserClient) -> None:
    created = user_a.post("/api/v1/conversations", json={"scope_type": "all"})
    conversation_id = created.json()["id"]
    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "What is chlorophyll?", "web_search": True},
    )
    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert "error" not in [name for name, _payload in events]
    sources_event = next(payload for name, payload in events if name == "sources")
    source_items = sources_event["items"]
    assert isinstance(source_items, list)
    web_items = [
        item for item in source_items if isinstance(item, dict) and item.get("source_type") == "web"
    ]
    assert web_items
    assert web_items[0].get("url")

    history = user_a.get(f"/api/v1/conversations/{conversation_id}/messages")
    messages = history.json()["items"]
    assert messages[0]["web_search_used"] is True
    assert any(source["source_type"] == "web" for source in messages[1]["sources"])


def _answered_conversation(client: UserClient) -> tuple[str, str, str]:
    """A conversation with one question and answer: (conversation id, user id, assistant id)."""
    conversation_id = client.post("/api/v1/conversations", json={"scope_type": "all"}).json()["id"]
    assert (
        client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": "What is mitochondria?"},
        ).status_code
        == 200
    )
    items = client.get(f"/api/v1/conversations/{conversation_id}/messages").json()["items"]
    by_role = {item["role"]: item["id"] for item in items}
    return conversation_id, by_role["user"], by_role["assistant"]


def _diagram_usage_rows(client: UserClient) -> int:
    app = client.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(LlmUsage)
            .where(LlmUsage.user_id == client.user_id, LlmUsage.operation == "diagram")
        )
    return int(count or 0)


def test_visualize_answer_saves_diagram_once(user_a: UserClient) -> None:
    conversation_id, _question_id, answer_id = _answered_conversation(user_a)
    url = f"/api/v1/conversations/{conversation_id}/messages/{answer_id}/diagram"

    first = user_a.post(url)
    assert first.status_code == 200, first.text
    diagram = first.json()["diagram"]
    assert [node["kind"] for node in diagram["nodes"]] == ["concept", "formula", "graph", "text"]
    assert diagram["edges"][0] == {"from": "idea", "to": "rule", "label": "described by"}

    # Asking again returns the saved diagram without another model call.
    second = user_a.post(url)
    assert second.status_code == 200
    assert second.json()["diagram"] == diagram
    assert _diagram_usage_rows(user_a) == 1

    items = user_a.get(f"/api/v1/conversations/{conversation_id}/messages").json()["items"]
    saved = {item["role"]: item["diagram"] for item in items}
    assert saved == {"user": None, "assistant": diagram}


def test_visualize_rejects_user_messages_and_other_users(
    user_a: UserClient, user_b: UserClient
) -> None:
    conversation_id, question_id, answer_id = _answered_conversation(user_a)
    base = f"/api/v1/conversations/{conversation_id}/messages"

    assert user_a.post(f"{base}/{question_id}/diagram").status_code == 404
    assert user_a.post(f"{base}/{uuid.uuid4()}/diagram").status_code == 404
    assert user_b.post(f"{base}/{answer_id}/diagram").status_code == 404


def test_unusable_diagram_is_an_error_but_usage_is_kept(
    user_a: UserClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    conversation_id, _question_id, answer_id = _answered_conversation(user_a)
    app = user_a.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.chat, "_diagram", lambda: '{"nodes": [{"id": "only"}]}')

    response = user_a.post(f"/api/v1/conversations/{conversation_id}/messages/{answer_id}/diagram")
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"]["reason"] == "generation_failed"
    assert _diagram_usage_rows(user_a) == 1


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _new_conversation(client: UserClient) -> str:
    created = client.post("/api/v1/conversations", json={"scope_type": "all"})
    assert created.status_code == 201
    return str(created.json()["id"])


def test_question_with_a_picture_is_saved_and_served_privately(
    user_a: UserClient, user_b: UserClient, uploads_root: Path
) -> None:
    from app.application.chat_attachments import ATTACHMENT_RULE

    app = user_a.app
    assert isinstance(app, FastAPI)
    sent: list[list[object]] = []
    real_stream = app.state.chat.stream

    def recording_stream(messages: list[object], **kwargs: object) -> object:
        sent.append(list(messages))
        return real_stream(messages, **kwargs)

    app.state.chat.stream = recording_stream

    conversation_id = _new_conversation(user_a)
    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages/upload",
        data={"content": "What is on this diagram?"},
        files={"file": ("cell.png", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 200, response.text
    names = [name for name, _payload in _parse_sse(response.text)]
    assert "done" in names and "error" not in names
    question = sent[0][-1]
    images = getattr(question, "images", None) or ()
    assert images and images[0].data == PNG_BYTES
    assert any(getattr(m, "content", "") == ATTACHMENT_RULE for m in sent[0])

    items = user_a.get(f"/api/v1/conversations/{conversation_id}/messages").json()["items"]
    attachment = items[0]["attachment"]
    assert attachment["name"] == "cell.png"
    assert attachment["is_image"] is True
    assert items[1]["attachment"] is None

    served = user_a.get(attachment["url"])
    assert served.status_code == 200
    assert served.content == PNG_BYTES
    assert served.headers["content-type"] == "image/png"
    assert user_b.get(attachment["url"]).status_code == 404

    # A follow-up without a file still works (the picture is shown to the model again).
    follow_up = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages", json={"content": "And again?"}
    )
    assert "error" not in [name for name, _payload in _parse_sse(follow_up.text)]
    # The follow-up shows the picture again (with the rule), not just its name.
    assert any(getattr(m, "images", ()) for m in sent[1])
    assert any(getattr(m, "content", "") == ATTACHMENT_RULE for m in sent[1])

    stored = list(uploads_root.rglob("attachments/*"))
    assert len(stored) == 1
    assert user_a.delete(f"/api/v1/conversations/{conversation_id}").status_code == 204
    assert not stored[0].exists()


def test_question_with_a_text_file_sends_its_text(user_a: UserClient) -> None:
    conversation_id = _new_conversation(user_a)
    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages/upload",
        files={"file": ("lecture.txt", b"Mitochondria make ATP.", "text/plain")},
    )
    assert response.status_code == 200, response.text
    assert "error" not in [name for name, _payload in _parse_sse(response.text)]
    items = user_a.get(f"/api/v1/conversations/{conversation_id}/messages").json()["items"]
    assert items[0]["content"] == ""
    assert items[0]["attachment"]["content_type"] == "text/plain"
    assert items[0]["attachment"]["is_image"] is False

    conversation = user_a.get(f"/api/v1/conversations/{conversation_id}").json()
    assert conversation["title"] == "lecture.txt"


def test_unsupported_files_are_refused_before_streaming(
    user_a: UserClient, uploads_root: Path
) -> None:
    conversation_id = _new_conversation(user_a)
    response = user_a.post(
        f"/api/v1/conversations/{conversation_id}/messages/upload",
        files={"file": ("tool.exe", b"MZ\x90\x00binary", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert not list(uploads_root.rglob("attachments/*"))


def test_tutor_mode_guides_instead_of_answering(user_a: UserClient) -> None:
    _upload_ready_pdf(user_a, text="Photosynthesis turns light energy into chemical energy.")
    conversation_id = user_a.post("/api/v1/conversations", json={"scope_type": "all"}).json()["id"]

    def reply(body: dict[str, object]) -> str:
        response = user_a.post(f"/api/v1/conversations/{conversation_id}/messages", json=body)
        assert response.status_code == 200, response.text
        return "".join(
            str(payload["text"])
            for name, payload in _parse_sse(response.text)
            if name == "token" and "text" in payload
        )

    # The fake AI answers in the tutor's voice only when the tutor rule is in the prompt.
    assert "work it out together" in reply({"content": "What is photosynthesis?", "tutor": True})
    assert "work it out together" not in reply({"content": "What is photosynthesis?"})
