# Project Progress — AI Study Assistant

_Last updated: 2026-12-09_

## Current phase

**Phase 6 — Chat / RAG answers** (Giorgi) · branch `feature/chat`

| Step | Description | Status |
|---|---|---|
| 6.1 | ADR 0010: OpenAI `gpt-6-luna` streaming Chat Completions (Georgian) | ✅ Done |
| 6.2 | Migration: `conversations`, `messages`, `message_sources` | ✅ Done |
| 6.3 | `ChatClient` + Fake + OpenAI + RAG system prompt | ✅ Done |
| 6.4 | `ChatService` + conversation API + SSE `token`/`sources`/`done`/`error` | ✅ Done |
| 6.5 | Frontend chat page (EN/KA) wired to streaming API | ✅ Done |
| 6.6 | Tests + docs; open PR — **do not merge without review** | ✅ Done (PR pending review) |

Out of scope this phase: web search toggle (FR-CHAT-4 → Phase 7).

## Completed phases

| Phase | Result |
|---|---|
| 1 — System planning | Approved 2026-12-09. Outputs recorded in `docs/`. |
| 2 — Project foundation | Merged into `main` on 2026-12-09 ([PR #1](https://github.com/Veshapa228/AI-study-assistant/pull/1)). |
| 3 — Authentication | Merged into `main` on 2026-12-09 ([PR #3](https://github.com/Veshapa228/AI-study-assistant/pull/3)). |
| 4 — Documents / worker / Stitch UI | Merged into `main` on 2026-12-09 ([PR #2](https://github.com/Veshapa228/AI-study-assistant/pull/2), [PR #4](https://github.com/Veshapa228/AI-study-assistant/pull/4)). |
| 5 — Embeddings / retrieval | Merged into `main` on 2026-12-09 ([PR #5](https://github.com/Veshapa228/AI-study-assistant/pull/5)). |

## Implemented components

| Component | Location | Notes |
|---|---|---|
| Application factory | `backend/app/main.py` | `create_app(settings)`; embeddings + chat clients on `app.state` |
| Settings | `backend/app/config/settings.py` | Typed, from env / `.env`; chat + embedding providers |
| AI embeddings | `backend/app/ai/` | Cohere multilingual embed + fake client; usage in `llm_usage` |
| AI chat | `backend/app/ai/` | OpenAI streaming + fake client; RAG prompts (ADR 0010) |
| Retrieval | `backend/app/application/retrieval.py` | Owner-filtered cosine search |
| Chat service | `backend/app/application/chat.py` | Conversations, grounded streaming answers, citations |
| Conversations API | `backend/app/api/routers/conversations.py` | CRUD + SSE messages |
| Chat UI | `frontend/chat.html`, `js/pages/chat.js`, `js/api/chat.js` | History + streaming composer |
| Auth / account / admin / subjects / documents | `backend/app/api/routers/` | Cookie sessions + CSRF |
| Database | PostgreSQL + pgvector; Alembic migrations through chat tables | |
| Frontend shell | `frontend/js/components/app-shell.js` | Chat nav enabled |

## Project structure

```
.cursor/rules/project.mdc   engineering rules for both developers' Cursor agents
.github/                    CI workflow, Dependabot, pull request template
.pre-commit-config.yaml     checks run before every commit
backend/app/                FastAPI application (api, application, ai, config, data, documents, domain, email, schemas, security)
backend/migrations/         Alembic migration environment and versions
frontend/                   HTML pages, CSS, JavaScript modules, self-hosted assets
scripts/                    asset generators (fonts, icon sprite), create_admin.py
package.json, eslint.config.js, .prettierrc.json   JavaScript tooling (development only)
tests/                      pytest test suite (tests/integration/ needs the database)
docker/postgres/init/       database initialisation scripts (first start only)
Dockerfile, .dockerignore   application image
compose.yaml, compose.dev.yaml   Docker Compose services (base + development override)
alembic.ini, .env.example   migration config, environment template
docs/                       specification, architecture, design documents, ADRs
pyproject.toml, uv.lock     Python project, dependencies and tool configuration
README.md, CONTRIBUTING.md, PROJECT_PROGRESS.md
.gitignore, .gitattributes, .editorconfig, .python-version
```

## Architectural decisions

See `docs/adr/` — ADRs 0001–0010 accepted on 2026-12-09.

## Database changes

| Revision | Step | Change |
|---|---|---|
| `b33c58197d20` | 2.5 | Enable the `vector` extension. No tables yet. |
| `118f2e6c4851` | 3.1 | Auth tables (`users`, sessions, security tokens, login attempts) |
| `00180c63fc60` | 3.7 | `admin_role_changes` audit table |
| `73bbbe4c6417` | 4.3 | Subjects, documents, jobs, chunks |
| `a1b2c3d4e5f6` | 5 | Chunk embeddings `vector(1024)`, HNSW, `search_vector`, `llm_usage` |
| `b2c3d4e5f607` | 6 | `conversations`, `messages`, `message_sources` |

## API changes

| Endpoint | Added |
|---|---|
| Health, OpenAPI | 2.4 |
| Auth, account, admin | 3.x |
| Subjects, documents | 4.x |
| Conversations + SSE messages | 6 |

## Dependencies introduced

Python 3.12 (pinned in `.python-version`); exact versions locked in `uv.lock`.

| Package | Group | Purpose | Added |
|---|---|---|---|
| fastapi | runtime | Web framework / REST API | 2.3 |
| uvicorn[standard] | runtime | ASGI server | 2.3 |
| pydantic-settings | runtime | Typed settings from environment | 2.3 |
| sqlalchemy | runtime | ORM | 2.3 |
| psycopg[binary] | runtime | PostgreSQL driver | 2.3 |
| alembic | runtime | Migrations | 2.3 |
| argon2-cffi | runtime | Password hashing | 3.1 |
| email-validator | runtime | Email normalisation | 3.1 |
| pypdf / python-docx / python-pptx | runtime | Document extraction | 4.1 |
| python-multipart | runtime | Multipart uploads | 4.4 |
| pgvector | runtime | Vector columns + distance ops | 5 |
| httpx | runtime | Cohere Embed + OpenAI Chat HTTP | 5–6 |

## Tests

Phase 6 adds unit tests for fake chat / prompts and integration tests for conversation CRUD,
streaming SSE, citation persistence, and multi-user isolation. Run with Docker Postgres up.

## Known bugs

None.

Known limitations: Georgian UI strings need a native speaker's review; FR-CHAT-4 web search not
implemented yet.

## Outstanding issues

- Sample study materials (English and Georgian) for evaluation.
- Production email provider decided in Phase 11.
- Chat monthly quota enforcement (setting exists; soft limit enforcement can follow usage UI).

## Task ownership

| Area | Owner |
|---|---|
| Phase 2–5 | Complete on `main` |
| Phase 6 chat / RAG answers | Giorgi (`feature/chat`) |

## Next approved task

Finish Phase 6 verification, push `feature/chat`, open PR for Luka — **do not merge without
review**. Then Phase 7 (web search) or parallel study-tool phases as agreed.

Migration rule (agreed 2026-12-09): only one open pull request with a migration at a time.
