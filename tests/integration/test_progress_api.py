"""Progress summary and weak topics (Phase 9 / FR-PROG-1, FR-PROG-2)."""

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
from tests.document_samples import build_pdf
from tests.integration.test_documents_api import UserClient, _create_subject, _email_token

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-1"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("progress-uploads")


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
        _sign_in(client, "prog-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "prog-b")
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


def _ready_subject_document(client: UserClient) -> tuple[str, str]:
    subject = _create_subject(client, f"Physics {uuid.uuid4().hex[:6]}")
    response = client.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={
            "file": (
                "energy.pdf",
                build_pdf("Kinetic energy equals one half mass times velocity squared."),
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


def test_progress_summary_continue_and_isolation(user_a: UserClient, user_b: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(user_a)

    note = user_a.post(
        "/api/v1/notes",
        json={"subject_id": subject_id, "document_id": document_id},
    )
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    assert user_a.get(f"/api/v1/notes/{note_id}").status_code == 200

    quiz = user_a.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 3},
    )
    assert quiz.status_code == 201, quiz.text
    assert quiz.json()["title"] == "Quiz — energy"  # named after the chosen file
    quiz_id = quiz.json()["id"]
    questions = quiz.json()["questions"]
    attempt = user_a.post(f"/api/v1/quizzes/{quiz_id}/attempts")
    assert attempt.status_code == 201
    attempt_id = attempt.json()["id"]
    # Answer with the first option so some may be wrong (feeds weak topics).
    submit = user_a.post(
        f"/api/v1/quizzes/{quiz_id}/attempts/{attempt_id}/submit",
        json={
            "answers": [
                {
                    "question_id": question["id"],
                    "given_answer": (question["options"] or ["True"])[0],
                }
                for question in questions
            ]
        },
    )
    assert submit.status_code == 200, submit.text

    deck = user_a.post(
        "/api/v1/decks",
        json={"subject_id": subject_id, "document_id": document_id, "card_count": 4},
    )
    assert deck.status_code == 201, deck.text
    assert deck.json()["title"] == "Deck — energy"
    deck_id = deck.json()["id"]
    card_id = deck.json()["cards"][0]["id"]
    assert user_a.patch(f"/api/v1/flashcards/{card_id}", json={"known": True}).status_code == 200
    assert user_a.get(f"/api/v1/decks/{deck_id}").status_code == 200

    summary = user_a.get("/api/v1/progress/summary")
    assert summary.status_code == 200, summary.text
    payload = summary.json()
    assert payload["streak_days"] >= 1
    assert len(payload["activity_last_7_days"]) == 7
    assert payload["flashcards"]["total"] >= 4
    assert payload["flashcards"]["learning"] >= 0
    assert len(payload["quiz_scores"]) >= 1
    assert payload["quiz_scores"][0]["quiz_title"]
    assert payload["continue_studying"] is not None
    continue_item = payload["continue_studying"]
    assert continue_item["resource_type"] in {
        "note",
        "quiz",
        "deck",
        "subject",
        "document",
    }
    assert continue_item["href"].startswith("/")
    assert continue_item["suggested_action"].startswith("progress.action.")
    if continue_item["resource_type"] in {"note", "quiz", "deck", "subject"}:
        assert str(continue_item["resource_id"]) in continue_item["href"]

    weak = user_a.get("/api/v1/progress/weak-topics")
    assert weak.status_code == 200
    assert "items" in weak.json()

    # User B sees an empty private dashboard, never user A's continue target.
    empty = user_b.get("/api/v1/progress/summary")
    assert empty.status_code == 200
    other = empty.json()
    assert other["streak_days"] == 0
    assert other["quiz_scores"] == []
    assert other["flashcards"]["total"] == 0
    assert (
        other["continue_studying"] is None or other["continue_studying"]["resource_id"] != note_id
    )

    assert user_b.get("/api/v1/progress/weak-topics").json()["items"] == []


def test_streak_counts_consecutive_utc_days_from_the_database(
    app: FastAPI, user_a: UserClient
) -> None:
    """Runs the real SQL: distinct UTC days, independent of the connection's time zone."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import text

    from app.application.progress import ProgressService
    from app.data.models.study import StudyEvent
    from app.data.models.user import User

    me = user_a.get("/api/v1/auth/me").json()
    user_id = uuid.UUID(me["user"]["id"])
    now = datetime.now(UTC)
    # 23:30 UTC yesterday is already "today" in Tbilisi (UTC+4): it must still count as
    # yesterday, because streak days are UTC days whatever the session time zone is.
    late_yesterday = datetime(now.year, now.month, now.day, tzinfo=UTC) - timedelta(minutes=30)
    timestamps = [
        now,
        now - timedelta(minutes=5),  # same day twice: counted once
        late_yesterday,
        now - timedelta(days=2),
        now - timedelta(days=4),  # gap on day 3: not part of the streak
    ]

    with app.state.database.session_factory() as session:
        assert session.get(User, user_id) is not None
        for created_at in timestamps:
            session.add(
                StudyEvent(user_id=user_id, event_type="note_opened", created_at=created_at)
            )
        session.commit()

        session.execute(text("SET TIME ZONE 'Asia/Tbilisi'"))
        assert ProgressService(session)._streak_days(user_id) == 3

    assert user_a.get("/api/v1/progress/summary").json()["streak_days"] == 3


def test_deleting_a_subject_keeps_its_study_history(app: FastAPI, user_a: UserClient) -> None:
    """study_events.subject_id is cleared, but the event (and its user_id) must survive."""
    from sqlalchemy import select

    from app.data.models.study import StudyEvent

    subject = _create_subject(user_a, "History to keep")
    user_id = uuid.UUID(user_a.get("/api/v1/auth/me").json()["user"]["id"])
    with app.state.database.session_factory() as session:
        session.add(
            StudyEvent(
                user_id=user_id,
                event_type="note_opened",
                subject_id=uuid.UUID(subject["id"]),
                resource_title="Lecture notes",
            )
        )
        session.commit()

    response = user_a.delete(f"/api/v1/subjects/{subject['id']}")
    assert response.status_code == 204, response.text

    with app.state.database.session_factory() as session:
        events = list(
            session.scalars(
                select(StudyEvent).where(
                    StudyEvent.user_id == user_id, StudyEvent.resource_title == "Lecture notes"
                )
            )
        )
    assert len(events) == 1
    assert events[0].user_id == user_id
    assert events[0].subject_id is None


def test_continue_studying_skips_deleted_items(user_a: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(user_a)
    deck = user_a.post(
        "/api/v1/decks",
        json={"subject_id": subject_id, "document_id": document_id, "card_count": 4},
    )
    assert deck.status_code == 201, deck.text
    deck_id = deck.json()["id"]
    assert user_a.get(f"/api/v1/decks/{deck_id}").status_code == 200
    note = user_a.post("/api/v1/notes", json={"subject_id": subject_id, "document_id": document_id})
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    assert user_a.get(f"/api/v1/notes/{note_id}").status_code == 200

    before = user_a.get("/api/v1/progress/summary").json()["continue_studying"]
    assert before["resource_type"] == "note"

    assert user_a.delete(f"/api/v1/notes/{note_id}").status_code == 204
    after = user_a.get("/api/v1/progress/summary").json()["continue_studying"]
    # The newest event points at the deleted note; the next live item (the deck) is offered.
    assert after is not None
    assert after["resource_id"] != note_id
    assert after["resource_type"] == "deck"
    assert after["resource_id"] == deck_id


def test_list_endpoints_report_question_and_card_counts(user_a: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(user_a)
    quiz = user_a.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 3},
    )
    assert quiz.status_code == 201, quiz.text
    deck = user_a.post(
        "/api/v1/decks",
        json={"subject_id": subject_id, "document_id": document_id, "card_count": 4},
    )
    assert deck.status_code == 201, deck.text

    quizzes = {item["id"]: item for item in user_a.get("/api/v1/quizzes").json()["items"]}
    assert quizzes[quiz.json()["id"]]["question_count"] == len(quiz.json()["questions"])
    decks = {item["id"]: item for item in user_a.get("/api/v1/decks").json()["items"]}
    listed = decks[deck.json()["id"]]
    assert listed["card_count"] == len(deck.json()["cards"])
    assert listed["unlearned_count"] == len(deck.json()["cards"])  # new cards start unlearned


def test_submitting_a_completed_attempt_again_is_rejected(user_a: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(user_a)
    quiz = user_a.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 3},
    ).json()
    attempt_id = user_a.post(f"/api/v1/quizzes/{quiz['id']}/attempts").json()["id"]
    body = {
        "answers": [
            {"question_id": q["id"], "given_answer": (q["options"] or ["True"])[0]}
            for q in quiz["questions"]
        ]
    }
    url = f"/api/v1/quizzes/{quiz['id']}/attempts/{attempt_id}/submit"
    assert user_a.post(url, json=body).status_code == 200
    again = user_a.post(url, json=body)
    assert again.status_code == 422, again.text
    assert again.json()["error"]["code"] == "VALIDATION_ERROR"


def test_notes_need_document_text(user_a: UserClient) -> None:
    empty_subject = _create_subject(user_a, f"Empty {uuid.uuid4().hex[:6]}")
    response = user_a.post("/api/v1/notes", json={"subject_id": empty_subject["id"]})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"]["field"] == "subject_id"
