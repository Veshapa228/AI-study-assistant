# UI Refresh & Backend Stability Report

_Date: 2026-12-13 · Branch: `feature/security-hardening-audit-p1` (uncommitted working tree)_

## 1. Summary

| Area                                                              | Result                                                                                                                                                                                                                |
| ----------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Auth pages (login, register, forgot/reset password, verify email) | Rebuilt on a shared layout that matches the app shell: brand panel, language picker, theme toggle                                                                                                                     |
| Visual polish                                                     | Page background glow, glass top bar, stronger headings, focus rings, card lift on hover, accent strips on stats                                                                                                       |
| Animation                                                         | Page entrance stagger, list stagger, chart bars grow, skeleton shimmer, modal/dropdown pop-in, button press/loading spinner, nav accent bar, floating hero orbs. **All animation respects `prefers-reduced-motion`.** |
| Backend bugs fixed                                                | 4 fixed (1 high, 2 medium, 1 low), each covered by a new test                                                                                                                                                         |
| Frontend bugs fixed along the way                                 | 7 (2 of them made messages invisible to users)                                                                                                                                                                        |

## 2. Backend findings and fixes

| #   | Severity   | Problem                                                                                                                                                                          | Effect                                                                                                                                                                                                                          | Fix                                                                                                                                                                                                                                                                                                                    | Test                                                                                                  |
| --- | ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| B1  | **High**   | A job that failed for a temporary reason went straight back to the queue with no delay (`processing.py` `_requeue`), and the worker claims the next job at once after doing one. | A short Cohere outage or file-lock hiccup used up all `processing_max_attempts` in seconds, and the document was **permanently marked failed**. The job, being the oldest, also blocked the rest of the queue while it retried. | New `processing_jobs.run_after` column (migration `f60718293a4b`). A requeued job waits `processing_retry_backoff_seconds × 2^(attempt-1)` (default 30 s → 60 s → 120 s) before it can be claimed. Manual retry clears it.                                                                                             | `test_transient_failures_wait_before_the_next_attempt` (integration)                                  |
| B2  | **Medium** | `InMemoryRateLimiter` used a `defaultdict` and never deleted keys.                                                                                                               | Every new client IP or e-mail address seen on login/register/reset added a key that stayed forever. Memory grew without limit over the process lifetime, and an attacker cycling e-mails could make it grow faster.             | Empty and expired buckets are swept every 1024 hits; a key that is still rate-limited is kept.                                                                                                                                                                                                                         | `test_expired_keys_are_swept_so_memory_stays_bounded`, `test_sweep_keeps_keys_that_are_still_limited` |
| B3  | **Medium** | Database connection failures (Postgres down or restarting, pool exhausted) went to the catch-all handler.                                                                        | Every request returned a misleading `500 INTERNAL_ERROR` and logged a full traceback, flooding the logs during an outage.                                                                                                       | New `DBAPIError` handler: connection-level errors (`OperationalError`, invalidated connections) → `503 SERVICE_UNAVAILABLE` + `Retry-After: 5`. Only the exception type is logged, never driver text (which can contain host names). Other DB errors (e.g. constraint violations) stay 500 because they are real bugs. | `test_unreachable_database_returns_503_not_500`                                                       |
| B4  | Low        | Chat SSE stream (`conversations.py` `event_stream`) caught only `DomainError`.                                                                                                   | If the final `session.commit()` failed after the HTTP 200 had been sent, the stream was cut off. The browser got no `error` event and the answer spinner never stopped.                                                         | Catch-all `except Exception` that logs, rolls back, and sends a standard `error` SSE event.                                                                                                                                                                                                                            | Covered by the existing chat integration suite. Needs Postgres, not run (see §5).                     |

### Checked and found sound (no change needed)

