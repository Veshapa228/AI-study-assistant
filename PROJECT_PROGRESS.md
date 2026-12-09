# Project Progress — AI Study Assistant

_Last updated: 2026-12-09_

## Current phase

**Phase 3 — Authentication** (completing) · branch `feature/authentication`

| Step | Description | Status |
|---|---|---|
| 3.1 | Users/sessions tables, Argon2 hashing, repositories | ✅ Done |
| 3.2 | Register / login / logout API, session cookies, CSRF | ✅ Done |
| 3.3 | Email verification (Mailpit) | ✅ Done |
| 3.4 | Password reset + login rate limiting / lockout | ✅ Done |
| 3.5 | Account change password, profile, delete account | ✅ Done |
| 3.6 | Frontend: register, login, logout, account, guards | ✅ Done |
| 3.7 | Admin list/disable/role/delete + bootstrap CLI | ✅ Done |

## Completed phases

| Phase | Result |
|---|---|
| 1 — System planning | Approved 2026-12-09. Outputs recorded in `docs/`. |
| 2 — Project foundation | Squash-merged to `main` via [PR #1](https://github.com/Veshapa228/AI-study-assistant/pull/1) after Luka's approval (2026-12-09). |

## Implemented components

| Component | Location | Notes |
|---|---|---|
| Application factory | `backend/app/main.py` | API + static frontend; mailer on `app.state` |
| Auth service | `backend/app/application/auth.py` | Register, verify, login/lockout, reset, sessions |
| Account service | `backend/app/application/account.py` | Change password, profile, delete account |
| Admin service | `backend/app/application/admin.py` | List/disable/delete users, roles, usage |
| Auth / account / admin API | `backend/app/api/routers/` | Cookie sessions + CSRF |
| Email | `backend/app/email/` | SMTP + memory sender; EN/KA templates |
| Admin CLI | `scripts/create_admin.py` | First admin (never via the web UI) |
| Frontend auth pages | `frontend/*.html`, `js/pages/` | Login, register, verify, reset, account, admin |
| App shell | `frontend/js/components/app-shell.js` | Logout; admin nav when role is admin |

## Database changes

| Revision | Step | Change |
|---|---|---|
| `b33c58197d20` | 2.5 | Enable the `vector` extension |
| `118f2e6c4851` | 3.1 | Auth tables |
| `00180c63fc60` | 3.7 | `admin_role_changes` audit table |

## Task ownership

| Area | Owner |
|---|---|
| Phase 3 authentication | Giorgi (`feature/authentication`) |
| Phase 4 documents and worker | Luka (parallel; wait for `users` on `main` before `documents.user_id` FK) |

## Next approved task

Open a pull request for `feature/authentication` → `main` after Phase 3 review. Then Phase 4 coordination with Luka / Phase 5 planning as agreed.

## Outstanding issues

- Georgian UI and email strings need a native speaker's review.
- Sample study materials (EN/KA) for Phase 4–5 testing.
- Production email provider decided in Phase 11.
