"""Broader browser flow: ready document → chat → quiz generate (post-audit)."""

from __future__ import annotations

import json
import re
import uuid

import pytest
from fastapi import FastAPI
from playwright.sync_api import Page, expect
from tests.document_samples import build_pdf
from tests.e2e.conftest import PASSWORD, _token_from_email

from app.application.processing import DocumentProcessor
from app.email.sender import MemoryEmailSender
from app.security.cookies import CSRF_COOKIE, CSRF_HEADER

pytestmark = [pytest.mark.e2e, pytest.mark.integration]


def _login(page: Page, base_url: str, email: str) -> None:
    page.goto(f"{base_url}/login.html", wait_until="networkidle")
    page.locator("#login-email").fill(email)
    page.locator("#login-password").fill(PASSWORD)
    with page.expect_response(re.compile(r"/api/v1/auth/login")) as login_wait:
        page.locator('#login-form button[type="submit"]').click()
    assert login_wait.value.ok
    expect(page).to_have_url(re.compile(r"/$"))


def _csrf_headers(page: Page, base_url: str) -> dict[str, str]:
    cookies = page.context.cookies(base_url)
    token = next(cookie["value"] for cookie in cookies if cookie["name"] == CSRF_COOKIE)
    return {"Origin": base_url, CSRF_HEADER: token}


def test_upload_chat_and_quiz_generate(
    page: Page, e2e_base_url: str, e2e_app: FastAPI, e2e_mailer: MemoryEmailSender
) -> None:
    email = f"e2e-study-{uuid.uuid4().hex[:10]}@example.com"
    page.goto(f"{e2e_base_url}/register.html", wait_until="networkidle")
    page.locator("#register-email").fill(email)
    page.locator("#register-display-name").fill("Study E2E")
    page.locator("#register-username").fill(f"study_{uuid.uuid4().hex[:8]}")
    page.locator("#register-terms").check()
    page.locator("#register-password").fill(PASSWORD)
    page.locator("#register-language").select_option("en")
    with page.expect_response(re.compile(r"/api/v1/auth/register")) as register_wait:
        page.locator('#register-form button[type="submit"]').click()
    assert register_wait.value.ok

    token = _token_from_email(e2e_mailer)
    verify = page.request.post(
        f"{e2e_base_url}/api/v1/auth/verify-email",
        headers={"Content-Type": "application/json"},
        data=json.dumps({"token": token}),
    )
    assert verify.ok, verify.text()

    _login(page, e2e_base_url, email)
    headers = _csrf_headers(page, e2e_base_url)

    subject = page.request.post(
        f"{e2e_base_url}/api/v1/subjects",
        headers={**headers, "Content-Type": "application/json"},
        data=json.dumps({"name": "Biology E2E", "description": None}),
    )
    assert subject.ok, subject.text()
    subject_id = subject.json()["id"]

    pdf_bytes = build_pdf("Mitochondria produce ATP for the cell during respiration.")
    upload = page.request.post(
        f"{e2e_base_url}/api/v1/documents",
        headers=headers,
        multipart={
            "subject_id": subject_id,
            "file": {
                "name": "mito.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf_bytes,
            },
        },
    )
    assert upload.ok, upload.text()
    document_id = upload.json()["id"]

    processor = DocumentProcessor(
        e2e_app.state.database.session_factory,
        e2e_app.state.settings,
        e2e_app.state.storage,
        e2e_app.state.embeddings,
    )
    for _ in range(100):
        status = page.request.get(f"{e2e_base_url}/api/v1/documents/{document_id}").json()["status"]
        if status in ("ready", "failed"):
            assert status == "ready"
            break
        if not processor.process_next():
            break
    else:
        pytest.fail("document not processed")

    page.goto(f"{e2e_base_url}/chat.html", wait_until="networkidle")
    page.locator("#new-chat").click()
    page.locator("#chat-input").fill("What produces ATP?")
    with page.expect_response(re.compile(r"/api/v1/conversations/.+/messages")) as chat_wait:
        page.locator("#chat-send").click()
    assert chat_wait.value.ok
    expect(page.locator(".chat-message--assistant .chat-message__body")).to_be_visible(
        timeout=30_000
    )
    expect(page.locator(".chat-message--assistant .chat-message__body")).not_to_have_text("")

    page.goto(f"{e2e_base_url}/quizzes.html", wait_until="networkidle")
    page.locator("#generate-quiz").click()
    dialog = page.locator("dialog.generate-dialog[open]")
    dialog.locator("#generate-quiz-subject").select_option(subject_id)
    submit = dialog.locator('button[type="submit"]')
    expect(submit).to_be_enabled()  # enabled once the subject's ready documents have loaded
    with page.expect_response(re.compile(r"/api/v1/quizzes$")) as quiz_wait:
        submit.click()
    assert quiz_wait.value.ok
    expect(dialog).to_be_hidden()
    expect(page.locator("#quizzes-list .study-card").first).to_be_visible(timeout=60_000)