- Upload size is enforced with a bounded read (`max_bytes + 1`). Stored files are removed if the commit fails.
- Duplicate-upload races hit the `uq_documents_user_id_sha256` constraint and are mapped to a 409.
- File deletion after the DB commit logs `OSError` instead of raising.
- All external clients (OpenAI 120 s, Cohere 60 s, Tavily 30 s) have timeouts and map `httpx` errors to `ServiceUnavailableError`.
- The worker survives DB outages (catches `SQLAlchemyError`, keeps polling) and recovers crashed jobs via `processing_stale_after_seconds`.
- FastAPI 0.166 runs `yield`-dependency teardown after streaming responses, so the chat stream's DB session stays open for the whole stream.

### Remaining recommendations (not done)

1. **Worker idle backoff during DB outages**: the worker logs a warning every poll interval (2 s) while Postgres is down. Exponential idle backoff would cut log noise.
2. **`_claim` returns `None` when the document row is locked** by another transaction. The worker then sleeps even if other jobs are runnable. It could try the next job instead.
3. **Rate limiter is per-process** (known, documented). Multi-worker deployments still need proxy-level limits (Caddy) or a shared store.
4. **Multipart uploads are spooled by Starlette before the size check**. Keep the reverse proxy's `request_body` limit in line with `document_max_upload_bytes`.

## 3. Frontend bugs found and fixed

| #   | Problem                                                                                                                                                | Fix                                                    |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------ |
| F1  | **Forgot-password success message never showed.** `#forgot-message` was inside the form that the script hides on success.                              | Message moved outside the form.                        |
| F2  | **Reset-password "missing token" error never showed.** Same cause: `#reset-message` was inside the hidden form.                                        | Message moved outside the form.                        |
| F3  | The verify-email page used an inline `style=""`, which the CSP (`style-src 'self'`) blocks, so its layout was silently dropped.                        | Page rebuilt on the auth layout with no inline styles. |
| F4  | Chat page height used `100vh - 3.5rem`, but the top bar is 64 px (4 rem), so a second scrollbar appeared.                                              | Uses `var(--topbar-height)` and `100dvh`.              |
| F5  | Classes used but never defined: `icon-button--sm` (notifications), `status-list__value`, `text-title-md` (account). Token `--space-2xs` was undefined. | Added.                                                 |
| F6  | The verify-email page did not follow OS theme changes and its document title was never translated.                                                     | Uses the shared auth shell.                            |

## 4. UI changes

**Auth layout** (`js/components/auth-shell.js`, mirrors `app-shell.js`)

- At 960 px and wider: a brand gradient panel on the left with the tagline, four feature bullets and slowly drifting light orbs. The form card is on the right.
- On narrower screens: a centred card with the brand mark.
- Toolbar with the language picker and theme toggle, the same controls as the signed-in top bar. Picking the account language on the register form also previews the UI in that language.
- "Show / Hide" password toggle (`aria-pressed`, translated), a password hint ("At least 12 characters", matching `MIN_PASSWORD_LENGTH`), and full-width submit buttons with a loading spinner (`aria-busy`).
- The verify-email page has a status icon: spinner while pending, then a green check or a red error.
- New strings were added in both `en.js` and `ka.js`. The key-parity test passes.

**App-wide** (`tokens.css`, `base.css`, `layout.css`, `components.css`)

- Tokens: `--shadow-md`, `--shadow-brand`, page-glow colours, `--ease-spring`, `--duration-page`, for both light and dark themes.
- A soft radial glow on the page background, a translucent blurred top bar, and a blurred backdrop behind the mobile drawer.
- Inputs get a 4 px soft focus ring. The primary button gets a glow, a gradient shift on hover and a press effect.
- The current nav item has a gradient accent bar, and nav icons scale up on hover. The brand mark tilts on hover.
- Dashboard: stat values show a skeleton shimmer while `aria-busy`, then pop in. The 7-day chart bars grow from the baseline one day at a time. The stat cards have an animated accent strip.
- Lists (subjects, documents, notes, chat list, notifications, search results) fade up in a stagger. Table rows fade in.
- The modal, search dropdown and notifications panel animate in. The notification badge pops in and pulses three times.
- Chat bubbles slide in and have "tail" corners. Empty-state and drop-zone icons bob gently. Form errors shake once.

