# Project Progress — AI Study Assistant

_Last updated: 2026-12-09_

## Current phase

**Phase 2 — Project foundation** (approved 2026-12-09) · branch `feature/project-foundation`

| Step | Description | Status |
|---|---|---|
| 2.1 | Repository hygiene, first commit and push to `main` | ✅ Done (`c8153a8`) |
| 2.2 | Documentation (specification, architecture, design docs, ADRs) | ✅ Done |
| 2.3 | Python project with uv | ✅ Done |
| 2.4 | Backend skeleton (FastAPI, settings, logging, errors, health) | 📋 Next |
| 2.5 | Docker Compose, PostgreSQL + pgvector, Mailpit, Alembic | 📋 |
| 2.6 | Frontend shell, design tokens, API client, JS tooling | 📋 |
| 2.7 | Quality tooling, pre-commit, GitHub Actions CI | 📋 |
| 2.8 | Teammate onboarding and first pull request review | 📋 |

## Completed phases

| Phase | Result |
|---|---|
| 1 — System planning | Approved 2026-12-09. Outputs recorded in `docs/`. |

## Implemented components

None yet (no application code).

## Project structure

```
.cursor/rules/project.mdc   engineering rules for both developers' Cursor agents
docs/                       specification, architecture, design documents, ADRs
README.md, CONTRIBUTING.md, PROJECT_PROGRESS.md
.gitignore, .gitattributes, .editorconfig
```

## Architectural decisions

See `docs/adr/` — ADRs 0001–0008 accepted on 2026-12-09.

## Database changes

None yet.

## API changes

None yet.

## Dependencies introduced

Python 3.12 (pinned in `.python-version`); exact versions locked in `uv.lock`.

| Package | Group | Purpose | Added |
|---|---|---|---|
| fastapi | runtime | Web framework / REST API | 2.3 |
| uvicorn[standard] | runtime | ASGI server that runs FastAPI (with auto-reload support) | 2.3 |
| pydantic-settings | runtime | Typed settings from environment variables / `.env` | 2.3 |
| sqlalchemy | runtime | ORM and database toolkit | 2.3 |
| psycopg[binary] | runtime | PostgreSQL driver (precompiled, works on Windows without extra installs) | 2.3 |
| alembic | runtime | Database schema migrations | 2.3 |
| pytest | dev | Test runner | 2.3 |
| httpx | dev | HTTP client used by FastAPI's `TestClient` | 2.3 |
| ruff | dev | Linter and formatter | 2.3 |
| mypy | dev | Static type checker | 2.3 |
| pre-commit | dev | Runs checks automatically before each commit | 2.3 |

Deferred until needed: `pgvector` (Phase 5), `argon2-cffi` (Phase 3), `python-multipart` (Phase 3/4),
document parsers (Phase 4).

## Tests

None yet.

## Known bugs

None.

## Outstanding issues

- Teammate (Luka070) has been invited to the repository; invitation pending acceptance.
- Stitch UI designs in progress (teammate); design tokens will be applied in step 2.6 or later.
- Sample study materials (English and Georgian) to be collected for testing and evaluation.

## Task ownership

| Area | Owner |
|---|---|
| Phase 2 foundation | Both (Giorgi implementing, Luka reviewing) |
| Phase 3 authentication | Developer A (to be assigned) |
| Phase 4 documents and worker | Developer B (to be assigned) |

## Next approved task

Step 2.4 — Backend skeleton (FastAPI app, settings, logging, error format, health endpoints, tests).
