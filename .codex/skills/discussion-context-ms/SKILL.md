---
name: "Retrieve Discussion context pages referenced by MS-\u2026 links"
description: "Use when a changed page references discussion pages like MS-10; fetch and attach that context to improve interpretation/summarization of changes."
---

# Retrieve Discussion context (MS-…) pages

## Goal

Changed algorithm pages often reference **Discussion** pages labeled like `MS-10`.
This skill builds a lightweight context bundle for each change:
- the referenced MS page(s)
- optionally ±1 adjacent page around each MS page
- relevant TOC section titles

This context is fed into GPT change interpretation so summaries are clinically meaningful.

## When to use

- After identifying changed pages.
- Before asking GPT to explain changes (so it can cite relevant discussion rationale).

## Inputs

- `new_pdf` (preferred for context, since it reflects latest discussion)
- list of `ms_refs` extracted from:
  - Updates section
  - changed page text (regex)
  - link annotations (if present)

## Outputs (JSON)

```json
{
  "ms_ref": "MS-10",
  "page_index": 123,
  "context_pages": [122, 123, 124],
  "snippets": [
    {"page_index": 123, "clean_text": "…", "image_path": "…"}
  ]
}
```

## Procedure

1. Build a page-label index:
   - For each page, detect labels like `MS-10`, `NSCL-19`
   - Use header/footer text (do not strip labels)

2. Resolve `MS-10` → page_index:
   - Use exact match; fallback to fuzzy match.

3. Extract context:
   - Page text + image for the MS page
   - Add adjacent pages if they share same header/section

4. Provide a “context budget”:
   - cap at e.g., 3 pages total per MS ref to control tokens

## Repo pointers

- `src/pdf_layout_diff/pdf_io.py` — page label detection
- `src/pdf_layout_diff/pipeline.py` — assemble context for GPT extraction

## Tests

- Unit: regex detects MS labels in header text.
- Unit: context budget is enforced.
