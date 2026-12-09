# ADR 0012 — Production hosting on a VPS with Docker Compose and Caddy

- **Status:** Accepted
- **Date:** 2026-12-10

## Context

Phase 13 makes the app deployable as a hosted demo. Requirements:

1. Long-lived SSE streaming for chat.
2. Two long-running processes (API app + document worker).
3. PostgreSQL with pgvector and persistent uploads.
4. HTTPS with secure cookies (`__Host-` prefix, ADR 0002).
5. Transactional email for verification and password reset.
6. Automated database / uploads backups.

## Decision

- Host on a **single VPS** (Hetzner / DigitalOcean / Lightsail class) with **Docker Compose**.
- Terminate TLS with **Caddy** (automatic Let’s Encrypt) in front of the app container.
- Keep **local volume storage** for uploads (ADR 0007) on the same host until object storage is needed.
- Send mail over **SMTP** (already implemented) using a transactional provider’s SMTP relay
  (e.g. Resend, Mailgun, Postmark) — no new mail SDK.
- Document restore and backup procedures in `docs/DEPLOYMENT.md`.

## Alternatives considered

- **Render / Railway / Fly.io + managed Postgres** — less OS work, but SSE and dual
  services are fiddlier, ephemeral disks conflict with local uploads, and pgvector
  availability varies by plan.
- **Cloud Run / Azure Container Apps** — strong ops story; streaming and sticky worker
  semantics need extra design; overkill for a two-developer demo.
- **Kubernetes** — unnecessary operational cost for this scale.

## Consequences

- Operators own OS patching, firewall, and backup scheduling.
- `compose.prod.yaml` + `docker/Caddyfile` are the production entrypoint.
- Production settings refuse `http://` origins, fake AI providers, and non-TLS SMTP.
