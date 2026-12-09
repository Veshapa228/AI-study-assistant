"""Browser E2E fixtures: live uvicorn + Playwright (Phase 14)."""

from __future__ import annotations

import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import uvicorn
from fastapi import FastAPI

from app.config.settings import Settings
from app.email.sender import MemoryEmailSender
from app.main import create_app

# Reuse the integration DB migration fixtures.
pytest_plugins = ["tests.integration.conftest"]

PASSWORD = "correct-horse-1"
ORIGIN_HOST = "127.0.0.1"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((ORIGIN_HOST, 0))
        return int(sock.getsockname()[1])


def _token_from_email(mailer: MemoryEmailSender) -> str:
    assert mailer.messages, "expected a verification email"
    match = re.search(r"https?://\S+", mailer.messages[-1].text_body)
    assert match is not None
    query = parse_qs(urlparse(match.group(0)).query)
    token = query.get("token", [None])[0]
    assert token
    return token


@pytest.fixture
def e2e_uploads_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("e2e-uploads")


@pytest.fixture
def e2e_app(migrated_database: str, e2e_uploads_root: Path) -> FastAPI:
    port = _free_port()
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=migrated_database,
        app_origin=f"http://{ORIGIN_HOST}:{port}",
        uploads_root=e2e_uploads_root,
        embedding_provider="fake",
        chat_provider="fake",
        web_search_provider="fake",
    )
    app = create_app(settings)
    # Stash the bound port for the live-server fixture (test-only attribute).
    app.state.e2e_port = port
    return app


@pytest.fixture
def e2e_base_url(e2e_app: FastAPI) -> Iterator[str]:
    port = int(e2e_app.state.e2e_port)
    config = uvicorn.Config(
        e2e_app,
        host=ORIGIN_HOST,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        while time.time() < deadline:
            try:
                sock.connect((ORIGIN_HOST, port))
                break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("E2E server did not start in time")
    try:
        yield f"http://{ORIGIN_HOST}:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def e2e_mailer(e2e_app: FastAPI) -> MemoryEmailSender:
    mailer = e2e_app.state.mailer
    assert isinstance(mailer, MemoryEmailSender)
    return mailer


@pytest.fixture(scope="session")
def browser_context_args() -> dict[str, object]:
    # Critical flows only need Chromium; keep CI / local installs small.
    return {"viewport": {"width": 1280, "height": 720}}
