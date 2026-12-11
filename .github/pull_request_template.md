## What and why

<!-- What does this change do, and which problem does it solve? -->

Requirements: <!-- e.g. FR-AUTH-1, or "none (tooling)" -->

## How to test

<!-- Exact PowerShell commands or click-steps a reviewer can follow, and the expected result. -->

## Checklist

- [ ] CI is green
- [ ] Tests added or updated for the changed behaviour
- [ ] User-owned data: every query is filtered by the authenticated user (not a user ID from the request)
- [ ] No secrets, `.env` files or large files committed
- [ ] Database changes come with a reviewed Alembic migration (`upgrade` and `downgrade`)
- [ ] API contract changes are reflected in `docs/API_INTEGRATION.md` and the frontend
- [ ] New interface text exists in both `en.js` and `ka.js`
- [ ] Documentation updated (`docs/` / README when behaviour or ops change)
- [ ] Screenshots attached for visible UI changes

## Notes for the reviewer

<!-- Risks, open questions, anything you are unsure about. -->
