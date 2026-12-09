# Project Progress — AI Study Assistant

_Last updated: 2026-12-09_

## Current phase

**Phase 4 — Subjects, documents, worker** (Luka) · branch `feature/documents-api`, built on
`feature/authentication` (Phase 3, Giorgi). Frontend pages follow the Stitch *Lumina Study* mockups.

| Step | Description | Status |
|---|---|---|
| 4.1 | Document library: validation, extraction, chunking, file storage | ✅ Merged ([PR #2](https://github.com/Veshapa228/AI-study-assistant/pull/2)) |
| 4.2 | Subject/document API contracts in `docs/API_INTEGRATION.md` | ✅ Done (`description`, `error_code`, GET by id) |
| 4.3 | Database models and migration (subjects, documents, jobs, chunks) | ✅ Done (PR after Phase 3 lands on main) |
| 4.4 | Subject/document API, worker, Stitch-matched frontend, Docker worker | ✅ Done (opening PR) |

**Phase 3 — Authentication** (Giorgi) · branch `feature/authentication` · approved, mergeable
([PR #3](https://github.com/Veshapa228/AI-study-assistant/pull/3)).

| Step | Description | Status |
|---|---|---|
| 3.1 | Users/sessions tables, Argon2 hashing, repositories | ✅ Done |
| 3.2 | Register / login / logout API, session cookies, CSRF | ✅ Done |
| 3.3 | Email verification (Mailpit) | ✅ Done |
| 3.4 | Password reset + login rate limiting / lockout | ✅ Done |
| 3.5 | Account change password, profile, delete account | ✅ Done |
| 3.6 | Frontend: register, login, logout, account, guards | ✅ Done |
| 3.7 | Admin list/disable/role/delete + bootstrap CLI | ✅ Done |

## Completed phases

| Phase | Result |
|---|---|
| 1 — System planning | Approved 2026-12-09. Outputs recorded in `docs/`. |
| 2 — Project foundation | Merged into `main` on 2026-12-09 ([PR #1](https://github.com/Veshapa228/AI-study-assistant/pull/1)). |
| 4.1 — Document library | Merged into `main` on 2026-12-09 ([PR #2](https://github.com/Veshapa228/AI-study-assistant/pull/2)). |

## Implemented components

| Component | Location | Notes |
|---|---|---|
| Application factory | `backend/app/main.py` | `create_app(settings)`; run with `uvicorn app.main:create_app --factory --app-dir backend` |
| Settings | `backend/app/config/settings.py` | Typed, from env / `.env`; `DATABASE_URL` required and stored as a secret |
| Logging | `backend/app/config/logging.py` | Text or JSON; every record carries the request ID |
| Request-ID middleware | `backend/app/api/middleware.py` | `X-Request-ID` header, one log line per request (path only, no query string) |
| Error handling | `backend/app/api/errors.py` | Standard error format; no stack traces or submitted values leaked |
| Domain exceptions | `backend/app/domain/exceptions.py` | Auth + document errors (`AuthenticationError`, `InvalidCurrentPasswordError`, `FileTooLargeError`, …) |
| Document processing | `backend/app/documents/` | Format detection from content, size and zip-bomb limits, per-page/slide extraction, cleanup, chunking with page ranges, `LocalFileStorage` (not used by any route yet) |
| Auth service | `backend/app/application/auth.py` | Register, verify, login/lockout (timing-safe), reset, sessions |
| Account service | `backend/app/application/account.py` | Change password, profile, delete account |
| Admin service | `backend/app/application/admin.py` | List/disable/delete users, roles, usage |
| Auth / account / admin API | `backend/app/api/routers/` | Cookie sessions + CSRF |
| Email | `backend/app/email/` | SMTP + memory sender; EN/KA templates (HTML-escaped) |
| Admin CLI | `scripts/create_admin.py` | First admin (never via the web UI) |
| Frontend auth pages | `frontend/*.html`, `js/pages/` | Login, register, verify, reset, account, admin |
| Database | `backend/app/data/db.py` | Engine with connection pool, session factory, connectivity check |
| Dependencies | `backend/app/api/dependencies.py` | `DatabaseDep`, `DbSessionDep`, auth deps |
| Health endpoints | `backend/app/api/routers/health.py` | `GET /api/v1/health`, `GET /api/v1/health/ready` |
| ORM base | `backend/app/data/models/base.py` | `Base` with constraint naming convention |
| Auth models | `backend/app/data/models/user.py` | Users, sessions, security tokens, login attempts, admin role audit |
| Migrations | `alembic.ini`, `backend/migrations/` | URL read from settings; date-prefixed files; Ruff runs on new migrations |
| Container image | `Dockerfile`, `.dockerignore` | Multi-stage uv build, non-root user, health check |
| Local services | `compose.yaml`, `compose.dev.yaml`, `docker/postgres/init/` | PostgreSQL 18 + pgvector 1.0.0, Mailpit, test database, auto-reload |
| Config template | `.env.example` | Copy to the git-ignored `.env` |
| Frontend serving | `backend/app/main.py` | `frontend/` mounted at `/` after the API routes; correct MIME types on Windows |
| Security headers | `backend/app/api/middleware.py` | Strict CSP, nosniff, no framing, HSTS in production, no caching of API responses |
| Design tokens and CSS | `frontend/css/` | From the Stitch design system; light and dark themes (FR-UI-1) |
| Fonts and icons | `frontend/assets/`, `scripts/` | Self-hosted Noto Sans (+ Georgian), Source Code Pro; 21-icon SVG sprite |
| App shell | `frontend/js/components/app-shell.js` | Sidebar, top bar, mobile drawer, language and theme controls; logout; admin nav |
| Translations | `frontend/js/i18n/` | English and Georgian, `t(key)`; browser preference before login (FR-I18N-1) |
| API client | `frontend/js/api/client.js` | `apiRequest()`, `ApiError`; timeouts, CSRF, network errors |
| Home page | `frontend/index.html`, `frontend/js/pages/home.js` | Live system-status card (readiness check) |
| Commit hooks | `.pre-commit-config.yaml` | No commits to `main`, large files, private keys, gitleaks, YAML/TOML/JSON, LF, Ruff, ESLint, Prettier |
| CI | `.github/workflows/ci.yml` | Backend (Ruff, mypy, migrations, `alembic check`, pytest on PostgreSQL + pgvector), frontend, Docker image smoke test, gitleaks history scan |
| Dependency updates | `.github/dependabot.yml` | Monthly grouped pull requests for Actions, Python, npm |
| Pull request template | `.github/pull_request_template.md` | Testing steps and checklist (data isolation, migrations, contracts, translations) |

## Project structure

```
.cursor/rules/project.mdc   engineering rules for both developers' Cursor agents
.github/                    CI workflow, Dependabot, pull request template
.pre-commit-config.yaml     checks run before every commit
backend/app/                FastAPI application (api, application, config, data, documents, domain, email, schemas, security)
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

See `docs/adr/` — ADRs 0001–0008 accepted on 2026-12-09.

## Database changes

| Revision | Step | Change |
|---|---|---|
| `b33c58197d20` | 2.5 | Enable the `vector` extension. No tables yet. |
| `118f2e6c4851` | 3.1 | Auth tables (`users`, sessions, security tokens, login attempts) |
| `00180c63fc60` | 3.7 | `admin_role_changes` audit table |

## API changes

| Endpoint | Added |
|---|---|
| `GET /api/v1/health` (liveness) | 2.4 |
| `GET /api/v1/health/ready` (readiness, checks database) | 2.4 |
| `GET /api/v1/openapi.json`, `GET /docs` | 2.4 |
| Auth, account, admin routes (`/api/v1/auth/*`, `/account/*`, `/admin/*`) | 3.x |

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
| httpx2 | dev | HTTP client used by FastAPI's `TestClient` (Starlette's preferred successor to `httpx`) | 2.4 |
| ruff | dev | Linter and formatter | 2.3 |
| mypy | dev | Static type checker | 2.3 |
| pre-commit | dev | Runs checks automatically before each commit | 2.3 |
| argon2-cffi | runtime | Password hashing (Argon2id) | 3.1 |
| email-validator | runtime | Email normalisation / validation | 3.1 |
| pypdf | runtime | PDF text extraction, page by page | 4.1 |
| python-docx | runtime | Word (DOCX) text extraction, including tables | 4.1 |
| python-pptx | runtime | PowerPoint (PPTX) text extraction, slide by slide | 4.1 |

JavaScript development tools (exact versions in `package.json`, full tree in `package-lock.json`;
never shipped to the browser): `eslint` 10.16.0, `@eslint/js` 10.0.1, `globals` 17.15.0 (lint),
`prettier` 3.10.2 (formatting). Added in 2.6.

Docker images (tags pinned in the Compose files and `Dockerfile`): `python:3.12-slim-trixie`,
`ghcr.io/astral-sh/uv:0.13.13`, `pgvector/pgvector:1.0.0-pg18-trixie`, `axllent/mailpit:v1.34`.

Commit hooks (versions pinned in `.pre-commit-config.yaml`, added in 2.7): `pre-commit-hooks`
v6.0.0, `gitleaks` v8.30.1, `ruff-pre-commit` v0.17.6. CI actions (pinned by commit SHA):
`actions/checkout` v7.0.1, `actions/setup-node` v7.2.0, `astral-sh/setup-uv` v10.4.2.

Deferred until needed: `pgvector` Python package (Phase 5), `python-multipart` (Phase 4 upload routes).

## Tests

Phase 3 branch: auth suite green (73+ tests including lockout, reset, account, admin). Step 4.1 on
`main` added 39 document-library tests. Combined count after merging Phase 3 onto `main` will be
verified in CI. Ruff and mypy (strict) pass on each branch.

Manually verified (step 2.5): all containers healthy; readiness `200` inside Docker; app runs as
uid 10001; no `.env` or tests in the image; auto-reload works; data survives `docker compose down`.

## Known bugs

None.

Known limitations: unknown frontend URLs return the JSON 404 error (an HTML "page not found" comes
with more pages); Georgian interface strings were written by the AI assistant and need a native
speaker's review.

## Outstanding issues

- Sample study materials (English and Georgian) to be collected for testing and evaluation.
- Production email provider decided in Phase 11.
- Georgian UI and email strings need a native speaker's review.

## Task ownership

| Area | Owner |
|---|---|
| Phase 2 foundation | Both (complete) |
| Phase 3 authentication | Giorgi (`feature/authentication`, PR #3) |
| Phase 4 documents and worker | Luka (4.1 on `main`; 4.3 waits for `users`) |

## Next approved task

Luka re-reviews and merges [PR #3](https://github.com/Veshapa228/AI-study-assistant/pull/3) after
the security review fixes (HTML-escaped emails, login timing equalization, wrong-password 403,
restored progress doc). Then Luka continues Phase 4.3 with `documents.user_id` FK against `users`
on `main`.

Migration rule (agreed 2026-12-09): only one open pull request with a migration at a time.
