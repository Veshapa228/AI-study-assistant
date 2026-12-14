# Master Specification — AI Study Assistant

| | |
|---|---|
| Status | **Approved** (Phase 1, 2026-12-09); amended 2026-12-09 after the UI design review (see section 6) |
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
**Languages:** user interface in English or Georgian (user's choice); document content, questions,
and answers in English or Georgian.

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
| FR-ADMIN-2 | Administrators can grant and revoke the admin role. | Requires confirmation. An admin cannot change their own role, and the last remaining admin cannot be demoted. Every role change is recorded (who, whom, when). The change applies from the target user's next request. The first administrator is created with a command-line command, never through the web interface. |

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
| FR-CHAT-5 | When the account UI language is Georgian, answers default to Georgian; otherwise answers follow the question language (English or Georgian). If the user clearly asks for another language, follow that. | A Georgian-UI student gets Georgian answers by default; an English question under an English UI gets an English answer. |
| FR-CHAT-6 | Streaming responses and saved history. | Tokens stream to the browser. Conversations can be listed, renamed, and deleted. |

### 2.4 Study tools, progress, and usage

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-NOTE-1 | Generate notes/summaries from a document or subject. | Notes are stored, viewable, and deletable; generated only from the user's documents. |
| FR-QUIZ-1 | Generate quizzes with multiple-choice and true/false questions. | User chooses the number of questions. Output is validated before storage. |
| FR-QUIZ-2 | Take quizzes and receive scores. | Each answer shows the correct answer, an explanation, and a source citation. Retakes create new attempts. |
| FR-FLASH-1 | Generate flashcard decks and review them. | Cards can be marked "known" or "still learning". |
| FR-FLASH-2 | Practise the cards not learned yet. | New cards start as "still learning". "Known" and "still learning" set the card's status. A deck offers two sessions: Start (every card) and Practice not learned (only cards not marked "known"). Decks and the dashboard show how many cards are not learned yet. |
| FR-PROG-1 | Progress dashboard. | Shows quiz scores over time per subject, weak topics, flashcard status, and study activity including streaks. |
| FR-PROG-2 | "Continue studying" on the home dashboard. | Shows the most recently opened subject, document, note, quiz, or deck with a link back to it and a suggested next action. No completion percentage is shown, because the application does not measure one. |
| FR-USAGE-1 | Per-user AI usage limits. | When a limit is reached, AI actions return `429` with a clear message; the rest of the app keeps working. |

Web search is used **only in chat**; study tools use only the user's documents.

### 2.5 Interface, search, and notifications

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-I18N-1 | Interface in English and Georgian. | All interface text, validation and error messages, and emails exist in both languages. The choice is saved on the account and applies on every device and in emails; before login the browser's preferred language is used (Georgian if preferred, otherwise English) and can be switched. Dates and numbers are formatted for the chosen language. The interface language also influences default AI answer language (FR-CHAT-5). Notes, quizzes, flashcard decks and competition questions are generated in the interface language by default; the generate form lets the user pick English or Georgian for each item, and Georgian true/false questions use Georgian answer labels. |
| FR-UI-1 | Light and dark themes. | Follows the operating system preference until the user chooses; the choice is remembered in the browser (not sent to the server). Both themes meet WCAG AA contrast. |
| FR-SEARCH-1 | Global search across the user's own materials. | Matches the names and titles of subjects, documents, notes, quizzes, and flashcard decks; case-insensitive; works for Georgian text. Returns only the user's own items, grouped by type, each linking to the item. Searching inside document text is the job of chat (FR-CHAT-1). |
| FR-NOTIF-1 | In-app notifications for background work. | A notification is created when a document finishes processing or fails, and when generated notes, quizzes, or flashcard decks are ready or fail. Users see an unread count and can list notifications, mark one or all as read, and delete them. Notifications are private to their owner. No email notifications. |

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

OCR for scanned documents; sharing between users; social login; editing generated materials
(delete and regenerate instead); payments; native mobile or desktop apps; profile photos; study
reminders and email notifications; full-text search inside documents from the search bar.

---

## 5. Open items

| Item | Resolved in |
|---|---|
| LLM and embedding provider/models (Georgian support is decisive) | Embedding: ADR 0009 (Cohere `embed-multilingual-v3.0`). Chat LLM: Phase 6 (ADR) |
| Web search provider | Phase 7 (ADR) |
| Concrete usage quota values | Phase 12 — chat `500_000` / embedding `2_000_000` monthly tokens (env-configurable) |
| Production email provider and hosting platform | Phase 13 — VPS + Compose + Caddy (ADR 0012); SMTP TLS to a transactional relay |
| Notification retention period | Phase 11 — default 90 days (`NOTIFICATION_RETENTION_DAYS`); worker purges older rows |

---

## 6. Change log

| Date | Change | Reason |
|---|---|---|
| 2026-12-09 | Added FR-ADMIN-2, FR-PROG-2, FR-UI-1, FR-SEARCH-1, FR-NOTIF-1; extended the out-of-scope list | UI design review (Google Stitch export). Design elements outside the specification (profile photos, study reminders) are removed from the screens. |
| 2026-12-09 | Added FR-I18N-1 (Georgian interface) and FR-FLASH-2 (Leitner spaced repetition); removed both from the out-of-scope list | Developer decision after the design review: both features appear in the design. Leitner boxes were chosen because they match the design's two review buttons. |
| 2026-12-15 | FR-FLASH-2 changed from Leitner spaced repetition to practising cards not learned yet | Developer decision: due dates hid cards the learner still wanted to practise. |
| 2026-12-15 | FR-I18N-1: output-language choice when generating study material; the top-bar language switch now saves to the account | The top-bar switch only changed the screen, so AI output stayed in the account's old language. |
