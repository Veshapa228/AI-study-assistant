"""Live quiz competitions between friends (social, stage 3)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from app.data.models.competition import Competition
from tests.integration.test_documents_api import UserClient
from tests.integration.test_social_api import _befriend, _user
from tests.integration.test_social_api import app as app  # noqa: F401  (fixture)
from tests.integration.test_social_api import uploads_root as uploads_root  # noqa: F401
from tests.integration.test_study_tools_api import _ready_subject_document

pytestmark = pytest.mark.integration

API = "/api/v1/competitions"


@pytest.fixture
def alice(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "alice")


@pytest.fixture
def bob(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "bob")


@pytest.fixture
def carol(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "carol")


def _create_topic_room(host: UserClient, count: int = 3) -> str:
    response = host.post(
        API,
        json={
            "source": "topic",
            "topic": "The water cycle",
            "question_count": count,
            "question_seconds": 10,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _shift_clock(app: FastAPI, room: str, seconds: float) -> None:
    """Move the current question's clock into the past, as if ``seconds`` had gone by."""
    delta = timedelta(seconds=seconds)
    with app.state.database.session_factory() as session:
        session.execute(
            update(Competition)
            .where(Competition.id == uuid.UUID(room))
            .values(
                question_started_at=Competition.question_started_at - delta,
                question_ended_at=Competition.question_ended_at - delta,
            )
        )
        session.commit()


def _state(client: UserClient, room: str) -> dict:  # type: ignore[type-arg]
    response = client.get(f"{API}/{room}")
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def test_room_is_only_for_the_hosts_friends(
    alice: UserClient, bob: UserClient, carol: UserClient
) -> None:
    _befriend(alice, bob)
    room = _create_topic_room(alice)
    lobby = _state(alice, room)
    assert lobby["status"] == "lobby" and lobby["is_host"] is True
    # The host previews the questions, answers included.
    assert len(lobby["questions"]) == 3
    assert all(q["correct_answer"] in q["options"] for q in lobby["questions"])

    # A friend can find the room by its code and join; a stranger cannot even see it.
    found = bob.get(f"{API}/code/{lobby['join_code'].lower()}")
    assert found.status_code == 200 and found.json()["id"] == room
    assert carol.get(f"{API}/code/{lobby['join_code']}").status_code == 404
    assert carol.get(f"{API}/{room}").status_code == 404
    assert carol.post(f"{API}/{room}/join").status_code == 404

    # Starting needs a second player.
    alone = alice.post(f"{API}/{room}/start")
    assert alone.status_code == 409
    assert alone.json()["error"]["details"]["reason"] == "not_enough_players"
    assert bob.post(f"{API}/{room}/join").status_code == 204
    bob_view = _state(bob, room)
    assert bob_view["my_status"] == "joined"
    assert bob_view["questions"] == []  # players do not get a preview
    assert bob.post(f"{API}/{room}/start").status_code == 409  # only the host starts