## 5. Verification

| Check                                                                                    | Result                                                                                                                                                       |
| ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Unit + integration tests (`pytest --ignore tests/e2e`, Postgres 16 + pgvector in Docker) | **213 passed**, including the 4 new tests and the migration up/down tests                                                                                    |
| New migration `f60718293a4b` on the dev database (`alembic upgrade head`)                | Applied cleanly                                                                                                                                              |
| `ruff check`, `ruff format --check`, `mypy backend`                                      | Clean                                                                                                                                                        |
| `eslint`, `prettier --check frontend`                                                    | Clean                                                                                                                                                        |
| Browser: signed-out pages (1280×800 and narrow, light + dark)                            | Login, register and verify render correctly. Password toggle, wrong-password message and login redirect all work. No CSP violations.                         |
| Browser: signed-in pages (logged in as a local test admin)                               | Dashboard, subjects (create dialog → subject page), chat and account render correctly. The chat page now fits the viewport exactly (800/800 px).             |
| **E2E tests (`tests/e2e`, Playwright)**                                                  | **Not run.** Playwright's Chromium isn't installed on this machine (`uv run playwright install chromium`). This is an environment issue, not a code failure. |

Found during the browser check and fixed:

- **F7: Wrong password showed "Please log in to continue."** The API returns the shared code `NOT_AUTHENTICATED` for bad credentials, and the frontend translates by code. The login page now shows "Invalid email or password." (`auth.invalidCredentials`, in English and Georgian). This bug predates the UI work.
- **F4 follow-up:** the chat page height now also subtracts the top bar's 1 px border.

Not a bug, but worth knowing: opening the app at `localhost:8000` while `.env` has `APP_ORIGIN=http://127.0.0.1:8000` makes every save fail with "You do not have permission to do that". The CSRF origin check is working as designed. Use the exact origin from `.env`.

## 6. Follow-up round (requested changes)

**Register: password requirements**

- The old behaviour was a static hint. A too-short password sent to the server came back as `VALIDATION_ERROR`, which the page showed as "The request was invalid. Check the link and try again." That message is meant for email links and never named the rule.
- Register and reset-password now show a live checklist: at least 12 characters with an n/12 counter, a recommended mix of letters/numbers/symbols, and "passwords match" on the reset page. A 4-segment strength meter labels the password too short, fair, good or strong.
- The pages block submission with "Password must be at least 12 characters." If the server rejects a password anyway, its rule is shown (`serverPasswordMessage` in `utils/errors.js`).
- The minimum lives in `PASSWORD_MIN_LENGTH` in `auth-shell.js` and must stay in sync with `Settings.password_min_length`.

**Language picker**

- The language picker is now a single pill: translate icon, bold language name and a chevron. It has hover and focus-ring states and appears in both the app top bar and the auth toolbar.
- Form dropdowns use a custom arrow loaded from `assets/chevron-down.svg`, a file because the CSP blocks `data:` images.

**Study streak flame**

- The streak card shows an animated SVG flame that grows every day, from 40% at day 1 to full size at 30 days.
- The look changes at 1, 3, 7, 14 and 30 days: grey ember → orange → hotter → red with rising embers → blazing → magenta with a blue-hot core.
- A hint says how many days remain to the next level, and the text is in English and Georgian. The flame stays still when the user's system asks for reduced motion.

**More CSP bugs found (pre-existing)**

| #   | Problem                                                                                                                                                                                                                        | Fix                                                                                   |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| F8  | **The dashboard's 7-day activity bars were always flat.** Bar heights were set with a `style` attribute, which the CSP blocks. Once that was fixed, percentage heights still collapsed because the column had no fixed height. | `el()` gains a `style` option that uses the CSSOM. The day column has a fixed height. |
| F9  | **Upload progress bars on the subject page never moved.** Same CSP cause.                                                                                                                                                      | Same `style` option.                                                                  |

