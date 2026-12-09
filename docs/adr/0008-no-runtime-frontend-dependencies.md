# ADR 0008 — No runtime frontend dependencies (own Markdown renderer, SVG charts)

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

AI answers and notes contain Markdown. The progress dashboard needs charts. Rendering untrusted
content as HTML is the main XSS risk in the frontend.

## Decision

- Write a small Markdown renderer that supports a limited subset (headings, paragraphs, lists,
  bold, italic, inline code, code blocks, citation markers) and builds DOM nodes with
  `createElement` / `textContent`. It never produces HTML strings, so it is safe by construction.
- Draw dashboard charts with hand-built SVG.

## Alternatives considered

- **marked + DOMPurify** — richer Markdown (tables etc.), but two dependencies and reliance on a
  sanitizer for security.
- **Chart.js** — faster to build, but an additional dependency.

## Consequences

- No third-party JavaScript at runtime; a strict Content-Security-Policy is easy to apply.
- Limited Markdown features; tables can be added to the renderer later if needed.
- More frontend code to write and test, with higher learning value.
