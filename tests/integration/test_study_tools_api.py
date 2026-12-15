"""Notes, quizzes and flashcards API tests (Phase 8)."""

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
    return tmp_path_factory.mktemp("study-uploads")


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
        _sign_in(client, "study-a")
        yield client


@pytest.fixture
def user_b(app: FastAPI) -> Iterator[UserClient]:
    with UserClient(app) as client:
        _sign_in(client, "study-b")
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
    subject = _create_subject(client, f"Biology {uuid.uuid4().hex[:6]}")
    response = client.post(
        "/api/v1/documents",
        data={"subject_id": subject["id"]},
        files={
            "file": (
                "cell.pdf",
                build_pdf("Mitochondria produce ATP for the cell."),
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


def test_notes_quiz_deck_isolation(user_a: UserClient, user_b: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(user_a)

    note = user_a.post(
        "/api/v1/notes",
        json={"subject_id": subject_id, "document_id": document_id},
    )
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    assert "ATP" in note.json()["content"] or "Study notes" in note.json()["title"]

    quiz = user_a.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 3},
    )
    assert quiz.status_code == 201, quiz.text
    quiz_id = quiz.json()["id"]
    questions = quiz.json()["questions"]
    assert len(questions) == 3

    attempt = user_a.post(f"/api/v1/quizzes/{quiz_id}/attempts")
    assert attempt.status_code == 201
    attempt_id = attempt.json()["id"]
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
    assert submit.json()["attempt"]["max_score"] == 3

    deck = user_a.post(
        "/api/v1/decks",
        json={"subject_id": subject_id, "document_id": document_id, "card_count": 4},
    )
    assert deck.status_code == 201, deck.text
    card_id = deck.json()["cards"][0]["id"]
    reviewed = user_a.patch(f"/api/v1/flashcards/{card_id}", json={"known": True})
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "known"

    deck_id = deck.json()["id"]
    all_cards = user_a.get(f"/api/v1/decks/{deck_id}/review")
    assert all_cards.status_code == 200
    assert len(all_cards.json()) == len(deck.json()["cards"])
    unlearned = user_a.get(f"/api/v1/decks/{deck_id}/review", params={"only_unlearned": "true"})
    assert unlearned.status_code == 200
    unlearned_ids = {card["id"] for card in unlearned.json()}
    assert card_id not in unlearned_ids
    assert len(unlearned_ids) == len(deck.json()["cards"]) - 1
    assert user_a.get(f"/api/v1/decks/{deck_id}").json()["unlearned_count"] == len(unlearned_ids)

    georgian = user_a.post(
        "/api/v1/quizzes",
        json={
            "subject_id": subject_id,
            "document_id": document_id,
            "question_count": 3,
            "language": "ka",
        },
    )
    assert georgian.status_code == 201, georgian.text
    true_false = [q for q in georgian.json()["questions"] if q["question_type"] == "tf"]
    assert true_false and all(q["options"] == ["მართალია", "მცდარია"] for q in true_false)
    assert (
        user_a.post(
            "/api/v1/decks",
            json={"subject_id": subject_id, "card_count": 4, "language": "fr"},
        ).status_code
        == 422
    )

    assert user_b.get(f"/api/v1/notes/{note_id}").status_code == 404
    assert user_b.get(f"/api/v1/quizzes/{quiz_id}").status_code == 404
    assert user_b.get(f"/api/v1/decks/{deck.json()['id']}").status_code == 404
    assert user_b.patch(f"/api/v1/flashcards/{card_id}", json={"known": False}).status_code == 404


def test_note_translation_is_made_once_and_kept_private(
    user_a: UserClient, user_b: UserClient
) -> None:
    from sqlalchemy import func, select

    from app.data.models.usage import LlmUsage

    subject_id, document_id = _ready_subject_document(user_a)
    note = user_a.post("/api/v1/notes", json={"subject_id": subject_id, "document_id": document_id})
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]

    first = user_a.post(f"/api/v1/notes/{note_id}/translate", json={"language": "ka"})
    assert first.status_code == 200, first.text
    assert first.json()["language"] == "ka"
    assert first.json()["content"].startswith("[Georgian]")

    again = user_a.post(f"/api/v1/notes/{note_id}/translate", json={"language": "ka"})
    assert again.json()["content"] == first.json()["content"]

    app = user_a.app
    assert isinstance(app, FastAPI)
    with app.state.database.session_factory() as session:
        calls = session.scalar(
            select(func.count())
            .select_from(LlmUsage)
            .where(LlmUsage.user_id == user_a.user_id, LlmUsage.operation == "note_translation")
        )
    assert calls == 1

    assert (
        user_a.post(f"/api/v1/notes/{note_id}/translate", json={"language": "fr"}).status_code
        == 422
    )
    assert (
        user_b.post(f"/api/v1/notes/{note_id}/translate", json={"language": "ka"}).status_code
        == 404
    )


PHOTO = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _process_all(client: UserClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    processor = DocumentProcessor(
        app.state.database.session_factory,
        app.state.settings,
        app.state.storage,
        app.state.embeddings,
    )
    for _ in range(20):
        if not processor.process_next():
            break


def test_photos_become_a_document_that_study_tools_can_use(
    user_a: UserClient, user_b: UserClient
) -> None:
    subject = _create_subject(user_a, f"Photos {uuid.uuid4().hex[:6]}")
    created = user_a.post(
        "/api/v1/documents/from-photos",
        data={"subject_id": subject["id"]},
        files=[
            ("files", ("page1.png", PHOTO, "image/png")),
            ("files", ("page2.jpg", b"\xff\xd8\xff" + b"\x00" * 40, "image/jpeg")),
        ],
    )
    assert created.status_code == 201, created.text
    document = created.json()
    assert document["file_type"] == "md"
    assert document["original_filename"] == "Photo notes (2 photos).md"

    _process_all(user_a)
    ready = user_a.get(f"/api/v1/documents/{document['id']}").json()
    assert ready["status"] == "ready"

    note = user_a.post(
        "/api/v1/notes", json={"subject_id": subject["id"], "document_id": document["id"]}
    )
    assert note.status_code == 201, note.text

    # Another user cannot add photos to this subject.
    foreign = user_b.post(
        "/api/v1/documents/from-photos",
        data={"subject_id": subject["id"]},
        files=[("files", ("page.png", PHOTO, "image/png"))],
    )
    assert foreign.status_code == 404


def test_photos_must_be_pictures_and_at_most_six(user_a: UserClient) -> None:
    subject = _create_subject(user_a, f"Photos {uuid.uuid4().hex[:6]}")
    not_photo = user_a.post(
        "/api/v1/documents/from-photos",
        data={"subject_id": subject["id"]},
        files=[("files", ("notes.pdf", build_pdf("Text"), "application/pdf"))],
    )
    assert not_photo.status_code == 422
    assert not_photo.json()["error"]["details"]["reason"] == "not_a_photo"

    too_many = user_a.post(
        "/api/v1/documents/from-photos",
        data={"subject_id": subject["id"]},
        files=[("files", (f"p{i}.png", PHOTO, "image/png")) for i in range(7)],
    )
    assert too_many.status_code == 422
    assert too_many.json()["error"]["details"]["reason"] == "too_many_photos"


def test_exam_prep_mock_exams_history_and_plan(user_a: UserClient, user_b: UserClient) -> None:
    from datetime import date, timedelta

    subject_id, _document_id = _ready_subject_document(user_a)
    today = date.today()
    exam_day = (today + timedelta(days=20)).isoformat()
    created = user_a.post(
        f"/api/v1/exams?today={today.isoformat()}",
        json={"subject_id": subject_id, "title": "Biology final", "exam_date": exam_day},
    )
    assert created.status_code == 201, created.text
    exam = created.json()
    assert exam["days_left"] == 20
    assert exam["mock_count"] == 0

    detail = user_a.get(f"/api/v1/exams/{exam['id']}?today={today.isoformat()}").json()
    assert detail["has_documents"] is True
    assert [item["kind"] for item in detail["plan"]][0] == "mock_exam"

    mock = user_a.post(f"/api/v1/exams/{exam['id']}/mocks", json={"question_count": 10})
    assert mock.status_code == 201, mock.text
    assert mock.json()["time_limit_minutes"] == 15
    quiz_id = mock.json()["quiz_id"]

    quiz = user_a.get(f"/api/v1/quizzes/{quiz_id}").json()
    assert quiz["exam_id"] == exam["id"]
    assert quiz["time_limit_minutes"] == 15

    # Time ran out with only the first question answered: the rest count as wrong.
    attempt = user_a.post(f"/api/v1/quizzes/{quiz_id}/attempts").json()
    questions = quiz["questions"]
    first = questions[0]
    answers = [{"question_id": first["id"], "given_answer": (first["options"] or ["True"])[0]}]
    answers += [{"question_id": q["id"], "given_answer": ""} for q in questions[1:]]
    submitted = user_a.post(
        f"/api/v1/quizzes/{quiz_id}/attempts/{attempt['id']}/submit", json={"answers": answers}
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["attempt"]["score"] <= 1

    detail = user_a.get(f"/api/v1/exams/{exam['id']}?today={today.isoformat()}").json()
    assert len(detail["mocks"]) == 1
    assert detail["mocks"][0]["attempts"] == 1
    assert len(detail["history"]) == 1
    assert detail["weak_topics"]
    kinds = [item["kind"] for item in detail["plan"]]
    assert "mock_exam" not in kinds  # just taken one
    assert "weak_topic" in kinds

    assert user_b.get(f"/api/v1/exams/{exam['id']}").status_code == 404
    assert (
        user_b.post(f"/api/v1/exams/{exam['id']}/mocks", json={"question_count": 10}).status_code
        == 404
    )
    past = user_a.post(
        "/api/v1/exams",
        json={"subject_id": subject_id, "title": "Old", "exam_date": "2020-01-01"},
    )
    assert past.status_code == 422

    assert user_a.delete(f"/api/v1/exams/{exam['id']}").status_code == 204
    assert user_a.get(f"/api/v1/quizzes/{quiz_id}").status_code == 404


def test_ordinary_quizzes_still_need_every_answer(user_a: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(user_a)
    quiz = user_a.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 3},
    ).json()
    attempt = user_a.post(f"/api/v1/quizzes/{quiz['id']}/attempts").json()
    blank = [{"question_id": q["id"], "given_answer": ""} for q in quiz["questions"]]
    response = user_a.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts/{attempt['id']}/submit", json={"answers": blank}
    )
    assert response.status_code == 422


def test_national_exam_tests_are_linked_and_load_privately(
    user_a: UserClient, user_b: UserClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.application import national_exams

    catalog = user_a.get("/api/v1/national-exams").json()
    assert {item["year"] for item in catalog["items"]} == {2025, 2026}
    math = next(item for item in catalog["items"] if item["id"] == "2026-math-1")
    assert math["test_url"].startswith("https://naec.ge/uploads/postData/")
    assert math["key_url"]

    fetched: list[str] = []

    def fake_download(url: str, *, max_bytes: int) -> bytes:
        fetched.append(url)
        return build_pdf(f"National exam mathematics {uuid.uuid4().hex}")

    monkeypatch.setattr(national_exams, "_download", fake_download)
    subject = _create_subject(user_a, f"Math {uuid.uuid4().hex[:6]}")
    loaded = user_a.post(
        "/api/v1/national-exams/2026-math-1/import",
        json={"subject_id": subject["id"], "title": "ეროვნული გამოცდა 2026 — მათემატიკა I"},
    )
    assert loaded.status_code == 201, loaded.text
    assert fetched == [math["test_url"]]
    assert loaded.json()["original_filename"] == "ეროვნული გამოცდა 2026 — მათემატიკა I.pdf"
    # Private: other users cannot see it or load into this subject.
    assert user_b.get(f"/api/v1/documents/{loaded.json()['id']}").status_code == 404
    other = user_b.post(
        "/api/v1/national-exams/2026-math-1/import",
        json={"subject_id": subject["id"], "title": "x"},
    )
    assert other.status_code == 404
    assert len(fetched) == 1  # nothing downloaded for someone else's subject
    missing = user_a.post(
        "/api/v1/national-exams/1999-math-1/import",
        json={"subject_id": subject["id"], "title": "x"},
    )
    assert missing.status_code == 404
