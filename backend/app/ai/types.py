"""Shared AI value types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

EmbeddingInputType = Literal["search_document", "search_query"]


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    """Vectors plus usage metadata from one embed request."""

    vectors: list[list[float]]
    model: str
    input_tokens: int
    provider: str
