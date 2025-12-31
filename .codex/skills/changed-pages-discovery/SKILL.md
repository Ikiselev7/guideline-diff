---
name: "Discover changed pages beyond the official updates section"
description: "Use when you must catch changes not mentioned in the guideline's updates section by scanning aligned page pairs and ranking likely diffs before running GPT extraction."
---

# Discover changed pages beyond the official Updates section

## Goal

The “Summary of Guideline Updates” may be incomplete. This skill finds additional changes by:
1) aligning pages
2) computing a cheap diff score for every aligned pair
3) selecting a top-K or threshold-based set of candidate changed pages

## When to use

- Always, after page alignment.
- Especially when you suspect unreported changes.

## Inputs

- aligned page pairs: `[(old_page_idx, new_page_idx)]`
- extracted `clean_text` for each page

## Output (JSON)

```json
{
  "candidates": [
    {"old_page": 40, "new_page": 42, "similarity": 73.2, "reason": "low text similarity"},
    {"old_page": 55, "new_page": 57, "similarity": 81.0, "reason": "footnote block changed"}
  ],
  "skipped": [
    {"old_page": 10, "new_page": 12, "similarity": 98.9}
  ],
  "threshold": 92.0
}
```

## Procedure

1. Compute similarity per pair:
   - `rapidfuzz.fuzz.token_set_ratio` is good for re-ordered lists
   - also compute `rapidfuzz.fuzz.ratio` for strict similarity
2. Derive heuristic signals:
   - large change in line count
   - presence/absence of key tokens (drug names, biomarker symbols)
3. Rank and select:
   - either `similarity < threshold` or top-K lowest similarities
4. Ensure coverage:
   - include all pages explicitly referenced by Updates section targets
   - plus discovered candidates

## Repo pointers

- `src/pdf_layout_diff/diffing.py` — candidate detection
- `src/pdf_layout_diff/pipeline.py` — merges candidates + update targets

## Tests

- Unit: a modified page is selected, a near-identical page is skipped.
