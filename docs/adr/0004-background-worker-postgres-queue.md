# ADR 0004 — Background worker with a PostgreSQL-backed job queue

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Extracting, chunking, and embedding a large document can take from seconds to minutes. Doing this
inside an HTTP request risks timeouts and lost work.

## Decision

- The upload endpoint stores the file, creates a `documents` row (`pending`) and a
  `processing_jobs` row, and returns immediately.
- A separate **worker** process (same Docker image, different command) claims jobs using
  `SELECT … FOR UPDATE SKIP LOCKED`, processes them, and updates status.
- Failed jobs record the error and can be retried by the user.

## Alternatives considered

- **Processing inside the request** — simplest, but fragile for large files.
- **FastAPI `BackgroundTasks`** — runs in the web process; work is lost if the process restarts.
- **Redis + Celery/ARQ** — robust, but adds a new service without a demonstrated need.

## Consequences

- One additional container (`worker`), but no new infrastructure technology.
- Processing survives web process restarts.
- The frontend polls document status.
- Can migrate to a dedicated queue later if throughput requires it.
