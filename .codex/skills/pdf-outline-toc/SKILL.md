---
name: "Extract PDF table of contents (outline) with pypdf"
description: "Use when you need to extract, normalize, and index the PDF outline/TOC to align sections between two guideline PDFs."
---

# Extract PDF table of contents (outline) with pypdf

## Goal

Create a **stable, hierarchical TOC structure** from a guideline PDF using `pypdf` outlines,
so we can compare **matching sections** across two versions.

This skill produces:
- `toc_tree`: nested nodes (title, level, page_index, children)
- `toc_flat`: flattened list with stable IDs
- `title_index`: map from normalized title → candidate nodes

## When to use

- Before any page alignment.
- When you want to compare “same sections” across versions.
- When you need to locate special sections like:
  - “Summary of Guideline Updates”
  - “Summary of Guidelines Updates”
  - “Updates”
  - “Discussion (MS-…)”

## Inputs

- PDF path: `old.pdf` or `new.pdf`

## Outputs (JSON)

```json
{
  "pdf_path": "…",
  "toc_tree": [
    {"id":"1", "title":"…", "level":1, "page_index": 4, "children":[…]}
  ],
  "toc_flat": [
    {"id":"1.2", "title":"…", "level":2, "page_index": 12, "path_titles":["…","…"]}
  ],
  "title_index": {
    "summary of guideline updates": ["3.1"],
    "discussion": ["7.0", "7.1"]
  }
}
```

## Procedure

1. Load PDF:
   - Use `pypdf.PdfReader(path)`.

2. Extract outline:
   - Prefer `reader.outline` / `reader.outlines` (depending on pypdf version).
   - Expect a **nested list** with mixed types.
   - Convert each destination into a page index using pypdf helpers:
     - `reader.get_destination_page_number(dest)` when possible.

3. Normalize titles:
   - Lowercase
   - Collapse whitespace
   - Remove leading/trailing punctuation
   - Normalize common variants:
     - “guidelines” vs “guideline”
     - “updates” vs “update”
   - Keep original title too (for UI later).

4. Handle edge cases:
   - Some outline items have no destination or invalid destination → keep node, set `page_index=null`.
   - Some nodes point to same page → OK.
   - Some PDFs have empty outlines → fallback: later build a pseudo-TOC by scanning headings.

5. Persist results:
   - Save JSON under `output/toc/<doc_id>.json` for reuse.

## Repo pointers (if present)

- `src/pdf_layout_diff/toc.py` — TOC extraction + normalization
- `src/pdf_layout_diff/models.py` — Pydantic models for TOC nodes

## Tests

- Add a unit test that runs TOC extraction on a fixture PDF and asserts:
  - at least one node exists
  - returned page indices are within page count bounds
  - normalization maps both “Summary of Guideline Updates” and “Summary of Guidelines Updates” to same key
