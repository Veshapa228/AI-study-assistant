# Project Progress — AI Study Assistant

_Last updated: 2026-12-10_

## Current phase

**Phase 12 — Usage limits (FR-USAGE-1)** (Giorgi) · branch `feature/usage-limits`

| Step | Description | Status |
|---|---|---|
| 12.1 | `UsageQuotaService` + `UsageQuotaExceededError` → HTTP 429 | ✅ Done |
| 12.2 | Enforce before chat / study tools / embeddings / document processing | ✅ Done |
| 12.3 | `GET /account/usage` + account page + EN/KA | ✅ Done |
| 12.4 | Isolation/quota tests + docs + [PR #12](https://github.com/Veshapa228/AI-study-assistant/pull/12) — **do not merge without review** | 🔄 In progress |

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

## Database changes (this branch)

None — quotas read from existing `llm_usage`.

## Next approved task

Finish Phase 12 verification, push PR for review — **do not merge without review**.
