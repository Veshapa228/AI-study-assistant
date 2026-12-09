"""Cohere embed client unit tests (HTTP mocked; no live API)."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.ai.cohere_embeddings import CohereEmbeddingClient
from app.domain.exceptions import ServiceUnavailableError


def _patch_client(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    original_client = httpx.Client

    def fake_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(handler)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", fake_client)


def test_cohere_embed_parses_float_vectors(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/embed"
        assert request.headers["Authorization"] == "Bearer test-key"
        body = request.read()
        assert b"embed-multilingual-v3.0" in body
        assert b"search_document" in body
        return httpx.Response(
            200,
            json={
                "embeddings": {"float": [[0.1] * 1024, [0.2] * 1024]},
                "meta": {"billed_units": {"input_tokens": 7}},
            },
        )

    _patch_client(monkeypatch, handler)
    client = CohereEmbeddingClient(
        api_key="test-key",
        model="embed-multilingual-v3.0",
        dimensions=1024,
    )
    result = client.embed(["one", "two"], input_type="search_document")
    assert len(result.vectors) == 2
    assert result.input_tokens == 7
    assert result.provider == "cohere"
    assert result.model == "embed-multilingual-v3.0"


def test_cohere_embed_maps_http_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"message": "down"})

    _patch_client(monkeypatch, handler)
    client = CohereEmbeddingClient(
        api_key="test-key",
        model="embed-multilingual-v3.0",
        dimensions=1024,
    )
    with pytest.raises(ServiceUnavailableError):
        client.embed(["x"], input_type="search_query")
