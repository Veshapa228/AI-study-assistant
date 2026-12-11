# Project Progress — AI Study Assistant

_Last updated: 2026-12-11_

## Current phase

**Security hardening (audit P1)** (Giorgi) · branch `feature/security-hardening-audit-p1` · [PR #15](https://github.com/Veshapa228/AI-study-assistant/pull/15)

| Step | Description | Status |
|---|---|---|
| S.1 | Disable OpenAPI /docs in production | ✅ Done |
| S.2 | Rate-limit register, password-reset, login-by-IP | ✅ Done |
| S.3 | Match cookie delete flags (Secure / __Host-) | ✅ Done |
| S.4 | Soften unverified-login oracle; fence study prompts; HTTPS-only web URLs | ✅ Done |
| S.5 | Refresh README / ARCHITECTURE / progress docs | ✅ Done |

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

## Database changes (this branch)

None.

## Next approved task

Merge security hardening after review. Deployment dry-run deferred. Follow-up candidates:
streaming uploads, `llm_usage` composite index, subject picker UX, safe markdown renderer,
broader E2E, pip-audit in CI, monitoring.
