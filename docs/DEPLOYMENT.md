# Deployment — AI Study Assistant

> **Status:** Local Docker (section 2) is implemented. Production VPS path (ADR 0012 / Phase 13)
> is documented here; nothing is hosted until you provision a server and set secrets.

## 1. Environments

| | Development | Test | Production |
|---|---|---|---|
| Purpose | Daily development | Automated tests (local and CI) | Hosted demo |
| Database | PostgreSQL + pgvector in Docker | Separate test database | Postgres container on the VPS (port unpublished) |
| DB port | Published on `127.0.0.1` only | Internal | Never public |
| App server | uvicorn with auto-reload | — | uvicorn without reload |
| Edge | — | — | Caddy (HTTPS + reverse proxy) |
| Email | Mailpit (catches all mail locally) | Fake sender | Transactional SMTP (TLS) |
| AI providers | Real, low quotas | Fakes | Real keys required; per-user quotas |
| Secrets | Local `.env` (git-ignored) | Test values | Host `.env` or secret manager |
| Logs | Human-readable | Minimal | Structured JSON, no sensitive data |
| HTTPS | No (`Secure` cookie flag off) | No | Required (`__Host-` cookies) |

## 2. Containers

| Service | Image | Environments | Purpose | Status |
|---|---|---|---|---|
| `app` | Project `Dockerfile` (`python:3.12-slim-trixie`, uv 0.13.13) | dev, prod | FastAPI API and the static frontend (`frontend/`, same origin) | ✅ |
| `db` | `pgvector/pgvector:1.0.0-pg18-trixie` | dev, prod | PostgreSQL 18 with pgvector 1.0.0, named volume `pgdata` | ✅ |
| `mailpit` | `axllent/mailpit:v1.34` | dev only | Catches all outgoing email locally | ✅ |
| `worker` | Project image (different command) | dev, prod | Document processing | ✅ |
| `caddy` | `caddy:2.10-alpine` | prod only | HTTPS and reverse proxy | ✅ Phase 13 |

Files:

| File | Purpose |
|---|---|
| `Dockerfile` | Two-stage build: dependencies from `uv.lock`, non-root user `app` (uid 10001) |
| `.dockerignore` | Keeps `.env`, `.git`, `.venv`, tests and docs out of the image |
| `compose.yaml` | Base services (`db`, `app`, `worker`) |
| `compose.dev.yaml` | Dev override: DB port, Mailpit, test DB, auto-reload |
| `compose.prod.yaml` | Prod override: `APP_ENV=production`, JSON logs, Caddy |
| `docker/Caddyfile` | TLS termination → `app:8000` |
| `docker/postgres/init/` | Creates `study_assistant_test` on first volume init |
| `.env.example` | Template for the git-ignored `.env` |
| `scripts/backup-postgres.ps1` | `pg_dump` gzip backup via Compose |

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

## 3. Production (VPS + Compose + Caddy, ADR 0012)

### Decision summary

| Choice | Selection |
|---|---|
| Host | Single VPS (Hetzner / DigitalOcean / Lightsail class) |
| Runtime | `compose.yaml` + `compose.prod.yaml` |
| TLS | Caddy automatic HTTPS (`DOMAIN` in `.env`) |
| Email | SMTP with TLS to a transactional provider |
| Files | Named volume `uploads` on the VPS (ADR 0007) |

### Pre-flight checklist

1. DNS `A`/`AAAA` for `DOMAIN` points at the VPS.
2. Firewall allows 22, 80, 443 only (no public Postgres).
3. `.env` on the server (never committed) includes at least:

| Variable | Production expectation |
|---|---|
| `APP_ENV` | `production` |
| `APP_ORIGIN` | `https://your.domain` (must match the browser URL) |
| `DOMAIN` | Hostname only for Caddy (e.g. `study.example.com`) |
| `LOG_FORMAT` | `json` (enforced) |
| `SMTP_*` | Real relay; `SMTP_USE_TLS=true` |
| `COHERE_API_KEY` / `OPENAI_API_KEY` | Required (fake providers refused) |
| `TAVILY_API_KEY` | Required unless you empty `WEB_SEARCH_ALLOWLIST` |
| `POSTGRES_PASSWORD` | Strong unique password |

Production settings refuse `http://` origins, `LOG_FORMAT=text`, non-TLS SMTP, and
`fake` AI providers.

### Bring-up

```powershell
# On the VPS, from the cloned repo root after configuring .env:
docker compose -f compose.yaml -f compose.prod.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.prod.yaml run --rm app `
  alembic upgrade head
uv run python scripts/create_admin.py --email admin@example.com --password '...' --name Admin
curl.exe -s https://your.domain/api/v1/health/ready
```

App remains on `127.0.0.1:8000` for local admin checks; public users hit Caddy on 443.

### Dry-run acceptance (ops — still outstanding until a real VPS exists)

Run once on a disposable host before calling production “verified”:

1. DNS resolves to the VPS; `https://$DOMAIN` serves the app (Caddy TLS).
2. `GET /api/v1/health/ready` is 200; `/docs` is 404 in production.
3. Register → verify email via real SMTP → login → upload PDF → worker marks ready.
4. Chat returns a grounded answer; generate notes/quiz/deck for that subject.
5. Auth abuse: hammer register/login until 429 + `Retry-After` (IP from Caddy, not spoofable `X-Forwarded-For`).
6. `scripts/create_admin.py` works; admin can list users but gets 404 on member documents.
7. Backup + restore smoke test (section below) succeeds once.
8. Confirm Caddyfile overwrites `X-Forwarded-For` with `{remote_host}` (already in repo).

### Backups

```powershell
.\scripts\backup-postgres.ps1 -OutputDir D:\backups\study-assistant
```

Restore smoke test (disposable DB recommended):

```powershell
docker compose -f compose.yaml -f compose.prod.yaml cp `
  .\backups\study-assistant-YYYYMMDD-HHMMSS.sql.gz db:/tmp/restore.sql.gz
docker compose -f compose.yaml -f compose.prod.yaml exec -T db `
  sh -c 'gunzip -c /tmp/restore.sql.gz | psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Also copy or snapshot the Docker volume `uploads`. Schedule both; periodically restore
into a temporary database before trusting a backup.

Mailpit is **not** started in production: it exists only in `compose.dev.yaml`. Use
`compose.yaml` + `compose.prod.yaml` alone on the VPS.

### Least privilege (follow-up)

Development uses one database role. Production can later split an application role
(DML only) from a migration/owner role; not required for the first VPS demo.

## 4. Hosting options (rejected for now)

| Option | Why not first |
|---|---|
| Container PaaS + managed Postgres | Extra cost; uploads/SSE/worker wiring is harder |
| Kubernetes | Operational overhead exceeds team size |

Revisit if the demo outgrows a single VPS.
