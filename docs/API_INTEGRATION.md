# API Integration — AI Study Assistant

> **Status: 📋 Planned.** No endpoints are implemented yet. Once implemented, FastAPI's generated
> OpenAPI documentation (`/docs`) is the reference for the actual contract; this file records
> conventions and agreed contracts **before** implementation so both developers can work in parallel.

## 1. Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1` |
| Origin | Frontend and API are served from the same origin (no CORS) |
| Format | JSON (`application/json`); uploads use `multipart/form-data` |
| Authentication | HttpOnly session cookie set by `POST /auth/login` |
| CSRF | All `POST`, `PUT`, `PATCH`, `DELETE` requests from authenticated users send `X-CSRF-Token` |
| Identity | The user is always derived from the session. User IDs in request bodies are never trusted. |
| Pagination | `?limit=` (default 20, max 100) and `?offset=`; responses include `total` |
| Timestamps | ISO 8601 with time zone (UTC) |
| IDs | UUID strings |

### Error format

Every error response has the same shape:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable description safe to show to the user.",
    "details": {}
  }
}
```

| Status | Meaning |
|---|---|
| 400 / 422 | Malformed request / validation error |
| 401 | Not authenticated or session expired |
| 403 | Authenticated but not allowed (e.g. non-admin on admin route, missing CSRF token) |
| 404 | Not found — **also used for resources owned by another user** |
| 409 | Conflict (e.g. duplicate subject name, duplicate document) |
| 413 | File too large |
| 415 | Unsupported file type |
| 429 | Rate limited or usage quota exceeded |
| 500 | Unexpected error — generic message, no stack trace |

## 2. Streaming chat responses

`POST /api/v1/conversations/{id}/messages` responds with `text/event-stream`. Events:

| Event | Data |
|---|---|
| `token` | A fragment of the answer text |
| `sources` | Citation list (document sources and, if enabled, web sources) |
| `done` | Final message ID and usage summary |
| `error` | Error object in the standard format |

The frontend reads the stream with `fetch()` and `response.body.getReader()` (not `EventSource`,
which only supports `GET`).

## 3. Planned endpoints

All paths are relative to `/api/v1`. 🔒 = session required. 🛡️ = admin role required.

| Area | Method and path | Auth | Requirement |
|---|---|---|---|
| Health ✅ | `GET /health` → `200 {"status": "ok"}` | — | NFR-REL-1 |
| Health ✅ | `GET /health/ready` → `200` or `503 {"status", "checks": {"database"}}` | — | NFR-REL-1 |
| Auth | `POST /auth/register` | — | FR-AUTH-1 |
| Auth | `POST /auth/verify-email` | — | FR-AUTH-2 |
| Auth | `POST /auth/login` | — | FR-AUTH-3, FR-AUTH-5 |
| Auth | `POST /auth/logout` | 🔒 | FR-AUTH-3 |
| Auth | `GET /auth/me` | 🔒 | FR-AUTH-3 |
| Auth | `POST /auth/password-reset/request` | — | FR-AUTH-4 |
| Auth | `POST /auth/password-reset/confirm` | — | FR-AUTH-4 |
| Account | `PATCH /account/password` | 🔒 | FR-AUTH-6 |
| Account | `DELETE /account` | 🔒 | FR-AUTH-6 |
| Subjects | `GET`, `POST /subjects`; `PATCH`, `DELETE /subjects/{id}` | 🔒 | FR-SUBJ-1 |
| Documents | `GET /documents?subject_id=`; `POST /documents` | 🔒 | FR-DOC-1, FR-DOC-2, FR-DOC-5 |
| Documents | `GET`, `DELETE /documents/{id}`; `POST /documents/{id}/retry` | 🔒 | FR-DOC-3, FR-DOC-5 |
| Chat | `GET`, `POST /conversations`; `GET`, `PATCH`, `DELETE /conversations/{id}` | 🔒 | FR-CHAT-1, FR-CHAT-6 |
| Chat | `GET`, `POST /conversations/{id}/messages` | 🔒 | FR-CHAT-2 … FR-CHAT-6 |
| Notes | `GET`, `POST /notes`; `GET`, `DELETE /notes/{id}` | 🔒 | FR-NOTE-1 |
| Quizzes | `GET`, `POST /quizzes`; `GET`, `DELETE /quizzes/{id}` | 🔒 | FR-QUIZ-1 |
| Quizzes | `GET`, `POST /quizzes/{id}/attempts` | 🔒 | FR-QUIZ-2 |
| Flashcards | `GET`, `POST /decks`; `GET`, `DELETE /decks/{id}`; `PATCH /flashcards/{id}` | 🔒 | FR-FLASH-1 |
| Progress | `GET /progress/summary`; `GET /progress/weak-topics` | 🔒 | FR-PROG-1 |
| Admin | `GET /admin/users`; `PATCH`, `DELETE /admin/users/{id}`; `GET /admin/usage` | 🔒🛡️ | FR-ADMIN-1 |

Detailed request/response schemas are added to this file in the phase that implements each area,
before the frontend work for that area starts.

## 4. Subjects and documents (Phase 4 contracts)

> **Status:** Contracts agreed before route implementation. Giorgi implements session/auth first;
> Luka implements the document processing library and these endpoints afterward. All routes require
> a valid session (`🔒`).

### Shared resource shapes

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "created_at": "2026-12-09T12:00:00+00:00",
  "updated_at": "2026-12-09T12:00:00+00:00"
}
```

