---
name: "Align pages across two PDFs using rapidfuzz similarity + monotonic DP"
description: "Use when you need a robust old\u2192new page mapping even when pages are inserted/removed; produces aligned page pairs for downstream GPT diffing."
---

# Align pages across two PDFs (rapidfuzz + DP)

## Goal

Compute a monotonic mapping between pages in **old** and **new** PDFs:
- handle inserted/removed pages
- tolerate minor layout drift
- output confidence per mapping

This mapping is used to:
- fetch “old version counterpart” for a changed new page
- compare same sections via TOC alignment

## When to use

- After extracting `clean_text` per page for both PDFs.
- Before running any expensive GPT calls.

## Inputs

- `old_pages`: list of `{page_index, clean_text}`
- `new_pages`: list of `{page_index, clean_text}`

## Output (JSON)

```json
{
  "pairs": [
    {"old_page": 10, "new_page": 12, "score": 92.3},
    {"old_page": 11, "new_page": 13, "score": 88.1}
  ],
  "unmatched_old": [0, 1],
  "unmatched_new": [2],
  "method": "rapidfuzz_token_set_ratio + DP",
  "threshold": 75
}
```

## Procedure

1. Build similarity matrix:
   - Use `rapidfuzz.fuzz.token_set_ratio(clean_text_old, clean_text_new)`.
   - Optionally downsample text (first N chars, strip refs) for speed.

2. Convert similarity to cost:
   - cost = 100 - score
   - Use `scipy.spatial.distance.cdist` only if you vectorize; otherwise compute pairwise.

3. Enforce monotonic alignment:
   - Use dynamic programming (sequence alignment / shortest path) that only allows increasing page indices.
   - Penalize large jumps.
   - Allow gaps (insertions/deletions).

4. Post-filter:
   - Drop pairs below threshold (e.g., 70–75).
   - Mark low-confidence pairs.

5. Persist alignment artifacts:
   - Save the score matrix if debugging (optional).
   - Always save final mapping.

## Optimization tips

- Precompute page fingerprints: normalize whitespace, drop stop-words, hash.
- Only compare pages in a local window if PDFs are mostly aligned (banded DP).
- Cache page `clean_text`.

## Repo pointers

- `src/pdf_layout_diff/alignment.py` — alignment algorithm
- `src/pdf_layout_diff/pipeline.py` — orchestrates this before GPT calls

## Tests

- Unit: alignment handles insertion of 1 page in the middle.
- Unit: mapping is monotonic (strictly increasing old and new indices).
