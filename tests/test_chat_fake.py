"""Unit tests for the deterministic fake chat client and prompt builder."""

from app.ai.chat import ChatMessage, create_chat_client
from app.ai.fake_chat import FakeChatClient
from app.ai.prompts import PromptExcerpt, build_system_prompt
from app.config.settings import Settings
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_prompt_marks_missing_excerpts() -> None:
    from app.ai.prompts import EXCERPT_END, EXCERPT_START

    prompt = build_system_prompt([])
    assert EXCERPT_START in prompt
    assert "[no relevant excerpts]" in prompt
    assert EXCERPT_END in prompt


def test_prompt_includes_excerpt_labels() -> None:
    prompt = build_system_prompt(
        [PromptExcerpt(index=1, label="notes.pdf · p.2", content="Mitochondria produce ATP.")]
    )
    assert "[1] notes.pdf · p.2" in prompt
    assert "Mitochondria produce ATP." in prompt


def test_fake_chat_refuses_without_excerpts() -> None:
    client = FakeChatClient()
    text, usage = client.complete(
        [
            ChatMessage(role="system", content=build_system_prompt([])),
            ChatMessage(role="user", content="What is ATP?"),
        ]
    )
    assert "could not find" in text.lower()
    assert usage.provider == "fake"
    assert usage.output_tokens >= 1


def test_fake_chat_answers_from_excerpts() -> None:
    client = FakeChatClient()
    system = build_system_prompt(
        [PromptExcerpt(index=1, label="bio.pdf", content="ATP stores chemical energy.")]
    )
    chunks = list(
        client.stream(
            [
                ChatMessage(role="system", content=system),
                ChatMessage(role="user", content="What does ATP do?"),
            ]
        )
    )
    answer = "".join(chunks)
    assert "ATP stores chemical energy" in answer
    assert len(chunks) > 1


def test_fake_chat_notes_use_fenced_study_excerpts() -> None:
    from app.ai.study_prompts import build_notes_prompt

    client = FakeChatClient()
    system = build_notes_prompt(
        [PromptExcerpt(index=1, label="bio.pdf", content="ATP stores chemical energy.")],
        language_hint="English",
    )
    text, _usage = client.complete(
        [
            ChatMessage(role="system", content=system),
            ChatMessage(role="user", content="Generate notes"),
        ]
    )
    assert "Study notes" in text
    assert "ATP" in text


def test_create_chat_client_uses_fake_in_test_env() -> None:
    settings = Settings(
        _env_file=None,
        database_url=UNREACHABLE_DATABASE_URL,
        app_env="test",
        chat_provider="openai",
    )
    client = create_chat_client(settings)
    assert isinstance(client, FakeChatClient)
