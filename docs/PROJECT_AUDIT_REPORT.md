# Project audit — 13 December 2026

A full pass over the backend (about 10,000 lines), the frontend (14 pages) and the test setup.
The aim was to find errors, bugs, instabilities and visual inconsistencies. Backend problems were
fixed and covered by tests. Frontend problems are listed in section 3 and are **not changed yet**;
they need your approval first.

## 1. Summary

| Area                      | Found | Fixed | Waiting                   |
| ------------------------- | ----- | ----- | ------------------------- |
| Backend bugs              | 8     | 8     | —                         |
| Test setup instability    | 1     | 1     | —                         |
| Backend notes (no change) | 5     | —     | Design decisions, see 2.3 |
| Frontend bugs / visual    | 9     | 9     | —                         |

Tests: 238 pass after merging `main` (10 new in this audit). `ruff`, `mypy`, `eslint` and `prettier` are clean. The
Playwright browser tests could not run on this machine (Chromium is not installed).

## 2. Backend

### 2.1 Fixed

| #   | Problem                                                                                                                                                                                                                 | Effect for users                                                                                                                                 | Fix                                                                                                                                                           |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| B1  | **Deleting a subject you had studied failed with a server error.** `study_events` has a foreign key on `(subject_id, user_id)` with `ON DELETE SET NULL`, which clears _both_ columns, but `user_id` must not be empty. | Any subject with an opened note, quiz or deck could not be deleted ("Something went wrong").                                                     | New migration `0718293a4b5c`: `ON DELETE SET NULL (subject_id)` clears only the subject. Study history is kept.                                               |
| B2  | **"Continue studying" could point at deleted items.** It used the newest study event without checking that the note, quiz or deck still exists.                                                                         | After deleting the last opened note, the dashboard's Continue button led to a "not found" page.                                                  | It skips events whose item is gone and offers the newest item that still exists.                                                                              |
| B3  | **Notes were generated without any source text.** Quizzes and decks refused this case; notes did not.                                                                                                                   | With an empty subject, the AI invented notes from its own knowledge. I saw this happen during the audit (a note titled "Insufficient material"). | Notes now return the same "no ready document text" validation error.                                                                                          |
| B4  | **The AI quota counted words, not tokens.** The OpenAI client asked for real token usage but ignored it and stored word counts.                                                                                         | Monthly limits undercounted real usage, by a lot for Georgian text, so users could go past their quota.                                          | Already fixed on `main` (PR #17, `ChatStream.usage`) while this audit ran. This branch's own fix was dropped when `main` was merged in.                       |
| B5  | **Quiz options were cut after the answer check.** Options were trimmed to 6 (and answers to 500 characters) _after_ checking that the correct answer is one of them.                                                    | Rarely, a quiz question could be impossible to answer correctly.                                                                                 | Options are trimmed and de-duplicated first, then checked. True/false answers in lower case ("true") are accepted.                                            |
| B6  | **Double-submitting a quiz caused a server error.** Two submits at the same moment both passed the "already completed" check; the second failed on a database rule.                                                     | A double click on "Submit" could show an error.                                                                                                  | The attempt row is locked while it is submitted, so the second submit gets a clear "already completed" response. The flashcard review is locked the same way. |
| B7  | **The only administrator could delete their own account.** The admin panel blocks this; the Account page did not.                                                                                                       | The installation could be left with no administrator.                                                                                            | Refused with a 409 conflict until another user is made an administrator.                                                                                      |
| B8  | **Slow quiz and deck lists.** For every quiz or deck in the list, all its questions or cards were loaded just to count them (2 extra queries per item).                                                                 | Lists slowed down as content grew (up to 200 extra queries per page).                                                                            | One grouped count query per list.                                                                                                                             |

New tests:

- `tests/test_study_quiz_validation.py`: B4 and B5.
- `tests/integration/test_progress_api.py`: B1, B2, B3, B6 and B8.
- `tests/integration/test_auth_phase3.py`: B7.

Each test was confirmed to fail before its fix where that was practical (B1 returned 500 before
the migration).

### 2.2 Test setup instability (fixed with your OK)

The integration tests share one PostgreSQL test database that is never cleaned at the start. Only
the migration test happens to wipe it partway through a full run. Running a single test file
twice, or starting after an interrupted run, makes 3 existing tests fail with "already
registered" conflicts. This caused one red run during the audit, and it was reproduced on
purpose.

Fix: `tests/db.py` now downgrades the test database to the base and upgrades it again at the
start of each test session. This deletes all data in the **test** database (the one in
`TEST_DATABASE_URL`, never the dev database) each time the tests run. Running the auth test file
twice in a row and the full suite twice in a row now passes every time.

### 2.3 Noted, not changed

- **Chat errors mid-answer:** if the AI provider fails mid-answer, your question is saved without
  a reply. The next answer then sees two questions in a row. This is harmless, but it shows in the
  history.
- **Old notifications:** notifications keep links to items deleted later, so clicking one opens
  a "not found" page.
- **Admin race:** the last-admin checks are not atomic. Two admins demoting each other at exactly
  the same moment could both succeed. This is very unlikely.
- **Document chats are deleted with the document:** deleting a document also deletes chats that
  were scoped to that one document (`ON DELETE CASCADE`). This may be intended, but users get no
  warning.
- **UTC days:** streak days and the 7-day chart use UTC days, as noted in the UI report.

## 3. Frontend (fixed with your approval)

| #   | Problem                                                                     | What changed                                                                                                                                                                                                                                                                                                                                     |
| --- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| F1  | "Generate" on Notes, Quizzes and Flashcards always used your first subject. | New shared dialog (`components/generate-dialog.js`): pick the subject, one ready document or all of them, and the number of questions (3–20) or cards (4–40). It blocks subjects with no ready documents, links to the upload page, and remembers the last subject.                                                                              |
| F2  | Misleading error messages ("Check the link…" for everything).               | The server now sends a `reason` with study and admin refusals (`no_document_text`, `document_not_ready`, `generation_failed`, `attempt_completed`, `last_admin`, `last_admin_target`, `own_account`). `errorMessage()` shows a specific translated message for each. The link wording is kept only on the verify-email and reset-password pages. |
| F3  | Note cards showed raw Markdown and repeated the title.                      | New safe renderer (`utils/markdown.js`) for headings, lists, bold, italic and code; it builds DOM nodes and never uses `innerHTML`. The repeated title is dropped. Long notes start collapsed with "Show more". Before, they were cut off at 1,200 characters with no way to read the rest.                                                      |
| F4  | "Progress" in the navigation was a second link to the Dashboard.            | Removed.                                                                                                                                                                                                                                                                                                                                         |
| F5  | Mixed heading capitals.                                                     | Sentence case: "My subjects", "Upload study materials", "Course documents", "PDF document", "Word document".                                                                                                                                                                                                                                     |
| F6  | Plain one-line empty states on Notes, Quizzes and Flashcards.               | The same styled empty state as elsewhere, with an icon, a hint and a Generate button.                                                                                                                                                                                                                                                            |
| F7  | Subject cards had a grey-green tint.                                        | White cards with the standard large radius, like every other card.                                                                                                                                                                                                                                                                               |
| F8  | Full-width Delete button on note cards.                                     | Compact button in an actions row, like the other pages.                                                                                                                                                                                                                                                                                          |
| F9  | No feedback while generating.                                               | The dialog's button shows a spinner, a status line explains the wait, and the dialog cannot be closed until the request finishes.                                                                                                                                                                                                                |

Also fixed while there: deleting a quiz or deck now shows an error message if it fails, instead of
failing silently.

Checked in the browser on desktop and phone (375 px), in light and dark mode, in English and
Georgian. A quiz, a note and a deck were generated through the new dialog.

## 4. Merging `main`

`main` had moved on (PRs #16–#18) and touched 17 of the same files. Resolved as follows:

- **Token usage (B4):** `main`'s version kept; it already reports real usage.
- **Rate limiter:** this branch's version kept. `main`'s attempt to drop empty buckets
  re-created them straight away, and never removed keys that stopped sending requests.
- **Subject picker:** `main` added a subject drop-down next to each Generate button. It was
  replaced by the Generate dialog (F1), which also picks the document and count, so
  `utils/study-scope.js` and its styles and translations were removed.
- **Markdown:** both branches added `utils/markdown.js`. They are merged into one renderer, used
  by chat and notes, that keeps `main`'s code blocks and `[n]` citations and this branch's
  numbered lists, underscore emphasis and title skipping.
- **Migrations:** both branches used revision id `f60718293a4b`. This branch's `run_after`
  migration is now `1829304a5b6c`, after `main`'s index migration, so there is one chain:
  `e5f60718293a → f60718293a4b → 1829304a5b6c → 0718293a4b5c`.

## 5. What I touched outside the code

- The dev server ran old code during the audit. Clicking "Generate notes" to inspect the page
  generated a real note ("Insufficient material") in your dev database, which is bug B3. I deleted
  that note. Its "note ready" notification and study event remain.
- The dev server was restarted to load the fixes. Migration `0718293a4b5c` was applied to the dev
  database.
- To test generating, I uploaded a one-page sample PDF (`photosynthesis.pdf`) to the test
  account's "Biology 101" subject, ran the document worker once, and generated one note, one quiz
  and one deck. All of this is in the test account `ui-check@example.com` only.
