# Deployment — AI Study Assistant

> **Status: 🚧 In progress.** The local Docker setup (section 2) is implemented since step 2.5.
> Production hosting is decided in Phase 11. Nothing is deployed yet.

## 1. Environments

| | Development | Test | Production |
|---|---|---|---|
| Purpose | Daily development | Automated tests (local and CI) | Hosted demo |
| Database | PostgreSQL + pgvector in Docker | Separate test database | Managed PostgreSQL or protected container |
| DB port | Published on `127.0.0.1` only | Internal | Never public |
| App server | uvicorn with auto-reload | — | uvicorn without reload |
| Email | Mailpit (catches all mail locally) | Fake sender | Transactional email provider |
| AI providers | Real, low quotas | Fakes | Real, per-user quotas |
| Secrets | Local `.env` (git-ignored) | Test values | Platform secret manager |
| Logs | Human-readable | Minimal | Structured JSON, no sensitive data |
| HTTPS | No (`Secure` cookie flag off) | No | Required |

## 2. Containers

| Service | Image | Environments | Purpose | Status |
|---|---|---|---|---|
| `app` | Project `Dockerfile` (`python:3.12-slim-trixie`, uv 0.13.13) | dev, prod | FastAPI API and the static frontend (`frontend/`, same origin) | ✅ |
| `db` | `pgvector/pgvector:1.0.0-pg18-trixie` | dev, prod | PostgreSQL 18 with pgvector 1.0.0, named volume `pgdata` | ✅ |
| `mailpit` | `axllent/mailpit:v1.34` | dev only | Catches all outgoing email locally | ✅ |
| `worker` | Project image (different command) | dev, prod | Document processing | 📋 Phase 4 |
| `caddy` | Official image | prod only (VPS option) | HTTPS and reverse proxy | 📋 Phase 11 |

Files:

| File | Purpose |
|---|---|
| `Dockerfile` | Two-stage build: dependencies installed from `uv.lock` (no dev tools), then copied into a clean runtime image that runs as non-root user `app` (uid 10001) |
| `.dockerignore` | Keeps `.env`, `.git`, `.venv`, tests and docs out of the build context and image |
| `compose.yaml` | Base services (`db`, `app`); no ports published except the app on `127.0.0.1` |
| `compose.dev.yaml` | Development override: database port on `127.0.0.1`, Mailpit, test database, auto-reload with the source folder mounted |
| `docker/postgres/init/` | Scripts run **only when the database volume is first created** (creates `study_assistant_test`) |
| `.env.example` | Template for the git-ignored `.env` |

Migrations run as an explicit command, never automatically on startup.

### Local development (PowerShell, from the project root)

```powershell
Copy-Item .env.example .env          # once; then set your own password in .env
docker compose -f compose.yaml -f compose.dev.yaml up -d --build --wait
uv run alembic upgrade head          # apply migrations (from the host, via 127.0.0.1:5432)
curl.exe -s http://127.0.0.1:8000/api/v1/health/ready
```

| Address | Service |
|---|---|
| http://127.0.0.1:8000/docs | API documentation |
| http://127.0.0.1:8025 | Mailpit inbox |
| `127.0.0.1:5432` | PostgreSQL (for the host, tests and database tools) |

```powershell
docker compose -f compose.yaml -f compose.dev.yaml ps          # status and health
docker compose -f compose.yaml -f compose.dev.yaml logs -f app # follow app logs
docker compose -f compose.yaml -f compose.dev.yaml down        # stop; data is kept
docker compose -f compose.yaml -f compose.dev.yaml down -v     # stop and DELETE all database data
```

Notes:

- Inside Docker, the app reaches PostgreSQL at host `db`; from Windows it is `127.0.0.1`.
- Use `127.0.0.1` rather than `localhost` in `.env` URLs: on Windows `localhost` tries IPv6
  first and adds about 2 seconds to every connection.
- Changing `POSTGRES_PASSWORD` in `.env` after the volume exists has no effect on the database;
  the password is set only when the volume is first initialised (reset with `down -v`).
- Auto-reload inside the container uses file polling (`WATCHFILES_FORCE_POLLING`), because file
  change events do not cross from Windows into Linux containers.

## 3. Development simplifications (to be revisited in Phase 11)

- A single database role is used locally. Production will use a restricted application role
  (data access only) and a separate migration/owner role (least privilege).

## 4. Hosting options (decision in Phase 11)

| Option | Pros | Cons |
|---|---|---|
| VPS (e.g. Hetzner, DigitalOcean, Lightsail) + Docker Compose + Caddy | Cheapest, identical to development, full control | We manage OS updates, firewall, backups |
| Container PaaS (e.g. Render, Railway, Fly.io, Cloud Run, Azure Container Apps) + managed PostgreSQL with pgvector | Less operations work, managed backups | Higher cost; ephemeral disks require object storage; worker needs a second service; streaming support must be verified |

Requirements for any host: long-lived streaming responses, two processes (app and worker),
PostgreSQL with pgvector, persistent file storage, transactional email, HTTPS, automated backups.

## 5. Backups (production)

Scheduled `pg_dump` of the database and backup of the uploads volume, with periodic restore tests.
