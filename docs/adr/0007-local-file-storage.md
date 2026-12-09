# ADR 0007 — Local file storage behind a storage interface

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Uploaded documents (up to 20 MB each) must be stored for processing and possible reprocessing
(e.g. after changing the embedding model).

## Decision

- Store files on the filesystem in a Docker volume behind a `FileStorage` interface.
- Path format: `uploads/<user_id>/<document_uuid>.<ext>` — never the user-supplied filename.
- Stream uploads to a temporary file while enforcing the size limit and computing SHA-256; move
  into place only after validation.

## Alternatives considered

- **PostgreSQL `bytea`** — single backup, but bloats the database; discouraged by project rules.
- **S3-compatible object storage** — scalable and durable; deferred until hosting requires it
  (the interface allows a drop-in implementation).

## Consequences

- Simple and free in development and on a VPS.
- The uploads volume must be included in backups.
- Platforms with ephemeral disks will require an object-storage implementation.
