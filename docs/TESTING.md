# Testing — AI Study Assistant

> **Status: 🚧 In progress.** Unit and API tests exist since step 2.4, database integration tests
> since step 2.5. Isolation, AI, and end-to-end tests are added in later phases as their features
> are built.

## 1. Strategy

| Level | Scope | Tools |
|---|---|---|
| Unit | Pure functions: hashing, tokens, validation, chunking, citation parsing, quota rules, grading | pytest |
| Database / integration | Repositories, transactions, cascades, vector search | pytest + dedicated test database |
| API | Status codes, schemas, error format, CSRF, rate limiting | pytest + FastAPI `TestClient` |
| **Isolation (mandatory)** | Cross-user access attempts on every user-owned resource | pytest |
| AI workflows | Prompt construction, structured output validation, retries, "not found" behaviour | pytest + fake providers |
| Real provider checks | Live provider connectivity — run manually, never in CI | pytest marker `live` |
| Frontend end-to-end | Critical user flows in a real browser | Playwright for Python (`tests/e2e/`, Phase 14) |
| JavaScript static checks | Lint and formatting | ESLint, Prettier |
| RAG quality | Retrieval precision, recall@k, MRR; answer faithfulness and citation accuracy | `evals/` scripts |

## 2. Mandatory multi-user isolation tests

These must exist and pass for every user-owned resource type:

- User A cannot read User B's documents, conversations, notes, quizzes, flashcards, or progress.
- User A cannot modify User B's resources.
- User A cannot delete User B's resources.
- User A's vector search never returns User B's chunks.
- Unauthenticated requests to protected endpoints return `401`.
- Admins cannot access user content.

## 3. Rules

- Tests use a **separate test database**; development data is never touched.
- External APIs (LLM, embeddings, search, email) are replaced by fakes in automated tests.
  Embeddings use `FakeEmbeddingClient` whenever `APP_ENV=test` or `EMBEDDING_PROVIDER=fake`.
  A passing mocked test does **not** prove that a real integration works.
- Every bug fix includes a regression test.
- CI runs the full automated suite on every pull request.

## 4. Running checks

Integration tests (marker `integration`, folder `tests/integration/`) use the database in
`TEST_DATABASE_URL` (`study_assistant_test`, created automatically by the dev Compose setup).
They migrate it to the latest revision at the start of the run. If `TEST_DATABASE_URL` is not
set they are **skipped** — except in CI, where skipping is an error; if it is set but the
database is unreachable they **fail**.

Browser E2E (marker `e2e`) starts a live uvicorn against the test database with fake AI
providers and `MemoryEmailSender`. Shared DB fixtures live in `tests/db.py` (loaded from
top-level `tests/conftest.py` via `pytest_plugins`) so E2E and integration tests share
`migrated_database`. Install the browser once: `uv run playwright install chromium`.

```powershell
uv run pytest tests/e2e -m e2e --browser chromium
```

```powershell
# From the project root; start the database first:
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait db

uv run pytest                        # all tests
uv run pytest -m "not integration"   # only tests that need no database
uv run pytest -m "not live"          # exclude live provider tests (CI default)
npm run check                  # JavaScript lint (ESLint) + formatting (Prettier)
uv run ruff check              # lint
uv run ruff format --check     # formatting
uv run mypy                    # static type check (strict)
uv run pre-commit run --all-files   # every commit hook on every file
```

## 5. Automation

**Before each commit (pre-commit, `.pre-commit-config.yaml`).** Install once per clone with
`uv run pre-commit install`. On `git commit`, the staged files are checked: no direct commits to
`main`, no files over 500 KB, no private keys or secrets (gitleaks), valid YAML/TOML/JSON, LF line
endings, Ruff, ESLint and Prettier. Hooks that fix files (Ruff, Prettier, line endings) stop the
commit; review the changes, `git add` them and commit again. `git commit --no-verify` skips the
hooks — CI still runs the same checks, so it only postpones the failure.

**On every pull request and push to `main` (GitHub Actions, `.github/workflows/ci.yml`).**

| Job | Checks |
|---|---|
| Backend | `uv sync --locked`, Ruff, mypy, `alembic upgrade head` on an empty PostgreSQL + pgvector (same image as Compose), `alembic check` (models match migrations), pytest including integration tests |
| Frontend | `npm ci`, ESLint, Prettier |
| Docker image | Production build, runs as uid 10001, container starts and serves the API and `/` |
| Secret scan | gitleaks over the full Git history |

A pull request is merged only when all four jobs are green. Dependabot (`.github/dependabot.yml`)
proposes grouped monthly updates for GitHub Actions, Python and npm packages.

## 6. Results log

| Date | Phase | Result |
|---|---|---|
| 2026-12-09 | 2.4 | 23 passed (unit + API tests, no database required); ruff and mypy strict clean |
| 2026-12-09 | 2.5 | 31 passed (adds 7 integration tests on real PostgreSQL 18.7 + pgvector, single-head check); ruff and mypy strict clean |
| 2026-12-09 | 2.6 | 47 passed (adds static serving, content types, path traversal, security headers, translation key parity); ESLint and Prettier clean. Manual browser check: both themes, both languages, tablet rail, mobile drawer focus handling, self-hosted fonts loaded, no failed or blocked resources; WCAG AA contrast computed for 22 token pairs (all pass) |
| 2026-12-09 | 2.7 | First CI run on [PR #1](https://github.com/Veshapa228/AI-study-assistant/pull/1): all four jobs green; 47 passed, 0 skipped on PostgreSQL + pgvector in GitHub Actions; `alembic check` clean. Locally: all commit hooks pass on every file; ESLint hook rejects `innerHTML`; CI guard fails integration tests when the database is missing |
| 2026-12-09 | 3.1 | 60 passed (Argon2 hashing, token helpers, auth tables/repositories on real PostgreSQL); `alembic check` clean after `118f2e6c4851` |
| 2026-12-09 | 3.2 | Auth HTTP round-trip (register → verify in DB → login → me → logout), CSRF required on logout, generic duplicate/login errors |
| 2026-12-09 | 3.3 | 69 passed; register emails a verification link (MemoryEmailSender in tests; live check against Mailpit succeeded); `POST /auth/verify-email`; used tokens rejected; EN/KA email copy |
| 2026-12-09 | 3.4–3.7 | 73 passed; password reset, login lockout (`429`), account password/delete, admin list/disable/role; frontend auth pages + translation key parity |
