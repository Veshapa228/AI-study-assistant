# ADR 0005 — Synchronous endpoints and SQLAlchemy (initially)

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

FastAPI supports both `async def` and regular `def` endpoints. LLM calls are slow I/O operations,
which favours async for high concurrency, but async code has pitfalls: a single blocking call
stalls the event loop, and async SQLAlchemy restricts lazy loading.

## Decision

Use regular `def` endpoints and synchronous SQLAlchemy sessions. FastAPI runs synchronous endpoints
in a thread pool, so slow operations do not block other requests. Streaming responses use
synchronous generators. AI client interfaces are designed so that async implementations can be
introduced later.

## Alternatives considered

- **Fully async** (async endpoints + async SQLAlchemy) — more efficient under heavy concurrency,
  but harder to get right while learning.

## Consequences

- Simpler code and debugging.
- Each in-progress streaming chat occupies one thread; acceptable at demo scale.
- Revisit if load testing shows thread-pool exhaustion.
