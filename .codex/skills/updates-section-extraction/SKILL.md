---
name: "Extract \u201cSummary of Guideline(s) Updates\u201d into structured change list (GPT multimodal)"
description: "Use when you need to parse the guideline's official updates section (often includes links to changed pages) using GPT with page text + page image."
---

# Extract “Summary of Guideline(s) Updates” (GPT multimodal)

## Goal

From the **newest** guideline PDF:
1) find the Updates section pages
2) parse each update bullet into a **structured** list:
   - what changed
   - where (target page refs / internal links)
   - clinical metadata (therapy type, line, drugs) if present
   - any explicit cross-links to other sections

This list becomes a **candidate changed-page set** (but we still detect extra diffs elsewhere).

## When to use

- After determining which PDF is newer.
- After TOC extraction (to find section quickly).
- Before page-by-page GPT diffing (to limit scope).

## Inputs

- `new_pdf`
- TOC results (preferred)
- fallback: scan early pages for heading strings

## Output (JSON)

```json
{
  "updates_section": {
    "start_page": 3,
    "end_page": 6,
    "title": "Summary of Guideline Updates"
  },
  "updates": [
    {
      "update_id": "U001",
      "text": "…",
      "targets": [{"page_label":"NSCL-19","page_index": 40}],
      "ms_refs": ["MS-10"],
      "confidence": 0.78
    }
  ],
  "unresolved_targets": ["NSCL-??"]
}
```

## Procedure

### Step 1 — Locate section

Prefer TOC:
- look for normalized title keys:
  - "summary of guideline updates"
  - "summary of guidelines updates"
  - "updates"

If TOC missing:
- scan pages 0–10 text for heading.

### Step 2 — Extract pages (text + image)

For each page in the section:
- get `clean_text`
- render image

### Step 3 — Multimodal GPT parse

Send (page_text + page_image) to GPT with a strict JSON output:
- Extract bullets
- Extract link targets:
  - if the PDF uses internal link annotations, also parse annotations and provide to GPT
- Extract page labels like “NSCL-19” (common NCCN convention)
- Extract “MS-…” discussion references

Important prompt constraints:
- Do not invent targets.
- Include `evidence` (exact substrings) for each extracted field.

### Step 4 — Resolve targets

Resolve:
- "NSCL-19" → page_index using a page-label index built from headers/footers.
- internal link destinations (annotation → page index)

Anything unresolved stays in `unresolved_targets` for manual review.

## Repo pointers

- `src/pdf_layout_diff/updates.py` — updates extraction + target resolution
- `src/pdf_layout_diff/pdf_io.py` — render/text
- `src/pdf_layout_diff/openai_client.py` — GPT call wrapper

## Tests

- Unit: normalize title variants (“Guideline(s) Updates”).
- Integration: parse a small synthetic updates page into JSON.
