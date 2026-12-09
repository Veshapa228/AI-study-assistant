"""Prompts for notes, quizzes and flashcard generation (Phase 8)."""

from __future__ import annotations

from app.ai.prompts import PromptExcerpt

NOTES_MARKER = "<<<STUDY_NOTES_TASK>>>"
QUIZ_MARKER = "<<<STUDY_QUIZ_TASK>>>"
FLASHCARDS_MARKER = "<<<STUDY_FLASHCARDS_TASK>>>"


def _excerpts_block(excerpts: list[PromptExcerpt]) -> str:
    if not excerpts:
        return "[no relevant excerpts]"
    return "\n\n".join(f"[{item.index}] {item.label}\n{item.content}" for item in excerpts)


def build_notes_prompt(excerpts: list[PromptExcerpt], *, language_hint: str) -> str:
    return f"""{NOTES_MARKER}
You create concise study notes from the document excerpts only.
Language: write the notes in {language_hint}.
Return plain markdown with a short title line starting with "# " then sections with bullet points.
Do not invent facts that are not in the excerpts.
If excerpts are insufficient, say so briefly.

EXCERPTS:
{_excerpts_block(excerpts)}
"""


def build_quiz_prompt(
    excerpts: list[PromptExcerpt], *, question_count: int, language_hint: str
) -> str:
    return f"""{QUIZ_MARKER}
Create exactly {question_count} quiz questions from the excerpts only.
Language: {language_hint}.
Return ONLY a JSON array. Each item:
{{
  "question_type": "mcq" or "tf",
  "question_text": "...",
  "options": ["A","B","C","D"] for mcq else ["True","False"],
  "correct_answer": "exact option text",
  "explanation": "short explanation grounded in excerpts",
  "topic": "short topic label",
  "source_index": 1
}}
Mix mcq and tf when possible. No markdown fences.

EXCERPTS:
{_excerpts_block(excerpts)}
"""


def build_flashcards_prompt(
    excerpts: list[PromptExcerpt], *, card_count: int, language_hint: str
) -> str:
    return f"""{FLASHCARDS_MARKER}
Create exactly {card_count} flashcards from the excerpts only.
Language: {language_hint}.
Return ONLY a JSON array. Each item:
{{"front": "...", "back": "...", "topic": "short topic"}}
No markdown fences.

EXCERPTS:
{_excerpts_block(excerpts)}
"""
