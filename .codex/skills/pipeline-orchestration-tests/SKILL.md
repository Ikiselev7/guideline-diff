---
name: "Run the end-to-end diff pipeline reliably (tests + CLI)"
description: "Use when you need to wire all steps into a reproducible pipeline with CLI entry points and pytest-based regression tests using fixtures and cached GPT responses."
---

# End-to-end pipeline orchestration + tests

## Goal

Provide a reproducible, testable pipeline:

1. Extract TOC (both PDFs)
2. Extract guideline metadata (version ordering)
3. Align pages (old ↔ new)
4. Parse Updates section (new PDF)
5. Expand changed-page set:
   - pages linked by updates bullets
   - plus discovered diffs across all aligned pairs
6. For each changed page:
   - get aligned old page
   - fetch MS discussion context (if referenced)
   - multimodal GPT change extraction with citations
7. Summarize diffs

## When to use

- Implementing/maintaining `pipeline.py` and CLI.
- Adding regression tests for a new PDF fixture.

## Recommended artifacts

- `output/run_<timestamp>/`
  - `metadata.json`
  - `toc_old.json`, `toc_new.json`
  - `alignment.json`
  - `updates.json`
  - `changed_pages.json`
  - `changes.jsonl` (one JSON per page)
  - `report.md`, `summary.json`

## Testing strategy

### Unit tests
- TOC parsing
- label detection
- alignment monotonicity
- citation validator
- updates parsing schema validation

### Integration tests
- Run pipeline on a tiny PDF fixture (2–5 pages).
- Mock GPT responses OR use cached fixtures.

### Golden tests
- Store expected JSON for a fixture.
- Compare normalized outputs (ignore timestamps).

## Repo pointers

- `src/pdf_layout_diff/pipeline.py` — orchestrator
- `src/pdf_layout_diff/cli.py` — CLI entry points
- `tests/` — unit + integration tests

## Commands (typical)

- `poetry run pytest -q`
- `poetry run ruff check .`
- `poetry run mypy src`

## Acceptance criteria

- Pipeline runs end-to-end for a fixture without network (using cached GPT).
- Outputs are stable (golden tests pass).
