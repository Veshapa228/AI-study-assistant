# Deployment — AI Study Assistant

> **Status: 📋 Planned.** Docker configuration is created in Phase 2 (step 2.5). Production
> hosting is decided in Phase 11. Nothing is deployed yet.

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

## 2. Containers (planned)

| Service | Image | Environments | Purpose |
|---|---|---|---|
| `app` | Project image | dev, prod | FastAPI + static frontend |
| `worker` | Project image (different command) | dev, prod | Document processing (added in Phase 4) |
| `db` | `pgvector/pgvector` (tag verified at implementation) | dev, prod | PostgreSQL with pgvector, named volume |
| `mailpit` | Official image | dev only | Local email testing |
| `caddy` | Official image | prod only (VPS option) | HTTPS and reverse proxy |

Migrations run as an explicit command, never automatically on startup.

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