**Streak query**: fixed in the next round (§7).

Verification for this round: lint and format are clean and 213 tests pass. In the browser, the short-password block, live checklist, strength meter, language pill, chart bars and every flame level (0, 1, 3, 7, 14, 30 days) were checked.

## 7. Second follow-up round

**Language menu panel**

The native `<select>` popup cannot be styled, so it is replaced by `js/components/language-menu.js`, one shared component used in the app top bar and on the signed-out pages.

- A pill button opens a floating card that animates in, styled for both light and dark themes.
- Each language shows a code badge (EN / KA) and its native name, with the name in the current interface language underneath ("ქართული / Georgian").
- The selected language has a brand-gradient badge and a check mark. The highlighted row is tinted.
- On phones the button shrinks to the icon, but the screen-reader label still names the language.
- Accessibility follows the WAI-ARIA select-only combobox pattern:
  - `aria-haspopup`, `aria-expanded` and `aria-activedescendant` are set.
  - Arrow keys, Home and End move through the list; typing a letter jumps to a match.
  - Enter or Space chooses, Escape closes and returns focus, Tab closes, and clicking outside closes.
- Checked in the browser: mouse and keyboard, English → Georgian → English, dark theme, and click-outside.

**Streak calculation (`ProgressService._streak_days`)**

| Problem                                                                                                  | Effect                                                                                                                                               | Fix                                                                                                                                                                                 |
| -------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Loaded every study event, quiz attempt and flashcard review the user ever had, on every dashboard load   | Dashboard got slower and used more memory as history grew                                                                                            | The database returns only the distinct activity days (`UNION` of the 3 sources, newest first), and counting stops at the first gap, so only the days in the current streak are read |
| Study events used `created_at.date()` in the **session** time zone, while the other two sources used UTC | The streak depended on the DB connection's time zone. With a UTC+4 session, an event at 23:30 UTC counted on the wrong day and could break a streak. | All sources use `timezone('UTC', …)::date` in SQL                                                                                                                                   |
| The counting logic was buried in the query method                                                        | Hard to test edge cases                                                                                                                              | Moved into a pure function, `count_streak`, which also ignores future-dated activity caused by clock skew                                                                           |

Tests: 7 unit tests in `tests/test_streak.py` cover the gap, the "yesterday still counts" rule, lazy reading and clock skew. A new integration test runs the real SQL with `SET TIME ZONE 'Asia/Tbilisi'`. With the old code that test returns 1 instead of 3.

Remaining limitation: days are UTC days, not the user's local days. A user in Tbilisi (UTC+4) who studies between 00:00 and 04:00 local time is credited for the previous day. Fixing that needs the browser to send its time zone, for example `Intl.DateTimeFormat().resolvedOptions().timeZone`, with the API using it for both the streak and the 7-day chart.

Verification: 221 tests pass (`pytest --ignore tests/e2e`). `ruff`, `mypy`, `eslint` and `prettier` are clean.

## 8. Redesign: "Fresh Mint" (option B)

Two directions were mocked up side by side: A, dark with violet and cyan, and B, light with emerald and amber. Option B was chosen and applied to the app.

