"""Integration tests for authentication tables and repositories."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models.user import SecurityToken, User, UserSession
from app.data.repositories.login_attempts import LoginAttemptRepository
from app.data.repositories.security_tokens import SecurityTokenRepository
from app.data.repositories.sessions import SessionRepository
from app.data.repositories.users import UserRepository
from app.domain.enums import SecurityTokenPurpose, UiLanguage, UserRole
from app.security.passwords import hash_password, verify_password
from app.security.tokens import generate_token, hash_token

pytestmark = pytest.mark.integration


@pytest.fixture
def db_session(engine: Engine) -> Generator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


def test_user_round_trip_and_case_insensitive_email(db_session: Session) -> None:
    users = UserRepository(db_session)
    password_hash = hash_password("strong-password-1")
    user = users.add(
        User(
            email="Giorgi@Example.com",
            display_name="Giorgi",
            username=f"u_{uuid.uuid4().hex[:12]}",
            password_hash=password_hash,
            role=UserRole.USER.value,
            ui_language=UiLanguage.KA.value,
        )
    )
    db_session.flush()

    found = users.get_by_email("giorgi@example.com")
    assert found is not None
    assert found.id == user.id
    assert found.ui_language == UiLanguage.KA.value
    assert verify_password(found.password_hash, "strong-password-1")


def test_duplicate_email_rejected_case_insensitively(db_session: Session) -> None:
    users = UserRepository(db_session)
    users.add(
        User(
            email="dup@example.com",
            display_name="One",
            username=f"u_{uuid.uuid4().hex[:12]}",
            password_hash=hash_password("strong-password-1"),
        )
    )
    db_session.flush()
    with pytest.raises(IntegrityError):
        # UserRepository.add flushes immediately, so the unique index fails here.
        users.add(
            User(
                email="DUP@example.com",
                display_name="Two",
                username=f"u_{uuid.uuid4().hex[:12]}",
                password_hash=hash_password("strong-password-2"),
            )
        )
    db_session.rollback()


def test_session_lookup_by_raw_token_and_cascade_delete(db_session: Session) -> None:
    users = UserRepository(db_session)
    sessions = SessionRepository(db_session)
    user = users.add(
        User(
            email="session@example.com",
            display_name="Session",
            username=f"u_{uuid.uuid4().hex[:12]}",
            password_hash=hash_password("strong-password-1"),
        )
    )
    raw = generate_token()
    csrf_raw = generate_token()
    sessions.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(raw),
            csrf_token_hash=hash_token(csrf_raw),
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
    )
    db_session.flush()

    loaded = sessions.get_by_raw_token(raw)
    assert loaded is not None
    assert loaded.user.email == "session@example.com"
    assert sessions.get_by_raw_token("missing-token") is None

    user_id = user.id
    db_session.delete(user)
    db_session.flush()
    remaining = db_session.scalar(
        text("SELECT count(*) FROM user_sessions WHERE user_id = :uid"),
        {"uid": user_id},
    )
    assert remaining == 0


def test_security_token_usable_once(db_session: Session) -> None:
    users = UserRepository(db_session)
    tokens = SecurityTokenRepository(db_session)
    user = users.add(
        User(
            email="verify@example.com",
            display_name="Verify",
            username=f"u_{uuid.uuid4().hex[:12]}",
            password_hash=hash_password("strong-password-1"),
        )
    )
    raw = generate_token()
    now = datetime.now(UTC)
    tokens.add(
        SecurityToken(
            user_id=user.id,
            purpose=SecurityTokenPurpose.VERIFY_EMAIL.value,
            token_hash=hash_token(raw),
            expires_at=now + timedelta(hours=24),
        )
    )
    db_session.flush()

    usable = tokens.get_usable(
        raw,
        purpose=SecurityTokenPurpose.VERIFY_EMAIL,
        now=now,
    )
    assert usable is not None
    tokens.mark_used(usable, when=now)
    db_session.flush()
    assert tokens.get_usable(raw, purpose=SecurityTokenPurpose.VERIFY_EMAIL, now=now) is None


def test_login_attempt_failure_count(db_session: Session) -> None:
    attempts = LoginAttemptRepository(db_session)
    now = datetime.now(UTC)
    attempts.add(email="lock@example.com", succeeded=False, when=now)
    attempts.add(email="lock@example.com", succeeded=False, when=now)
    attempts.add(email="lock@example.com", succeeded=True, when=now)
    db_session.flush()

    since = now - timedelta(minutes=15)
    assert attempts.count_failures_since_last_success("LOCK@example.com", since=since) == 0
    # After the successful attempt, only later failures count; add two more failures.
    later = now + timedelta(seconds=1)
    attempts.add(email="lock@example.com", succeeded=False, when=later)
    attempts.add(email="lock@example.com", succeeded=False, when=later)
    db_session.flush()
    assert attempts.count_failures_since_last_success("LOCK@example.com", since=since) == 2
