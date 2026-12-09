# AI Study Assistant

A multi-user web application where students upload their study materials (PDF, DOCX, PPTX)
and study with AI: document-grounded chat with source citations, generated notes, quizzes,
flashcards, and learning-progress tracking.

## Status

**Phase 2 — Project foundation (in progress).** No application features are implemented yet.
See [`PROJECT_PROGRESS.md`](PROJECT_PROGRESS.md) for the current state.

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
| AI | API-accessible LLM + embedding service (provider to be selected), RAG |
| Infrastructure | Docker, Docker Compose, GitHub, GitHub Actions |

## Getting started

Setup instructions will be added as the foundation is built during Phase 2.

## Team

Two developers collaborating through this repository using feature branches and pull requests.
Project engineering rules live in `.cursor/rules/project.mdc`.
