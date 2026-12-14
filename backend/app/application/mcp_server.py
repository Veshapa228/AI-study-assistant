"""GiLu's MCP server: JSON-RPC messages from connected AI apps, answered with the person's data.

Implements the Model Context Protocol over Streamable HTTP without server-sent events: every
POST carries one JSON-RPC message and gets one JSON answer. Only tools are offered; each one
acts as the person who approved the app, through the same services as the website.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.chat import ChatClient
from app.ai.embeddings import EmbeddingClient
from app.application.progress import ProgressService
from app.application.retrieval import RetrievalService
from app.application.study_tools import StudyToolsService
from app.application.subjects import SubjectService
from app.config.settings import Settings
from app.data.models.document import Document
from app.data.models.user import User
from app.data.repositories.documents import DocumentRepository
from app.domain.exceptions import DomainError

SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
LATEST_VERSION = "2025-06-18"
SERVER_VERSION = "1.0.0"

INSTRUCTIONS = (
    "GiLu is a study assistant. These tools read and add to the signed-in student's own "
    "subjects, uploaded documents, notes, quizzes and flashcards. Use search_materials to "
    "answer from their course documents and cite the document names. Subjects, notes, "
    "quizzes and decks are identified by ids returned from the list tools."
)

# JSON-RPC 2.0 error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


@dataclass(slots=True)
class McpContext:
    session: Session
    settings: Settings
    embeddings: EmbeddingClient
    chat: ChatClient
    user: User

    @property
    def origin(self) -> str:
        return self.settings.app_origin.rstrip("/")

    def study(self) -> StudyToolsService:
        return StudyToolsService(self.session, self.settings, self.embeddings, self.chat)


class ToolInputError(Exception):
    """The app sent arguments that do not fit the tool; shown to the model so it can retry."""


# --- argument helpers ------------------------------------------------------------------------


def _optional_id(args: dict[str, Any], name: str) -> uuid.UUID | None:
    value = args.get(name)
    if value is None or value == "":
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise ToolInputError(f"'{name}' must be an id returned by a list tool.") from None


def _id(args: dict[str, Any], name: str) -> uuid.UUID:
    value = _optional_id(args, name)
    if value is None:
        raise ToolInputError(f"'{name}' is required.")
    return value


def _text(args: dict[str, Any], name: str, *, max_length: int) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ToolInputError(f"'{name}' is required text.")
    if len(value) > max_length:
        raise ToolInputError(f"'{name}' must be at most {max_length} characters.")
    return value


def _limit(args: dict[str, Any], *, default: int, maximum: int) -> int:
    value = args.get("limit", default)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ToolInputError(f"'limit' must be a whole number from 1 to {maximum}.")
    return value


def _iso(value: object) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else None


# --- tools ---------------------------------------------------------------------------------


def _list_subjects(ctx: McpContext, _args: dict[str, Any]) -> dict[str, Any]:
    rows, _total = SubjectService(ctx.session).list_subjects(ctx.user, limit=100, offset=0)
    return {
        "subjects": [
            {
                "id": str(subject.id),
                "name": subject.name,
                "description": subject.description,
                "documents": count,
                "url": f"{ctx.origin}/subject.html?id={subject.id}",
            }
            for subject, count in rows
        ]
    }


def _list_documents(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    subject_id = _optional_id(args, "subject_id")
    if subject_id is not None:
        SubjectService(ctx.session).require_subject(ctx.user, subject_id)
    documents, _total = DocumentRepository(ctx.session).list_for_user(
        ctx.user.id, subject_id=subject_id, limit=100, offset=0
    )
    return {
        "documents": [
            {
                "id": str(document.id),
                "name": document.original_filename,
                "subject_id": str(document.subject_id),
                "status": document.status,
                "pages": document.page_count,
            }
            for document in documents
        ]
    }


def _search_materials(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    query = _text(args, "query", max_length=500)
    subject_id = _optional_id(args, "subject_id")
    if subject_id is not None:
        SubjectService(ctx.session).require_subject(ctx.user, subject_id)
    limit = _limit(args, default=6, maximum=10)
    found = RetrievalService(ctx.session, ctx.settings, ctx.embeddings).search(
        ctx.user.id, query, limit=limit, subject_id=subject_id
    )
    document_ids = {item.chunk.document_id for item in found}
    names: dict[uuid.UUID, str] = {}
    if document_ids:
        rows = ctx.session.execute(
            select(Document.id, Document.original_filename).where(Document.id.in_(document_ids))
        )
        names = {document_id: name for document_id, name in rows}
    return {
        "results": [
            {
                "document": names.get(item.chunk.document_id, "Document"),
                "document_id": str(item.chunk.document_id),
                "pages": (
                    None
                    if item.chunk.page_start is None
                    else f"{item.chunk.page_start}-{item.chunk.page_end or item.chunk.page_start}"
                ),
                "text": item.chunk.content,
            }
            for item in found
        ]
    }


def _list_notes(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    notes, _total = ctx.study().list_notes(
        ctx.user.id, limit=_limit(args, default=30, maximum=100), offset=0
    )
    return {
        "notes": [
            {
                "id": str(note.id),
                "title": note.title,
                "subject_id": str(note.subject_id),
                "updated_at": _iso(note.updated_at),
            }
            for note in notes
        ]
    }


def _get_note(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    note_id = _id(args, "note_id")
    note = ctx.study().get_note(ctx.user.id, note_id)
    return {
        "id": str(note.id),
        "title": note.title,
        "subject_id": str(note.subject_id),
        "content": note.content,
        "url": f"{ctx.origin}/notes.html?id={note.id}",
    }


def _list_quizzes(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    study = ctx.study()
    quizzes, _total = study.list_quizzes(
        ctx.user.id, limit=_limit(args, default=30, maximum=100), offset=0
    )
    counts = study.question_counts([quiz.id for quiz in quizzes])
    return {
        "quizzes": [
            {
                "id": str(quiz.id),
                "title": quiz.title,
                "subject_id": str(quiz.subject_id),
                "questions": counts.get(quiz.id, 0),
            }
            for quiz in quizzes
        ]
    }


def _get_quiz(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    quiz_id = _id(args, "quiz_id")
    study = ctx.study()
    quiz = study.get_quiz(ctx.user.id, quiz_id)
    return {
        "id": str(quiz.id),
        "title": quiz.title,
        "url": f"{ctx.origin}/quizzes.html?id={quiz.id}",
        "questions": [
            {
                "type": question.question_type,
                "question": question.question_text,
                "options": question.options,
                "answer": question.correct_answer,
                "explanation": question.explanation,
                "topic": question.topic,
            }
            for question in study.quiz_questions(quiz.id)
        ],
    }


def _list_decks(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    study = ctx.study()
    decks, _total = study.list_decks(
        ctx.user.id, limit=_limit(args, default=30, maximum=100), offset=0
    )
    counts = study.deck_card_counts([deck.id for deck in decks])
    return {
        "decks": [
            {
                "id": str(deck.id),
                "title": deck.title,
                "subject_id": str(deck.subject_id),
                "cards": counts.get(deck.id, (0, 0))[0],
                "not_learned": counts.get(deck.id, (0, 0))[1],
            }
            for deck in decks
        ]
    }


def _get_deck(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    deck_id = _id(args, "deck_id")
    study = ctx.study()
    deck = study.get_deck(ctx.user.id, deck_id)
    return {
        "id": str(deck.id),
        "title": deck.title,
        "url": f"{ctx.origin}/flashcards.html?id={deck.id}",
        "cards": [
            {"front": card.front, "back": card.back, "status": card.status}
            for card in study.deck_cards(deck.id)
        ],
    }


def _progress(ctx: McpContext, _args: dict[str, Any]) -> dict[str, Any]:
    progress = ProgressService(ctx.session)
    summary = progress.summary(ctx.user.id)
    return {
        "streak_days": summary.streak_days,
        "flashcards": summary.flashcards,
        "recent_quiz_scores": summary.quiz_scores,
        "activity_last_7_days": summary.activity_last_7_days,
        "weak_topics": progress.weak_topics(ctx.user.id),
        "continue_studying": (
            dataclasses.asdict(summary.continue_studying) if summary.continue_studying else None
        ),
    }


def _create_note(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    subject_id = _id(args, "subject_id")
    note = ctx.study().create_note(
        ctx.user.id,
        subject_id=subject_id,
        title=_text(args, "title", max_length=200),
        content=_text(args, "content", max_length=100_000),
    )
    return {"id": str(note.id), "title": note.title, "url": f"{ctx.origin}/notes.html?id={note.id}"}


def _create_deck(ctx: McpContext, args: dict[str, Any]) -> dict[str, Any]:
    subject_id = _id(args, "subject_id")
    raw_cards = args.get("cards")
    if not isinstance(raw_cards, list) or not raw_cards:
        raise ToolInputError("'cards' must be a list of {front, back} objects.")
    cards: list[tuple[str, str]] = []
    for card in raw_cards:
        if not isinstance(card, dict):
            raise ToolInputError("Each card must be an object with 'front' and 'back'.")
        cards.append((str(card.get("front", "")), str(card.get("back", ""))))
    deck, saved = ctx.study().create_deck(
        ctx.user.id,
        subject_id=subject_id,
        title=_text(args, "title", max_length=200),
        cards=cards,
    )
    return {
        "id": str(deck.id),
        "title": deck.title,
        "cards": len(saved),
        "url": f"{ctx.origin}/flashcards.html?id={deck.id}",
    }


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    title: str
    description: str
    properties: dict[str, Any]
    required: tuple[str, ...]
    read_only: bool
    run: Callable[[McpContext, dict[str, Any]], dict[str, Any]]

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": {
                "type": "object",
                "properties": self.properties,
                "required": list(self.required),
                "additionalProperties": False,
            },
            "annotations": {
                "title": self.title,
                "readOnlyHint": self.read_only,
                "destructiveHint": False,
                "idempotentHint": self.read_only,
                "openWorldHint": False,
            },
        }


_ID = {"type": "string", "format": "uuid"}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 100, "description": "How many to return."}

TOOLS: tuple[Tool, ...] = (
    Tool(
        "list_subjects",
        "List subjects",
        "List the student's subjects (courses) with how many documents each has.",
        {},
        (),
        True,
        _list_subjects,
    ),
    Tool(
        "list_documents",
        "List documents",
        "List uploaded course documents, optionally only those of one subject.",
        {"subject_id": {**_ID, "description": "Only this subject's documents."}},
        (),
        True,
        _list_documents,
    ),
    Tool(
        "search_materials",
        "Search course materials",
        "Find the passages in the student's uploaded documents that best match a question or "
        "topic. Returns text excerpts with document names and pages, for answers with sources.",
        {
            "query": {"type": "string", "description": "A question or topic.", "maxLength": 500},
            "subject_id": {**_ID, "description": "Search only this subject."},
            "limit": {**_LIMIT, "maximum": 10, "description": "Passages to return (default 6)."},
        },
        ("query",),
        True,
        _search_materials,
    ),
    Tool(
        "list_notes",
        "List notes",
        "List the student's study notes, newest first.",
        {"limit": _LIMIT},
        (),
        True,
        _list_notes,
    ),
    Tool(
        "get_note",
        "Read a note",
        "Read one study note in full (Markdown).",
        {"note_id": _ID},
        ("note_id",),
        True,
        _get_note,
    ),
    Tool(
        "list_quizzes",
        "List quizzes",
        "List the student's quizzes with their number of questions.",
        {"limit": _LIMIT},
        (),
        True,
        _list_quizzes,
    ),
    Tool(
        "get_quiz",
        "Read a quiz",
        "Read a quiz's questions with options, correct answers and explanations.",
        {"quiz_id": _ID},
        ("quiz_id",),
        True,
        _get_quiz,
    ),
    Tool(
        "list_flashcard_decks",
        "List flashcard decks",
        "List flashcard decks with how many cards each has and how many are not learned yet.",
        {"limit": _LIMIT},
        (),
        True,
        _list_decks,
    ),
    Tool(
        "get_flashcard_deck",
        "Read a flashcard deck",
        "Read every card of a deck (front, back, learning or known).",
        {"deck_id": _ID},
        ("deck_id",),
        True,
        _get_deck,
    ),
    Tool(
        "get_study_progress",
        "Study progress",
        "The student's study streak, flashcard totals, recent quiz scores, activity in the "
        "last 7 days and the topics they most often get wrong.",
        {},
        (),
        True,
        _progress,
    ),
    Tool(
        "create_note",
        "Save a note",
        "Save a study note (Markdown, may contain $LaTeX$ math) in one of the student's "
        "subjects. Use list_subjects first to pick the subject.",
        {
            "subject_id": _ID,
            "title": {"type": "string", "maxLength": 200},
            "content": {"type": "string", "description": "Markdown.", "maxLength": 100000},
        },
        ("subject_id", "title", "content"),
        False,
        _create_note,
    ),
    Tool(
        "create_flashcard_deck",
        "Save a flashcard deck",
        "Save a new flashcard deck (1-200 cards) in one of the student's subjects. The cards "
        "appear in GiLu's Flashcards page for review. Use list_subjects first.",
        {
            "subject_id": _ID,
            "title": {"type": "string", "maxLength": 200},
            "cards": {
                "type": "array",
                "minItems": 1,
                "maxItems": 200,
                "items": {
                    "type": "object",
                    "properties": {
                        "front": {"type": "string", "maxLength": 2000},
                        "back": {"type": "string", "maxLength": 4000},
                    },
                    "required": ["front", "back"],
                },
            },
        },
        ("subject_id", "title", "cards"),
        False,
        _create_deck,
    ),
)
_TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


# --- JSON-RPC ----------------------------------------------------------------------------------


def error_response(request_id: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _result(request_id: object, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _tool_result(data: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    text = json.dumps(data, ensure_ascii=False, indent=1, default=str)
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "isError": is_error}
    if not is_error:
        result["structuredContent"] = json.loads(text)  # ids and dates as plain strings
    return result


def _call_tool(ctx: McpContext, params: dict[str, Any]) -> dict[str, Any]:
    tool = _TOOLS_BY_NAME.get(str(params.get("name")))
    if tool is None:
        raise KeyError(params.get("name"))
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        return _tool_result({"error": "'arguments' must be an object."}, is_error=True)
    unknown = set(arguments) - set(tool.properties)
    if unknown:
        return _tool_result(
            {"error": f"Unknown argument(s): {', '.join(sorted(unknown))}."}, is_error=True
        )
    try:
        return _tool_result(tool.run(ctx, arguments))
    except ToolInputError as exc:
        return _tool_result({"error": str(exc)}, is_error=True)
    except DomainError as exc:
        ctx.session.rollback()
        return _tool_result({"error": str(exc)}, is_error=True)


def handle_message(ctx: McpContext, message: object) -> dict[str, Any] | None:
    """Answer one JSON-RPC message; None for notifications and responses (nothing to send)."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error_response(None, INVALID_REQUEST, "Expected one JSON-RPC 2.0 message.")
    method = message.get("method")
    if "id" not in message:
        return None  # a notification, e.g. notifications/initialized
    request_id = message["id"]
    if not isinstance(method, str):
        return None  # a response to something we never asked; nothing to do
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return error_response(request_id, INVALID_PARAMS, "params must be an object.")

    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in SUPPORTED_VERSIONS else LATEST_VERSION
        return _result(
            request_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "gilu", "title": "GiLu", "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS,
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": [tool.describe() for tool in TOOLS]})
    if method == "tools/call":
        try:
            return _result(request_id, _call_tool(ctx, params))
        except KeyError:
            return error_response(request_id, INVALID_PARAMS, "Unknown tool.")
    if method in {"resources/list", "prompts/list"}:
        key = method.split("/")[0]
        return _result(request_id, {key: []})
    return error_response(request_id, METHOD_NOT_FOUND, f"Method not supported: {method}")
