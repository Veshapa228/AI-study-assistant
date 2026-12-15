# GiLu (AI Study Assistant)

Multi-user web app where students upload study materials (PDF, DOCX, PPTX) and
learn with AI: document-grounded chat with citations, notes, quizzes, flashcards,
progress tracking, and English / Georgian UI.

> Portfolio / demo project by **Luka Tchelidze** and **Giorgi Veshapidze**.
> It is not a marketed consumer product and is not offered as a hosted service.

## Features

- Secure registration, email verification, login sessions (CSRF-protected)
- Per-user subjects, document upload, and background processing
- RAG chat over *your* materials only (owner-scoped retrieval + citations)
- Optional web search toggle (can be disabled to save cost)
- AI notes, quizzes, and Leitner flashcards
- Progress summary, global search, in-app notifications
- Monthly token quotas and site-wide daily safety limits
- Docker Compose + Caddy production path

## Screenshots

Add images under [`docs/images/`](docs/images/) and link them here after your
local smoke test, for example:

```markdown
![Chat with citations](docs/images/chat.png)
![Quiz](docs/images/quiz.png)
```

## Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, vanilla JavaScript (ES modules) |
| Backend | Python 3.12, FastAPI |
| Database | PostgreSQL + pgvector, SQLAlchemy, Alembic |
| AI | Cohere embeddings, OpenAI chat (`gpt-6-luna` by default), optional Tavily |
| Ops | Docker, Docker Compose, Caddy, GitHub Actions |

## Quick start (PowerShell)

Requirements: Git, Docker Desktop, [uv](https://docs.astral.sh/uv/), Node.js 22.13+
(for frontend lint/format only).

```powershell
git clone https://github.com/Veshapa228/GiLu-AI-study-assistant.git
cd GiLu-AI-study-assistant
uv sync
npm ci
uv run pre-commit install
Copy-Item .env.example .env   # set POSTGRES_PASSWORD and (optionally) AI keys
docker compose -f compose.yaml -f compose.dev.yaml up -d --build --wait
uv run alembic upgrade head
uv run pytest
npm run check
```

App: http://127.0.0.1:8000
Dev API docs: http://127.0.0.1:8000/docs
Local email (Mailpit): http://127.0.0.1:8025

Without live AI keys, fake providers are used in development/test so you can
explore the UI without spending API credits.

## Configuration

See [`.env.example`](.env.example) for all settings. Important cost-related knobs:

- `CHAT_MODEL` (default `gpt-6-luna`)
- `CHAT_REASONING_EFFORT`, `CHAT_MAX_COMPLETION_TOKENS`, `CHAT_HISTORY_MESSAGES`
- `WEB_SEARCH_PROVIDER=disabled` to avoid Tavily spend
- `CHAT_MONTHLY_TOKEN_QUOTA`, `CHAT_GLOBAL_DAILY_TOKEN_LIMIT`

Set hard spending limits in the OpenAI and Cohere dashboards before any live testing.

## Documentation

| Document | Contents |
|---|---|
| [`docs/MASTER_SPECIFICATION.md`](docs/MASTER_SPECIFICATION.md) | Product requirements |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System architecture |
| [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) | Schema design |
| [`docs/API_INTEGRATION.md`](docs/API_INTEGRATION.md) | API contracts |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Deploy / VPS notes |
| [`docs/BACKLOG.md`](docs/BACKLOG.md) | Deferred follow-ups |
| [`docs/adr/`](docs/adr/) | Architecture Decision Records |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Collaboration workflow |
| [`SECURITY.md`](SECURITY.md) | How to report vulnerabilities |

## Authors

- Luka Tchelidze
- Giorgi Veshapidze

## License

MIT — see [`LICENSE`](LICENSE).