**Subject**

```json
{
  "id": "uuid",
  "name": "Algorithms",
  "document_count": 3,
  "created_at": "…",
  "updated_at": "…"
}
```

**Document**

```json
{
  "id": "uuid",
  "subject_id": "uuid",
  "original_filename": "lecture-01.pdf",
  "file_type": "pdf",
  "size_bytes": 1048576,
  "status": "pending",
  "error_message": null,
  "page_count": null,
  "created_at": "…",
  "updated_at": "…",
  "processed_at": null
}
```

Field names match the `documents` table in `DATABASE_DESIGN.md`. `file_type` is one of `pdf`,
`docx`, `pptx`. `status` is one of `pending`, `processing`, `ready`, `failed` (FR-DOC-3).
`error_message` is a user-safe explanation when `failed`, otherwise `null`. `page_count` is the
number of pages or slides (`null` for DOCX and until processing finishes). The SHA-256 hash and
storage location are internal and never returned.

### Subjects

| Method | Path | Body | Success |
|---|---|---|---|
| `GET` | `/subjects` | — | `200` `{ "items": [Subject…], "total": N }` |
| `POST` | `/subjects` | `{ "name": "string" }` | `201` Subject |
| `PATCH` | `/subjects/{id}` | `{ "name": "string" }` | `200` Subject |
| `DELETE` | `/subjects/{id}` | — | `204` |

- Duplicate name for the same user → `409` `CONFLICT`.
- Unknown or another user's subject → `404` `NOT_FOUND`.

### Documents

| Method | Path | Body | Success |
|---|---|---|---|
| `GET` | `/documents?subject_id={uuid}&limit=&offset=` | — | `200` `{ "items": [Document…], "total": N }` |
| `POST` | `/documents` | `multipart/form-data`: `subject_id` (text), `file` | `201` Document |
| `GET` | `/documents/{id}` | — | `200` Document |
| `DELETE` | `/documents/{id}` | — | `204` |
| `POST` | `/documents/{id}/retry` | — | `202` Document |

Upload rules (FR-DOC-1, FR-DOC-2):

- Max file size default **20 MiB** → `413` `PAYLOAD_TOO_LARGE`. A DOCX/PPTX file whose unpacked
  contents exceed 200 MiB also returns `413`.
- Allowed types PDF, DOCX, PPTX, validated by content, not by file name → `415`
  `UNSUPPORTED_MEDIA_TYPE`.
- Identical content (same SHA-256) already uploaded by the same user → `409` `DUPLICATE_DOCUMENT`
  with `details.existing_document_id`.
- Per-user document limit (default **50**) reached → `409` `DOCUMENT_LIMIT_REACHED`. (`409`, not
  `429`: waiting does not help; the user has to delete documents first.)

Processing happens in the background worker (ADR 0004), so extraction problems never fail the
upload request. They set the document to `failed` with an `error_message`:

| Problem | Error code (backend) |
|---|---|
| No extractable text, e.g. a scanned document (FR-DOC-4) | `EMPTY_DOCUMENT` |
| Damaged or password-protected file | `UNREADABLE_DOCUMENT` |

List queries always filter by the authenticated owner; `subject_id` is optional (all subjects).

## 5. Contract change process

1. Propose the change in the pull request description (and update this file).
2. The other developer reviews it — especially if their frontend or backend code depends on it.
3. Breaking changes are avoided; if unavoidable, both sides are updated in the same pull request.
