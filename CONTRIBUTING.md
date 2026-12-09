# Contributing — AI Study Assistant

This project is developed by two developers using a shared private GitHub repository.
GitHub is the single source of truth: Cursor subscriptions do not share chats, context, or files.
Decisions are recorded in `docs/` (and `docs/adr/`) so both developers and their AI agents work
from the same information.

## Branching model

- `main` — always stable and working. Never commit directly to `main`.
- Work branches — short-lived, one task each, merged within a few days:

| Prefix | Use | Example |
|---|---|---|
| `feature/` | New functionality | `feature/authentication` |
| `fix/` | Bug fixes | `fix/chunk-overlap` |
| `docs/` | Documentation only | `docs/api-contracts` |
| `chore/` | Tooling, configuration | `chore/ci-cache` |

## Daily workflow (PowerShell, from the project root)

```powershell
# 1. Start from the latest main
git switch main
git pull

# 2. Create a branch for your task
git switch -c feature/short-description

# 3. Work, then review and commit your changes
git status
git add <files>
git commit -m "feat: short description of the change"

# 4. Publish the branch and open a pull request
git push -u origin feature/short-description
gh pr create --fill        # or open the pull request on github.com
```

While working on a long task, regularly bring in changes from `main`:

```powershell
git switch main
git pull
git switch feature/short-description
git merge main
```

## Commit messages

Use the format `type: description` — types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`.
Write the description in the imperative ("add login endpoint", not "added").

## Pull requests

- Keep pull requests small and focused on one task.
- Fill in the pull request template: what changed, requirement IDs, how it was tested,
  migrations, API contract changes.
- The other developer reviews and approves before merging.
- All CI checks must pass.
- Merge with **squash merge**, then delete the branch.

## Avoiding merge conflicts

- **Clear ownership:** each developer owns whole features (backend + frontend) at a time.
- **API contracts first:** agree on and document endpoint contracts in `docs/API_INTEGRATION.md`
  before implementing.
- **Database migrations:** only one developer creates a migration at a time — announce it first.
  Review every migration before merging.
- **Lock files** (`uv.lock`, `package-lock.json`): never edit by hand; on conflict, regenerate them.
- **Shared documents:** update `PROJECT_PROGRESS.md` in your pull request for your own task only.
- Pull `main` before starting any new task.

## Never commit

`.env` files, API keys, passwords, uploaded documents, sample study materials, `.venv/`,
`node_modules/`. If a secret is committed by mistake, tell the other developer immediately —
the secret must be revoked and replaced, because it remains in Git history.

## Destructive Git commands

Do not use `git push --force`, `git reset --hard`, or history rewriting on shared branches without
discussing it first.
