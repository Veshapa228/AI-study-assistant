# ADR 0013 — Concept diagrams drawn on request under chat answers

- **Status:** Accepted
- **Date:** 2026-12-14

## Context

Students asked for answers they can *see*: how ideas, formulas and graphs connect. A plain
"what is mitochondria?" question should still get a normal text answer first. The frontend has
no runtime dependencies and a strict `'self'`-only Content-Security-Policy (ADR 0008), so
diagram libraries (Mermaid, Cytoscape, ELK.js, function-plot) are not an option, and nothing may
use `eval`.

## Decision

- Every assistant answer gets a **Visualize** button. Diagrams are never drawn automatically, so
  normal answers cost nothing extra and keep working exactly as before.
- `POST /api/v1/conversations/{id}/messages/{message_id}/diagram` asks the chat model (one
  non-streaming call, `DIAGRAM_MAX_COMPLETION_TOKENS`) to describe a diagram as JSON: nodes of
  kind `concept`, `formula` (LaTeX), `graph` (an expression in x) or `text`, and labelled edges.
  The question and answer are fenced as untrusted data in the prompt.
- The JSON is validated with Pydantic (`app/schemas/diagram.py`): at most 12 nodes and 20 edges,
  unique ids, kind-specific fields, and graph expressions limited to numbers, `x`, arithmetic,
  parentheses and a short list of functions. Edges to missing nodes are dropped.
- The diagram is stored on the message (`messages.diagram`, JSONB), so asking again or reopening
  the chat costs nothing. Usage is recorded as operation `diagram` and counts toward the chat quota,
  also when the model's JSON turns out unusable.
- The model only says *what* is connected; the browser decides *where*. A small layered layout
  (`frontend/js/utils/diagram-layout.js`) places nodes; boxes are HTML (so formulas use the
  KaTeX already vendored for chat), arrows are SVG. Graph nodes are evaluated by a small
  recursive-descent parser (`frontend/js/utils/plot-expression.js`), never `eval`.
- All model text is inserted with `textContent` or the existing math helpers. Positions are set
  through the CSSOM, which the CSP allows.

## Alternatives considered

- **Tool calling inside the streamed answer** — the model could decide to draw by itself, but it
  makes every answer slower and more expensive, and complicates the token stream. Can be added
  later on top of the same schema and renderer.
- **Mermaid** — quick to start, but a large runtime dependency that writes HTML strings and inline
  styles (conflicts with ADR 0008 and the CSP), and cannot put formulas or plots inside boxes.
- **Model writes SVG** — most flexible, but layouts overlap and the output cannot be trusted.

## Consequences

- One more AI operation per diagram (roughly 500–1500 output tokens with reasoning).
- About 600 lines of frontend code to maintain (layout, parser, renderer) instead of a library.
- The schema is the contract: new node kinds (images, tables, timelines) need a schema change on
  both sides.
- Possible next steps: click a node to expand it, step-by-step reveal, saving a diagram to notes.
