# Testing — AI Study Assistant

> **Status: 📋 Planned.** The test suite is created in Phase 2 (step 2.4). Commands below become
> valid once that step is merged; this file will then be updated with actual results.

## 1. Strategy

| Level | Scope | Tools |
|---|---|---|
| Unit | Pure functions: hashing, tokens, validation, chunking, citation parsing, quota rules, grading | pytest |
| Database / integration | Repositories, transactions, cascades, vector search | pytest + dedicated test database |
| API | Status codes, schemas, error format, CSRF, rate limiting | pytest + FastAPI `TestClient` |
| **Isolation (mandatory)** | Cross-user access attempts on every user-owned resource | pytest |
| AI workflows | Prompt construction, structured output validation, retries, "not found" behaviour | pytest + fake providers |
| Real provider checks | Live provider connectivity — run manually, never in CI | pytest marker `live` |
| Frontend end-to-end | Critical user flows in a real browser | Playwright for Python (Phase 11) |
| JavaScript static checks | Lint and formatting | ESLint, Prettier |
| RAG quality | Retrieval precision, recall@k, MRR; answer faithfulness and citation accuracy | `evals/` scripts |

## 2. Mandatory multi-user isolation tests

These must exist and pass for every user-owned resource type:

- User A cannot read User B's documents, conversations, notes, quizzes, or flashcards.
- User A cannot modify User B's resources.
- User A cannot delete User B's resources.
- User A's vector search never returns User B's chunks.
- Unauthenticated requests to protected endpoints return `401`.
- Admins cannot access user content.

## 3. Rules

- Tests use a **separate test database**; development data is never touched.
- External APIs (LLM, embeddings, search, email) are replaced by fakes in automated tests.
  A passing mocked test does **not** prove that a real integration works.
- Every bug fix includes a regression test.
- CI runs the full automated suite on every pull request.

## 4. Running tests (available after step 2.4)

```powershell
# From the project root
uv run pytest            # all tests
uv run pytest -m "not live"   # exclude live provider tests (CI default)
```

## 5. Results log

| Date | Phase | Result |
|---|---|---|
| — | — | No tests yet |
