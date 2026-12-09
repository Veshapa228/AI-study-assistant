# ADR 0011 — Tavily web search for optional chat enrichment

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Phase 7 implements FR-CHAT-4: an optional per-question “Search the web too” toggle
(off by default). Web hits must:

1. Appear in a **separate** section titled “I also found this outside your provided files”.
2. Come **only from allowlisted domains**, with clickable links.
3. Never replace document-grounded answers (FR-CHAT-2 / FR-CHAT-3 still apply to uploads).

Search runs on the backend only (API keys must not reach the browser).

## Decision

- Use **Tavily Search** (`POST https://api.tavily.com/search`) as the default provider.
- Pass the configured domain allowlist via Tavily’s `include_domains` with
  `include_domains_mode: "restrict"` so results outside the allowlist are dropped by the API.
- Keep a provider-independent `WebSearchClient` in `backend/app/ai/` with a deterministic
  **fake** client for tests (`APP_ENV=test` / `WEB_SEARCH_PROVIDER=fake`).
- Default allowlist targets reputable educational / reference hosts (configurable via settings /
  env). Empty allowlist disables live search even if the toggle is on (fail closed).
- Persist web citations as `message_sources` with `source_type=web` and a URL; set
  `messages.web_search_used` when the toggle was requested for that turn.
- If the provider is unavailable, return a clear `SERVICE_UNAVAILABLE` SSE error after the
  user message is saved (same pattern as chat LLM failures).

## Alternatives considered

- **Brave Search API** — solid independent index, but domain filtering is via `site:` operators
  (easier to get wrong) and the free monthly credit requires a card.
- **Serper** — convenient Google JSON; free allowance is one-time, not monthly; no native
  allowlist parameter.
- **DuckDuckGo Instant Answer** — limited result quality for study Q&A; weak fit for
  allowlisted deep links.
- **LLM-native browsing tools** (OpenAI / Gemini) — couples search to the chat vendor and
  makes allowlisting harder to enforce centrally.

## Consequences

- Production / real local chat-with-web needs `TAVILY_API_KEY` (separate from Cohere / OpenAI).
- Allowlist changes are configuration, not migrations.
- Embedding provider (ADR 0009) and chat LLM (ADR 0010) are unchanged.
