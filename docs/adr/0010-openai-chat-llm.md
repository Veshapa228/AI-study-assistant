# ADR 0010 — OpenAI chat LLM for document-grounded answers

- **Status:** Accepted (updated 2026-12-11)
- **Date:** 2026-12-09

## Context

Phase 6 must stream grounded chat answers (FR-CHAT-1…6) with citations. Georgian answers for a
Georgian-first UI are required. Model identifiers and APIs must come from provider documentation.
Embeddings remain Cohere `embed-multilingual-v3.0` (ADR 0009).

## Decision

- Use **OpenAI Chat Completions** (`POST https://api.openai.com/v1/chat/completions`) with
  **`stream: true`** for token streaming (FR-CHAT-6).
- Default model: **`gpt-6-luna`** (cost-sensitive multilingual Chat Completions model).
  Switched from `gpt-5.6-luna` in December 2026: half the price ($0.10 / $0.50 per million
  input / output tokens) and newer; checked on production with English and Georgian answers.
- Default `reasoning_effort: "low"` (env `CHAT_REASONING_EFFORT`); `none` remains available for
  cheapest/lowest-latency runs.
- Cap generation with **`max_completion_tokens`** (env `CHAT_MAX_COMPLETION_TOKENS`, default 1200).
  Reasoning tokens share this budget with visible text; on `finish_reason=length` the UI shows a
  clear truncation message instead of keeping a partial answer.
- Record usage from the final stream chunk (`stream_options.include_usage`). Quotas count
  **`completion_tokens`** (includes `reasoning_tokens`).
- Keep a provider-independent `ChatClient` protocol with a deterministic **fake** client for tests.
- Static system instructions are the **first** message; variable RAG/web blocks follow (prompt
  caching). Retrieved context is capped by `RETRIEVAL_DEFAULT_LIMIT` and
  `RETRIEVAL_MAX_EXCERPT_CHARS`.
- Citations are produced by **our** RAG layer from retrieved chunks, not trusted solely from model
  free-text.

## Alternatives considered

- **`gpt-6-luna`** — newer family; kept optional via `CHAT_MODEL` if quality/cost trade-offs change.
- **Cohere Command** — published language lists historically weak for Georgian.
- **OpenAI Responses API** — richer tools; Chat Completions is enough for streaming here.

## Consequences

- Production chat needs `OPENAI_API_KEY`.
- Changing the chat model / effort / token cap is a settings change; no schema migration required.
- Operators should set an OpenAI dashboard spend limit; app quotas are a second line of defence.
