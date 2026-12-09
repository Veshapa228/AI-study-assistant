"""Deterministic fake embedder for tests and local runs without an API key."""

from __future__ import annotations

import hashlib
import math

from app.ai.types import EmbeddingInputType, EmbeddingResult


class FakeEmbeddingClient:
    """Hash-based unit vectors: same text → same vector; enough for isolation and wiring tests."""

    def __init__(self, *, dimensions: int = 1024, model: str = "fake-embed-v1") -> None:
        if dimensions < 8:
            raise ValueError("Fake embedder needs at least 8 dimensions")
        self._dimensions = dimensions
        self._model = model

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed(self, texts: list[str], *, input_type: EmbeddingInputType) -> EmbeddingResult:
        del input_type  # Fake ignores asymmetry; real Cohere uses input_type.
        vectors = [_unit_vector(text, self._dimensions) for text in texts]
        input_tokens = sum(max(1, len(text.split())) for text in texts)
        return EmbeddingResult(
            vectors=vectors,
            model=self._model,
            input_tokens=input_tokens,
            provider="fake",
        )


def _unit_vector(text: str, dimensions: int) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    values: list[float] = []
    while len(values) < dimensions:
        digest = hashlib.sha256(digest).digest()
        for byte in digest:
            values.append((byte / 255.0) * 2.0 - 1.0)
            if len(values) >= dimensions:
                break
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]
