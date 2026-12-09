"""Deterministic fake embedder for tests and local runs without an API key."""

from __future__ import annotations

import hashlib
import math
import re

from app.ai.types import EmbeddingInputType, EmbeddingResult

_TOKEN = re.compile(r"\S+")


class FakeEmbeddingClient:
    """Bag-of-words style unit vectors so overlapping text ranks nearer than unrelated text."""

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
        del input_type
        vectors = [_unit_vector(text, self._dimensions) for text in texts]
        input_tokens = sum(max(1, len(_TOKEN.findall(text))) for text in texts)
        return EmbeddingResult(
            vectors=vectors,
            model=self._model,
            input_tokens=input_tokens,
            provider="fake",
        )


def _unit_vector(text: str, dimensions: int) -> list[float]:
    values = [0.0] * dimensions
    tokens = _TOKEN.findall(text.lower()) or ["_empty_"]
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        for offset in range(0, min(len(digest), 16)):
            index = digest[offset] % dimensions
            sign = 1.0 if digest[(offset + 1) % len(digest)] % 2 == 0 else -1.0
            values[index] += sign
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]