def test_invites_notify_friends_only(alice: UserClient, bob: UserClient, carol: UserClient) -> None:
    _befriend(alice, bob)
    room = _create_topic_room(alice)
    response = alice.post(
        f"{API}/{room}/invites", json={"user_ids": [str(bob.user_id), str(carol.user_id)]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["invited"] == 1
    listed = bob.get(API).json()["items"]
    assert [(i["id"], i["my_status"]) for i in listed] == [(room, "invited")]
    notifications = bob.get("/api/v1/notifications").json()["items"]
    assert notifications[0]["event_type"] == "competition_invite"
    assert notifications[0]["href"] == f"/competitions.html?room={room}"
    assert carol.get(API).json()["items"] == []


def test_full_game_scoring_and_rematch(app: FastAPI, alice: UserClient, bob: UserClient) -> None:  # noqa: F811
    _befriend(alice, bob)
    room = _create_topic_room(alice, count=3)
    questions = _state(alice, room)["questions"]
    assert bob.post(f"{API}/{room}/join").status_code == 204
    assert alice.post(f"{API}/{room}/start").status_code == 204

    countdown = _state(bob, room)
    assert countdown["phase"] == "countdown" and countdown["question"] is None
    early = bob.post(f"{API}/{room}/answers", json={"position": 0, "answer": "x"})
    assert early.status_code == 409

    _shift_clock(app, room, 4)  # countdown over, 1 s into question 1
    playing = _state(bob, room)
    assert playing["phase"] == "question" and playing["current_index"] == 0
    assert "correct_answer" not in playing["question"]
    assert playing["correct_answer"] is None

    first = questions[0]
    wrong = next(o for o in first["options"] if o != first["correct_answer"])
    right = alice.post(
        f"{API}/{room}/answers", json={"position": 0, "answer": first["correct_answer"]}
    )
    assert right.status_code == 200, right.text
    assert right.json()["is_correct"] is True
    assert 500 <= right.json()["points"] <= 1000
    again = alice.post(f"{API}/{room}/answers", json={"position": 0, "answer": wrong})
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "already_answered"
    not_option = bob.post(f"{API}/{room}/answers", json={"position": 0, "answer": "made up"})
    assert not_option.status_code == 422
    miss = bob.post(f"{API}/{room}/answers", json={"position": 0, "answer": wrong})
    assert miss.json() == {"is_correct": False, "points": 0}

    # Everyone answered, so the question closes at once and the answer is revealed.
    reveal = _state(bob, room)
    assert reveal["phase"] == "reveal"
    assert reveal["correct_answer"] == first["correct_answer"]
    assert reveal["my_answer"] == wrong and reveal["my_points"] == 0
    assert [p["score"] > 0 for p in reveal["players"]] == [True, False]  # alice leads

    # After the reveal the next question opens; nobody answers it and its time runs out.
    _shift_clock(app, room, 7)
    second = _state(alice, room)
    assert second["phase"] == "question" and second["current_index"] == 1
    _shift_clock(app, room, 12)
    late = alice.post(f"{API}/{room}/answers", json={"position": 1, "answer": "x"})
    assert late.status_code == 409
    assert _state(alice, room)["phase"] == "reveal"

    # Bob leaves; the last question then closes as soon as alice answers.
    _shift_clock(app, room, 7)
    assert bob.post(f"{API}/{room}/leave").status_code == 204
    third = questions[2]
    alice.post(f"{API}/{room}/answers", json={"position": 2, "answer": third["correct_answer"]})
    _shift_clock(app, room, 7)
    final = _state(alice, room)
    assert final["status"] == "finished" and final["phase"] == "finished"
    assert len(final["questions"]) == 3  # everyone can review the answers at the end
    assert final["players"][0]["correct_count"] == 2
    assert final["champion_ids"] == [str(alice.user_id)]  # alice won: she gets the bird

    # A rematch reuses the questions and invites the people who played.
    rematch = alice.post(f"{API}/{room}/rematch")
    assert rematch.status_code == 201
    new_room = rematch.json()["id"]
    assert alice.post(f"{API}/{room}/rematch").json()["id"] == new_room  # only once
    assert _state(bob, room)["rematch_id"] == new_room
    assert any(
        i["id"] == new_room and i["my_status"] == "invited" for i in bob.get(API).json()["items"]
    )
    assert len(_state(alice, new_room)["questions"]) == 3
    # ...and keeps it in the next round's lobby until that round starts.
    assert _state(bob, new_room)["champion_ids"] == [str(alice.user_id)]
    assert bob.post(f"{API}/{new_room}/join").status_code == 204
    assert alice.post(f"{API}/{new_room}/start").status_code == 204
    assert _state(alice, new_room)["champion_ids"] == []


def test_host_controls_and_quiz_source(alice: UserClient, bob: UserClient) -> None:
    subject_id, document_id = _ready_subject_document(alice)
    quiz = alice.post(
        "/api/v1/quizzes",
        json={"subject_id": subject_id, "document_id": document_id, "question_count": 4},
    )
    assert quiz.status_code == 201, quiz.text
    from_quiz = alice.post(
        API,
        json={
            "source": "quiz",
            "quiz_id": quiz.json()["id"],
            "question_count": 3,
            "question_seconds": 20,
        },
    )
    assert from_quiz.status_code == 201, from_quiz.text
    room = from_quiz.json()["id"]
    state = _state(alice, room)
    assert state["title"] == quiz.json()["title"] and len(state["questions"]) == 3

    # The host can drop a question in the lobby; positions stay continuous.
    assert alice.delete(f"{API}/{room}/questions/0").status_code == 204
    assert [q["position"] for q in _state(alice, room)["questions"]] == [0, 1]

    # Someone else's quiz cannot be used.
    stolen = bob.post(
        API,
        json={
            "source": "quiz",
            "quiz_id": quiz.json()["id"],
            "question_count": 3,
            "question_seconds": 20,
        },
    )
    assert stolen.status_code == 404

    # From documents uses the AI on the host's own material.
    from_docs = alice.post(
        API,
        json={
            "source": "documents",
            "subject_id": subject_id,
            "question_count": 3,
            "question_seconds": 30,
        },
    )
    assert from_docs.status_code == 201, from_docs.text

    # Bad settings and too many open rooms are refused.
    bad = alice.post(
        API, json={"source": "topic", "topic": "x", "question_count": 3, "question_seconds": 7}
    )
    assert bad.status_code == 422
    _create_topic_room(alice)
    too_many = alice.post(
        API,
        json={"source": "topic", "topic": "Rivers", "question_count": 3, "question_seconds": 10},
    )
    assert too_many.status_code == 409
    assert too_many.json()["error"]["details"]["reason"] == "too_many_rooms"

    # Cancelling frees a slot and hides the room from lists.
    assert alice.post(f"{API}/{room}/cancel").status_code == 204
    assert room not in [i["id"] for i in alice.get(API).json()["items"]]


def test_points_reward_speed() -> None:
    from app.application.competitions import points_for

    assert points_for(correct=False, elapsed=timedelta(seconds=1), seconds=20) == 0
    assert points_for(correct=True, elapsed=timedelta(0), seconds=20) == 1000
    assert points_for(correct=True, elapsed=timedelta(seconds=10), seconds=20) == 750
    assert points_for(correct=True, elapsed=timedelta(seconds=25), seconds=20) == 500
