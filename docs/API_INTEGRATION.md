# API Integration — AI Study Assistant

> **Status: 🚧 In progress.** Health and auth (register/login/logout/me) are implemented. FastAPI's
> OpenAPI documentation (`/docs`) is the reference for the actual contract; this file records
> conventions and agreed contracts so both developers can work in parallel.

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
| Auth ✅ | `POST /auth/register` | — | FR-AUTH-1 |
| Auth ✅ | `POST /auth/verify-email` | — | FR-AUTH-2 |
| Auth ✅ | `POST /auth/login` | — | FR-AUTH-3, FR-AUTH-5 (`429` when locked) |
| Auth ✅ | `POST /auth/logout` | 🔒 + CSRF | FR-AUTH-3 |
| Auth ✅ | `GET /auth/me` | 🔒 | FR-AUTH-3 |
| Auth ✅ | `POST /auth/password-reset/request` | — | FR-AUTH-4 (generic message always) |
| Auth ✅ | `POST /auth/password-reset/confirm` | — | FR-AUTH-4 |
| Account ✅ | `PATCH /account/password` | 🔒 + CSRF | FR-AUTH-6 (clears all sessions) |
| Account ✅ | `PATCH /account/profile` | 🔒 + CSRF | FR-I18N-1 |
| Account ✅ | `DELETE /account` | 🔒 + CSRF | FR-AUTH-6 |
| Admin ✅ | `GET /admin/users`, `GET /admin/usage` | 🔒🛡️ | FR-ADMIN-1 |
| Admin ✅ | `PATCH /admin/users/{id}`, `PATCH .../role`, `DELETE ...` | 🔒🛡️ | FR-ADMIN-1, FR-ADMIN-2 |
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

### Auth cookies (ADR 0002)

| Cookie | HttpOnly | Purpose |
|---|---|---|
| `session` (prod: `__Host-session`) | yes | Opaque session token |
| `csrf` (prod: `__Host-csrf`) | no | Raw CSRF token; JS sends it as `X-CSRF-Token` on POST/PUT/PATCH/DELETE |

`Origin` must equal `APP_ORIGIN` on state-changing requests in production. Login requires a
verified email (`email_verified_at`). Register creates an unverified account and emails a
one-time link to `{APP_ORIGIN}/verify-email.html?token=...` (Mailpit inbox in development:
http://127.0.0.1:8025).

### Auth bodies (steps 3.2–3.3)

`POST /auth/register` → `201` `{ "user": { id, email, display_name, role, ui_language, email_verified_at }, "message": "..." }`
(or `503` if the verification email cannot be sent — the account is not kept)

`POST /auth/verify-email` `{ "token": "..." }` → `200` `{ "user": { ... } }` with `email_verified_at` set

`POST /auth/login` → `200` `{ "user": { ... } }` + Set-Cookie for session and csrf

`GET /auth/me` → `200` `{ "user": { ... } }`

`POST /auth/logout` → `204` (requires CSRF) + clears cookies

## 4. Contract change process

1. Propose the change in the pull request description (and update this file).
2. The other developer reviews it — especially if their frontend or backend code depends on it.
3. Breaking changes are avoided; if unavoidable, both sides are updated in the same pull request.
