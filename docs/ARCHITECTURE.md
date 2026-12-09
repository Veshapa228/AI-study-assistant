# Architecture — AI Study Assistant

> **Status legend:** ✅ Implemented · 🚧 In progress · 📋 Planned
> At the time of writing (Phase 2), the components below are **planned** unless marked otherwise.

## 1. Overview

The system is a **modular monolith**: one FastAPI backend application, one vanilla
HTML/CSS/JavaScript frontend served from the same origin, one PostgreSQL database with pgvector,
and a background worker process that runs the same code base. See [ADR 0001](adr/0001-modular-monolith.md).

```
Browser (HTML / CSS / vanilla JS)
   │  fetch(): JSON, multipart uploads, streamed responses — same origin (/ and /api/v1)
   ▼
┌──────────────────────────── app container ────────────────────────────┐
│ API layer          routers, Pydantic schemas, dependencies, errors    │
│ Application layer  use-case services (register, upload, ask, quiz…)   │
│ Business logic     domain rules, ownership, quotas, grading           │
│ Data access        SQLAlchemy models + repositories ─────────────────┼──► PostgreSQL + pgvector
│ AI services        LLM, embeddings, RAG, web search ─────────────────┼──► external AI / search APIs
│ Document processing validation, extraction, preprocessing, chunking  │
│ Storage            file storage interface ───────────────────────────┼──► uploads volume
│ Email              email sender interface ───────────────────────────┼──► SMTP (Mailpit in dev)
│ Configuration      typed settings from environment variables          │
└───────────────────────────────────────────────────────────────────────┘
worker container (same image): claims pending documents → process → embed → store
```

## 2. Layers and responsibilities

| Layer | Package (planned) | Responsibility | May depend on |
|---|---|---|---|
| Presentation | `frontend/` | Pages, components, styling, API calls | Backend API only |
| API | `backend/app/api/` | HTTP routing, request/response validation, auth/CSRF dependencies, error mapping | Application, schemas |
| Schemas | `backend/app/schemas/` | Pydantic request/response contracts | — |
| Application | `backend/app/application/` | Orchestrates use cases and transactions | Domain, data, AI, documents, storage, email |
| Business logic | `backend/app/domain/` | Rules, enums, domain exceptions | — (no FastAPI, no SQL) |
| Security | `backend/app/security/` | Password hashing, sessions, CSRF, rate limiting, tokens | Data |
| Data access | `backend/app/data/` | Engine/session, models, owner-scoped repositories | — |
| AI services | `backend/app/ai/` | Provider-independent LLM/embedding/search interfaces, RAG pipeline, usage tracking | Data |
| Document processing | `backend/app/documents/` | Validation, extraction, preprocessing, chunking | — |
| Storage / Email | `backend/app/storage/`, `backend/app/email/` | File and email abstractions | Configuration |
| Worker | `backend/app/worker/` | Background processing loop | Application |
| Configuration | `backend/app/config/` | Settings, logging | — |

**Dependency rule:** dependencies point downward. Lower layers never import the API layer or the
frontend. Domain logic never imports FastAPI, so it can be tested without HTTP.

## 3. Key design decisions

| Decision | Choice | ADR |
|---|---|---|
| Overall architecture | Modular monolith, same-origin frontend | [0001](adr/0001-modular-monolith.md) |
| Authentication | Server-side sessions in HttpOnly cookies + CSRF tokens | [0002](adr/0002-session-cookie-authentication.md) |
| Vector storage | PostgreSQL + pgvector | [0003](adr/0003-postgresql-pgvector.md) |
| Document processing | Separate worker, PostgreSQL-backed job queue | [0004](adr/0004-background-worker-postgres-queue.md) |
| Concurrency model | Synchronous endpoints and SQLAlchemy | [0005](adr/0005-synchronous-backend.md) |
| Dependency management | uv (Python), npm for JS tooling only | [0006](adr/0006-uv-dependency-management.md) |
| File storage | Local volume behind a storage interface | [0007](adr/0007-local-file-storage.md) |
| Frontend dependencies | None at runtime: own Markdown renderer, SVG charts | [0008](adr/0008-no-runtime-frontend-dependencies.md) |

## 4. Frontend architecture

Multi-page application: one HTML file per page, each loading one ES module entry point.
Shared modules:

| Folder | Responsibility |
|---|---|
| `frontend/css/` | `tokens.css` (design variables), `base.css`, `layout.css`, `components.css` |
| `frontend/js/api/` | Single `fetch` wrapper: JSON handling, CSRF header, error format parsing, 401 redirect |
| `frontend/js/components/` | Reusable UI: toasts, modals, loaders, chat message renderer, uploader |
| `frontend/js/utils/` | Safe DOM helpers, validation, formatting |
| `frontend/js/pages/` | One entry module per HTML page |
| `frontend/js/i18n/` | Interface translations (`en`, `ka`) and the `t(key)` lookup function (FR-I18N-1) |

**Translations (FR-I18N-1):** every interface string is looked up by key, never hard-coded in
pages. The API returns stable error `code`s (e.g. `NOT_FOUND`) with an English `message`; the
frontend shows the translated message for the code. Emails are rendered on the backend in the
user's saved `ui_language`. Dates and numbers are formatted with the browser's `Intl` API.

User-controlled and AI-generated content is rendered with `textContent` / `createElement`, never
`innerHTML`. A Content-Security-Policy blocks inline scripts.

## 5. RAG pipeline

**Ingestion (worker):** upload → validation → text extraction → preprocessing → chunking →
embedding generation → vector storage.
**Query (API):** similarity search (owner- and scope-filtered) → context retrieval → prompt
construction → LLM generation (streamed) → response formatting → source attribution.

Uploaded documents and web results are untrusted; prompts delimit them as data and instruct the
model never to follow instructions inside them. See `MASTER_SPECIFICATION.md` FR-CHAT-* and
`DATABASE_DESIGN.md` for storage details.

## 6. Data isolation

- Every user-owned table has a non-nullable `user_id`; `document_chunks` stores `user_id` directly
  so vector search filters by owner in the same SQL query.
- Repository methods require the owner ID, which always comes from the verified session.
- Resources owned by another user return `404`.
- Mandatory automated isolation tests (see `TESTING.md`).

## 7. Implementation status

| Component | Status |
|---|---|
| Repository setup, documentation | ✅ Phase 2 |
| Backend skeleton, configuration, logging, error handling, health checks | ✅ Phase 2 |
| Docker Compose, database, migrations | ✅ Phase 2 |
| Frontend shell | 📋 Phase 2 |
| Authentication | 📋 Phase 3 |
| Subjects, documents, worker | 📋 Phase 4 |
| AI service layer, embeddings | 📋 Phase 5 |
| Retrieval and chat | 📋 Phase 6 |
| Web search | 📋 Phase 7 |
| Study tools | 📋 Phase 8 |
| Progress dashboard, admin | 📋 Phase 9 |
