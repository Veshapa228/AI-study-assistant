# AI Study Assistant

A multi-user web application where students upload their study materials (PDF, DOCX, PPTX)
and study with AI: document-grounded chat with source citations, generated notes, quizzes,
flashcards, and learning-progress tracking.

## Status

**Phases 1–14 complete** (foundation through Playwright auth E2E). Spec features are
implemented; remaining work is operational hardening, broader E2E, and UX polish.
See [`PROJECT_PROGRESS.md`](PROJECT_PROGRESS.md) and [`PROJECT_AUDIT_REPORT.md`](PROJECT_AUDIT_REPORT.md).

## Documentation

| Document | Contents |
|---|---|
| [`docs/MASTER_SPECIFICATION.md`](docs/MASTER_SPECIFICATION.md) | Approved product requirements |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System architecture and layers |
| [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) | Database entities, relationships, indexes |
| [`docs/API_INTEGRATION.md`](docs/API_INTEGRATION.md) | API conventions and endpoint contracts |
| [`docs/TESTING.md`](docs/TESTING.md) | Testing strategy |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Environments, containers, hosting |
| [`docs/adr/`](docs/adr/) | Architecture Decision Records |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Git workflow for both developers |

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, vanilla JavaScript (ES modules) |
| Backend | Python 3.12, FastAPI (REST API) |
| Database | PostgreSQL + pgvector, SQLAlchemy, Alembic |
| AI | Cohere embeddings, OpenAI chat, Tavily web search (+ fake providers for tests) |
| Infrastructure | Docker, Docker Compose, Caddy (prod), GitHub Actions |

## Getting started

Requirements: Git, Docker Desktop, [uv](https://docs.astral.sh/uv/), Node.js 22.13 or newer
(only for the JavaScript lint and format tools). Commands are for PowerShell, run from the
project root.

```powershell
uv sync                                   # create .venv with Python 3.12 and all dependencies
npm ci                                    # install ESLint and Prettier exactly as locked
uv run pre-commit install                 # run the checks automatically before each commit
Copy-Item .env.example .env               # then set your own database password in .env
docker compose -f compose.yaml -f compose.dev.yaml up -d --build --wait
uv run alembic upgrade head               # create / update the database schema
uv run pytest                             # run the Python test suite
npm run check                             # lint and format-check the frontend
```

The app is then at http://127.0.0.1:8000. In development, API docs are at
http://127.0.0.1:8000/docs (disabled when `APP_ENV=production`). Local email inbox (Mailpit):
http://127.0.0.1:8025. Frontend edits appear on browser refresh; backend edits restart the
server automatically. See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Team

Two developers collaborating through this repository using feature branches and pull requests.
See [`CONTRIBUTING.md`](CONTRIBUTING.md) for setup, the daily workflow and review rules. Every
pull request runs the CI checks described in [`docs/TESTING.md`](docs/TESTING.md). Project
engineering rules live in `.cursor/rules/project.mdc`.
