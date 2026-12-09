# Master Specification — AI Study Assistant

| | |
|---|---|
| Status | **Approved** (Phase 1, 2026-12-09) |
| Owners | Giorgi Veshapidze, Luka |
| Change process | Changes require agreement of both developers and an update to this file in a pull request |

This document is the primary source of functional requirements. Requirement IDs (e.g. `FR-AUTH-1`)
are referenced from the architecture, database design, API contracts, code, and tests.

---

## 1. Product summary

A multi-user web application in which students upload their own study materials and study with AI:
document-grounded chat with source citations, generated notes, quizzes, flashcards, and learning
progress tracking. Every user's data is private and isolated from every other user.

**Audience:** university and high-school students.
**Languages:** user interface in English; document content, questions, and answers in English or
Georgian.

---

## 2. Functional requirements

### 2.1 Accounts and administration

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-AUTH-1 | A user can register with display name, email, and password. | Duplicate email is rejected with a generic message. Password policy is enforced (minimum 12 characters). The account cannot log in until the email is verified. |
| FR-AUTH-2 | Email verification through a single-use, expiring link. | A used or expired link is rejected. Verifying sets `email_verified_at`. |
| FR-AUTH-3 | Login and logout with server-side sessions. | After logout, the old session cookie returns `401` on every protected endpoint. Sessions expire after the configured idle and absolute timeouts. |
| FR-AUTH-4 | Password reset by email through a single-use, expiring link. | The response to a reset request is identical whether or not the email exists. A successful reset invalidates all of the user's sessions. |
| FR-AUTH-5 | Login rate limiting and temporary lockout. | Repeated failed logins for an email trigger a temporary lockout and return `429`. |
| FR-AUTH-6 | Account page: change password; delete account. | Deletion requires the current password and removes all of the user's database rows and stored files. |
| FR-ADMIN-1 | Administrators can list users, disable/enable/delete accounts, and view usage statistics. | An admin cannot read any user's documents, chats, notes, quizzes, or flashcards — such requests return `404` like for any other user. |

### 2.2 Subjects and documents

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-SUBJ-1 | Create, rename, and delete subjects. | Subject names are unique per user. Deleting a subject requires confirmation and removes its documents. |
| FR-DOC-1 | Upload PDF, DOCX, and PPTX files into a subject. | Max 20 MB per file and 50 documents per user (configurable). Exceeding the size returns `413`. |
| FR-DOC-2 | Validate files by content and detect duplicates. | A non-matching file signature (e.g. renamed `.exe`) returns `415`. Re-uploading an identical file is reported as a duplicate. |
| FR-DOC-3 | Show processing status and allow retry. | Status is one of `pending`, `processing`, `ready`, `failed`. Failed documents show a user-friendly reason and can be retried. |
| FR-DOC-4 | Reject documents without extractable text. | Scanned/image-only files fail with a clear message. OCR is out of scope. |
| FR-DOC-5 | List and delete documents. | Deletion removes chunks, embeddings, and the stored file. |

### 2.3 Chat

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-CHAT-1 | A conversation is scoped to one document, one subject, or all of the user's materials. | Retrieval only uses chunks within the scope; the scope must belong to the user. |
| FR-CHAT-2 | Answers are grounded strictly in the user's documents and include citations (document name + page or slide). | Every citation references a chunk owned by the user that was included in the prompt. |
| FR-CHAT-3 | When the documents do not contain the answer, the assistant says so. | No fabricated answer when retrieval finds no sufficiently relevant content. |
| FR-CHAT-4 | Optional per-question "Search the web too" toggle. | Web results appear in a separate section titled "I also found this outside your provided files", only from allowlisted domains, with links. Off by default. |
| FR-CHAT-5 | Answers are in the language of the question (English or Georgian). | A Georgian question receives a Georgian answer, regardless of document language. |
| FR-CHAT-6 | Streaming responses and saved history. | Tokens stream to the browser. Conversations can be listed, renamed, and deleted. |

### 2.4 Study tools, progress, and usage

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-NOTE-1 | Generate notes/summaries from a document or subject. | Notes are stored, viewable, and deletable; generated only from the user's documents. |
| FR-QUIZ-1 | Generate quizzes with multiple-choice and true/false questions. | User chooses the number of questions. Output is validated before storage. |
| FR-QUIZ-2 | Take quizzes and receive scores. | Each answer shows the correct answer, an explanation, and a source citation. Retakes create new attempts. |
| FR-FLASH-1 | Generate flashcard decks and review them. | Cards can be marked "known" or "still learning". |
| FR-PROG-1 | Progress dashboard. | Shows quiz scores over time per subject, weak topics, flashcard status, and study activity including streaks. |
| FR-USAGE-1 | Per-user AI usage limits. | When a limit is reached, AI actions return `429` with a clear message; the rest of the app keeps working. |

Web search is used **only in chat**; study tools use only the user's documents.

---

## 3. Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-SEC-1 | Isolation | Every user-owned resource has exactly one owner; ownership is enforced on the backend for every read, write, delete, and vector search. |
| NFR-SEC-2 | Web security | Protection against CSRF, XSS, SQL injection, and broken access control. HTTPS in production. |
| NFR-SEC-3 | Secrets | No credentials in code, frontend, images, logs, or Git history. |
| NFR-SEC-4 | Untrusted input | Uploaded documents and web content are untrusted and can never override application instructions. |
| NFR-PRIV-1 | Privacy | Collect only email, display name, and password hash. Account deletion removes all user data. |
| NFR-LANG-1 | Language | Full support for Georgian script in storage, processing, retrieval, and display. |
| NFR-REL-1 | Reliability | Document processing survives application restarts and can be retried. External service failures produce clear errors, not crashes. |
| NFR-PERF-1 | Performance | Chat responses begin streaming within a few seconds (target to be measured). Processing never blocks the UI. |
| NFR-A11Y-1 | Accessibility | Semantic HTML, labelled inputs, keyboard navigation, WCAG AA contrast. |
| NFR-COST-1 | Cost | Usage tracking per user, configurable quotas, no redundant AI calls. |
| NFR-MAINT-1 | Maintainability | Layered modular monolith, automated tests, typed code, documentation. |
| NFR-PORT-1 | Portability | Runs via Docker; all configuration via environment variables. |

---

## 4. Out of scope (first version)

OCR for scanned documents; spaced-repetition scheduling; sharing between users; social login;
Georgian user interface; editing generated materials (delete and regenerate instead); payments;
native mobile or desktop apps.

---

## 5. Open items

| Item | Resolved in |
|---|---|
| LLM and embedding provider/models (Georgian support is decisive) | Phase 5 (ADR) |
| Web search provider | Phase 7 (ADR) |
| Concrete usage quota values | Phase 5 |
| Production email provider and hosting platform | Phase 11 |
