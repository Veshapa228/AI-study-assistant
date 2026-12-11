# Project Progress — AI Study Assistant

_Last updated: 2026-12-11_

## Current phase

**Post-audit improvements** (polish after Phases 1–14 + security P1) · branch
`feature/post-audit-improvements`

Spec build is complete on `main`. This branch closes the prioritized checkover
list (reliability, UX, tests, docs). Live VPS dry-run, Redis, S3, and Sentry
remain deferred — see `docs/BACKLOG.md`.

| Step | Description | Status |
|---|---|---|
| A.1 | Docs truth + living backlog | ✅ |
| A.2 | Upload streaming, extract timeout, quota lock, Caddy XFF | ✅ |
| A.3 | `llm_usage` index + pip-audit CI | ✅ |
| A.4 | Markdown renderer + subject pickers + nav dedupe | ✅ |
| A.5 | Quiz grading, Leitner known, password policy | ✅ |
| A.6 | Broader E2E, admin isolation, evals stub | ✅ |

## Completed phases

| Phase | Result |
|---|---|
| 1–5 | Merged (foundation through embeddings) |
| 6 — Chat / RAG | Merged ([PR #6](https://github.com/Veshapa228/AI-study-assistant/pull/6)) |
| 7 — Web search | Merged ([PR #7](https://github.com/Veshapa228/AI-study-assistant/pull/7)) |
| 8 — Study tools | Merged ([PR #8](https://github.com/Veshapa228/AI-study-assistant/pull/8)) |
| 9 — Progress | Merged ([PR #9](https://github.com/Veshapa228/AI-study-assistant/pull/9)) |
| 10 — Search | Merged ([PR #10](https://github.com/Veshapa228/AI-study-assistant/pull/10)) |
| 11 — Notifications | Merged ([PR #11](https://github.com/Veshapa228/AI-study-assistant/pull/11)) |
| 12 — Usage limits | Merged ([PR #12](https://github.com/Veshapa228/AI-study-assistant/pull/12)) |
| 13 — Production readiness | Merged ([PR #13](https://github.com/Veshapa228/AI-study-assistant/pull/13)) |
| 14 — Browser E2E | Merged ([PR #14](https://github.com/Veshapa228/AI-study-assistant/pull/14)) |
| Security hardening (audit P1) | Merged ([PR #15](https://github.com/Veshapa228/AI-study-assistant/pull/15)) |

## Database changes (this branch)

- Alembic `f60718293a4b`: composite index `ix_llm_usage_user_id_created_at` on
  `llm_usage (user_id, created_at)` for monthly quota queries.

## Next approved task

Review and merge post-audit improvements. After merge: optional live VPS dry-run
per `docs/DEPLOYMENT.md` (ops, not code).
