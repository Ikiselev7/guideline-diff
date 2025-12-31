---
name: "Summarize extracted changes into an executive report (with traceability)"
description: "Use when you have structured per-page changes and need a grouped, human-readable summary plus a machine-readable artifact for downstream UI or exports."
---

# Summarize extracted changes (executive report + JSON)

## Goal

Transform a set of structured `ExtractedChange` objects into:
- a concise markdown report (for humans)
- a normalized JSON summary (for UI)

Key requirements:
- group by therapy type / therapy line / drug
- preserve traceability to page indices + citations
- highlight:
  - changes from Updates section
  - additional discovered diffs (not mentioned in Updates)

## When to use

- After all page-level GPT extraction has completed.
- Before generating visualization UI (later).

## Inputs

- list of `changes` (structured JSON)
- metadata: old/new guideline version/date
- updates extraction result (optional)

## Outputs

1) `report.md`
2) `summary.json`

`summary.json` example:

```json
{
  "old_version": "2023-01-01",
  "new_version": "2023-04-01",
  "groups": [
    {
      "therapy_type": "systemic",
      "therapy_line": "1L",
      "drug": "osimertinib",
      "items": ["C0001", "C0007"]
    }
  ],
  "unmentioned_in_updates": ["C0007"]
}
```

## Procedure

1. Validate inputs:
   - ensure each change has citations and confidence
2. Group:
   - primary keys: therapy_type, therapy_line
   - secondary: drug/biomarker
3. Produce narrative:
   - per group: 3–5 bullets max
   - include page refs in parentheses (NSCL-19; old p40 → new p42)
4. Flag gaps:
   - changes that were not linked from Updates section
   - low-confidence changes (need manual review)

## Repo pointers

- `src/pdf_layout_diff/summarization.py`

## Tests

- Unit: grouping works and preserves traceability.
- Unit: flags `unmentioned_in_updates`.