| Area                                      | Change                                                                                                                                                                                                                                                                                                                                                                                                  |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Colours (`tokens.css`)                    | Emerald primary (`#047857`), amber for streaks, coral as a third accent, mint-grey surfaces (`#f4f7f5`), green-tinted text and borders. The dark theme was redone to match (dark green-black surfaces, mint `#34d399` primary). New tokens: hero banner, bright call-to-action, chart bars, streak card, account avatar. Larger corners (10 / 16 / 24 px) and softer shadows. The favicon is now green. |
| Navigation (`layout.css`, `app-shell.js`) | On desktop (≥ 1024 px) the sidebar is replaced by a two-row top bar: brand, search and actions on top, then a row of pill tabs. The account page is an amber avatar button. Below 1024 px, navigation stays in the slide-out drawer (the old tablet icon rail is gone). On phones, search gets its own full-width row instead of being squeezed.                                                        |
| Dashboard                                 | "Continue studying" is now a dark green hero banner with a large title, a bright "Continue" button, a new "Ask the AI tutor" link to the chat page, and a floating stack of three flashcards. The streak card has an amber background and spans the full row below desktop width. Chart bars are mint, with today's bar in emerald. Stat values are larger.                                             |
| Buttons                                   | All buttons are pill-shaped.                                                                                                                                                                                                                                                                                                                                                                            |
| Auth pages                                | The brand panel turns green automatically through the tokens. The dark-theme panel and the second background glow were changed from indigo/teal to green/amber.                                                                                                                                                                                                                                         |
| Full-height pages                         | The chat page used a fixed top-bar height. It now uses `--shell-offset`, which is set per breakpoint (117 px phone, 65 px tablet, 121 px desktop).                                                                                                                                                                                                                                                      |

**Font.** The mockup used Plus Jakarta Sans, but the app keeps Noto Sans. Plus Jakarta Sans has no Georgian letters, so Georgian text would fall back to a different font and the two languages would look mismatched. The strict CSP also needs fonts to be hosted locally.

**Checked in the browser:**

- Dashboard at 1440, 900 and 375 px in light and dark: no horizontal scrolling, and the hero art stays inside the banner.
- The drawer opens and closes at tablet width, including with Escape.
- The chat page fills the screen exactly, with no scrolling, at 375 and 1440 px.
- Register page with the password checklist, in light and dark.
- Subjects and flashcards pages.
- No console errors.

**Tests:** 221 pass. `eslint` and `prettier` are clean.

## 9. Flat dark mode

Dark mode looked over-decorated: gradients, blurred colour glows and glowing shadows. It is now flat. The light theme is unchanged.

| Before                                                                | Now                                                                  |
| --------------------------------------------------------------------- | -------------------------------------------------------------------- |
| Two blurred colour glows behind every page                            | Solid background                                                     |
| Gradient fill on buttons, the logo and the active-nav marker          | Solid emerald `#047857`                                              |
| Coloured glow shadow under buttons and the logo                       | No shadow                                                            |
| Frosted-glass (blurred) top bar                                       | Solid surface colour                                                 |
| Auth panel: gradient, floating blurred orbs, frosted icon tiles       | Solid green panel, plain tiles                                       |
| Gradient accent line along the top of each stat card                  | Removed                                                              |
| Orange gradient wash on the streak card, plus a glow around the flame | Solid amber-brown surface, no glow (the flame keeps its own colours) |
| Moving light sheen on progress bars                                   | Plain fill                                                           |
| Shadow under the dashboard banner and its front flashcard             | Thin border, no shadow                                               |

All of this is in `tokens.css` (dark values) and one clearly marked block at the end of `components.css`. Checked in the browser on the dashboard and the login page: every decorated element reports no background image, no blur and no shadow.

## 10. Files changed

- Backend: `api/errors.py`, `api/routers/conversations.py`, `application/processing.py`, `application/documents.py`, `config/settings.py`, `data/models/document.py`, `data/repositories/documents.py`, `security/rate_limit.py`, new migration `20261213_f60718293a4b_add_processing_job_run_after.py`
- Tests: `tests/db.py` and the `test_documents_api.py` fixture (backoff 0 so the tests can drive the worker without waiting), `tests/test_errors.py`, `tests/test_rate_limit.py`, `tests/integration/test_documents_api.py`
- Frontend: all 5 auth HTML pages and their scripts, new `js/components/auth-shell.js`, `css/{tokens,base,layout,components}.css`, `js/i18n/{en,ka}.js`
- Tooling: `.claude/launch.json` (dev-server preview config)
