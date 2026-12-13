"""Old sign-in rows are cleaned up, and hot endpoints keep a fixed number of queries."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.application.retention import purge_expired_auth_rows
from app.data.models.user import (
    LoginAttempt,
    PendingOAuthSignup,
    SecurityToken,
    User,
    UserSession,
)
from app.domain.enums import SecurityTokenPurpose, UiLanguage, UserRole
from app.security.tokens import generate_token, hash_token
from tests.integration.test_auth_models import db_session as db_session  # noqa: F401
from tests.integration.test_documents_api import UserClient
from tests.integration.test_social_api import _befriend, _user
from tests.integration.test_social_api import app as app  # noqa: F401
from tests.integration.test_social_api import uploads_root as uploads_root  # noqa: F401

pytestmark = pytest.mark.integration
MESSAGES = "/api/v1/social/messages"


def _new_user(session: Session) -> User:
    user = User(
        email=f"r-{uuid.uuid4().hex[:10]}@example.com",
        display_name="Retention",
        username=f"r_{uuid.uuid4().hex[:12]}",
        password_hash="x",
        role=UserRole.USER.value,
        ui_language=UiLanguage.EN.value,
    )
    session.add(user)
    session.flush()
    return user


def _count(session: Session, column: InstrumentedAttribute[Any], value: object) -> int:
    return int(session.scalar(select(func.count()).where(column == value)) or 0)


def test_purge_removes_only_expired_sign_in_rows(db_session: Session) -> None:  # noqa: F811
    now = datetime.now(UTC)
    user = _new_user(db_session)
    email = user.email
    for expires in (now - timedelta(minutes=1), now + timedelta(days=1)):
        db_session.add(
            UserSession(
                user_id=user.id,
                token_hash=hash_token(generate_token()),
                csrf_token_hash=hash_token(generate_token()),
                expires_at=expires,
            )
        )
    for expires in (now - timedelta(days=8), now - timedelta(days=1)):
        db_session.add(
            SecurityToken(
                user_id=user.id,
                purpose=SecurityTokenPurpose.RESET_PASSWORD.value,
                token_hash=hash_token(generate_token()),
                expires_at=expires,
            )
        )
    for when in (now - timedelta(days=31), now - timedelta(days=1)):
        db_session.add(LoginAttempt(email_normalized=email, attempted_at=when, succeeded=False))
    subject = f"google-{uuid.uuid4().hex}"
    for expires in (now - timedelta(minutes=1), now + timedelta(minutes=10)):
        db_session.add(
            PendingOAuthSignup(
                token_hash=hash_token(generate_token()),
                provider="google",
                subject=subject,
                email=email,
                display_name="Retention",
                next_path="/",
                expires_at=expires,
            )
        )
    db_session.flush()

    purged = purge_expired_auth_rows(db_session, now=now)

    assert purged.sessions >= 1 and purged.login_attempts >= 1
    assert _count(db_session, UserSession.user_id, user.id) == 1
    # Links expired a day ago are kept a little longer; older ones go.
    assert _count(db_session, SecurityToken.user_id, user.id) == 1
    assert _count(db_session, LoginAttempt.email_normalized, email) == 1
    assert _count(db_session, PendingOAuthSignup.subject, subject) == 1


def _queries(app: FastAPI, client: UserClient, url: str) -> int:  # noqa: F811
    engine: Engine = app.state.database.engine
    count = 0

    def hit(*_args: object) -> None:
        nonlocal count
        count += 1

    event.listen(engine, "before_cursor_execute", hit)
    try:
        assert client.get(url).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", hit)
    return count


def test_chat_list_and_unread_count_do_not_grow_with_chats(app: FastAPI) -> None:  # noqa: F811
    users: list[Iterator[UserClient]] = []
    hub_gen = _user(app, "hub")
    hub = next(hub_gen)

    def add_chat() -> None:
        gen = _user(app, f"friend{len(users)}")
        friend = next(gen)
        users.append(gen)
        _befriend(hub, friend)
        thread = hub.post(f"{MESSAGES}/threads", json={"user_id": str(friend.user_id)})
        friend.post(f"{MESSAGES}/threads/{thread.json()['id']}/messages", json={"body": "hi"})

    add_chat()
    before = {u: _queries(app, hub, u) for u in (f"{MESSAGES}/threads", f"{MESSAGES}/unread-count")}
    for _ in range(3):
        add_chat()
    after = {u: _queries(app, hub, u) for u in before}

    assert after == before
    assert hub.get(f"{MESSAGES}/unread-count").json()["unread_count"] == 4
    threads = hub.get(f"{MESSAGES}/threads").json()["items"]
    assert [t["unread_count"] for t in threads] == [1, 1, 1, 1]


def test_signed_in_requests_do_not_write_the_session_every_time(app: FastAPI) -> None:  # noqa: F811
    client = next(_user(app, "steady"))
    assert client.get("/api/v1/auth/me").status_code == 200
    # Within a minute of the last update, checking the session is a single read.
    assert _queries(app, client, "/api/v1/auth/me") == 1
