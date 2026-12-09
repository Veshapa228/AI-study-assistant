# ADR 0003 — PostgreSQL with pgvector as the vector store

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

RAG requires storing embeddings and running similarity search. Every search must be filtered by
document owner and conversation scope.

## Decision

Store embeddings in a `vector(N)` column of `document_chunks` in the same PostgreSQL database as
all relational data. Use cosine distance with an HNSW index (`vector_cosine_ops`). Keep a
`tsvector` column for future hybrid (keyword + vector) retrieval.

## Alternatives considered

- **Dedicated vector database** (e.g. Qdrant, Pinecone, Weaviate) — strong vector features, but a
  second data store to secure, back up, and keep consistent with ownership data.
- **In-memory / file-based index** (e.g. FAISS) — no multi-user filtering or transactions.

## Consequences

- Owner and scope filters run in the same SQL query as the similarity search.
- One backup, one transaction system, foreign keys between chunks and documents.
- The vector dimension is tied to the embedding model; changing models requires re-embedding.
- Sufficient performance for the expected scale; revisit only if measurements show a need.
