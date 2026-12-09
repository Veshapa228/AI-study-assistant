"""Cohere Embed API v2 client (ADR 0009).

Verified against Cohere docs:
- Endpoint: ``POST https://api.cohere.com/v2/embed``
- Model: ``embed-multilingual-v3.0`` (1024 dims; Georgian ``ka`` listed)
- Required ``input_type`` for v3+: ``search_document`` / ``search_query``
- Response embeddings under ``embeddings.float`` when ``embedding_types: ["float"]``
"""

from __future__ import annotations

from typing import Any

import httpx

from app.ai.types import EmbeddingInputType, EmbeddingResult
from app.domain.exceptions import ServiceUnavailableError

COHERE_EMBED_URL = "https://api.cohere.com/v2/embed"


class CohereEmbeddingClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        dimensions: int,
        timeout_seconds: float = 60.0,
        batch_size: int = 96,
    ) -> None:
        if batch_size < 1 or batch_size > 96:
            raise ValueError("Cohere embed batch size must be between 1 and 96")
        self._api_key = api_key
        self._model = model
        self._dimensions = dimensions
        self._timeout = timeout_seconds
        self._batch_size = batch_size

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed(self, texts: list[str], *, input_type: EmbeddingInputType) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(
                vectors=[],
                model=self._model,
                input_tokens=0,
                provider="cohere",
            )
        vectors: list[list[float]] = []
        input_tokens = 0
        with httpx.Client(timeout=self._timeout) as client:
            for start in range(0, len(texts), self._batch_size):
                batch = texts[start : start + self._batch_size]
                payload: dict[str, Any] = {
                    "model": self._model,
                    "texts": batch,
                    "input_type": input_type,
                    "embedding_types": ["float"],
                }
                try:
                    response = client.post(
                        COHERE_EMBED_URL,
                        headers={
                            "Authorization": f"Bearer {self._api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except httpx.HTTPError as exc:
                    raise ServiceUnavailableError(
                        "The embedding service is temporarily unavailable."
                    ) from exc
                if response.status_code >= 500:
                    raise ServiceUnavailableError(
                        "The embedding service is temporarily unavailable."
                    )
                if response.status_code >= 400:
                    # Do not include response body: it may echo input text.
                    raise ServiceUnavailableError(
                        "The embedding service rejected the request. Please try again later."
                    )
                body = response.json()
                float_vectors = body.get("embeddings", {}).get("float")
                if not isinstance(float_vectors, list) or len(float_vectors) != len(batch):
                    raise ServiceUnavailableError(
                        "The embedding service returned an unexpected response."
                    )
                for vector in float_vectors:
                    if not isinstance(vector, list) or len(vector) != self._dimensions:
                        raise ServiceUnavailableError(
                            "The embedding service returned an unexpected response."
                        )
                    vectors.append([float(value) for value in vector])
                meta = body.get("meta") or {}
                billed = (meta.get("billed_units") or {}).get("input_tokens")
                if isinstance(billed, int):
                    input_tokens += billed
                else:
                    input_tokens += sum(max(1, len(text.split())) for text in batch)
        return EmbeddingResult(
            vectors=vectors,
            model=self._model,
            input_tokens=input_tokens,
            provider="cohere",
        )
