"""Unit tests for the deterministic fake embedder."""

from app.ai.fake import FakeEmbeddingClient


def test_fake_embedder_is_deterministic_and_normalized() -> None:
    client = FakeEmbeddingClient(dimensions=32)
    first = client.embed(["hello world"], input_type="search_document")
    second = client.embed(["hello world"], input_type="search_query")
    assert first.vectors[0] == second.vectors[0]
    assert len(first.vectors[0]) == 32
    assert abs(sum(v * v for v in first.vectors[0]) - 1.0) < 1e-6
    assert first.provider == "fake"
    different = client.embed(["გამარჯობა"], input_type="search_document")
    assert different.vectors[0] != first.vectors[0]


def test_fake_embedder_batches() -> None:
    client = FakeEmbeddingClient(dimensions=16)
    result = client.embed(["a", "b", "c"], input_type="search_document")
    assert len(result.vectors) == 3
    assert result.input_tokens >= 3
