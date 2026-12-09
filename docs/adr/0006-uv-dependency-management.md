# ADR 0006 — uv for Python dependencies; npm for JavaScript tooling only

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Two developers on separate Windows machines, CI, and Docker must all install identical dependency
versions.

## Decision

- Use **uv** with `pyproject.toml` and a committed `uv.lock` for Python dependencies, and
  `.python-version` to pin the Python version.
- Use **npm** with `package.json` and a committed `package-lock.json` only for development
  tooling (ESLint, Prettier). The browser runs our JavaScript directly; there is no build step,
  and Node.js is not included in the application image.

## Alternatives considered

- **pip + pip-tools** — works, but slower and requires more manual steps.
- **Poetry** — mature, but slower and a heavier tool than needed.

## Consequences

- `uv sync` reproduces the exact environment on any machine.
- Lock files are never edited by hand; on merge conflicts they are regenerated.
- Both developers must install uv and Node.js.
