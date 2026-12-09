# ADR 0002 — Server-side sessions in HttpOnly cookies with CSRF protection

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Authentication is mandatory: registration, login, logout, password hashing, session management,
email verification, password reset, and an admin role. Frontend and API share one origin.

## Decision

- Hash passwords with **Argon2id** (`argon2-cffi`).
- On login, generate a 256-bit random session token (`secrets` module). Store only its **SHA-256
  hash** in `user_sessions`; send the raw token as a cookie.
- Cookie attributes: `HttpOnly`, `Secure` (production), `SameSite=Lax`, `Path=/`; `__Host-` prefix
  in production.
- Rotate the session on login; idle timeout (proposed 7 days) and absolute timeout (proposed
  30 days), both configurable. Logout deletes the session; password change/reset deletes all sessions.
- **CSRF:** per-session token sent in an `X-CSRF-Token` header on state-changing requests, plus
  `SameSite=Lax` and `Origin` header validation.
- **Rate limiting:** failed logins recorded in `login_attempts` with temporary lockout.
- Generic error messages that do not reveal whether an account exists.

## Alternatives considered

| Alternative | Reason not chosen |
|---|---|
| JWT in `localStorage` | Any XSS can steal the token; no immediate revocation |
| JWT in HttpOnly cookie | Still needs CSRF protection; revocation requires refresh-token machinery |
| External identity provider | Extra cost/service, less learning value; can be added later for social login |

## Consequences

- Immediate, reliable logout and session revocation.
- Tokens are not readable by JavaScript, limiting XSS impact.
- Every authenticated request performs one indexed session lookup.
- The frontend must include the CSRF token on state-changing requests.
