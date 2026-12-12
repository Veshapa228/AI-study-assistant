# RAG evaluation harness (stub)

This folder is the home for offline retrieval and answer-quality checks
(FR-CHAT / NFR quality). It is intentionally a **stub** until live-provider
credits are budgeted: CI must never call Cohere/OpenAI/Tavily.

## Planned metrics

| Metric | What it measures | How |
|---|---|---|
| Retrieval@k | Do the right chunks appear in the top-k? | Fixture Q/A pairs + `similarity_search` with fake or recorded embeddings |
| Citation faithfulness | Does every `[n]` map to a retrieved source? | Parse assistant citations against returned `sources` |
| Language (FR-CHAT-5) | Answers follow the user's UI language | Sample EN/KA prompts with a live model (manual / `pytest -m live`) |

## Layout (to implement)

```
evals/
  datasets/
    en_biology.jsonl      # {question, relevant_chunk_ids, language}
    ka_history.jsonl
  run_retrieval.py        # offline retrieval@k against a seeded DB dump
  run_faithfulness.py     # citation checks on recorded chat transcripts
  README.md               # this file
```

## Rules

- Default `pytest` / CI path stays on fake providers (`-m "not live"`).
- Live evals require explicit `EVAL_LIVE=1` (or `pytest -m live`) and never run in GitHub Actions.
- Do not commit API keys or production document text into datasets.

See `docs/BACKLOG.md` item “RAG eval suite”.
