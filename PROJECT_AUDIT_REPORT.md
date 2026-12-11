# PROJECT AUDIT REPORT — AI Study Assistant

**Date:** 2026-12-11
**Auditor role:** Senior architecture / security / QA / DevOps assessment
**Repository revision audited:** `43f099e` (`main`, Merge PR #14)
**Scope:** Full workspace audit (discovery → production readiness). No production exploit attempts; no secrets copied into this report.

---

## 1. Executive Summary

AI Study Assistant is a **well-structured modular monolith** with a vanilla same-origin frontend and FastAPI backend. Phases 1–14 cover the MASTER_SPEC functional requirements: multi-user auth, subjects/documents/RAG chat, web search, study tools, progress, search, notifications, usage quotas, production Compose/Caddy scaffolding, and Playwright auth E2E.

**Overall condition:** Strong for a two-developer teaching/demo product. Security baseline is above average (Argon2id, HttpOnly sessions, CSRF+Origin, owner-scoped queries, upload sniffing, CSP, no `innerHTML`). The largest gaps before a **public** production launch are operational (real VPS deploy, SMTP, monitoring/backups in practice), abuse controls (rate limits beyond login), disabling OpenAPI in production, and broader E2E / RAG evaluation coverage.

| Area | Verdict |
|---|---|
| Functionality | Spec features largely **WORKING**; some UX polish incomplete (markdown, docs freshness) |
| Security | **Solid baseline**; no verified critical auth bypass/IDOR/XSS; HIGH: public `/docs` in all envs |
| Code quality | High consistency, typed Python, layered services |
| Performance | Acceptable at demo scale; known scale risks (upload buffering, quota check races, parser cost) |
| Testing | Strong unit/integration/isolation + auth E2E; integration not re-run here (Docker Desktop down) |
| Production readiness | **Demo / private VPS ready with caveats**; not “set and forget” SaaS-ready |

---

## 2. Technology & Architecture Overview

### Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, vanilla ES modules (no React/Vue) |
| Backend | Python 3.12, FastAPI, Pydantic Settings, SQLAlchemy 2 |
| DB | PostgreSQL 18 + pgvector (HNSW cosine) |
| Migrations | Alembic |
| AI | Cohere embeddings, OpenAI chat, Tavily web search (+ fakes) |
| Auth | Server sessions in cookies, Argon2id, CSRF double-submit |
| Jobs | `python -m app.worker` polling `processing_jobs` (`FOR UPDATE SKIP LOCKED`) |
| Deploy | Docker Compose; prod: Caddy TLS (ADR 0012) |
| Tooling | uv, Ruff, mypy strict, ESLint, Prettier, pytest, Playwright, gitleaks CI |

### Architecture pattern

Modular monolith (ADR 0001):

```
Browser (frontend/) ──same origin──► FastAPI (backend/app)
                                      ├── api/routers + middleware
                                      ├── application/* services
                                      ├── data/models + repositories
                                      ├── ai/* providers
                                      ├── documents/* pipeline
                                      └── security/*
Worker ──► processing_jobs ──► extract/chunk/embed ──► document_chunks
```

Static frontend is mounted at `/`; API under `/api/v1`. Email: Mailpit (dev) / SMTP TLS (prod settings).

### Major components

- **Auth / account / admin** — register, verify, login, reset, profile, usage meters, admin users/roles
- **Subjects & documents** — upload PDF/DOCX/PPTX, worker indexing
- **Chat / RAG** — scoped conversations, SSE streaming, citations, optional web search
- **Study tools** — notes, quizzes, Leitner flashcards
- **Progress / search / notifications / quotas**

### Communication

Frontend `apiRequest` / `streamMessage` → REST/SSE with session cookie + `X-CSRF-Token` on mutations. Identity always from session (`CurrentAuthDep`), never from client-supplied user IDs.

### Dead / unused signals

- No `TODO`/`FIXME`/`NotImplemented` in source.
- `comingSoon` nav badge path exists but unused (all nav items have hrefs).
- `evals/` directory **missing** (mentioned in docs/ADRs).
- README still claims “Phase 2 — in progress” (documentation debt).

---

## 3. Functionality Assessment

Classification based on code + prior live local demo (2026-12-10) + unit tests this session. Integration/E2E against Postgres **not re-executed** this session because Docker Desktop was unavailable (`connection refused` on `127.0.0.1:5432`).

| Feature | Status | Reasoning |
|---|---|---|
| Register / verify / login / logout | WORKING | Implemented + Playwright E2E; Mailpit for local mail |
| Password reset | WORKING | Routes + templates; not re-browser-tested this session |
| Account profile / password / delete | WORKING | API + UI; usage meters present |
| Admin users / roles / usage | WORKING | Role gates + last-admin protections |
| Subjects CRUD | WORKING | API + UI |
| Document upload / status / retry / delete | WORKING | Magic-byte validation, worker pipeline |
| Chat + citations + SSE | WORKING | Code + prior demo; fake providers without keys |
| Web search toggle | WORKING | Allowlist + Tavily; fail-closed if empty allowlist |
| Notes generate / list / delete | PARTIALLY WORKING | Works functionally; content shown as plain `<pre>` (no markdown render despite ADR 0008 intent) |
| Quizzes generate / take / score | WORKING | Structured JSON validation path in study tools |
| Flashcards + Leitner | WORKING | Deck/review/patch known |
| Progress dashboard / continue studying | WORKING | Home page embeds progress |
| Global search | WORKING | Title ILIKE, owner-scoped |
| Notifications inbox | WORKING | Create on doc/study events; retention purge in worker |
| Usage quotas | WORKING | Pre-check + 429; calendar-month UTC; check-then-use race accepted at demo scale |
| Production Compose/Caddy | PARTIALLY WORKING | Scaffolding present; no live VPS verified in this audit |
| Georgian / English UI | WORKING | i18n dictionaries; `detectLanguage` export fixed in Phase 14 |
| Light/dark theme | WORKING | Boot script + preferences |
| OCR / sharing / payments / social login | NOT IMPLEMENTED | Explicitly out of scope |
| RAG quality evals | NOT IMPLEMENTED | No `evals/` |
| Broader E2E (upload→chat→quiz) | NOT IMPLEMENTED | Auth-only Playwright |
| In-app markdown rendering | NOT IMPLEMENTED | Notes/chat use `textContent` / `<pre>` |

---

## 4. Security Findings

| ID | Vulnerability | Severity | File/Location | Impact | Recommended Fix | Verification |
|---|---|---|---|---|---|---|
| SEC-01 | OpenAPI/Swagger always enabled | HIGH | `backend/app/main.py:77-79`; CSP exemption `api/middleware.py` | Public API map / recon including admin surface | Disable `docs_url`/`openapi_url` when `app_env=production` | Verified |
| SEC-02 | No rate limit on register / password-reset request | MEDIUM | `api/routers/auth.py` | Email bombing, SMTP cost, DB junk | Per-IP + per-email throttles | Verified |
| SEC-03 | Login lockout is email-only | MEDIUM | `application/auth.py` | Credential stuffing across emails; Argon2 CPU DoS | Add IP/subnet limits (app or Caddy) | Verified |
| SEC-04 | Uploads fully buffered in memory | MEDIUM | `api/routers/documents.py` (~20 MiB+1) | Memory DoS under parallel uploads | Stream to disk; concurrency caps; proxy body limits | Verified |
| SEC-05 | Document/Office parser resource exhaustion | MEDIUM | `documents/extractors.py` | Worker CPU/RAM spikes | Timeouts, isolate worker, memory limits | Theoretical |
| SEC-06 | Prompt injection via docs/web/study prompts | MEDIUM | `ai/prompts.py` (strong); `ai/study_prompts.py` (weaker fences) | Misleading AI output; instruction override | Align study prompts with chat delimiters; never execute model HTML | Theoretical (model) |
| SEC-07 | Cookie delete may omit `Secure`/`__Host-` match | LOW | `api/auth_http.py:43-46` | Sticky cookies after logout (server session already deleted) | Pass matching flags into `delete_cookie` | Theoretical |
| SEC-08 | Unverified-login reveals account+password correctness | LOW | `application/auth.py` (`EMAIL_NOT_VERIFIED`) | Soft oracle | Generic failure + silent resend | Verified |
| SEC-09 | Password policy length-only | LOW | `security/passwords.py` | Common long passwords | Optional breach-list / strength meter | Verified |
| SEC-10 | Web citation URLs not scheme-restricted | LOW | `tavily_web_search.py`; `chat.js` sets `href` | Residual `javascript:` if provider returned weird URL (allowlist usually blocks) | Allow only `https://` URLs before persist/render | Theoretical |
| SEC-11 | Minimal Caddyfile (no edge rate limit) | LOW | `docker/Caddyfile` | Abuse if app limits incomplete | Caddy rate_limit / firewall | Verified |
| SEC-12 | HSTS without includeSubDomains | INFO | `api/middleware.py` | Weaker multi-subdomain posture | Add when all subdomains HTTPS | Verified |

### Strong controls (positive)

- Argon2id; hashed session/CSRF/security tokens
- CSRF header + Origin check on unsafe methods
- Owner-scoped repositories (`get_for_user`, vector `user_id` filter) + isolation tests
- Upload magic-byte sniff, size limits, zip uncompressed cap
- No frontend `innerHTML`; ESLint ban; CSP without `unsafe-inline`
- Production settings refuse `http` origin, fake AI, non-TLS SMTP
- Non-root container user; gitleaks in CI

---

## 5. Bugs & Functional Problems

| ID | Issue | Severity | Evidence |
|---|---|---|---|
| BUG-01 | README / ARCHITECTURE / PROJECT_PROGRESS stale vs reality | MEDIUM | README still “Phase 2”; ARCHITECTURE still marks Phase 3/5/8/14 🚧; progress file still “14 in review” though #14 merged |
| BUG-02 | Notes (and chat) do not render markdown | LOW–MEDIUM | ADR 0008 promised renderer; UI uses `textContent` / `<pre>` (`notes.js`, `chat.js`) |
| BUG-03 | Notes “Generate” always uses first subject | MEDIUM UX | `notes.js` `createNote(subjects[0].id)` — no subject picker |
| BUG-04 | Quota check-then-use race | LOW (demo) | Documented in API_INTEGRATION; parallel requests near limit can both pass |
| BUG-05 | Local Mailpit misunderstanding | UX | Users expect real email; verification only in Mailpit unless SMTP configured |
| BUG-06 | Docker image can go stale | OPS | Prior local failure: missing `httpx` until rebuild |

No application-breaking logic bug verified in this audit session beyond documentation/UX gaps above.

---

## 6. Database Assessment

**Strengths**

- Clear ownership FKs with CASCADE
- Unique `lower(email)`; subject uniqueness per user
- HNSW on embeddings; job queue index on `(status, created_at)`
- Notifications/study_events indexes for recent/unread queries
- Alembic migrations reviewed historically via CI `alembic check`

**Weaknesses / risks**

| Issue | Detail |
|---|---|
| Quota query index | `llm_usage` indexed on `user_id` only; monthly SUM filters also `operation` + `created_at` → composite `(user_id, created_at)` (and/or operation) would help at scale |
| Single DB role | Dev/prod scaffold uses one role; least-privilege split documented as follow-up |
| Local file storage | Uploads volume on same host (ADR 0007); no S3 yet |
| No automated backup verification in CI | Script exists (`scripts/backup-postgres.ps1`); ops discipline required |
| Parser/job isolation | Heavy extract/embed in same worker process as claim loop |

**Growth readiness:** Fine for tens–low hundreds of concurrent students; re-evaluate connection pool, HNSW parameters, object storage, and quota indexing before thousands of users.

---

## 7. Frontend & UX Assessment

**Strengths**

- Consistent shell (sidebar, language, theme, search, notifications)
- EN/KA i18n coverage with translation parity tests
- Safe DOM helpers; loading/empty/error patterns on major pages
- Responsive drawer breakpoint

**Problems**

| Issue | Notes |
|---|---|
| Stale docs vs polished product | README understates maturity |
| Markdown not rendered | Notes look raw; chat is plaintext |
| Weak subject selection for generate flows | Defaults to first subject |
| Progress nav duplicates dashboard | Both “Dashboard” and “Progress” → `/` |
| Accessibility | Semantic HTML/labels present; full WCAG AA audit not instrumented (contrast/keyboard spot-check only) |
| No offline/PWA | N/A for scope |

---

## 8. Backend & API Assessment

**Strengths**

- Clear layering: routers thin, application services, repositories
- Consistent `{error:{code,message,details}}`
- Domain exceptions mapped centrally
- Dependency injection of settings/session/auth
- Fake providers for tests

**Issues**

| Issue | Notes |
|---|---|
| OpenAPI always on | SEC-01 |
| Sync SQLAlchemy + blocking AI calls | Acceptable per ADR 0005; long chat/embed can occupy workers/threads |
| Study prompts weaker than chat prompts | SEC-06 |
| Duplicated quota checks | Router + service (chat) — defense in depth, slight clutter |
| Admin “usage” is user counts, not LLM cost | Naming overlap with `/account/usage` |

---

## 9. Performance Assessment

**Measured this session**

- Unit tests: **129 passed** in ~7.3s
- Ruff / mypy / ESLint+Prettier: **pass**
- No load-test or latency profiling executed (Docker down)

**Code-based estimates (not measured)**

| Risk | Impact |
|---|---|
| Full-file upload buffering | Memory spikes |
| Embedding/chat synchronous in request/worker | Latency under load |
| ILIKE `%q%` search | Seq scans as data grows |
| Quota SUM over month | Needs better index |
| Playwright Chromium install each CI job | Slower pipelines |

**Recommendations:** composite index on `llm_usage`; stream uploads; cache Playwright browsers in CI; measure p95 chat TTFB with real providers before promising NFR-PERF-1.

---

## 10. Code Quality & Technical Debt

| Item | Assessment |
|---|---|
| Consistency | High — naming, layers, error codes |
| Type safety | mypy strict on `backend/app` + tests |
| Duplication | Moderate (sign-in helpers in many integration tests; study generate UX) |
| Overengineering | Low — appropriate monolith |
| Documentation debt | **High** (README/ARCHITECTURE/PROGRESS drift) |
| Dead code | Minimal |
| Frontend architecture | Clear api/pages/components split |

---

## 11. Testing Assessment

### Commands executed (this audit)

| Command | Result |
|---|---|
| `uv run ruff check backend tests` | Pass |
| `uv run ruff format --check backend tests` | Pass (157 files) |
| `uv run mypy` | Pass (147 files) |
| `uv run pytest -m "not live and not integration and not e2e"` | **129 passed**, 71 deselected |
| `npm run check` | Pass |
| `npm audit` / `npm audit --omit=dev` | **0 vulnerabilities** |
| `uv run pip-audit` | **Not available** (package not installed) |
| Integration/auth pytest with `CI=true` | **ERROR** — Postgres refused (Docker Desktop not running) |
| Live browser / Docker health | Not available this session |

### Coverage strengths

- Multi-user isolation tests for core resources
- Auth, documents, chat, study, progress, search, notifications, quotas
- Playwright auth E2E in CI
- Security headers / translation parity / frontend static MIME tests

### Gaps

- No upload→RAG→quiz browser E2E
- No `evals/` for retrieval quality
- No dependency CVE scanner in CI for Python
- Production Compose smoke not in CI (image start only)

---

## 12. Dependencies & Integrations

| Item | Notes |
|---|---|
| Python deps | Locked via `uv.lock`; httpx, FastAPI, SQLAlchemy, Argon2, pypdf, etc. |
| npm | Dev-only tooling (ADR 0008); audit clean |
| Cohere / OpenAI / Tavily | Fail over to fakes without keys in non-production |
| SMTP | Required TLS in production settings |
| pip-audit | Not in toolchain — recommend adding |

External failure handling: ServiceUnavailableError paths for chat/search/email generally present; study tools notify on failure.

---

## 13. Production Readiness

| Criterion | Status |
|---|---|
| Env separation | Yes (`development`/`test`/`production`) |
| Secret management | `.env` + example; not committed |
| HTTPS / secure cookies | Designed (Caddy + `__Host-` + HSTS) |
| Health checks | `/health`, `/health/ready` |
| Migrations | Explicit Alembic (not auto on boot) |
| Backups | Script + docs; **operator must schedule** |
| Monitoring / error tracking | Structured JSON logs only — **no Sentry/metrics** |
| Rate limiting | Login only — **insufficient for public internet** |
| Disable debug API docs | **Not done** (SEC-01) |
| Real deploy verified | **No** in this audit |

**Honest assessment:** Ready for a **controlled demo on a private VPS** after SEC-01, SMTP, keys, DNS, and backups. **Not** ready for untrusted public internet at scale without rate limits, monitoring, and operational runbooks practiced.

---

## 14. Complete Improvement Roadmap

### PRIORITY 0 — CRITICAL

*None verified as critical auth-bypass / data-exfiltration / RCE in this audit.*

### PRIORITY 1 — HIGH

| # | What | Why | Where | Change | Approach | Result | Complexity | Prereqs |
|---|---|---|---|---|---|---|---|---|
| P1-1 | Disable OpenAPI in production | Recon surface | `main.py` | `docs_url=None`, `openapi_url=None` when production | Settings gate + test | No public schema | LOW | None |
| P1-2 | Rate-limit register + reset + IP login | Abuse / email bomb | auth routers, Caddy | Token bucket / middleware | App middleware or Caddy | Abuse reduced | MEDIUM | Metrics optional |
| P1-3 | Refresh README / ARCHITECTURE / PROJECT_PROGRESS | Onboarding & truth | docs + README | Reflect Phases 1–14 complete | Doc PR | Accurate status | LOW | None |
| P1-4 | Production deploy dry-run | Prove ADR 0012 | VPS | Bring-up checklist | DEPLOYMENT.md | Live demo HTTPS | MEDIUM | Domain, SMTP, keys |

### PRIORITY 2 — MEDIUM

| # | What | Why | Where | Change | Approach | Result | Complexity | Prereqs |
|---|---|---|---|---|---|---|---|---|
| P2-1 | Stream uploads / concurrency caps | Memory DoS | documents router | Write temp file while reading | Streaming + limits | Safer uploads | MEDIUM | None |
| P2-2 | Align study prompts with chat fences | Prompt injection | `study_prompts.py` | Same `<<<>>>` delimiters + untrusted rules | Copy chat pattern | Stronger model boundary | LOW | None |
| P2-3 | Fix cookie delete flags | Clean logout UX | `auth_http.py` | Match `secure`/`httponly` on delete | Starlette delete_cookie kwargs | Cookies clear in prod | LOW | None |
| P2-4 | Composite index on `llm_usage` | Quota query cost | new Alembic revision | `(user_id, created_at)` | Migration | Faster quotas | LOW | Review migration |
| P2-5 | Subject picker for generate flows | UX correctness | notes/quizzes/flashcards JS | Modal select subject/doc | Match chat scope UX | Correct targeting | MEDIUM | None |
| P2-6 | Markdown renderer (safe) | UX + ADR 0008 | frontend utils | Restricted markdown → DOM (no raw HTML) | Own renderer | Readable notes | MEDIUM | XSS review |
| P2-7 | Expand E2E | Regression safety | `tests/e2e` | Upload + chat smoke | Playwright | Higher confidence | MEDIUM | Docker in CI |
| P2-8 | Add pip-audit / OSV to CI | Supply chain | workflow | `uv pip compile` + audit | CI job | Known CVEs visible | LOW | None |
| P2-9 | Monitoring (Sentry or equivalent) | Ops | backend | Error tracking | Env DSN | Faster incident response | MEDIUM | Vendor choice |

### PRIORITY 3 — LOW

| # | What | Why | Complexity |
|---|---|---|---|
| P3-1 | RAG `evals/` scripts | Quality measurement | HIGH |
| P3-2 | Unify Progress nav (remove duplicate) | UX clarity | LOW |
| P3-3 | Generic unverified-login message | Soft oracle | LOW |
| P3-4 | Password breach list | Account hygiene | MEDIUM |
| P3-5 | Caddy rate_limit + HSTS includeSubDomains | Edge hardening | LOW |
| P3-6 | HTTPS-only filter for web citation URLs | Defense in depth | LOW |
| P3-7 | Split DB app vs migrate roles | Least privilege | MEDIUM |
| P3-8 | Object storage when disk hurts | Scale | HIGH |
| P3-9 | Cache Playwright browsers in CI | Pipeline speed | LOW |

---

## 15. Final Overall Scores (0–10)

| Dimension | Score | Reasoning |
|---|---|---|
| Functionality | **8.5** | Spec FRs implemented; some UX incomplete (markdown, subject pickers) |
| Security | **7.5** | Excellent baseline; HIGH OpenAPI exposure + incomplete rate limits |
| Code quality | **8.5** | Clean layers, typing, consistent patterns |
| Architecture | **8.5** | Appropriate monolith; ADRs present |
| Database design | **8.0** | Solid ownership/indexes; quota index & roles to improve |
| Frontend quality | **7.5** | Coherent vanilla UI; markdown/docs drift |
| User experience | **7.5** | Clear flows; Mailpit confusion; generate UX shortcuts |
| Performance | **7.0** | Fine for demo; unmeasured under load; buffering risks |
| Testing | **8.0** | Strong automated suite; E2E auth only; Docker-dependent integration |
| Maintainability | **8.0** | High, minus doc drift |
| Production readiness | **6.5** | Scaffolding good; public internet needs P1 items + real ops |

---

## 16. FINAL CONCLUSION

### What is good

- Spec-complete multi-user study assistant with serious security hygiene for a student project
- Clear modular architecture and ADRs
- Owner isolation enforced in backend with automated tests
- Sensible Docker/dev/prod split and production settings hardening
- Playwright caught a real production bug (`detectLanguage` export)

### Biggest weaknesses

- Documentation lag (README still Phase 2)
- Public `/docs` in production builds
- Incomplete abuse controls for unauthenticated endpoints
- No monitoring / practiced backup restore
- AI quality not measured (`evals/` missing)

### Most dangerous problems

1. **SEC-01** — API schema publicly browsable in production
2. **SEC-02/03** — Abuse of register/reset/login at internet scale
3. **Operational** — Deploying without SMTP/keys/backups/monitoring

### Fix first (exact order)

1. Disable OpenAPI/docs in production + test
2. Add rate limits (register, password-reset, IP login)
3. Fix production cookie delete flags
4. Refresh README / ARCHITECTURE / PROJECT_PROGRESS
5. Harden study prompts
6. Dry-run VPS deploy with real secrets and Mail/SMTP
7. Schedule backups and restore-test once
8. Then UX (subject picker, markdown) and broader E2E

### Redesign?

No wholesale redesign needed. Keep the modular monolith. Revisit async IO / object storage only when load demands it.

### Missing for professional production grade

- Edge + app rate limiting
- APM/error tracking
- Practiced DR
- Broader E2E + RAG evals
- Dependency vulnerability scanning for Python
- Possibly CAPTCHA on auth endpoints

### If I owned go-live

Ship a **private demo** after P1-1…P1-4 this week; treat public marketing launch as a second milestone after P2 rate limits, monitoring, and restore drills.

---

*End of audit report. Audit-first: no broad code changes were made during this investigation.*
