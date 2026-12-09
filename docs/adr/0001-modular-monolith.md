# ADR 0001 — Modular monolith with a same-origin vanilla frontend

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

Two developers who are learning full-stack and AI engineering are building a multi-user study
assistant. The agreed stack is a vanilla HTML/CSS/JavaScript frontend, a FastAPI REST backend,
and PostgreSQL with pgvector. We need clear separation of responsibilities without the operational
cost of distributed systems.

## Decision

- Build **one backend application** (FastAPI) organized into logical layers: API, application,
  business logic, data access, AI services, document processing, storage, email, configuration.
- Serve the frontend's static files **from the same origin** as the API (`/` and `/api/v1`).
- Use a **multi-page frontend**: one HTML file per page, shared ES modules, no build step.
- Run background processing in a worker process that uses the same code base (see ADR 0004).

## Alternatives considered

- **Microservices** — independent scaling, but far more infrastructure, networking, and failure
  modes than the project needs.
- **Separate frontend origin** — requires CORS configuration and complicates cookie security.
- **Single-page app with a hand-written router** — smoother transitions, but adds routing and state
  management complexity without a framework.

## Consequences

- Simple deployment and debugging; one code base to test.
- Layer boundaries must be enforced by convention and code review (dependencies point downward).
- Same-origin serving enables `SameSite` cookies and avoids CORS.
- Full page loads between pages; acceptable for this application.
