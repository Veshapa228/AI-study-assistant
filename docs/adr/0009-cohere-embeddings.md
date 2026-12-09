# ADR 0009 — Cohere multilingual embeddings for document vectors

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Phase 5 must embed document chunks for owner-filtered similarity search (ADR 0003). The product
requires English and Georgian study materials (FR-I18N-1, MASTER_SPECIFICATION open item:
Georgian support is decisive). Model identifiers and capabilities must come from provider
documentation, not invention.

## Decision

- Use **Cohere** as the default embedding provider via `POST https://api.cohere.com/v2/embed`.
- Default model: **`embed-multilingual-v3.0`** (1024 dimensions). Cohere’s supported-languages
  table for the multilingual embed model lists **`ka` (Georgian)** explicitly
  ([Supported Languages](https://docs.cohere.com/v2/docs/supported-languages)).
- Use Cohere `input_type`: `search_document` when indexing chunks, `search_query` when embedding
  a retrieval query (asymmetric retrieval).
- Store vectors in `document_chunks.embedding` as `vector(1024)` with cosine distance / HNSW
  (`vector_cosine_ops`), and record `embedding_model` on each row.
- Keep a provider-independent `EmbeddingClient` protocol in `backend/app/ai/` so the worker and
  (later) chat retrieval can switch providers without rewriting application code.
- In automated tests and when no API key is configured in `test`/`development`, use a
  **deterministic fake embedder** (never call the network from CI).
- Defer the chat LLM provider choice to Phase 6; Phase 5 only ships the embedding path plus an
  `llm_usage` table for token/cost accounting of embedding (and later chat) calls.

## Alternatives considered

- **OpenAI `text-embedding-3-small`** — strong general quality and adjustable dimensions, but
  published language lists reviewed for this decision do **not** list Georgian.
- **Self-hosted multilingual-E5** — XLM-R language coverage can include Georgian, but adds GPU/CPU
  ops burden and model packaging outside the agreed “API-accessible” path for v1.
- **Voyage multilingual models** — competitive multilingual retrieval; Georgian not verified from
  the pages consulted for this ADR the way Cohere lists `ka`.
- **Cohere `embed-v4.0` / `embed-v5.0-*`** — newer and flexible dimensions; language listing for
  Georgian is clearer on the multilingual v3 supported-languages page, so v3 multilingual is the
  conservative default. Switching later requires a migration and full re-embed.

## Consequences

- Embedding dimension **N = 1024** is fixed in the schema until a new ADR and migration.
- Production and real local embedding require `COHERE_API_KEY`.
- Changing the embedding model later means reprocessing documents (worker re-embed) and possibly
  altering the `vector(N)` column.
- Retrieval quality for Georgian must still be measured in `evals/` once chat exists (Phase 6);
  “language listed” is not a guarantee of high recall.
