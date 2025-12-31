# AGENTS.md — Coding Agent Guide

This file is written for an automated coding agent (e.g., Codex) and for humans.
It defines the target workflow, repository conventions, and concrete implementation tasks.

---

## 1. Project context

We want to compare two versions of a clinical guideline PDF (e.g., NCCN) and answer:

- **What changed?**
- **Where (which section / which page)?**
- **How should a clinician interpret the change?**

Constraints / observations about the documents:

- The PDFs have a usable **Table of Contents** via the PDF outline/bookmarks.
- There is an **Updates** section ("Updates" / "Summary of Guidelines Updates") that lists many changes.
- Some changes are **not** listed in Updates.
- Page content is highly structured (nested lists, algorithms, tables, diagrams).
- Pages include repeated boilerplate (page numbers, headers/footers).
- Updated algorithm pages can reference the Discussion ("MS-…") section; that context is useful.

### 1.1 Target pipeline (current design)

The desired process is:

1. **Extract TOC** from both documents (pypdf outline).
2. **Extract guideline version** from both documents to determine which is newer.
   - Use GPT (vision + text) on page 1.
3. **Align pages** across the two documents using:
   - rapidfuzz similarity
   - a cdist-built distance matrix
   - a monotonic alignment algorithm (dynamic programming) so ordering is preserved.
4. **Extract Updates section** from the newer document.
   - Locate Updates pages via TOC.
   - Use GPT (vision + text) to return structured JSON:
     - update items
     - updated page references (e.g., "NSCL-19", "NSCL-I 1 of 2")
5. **Resolve updated page references → page indices** in the newer PDF.
6. For each updated page in the newer PDF:
   - Find the aligned page in the older PDF.
   - Compute similarity; if different, mark as "changed page pair".
7. **Gather Discussion context**:
   - On the newer page, detect referenced "MS-…" pages.
   - Pull those discussion pages (text + optionally images) as additional context.
8. **Extract page-level changes** using GPT:
   - Input: old page text + image, new page text + image, plus discussion context (text; optionally images).
   - Output: structured JSON with:
     - exact citations (short quotes) from old/new pages
     - explanation / interpretation
     - therapy type classification
     - therapy line classification
     - drug(s) involved
     - affected assets (tables/figures/flowcharts)
9. **Summarise** extracted change items into a clinician-friendly diff summary.

Important performance rule:

- GPT calls must be **conditional**: only run layout/structure extraction and page comparison for pages that are flagged as changed.

---

## 2. Repository conventions

### 2.1 Python

- Target Python: **3.12** (tested/primary), but **>=3.11** should also work
- Source layout: `src/pdf_layout_diff/`
- CLI entrypoint: `python -m pdf_layout_diff.cli ...`

### 2.2 Dev tooling

- Linting: `ruff`
- Tests: `pytest`
- Types: `mypy` (non-strict)

### 2.3 Commands

Poetry:

```bash
# Install
poetry env use python3.12
poetry install --with dev

# Test
poetry run pytest

# Lint / format
poetry run ruff check src tests
poetry run black src tests

# Types
poetry run mypy src
```

pip/venv:

```bash
# Install
pip install -r requirements-dev.txt
pip install -e .

# Test
pytest

# Lint / format
ruff check src tests

# Types
mypy src
```
## 3. Module overview

- `config.py` — environment-driven Settings (models, thresholds, prompts)
- `pdf_io.py` — text extraction per page + rendering page images
- `toc.py` — TOC extraction from PDF outline/bookmarks
- `metadata.py` — GPT extraction of guideline version and metadata from page 1
- `alignment.py` — page alignment (rapidfuzz + cdist + monotonic DP)
- `updates.py` — locate + GPT-extract Updates section, resolve updated page references
- `change_extraction.py` — GPT-powered page-pair change extraction (citations + classification)
- `summarization.py` — aggregate summarisation of change items
- `pipeline.py` — orchestration / output artifacts
- `cli.py` — CLI

---
## 4. Local Codex home

For consistent runs, set:

- `CODEX_HOME=$(pwd)/.codex`

This repository includes a skills pack under `.codex/skills/`.
Codex should discover these at startup.

## 5. How to use

If you are unsure how to proceed, list available skills and choose the most relevant one.
Prefer skills that produce **structured JSON** outputs and include **test commands**.