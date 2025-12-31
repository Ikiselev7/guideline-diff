---
name: "Extract exact changes from aligned page pairs (multimodal GPT) with citations"
description: "Use when you have an aligned (old_page, new_page) pair and need a structured, citation-backed description of the change, including therapy metadata and assets."
---

# Extract exact changes from aligned page pairs (multimodal GPT) with citations

## Goal

Given an aligned page pair:
- old guideline page (text + image)
- new guideline page (text + image)

Extract:
- **what changed** (precise)
- **citations**: exact quoted text spans from *both* pages (old/new)
- **clinical classification**:
  - therapy type (systemic, radiotherapy, surgery, supportive, diagnostics, etc.)
  - therapy line (adjuvant, neoadjuvant, 1L, 2L+, maintenance, etc.)
  - drugs/biomarkers involved
- **assets** detected: tables, algorithms, diagrams, footnotes

## When to use

- After page alignment + changed-page selection.
- Only for pages likely to differ (cheap diff score first).

## Inputs

- `old_page`: {page_index, page_label?, clean_text, image}
- `new_page`: {page_index, page_label?, clean_text, image}
- optional: `discussion_context` bundle (MS pages)

## Output (JSON)

```json
{
  "change_id": "C0001",
  "old_page_index": 40,
  "new_page_index": 42,
  "old_page_label": "NSCL-19",
  "new_page_label": "NSCL-19",
  "changes": [
    {
      "type": "recommendation_change",
      "summary": "…",
      "citations": {
        "old": [{"quote":"…", "page_index":40}],
        "new": [{"quote":"…", "page_index":42}]
      },
      "therapy_type": "systemic",
      "therapy_line": "1L",
      "drugs": ["osimertinib"],
      "biomarkers": ["EGFR"],
      "assets": ["algorithm", "footnote"],
      "explanation": "…",
      "confidence": 0.72
    }
  ],
  "notes": ["Any ambiguity, OCR artifacts, etc."]
}
```

## Procedure

### Step 0 — Gate with a cheap diff score

Before GPT:
- compute `rapidfuzz.ratio(old.clean_text, new.clean_text)`
- if score > 95: skip GPT; mark as unchanged

### Step 1 — Assemble GPT payload

Provide:
- old text + new text
- old image + new image
- page labels / numbers
- optional MS discussion context (text + images), but keep small

### Step 2 — GPT prompt requirements

- Produce **strict JSON** only.
- Every non-trivial claim must have:
  - at least 1 quote from old and/or new page
- Quotes must be exact substrings visible in the page text or image.
- If a detail is inferred, label it as inference and cite the supporting text.

### Step 3 — Post-validate citations

After GPT returns JSON:
- verify each quote exists in extracted page text
  - if not found, attempt a fallback “quote normalization” (strip whitespace)
  - if still not found, mark citation invalid and optionally re-ask GPT

### Step 4 — Normalize entities

Normalize drugs/biomarkers:
- lowercase canonicalization
- strip punctuation
- keep original surface form in `evidence`

## Repo pointers

- `src/pdf_layout_diff/change_extraction.py` — GPT call + post-validation
- `src/pdf_layout_diff/models.py` — Pydantic models for `ExtractedChange`

## Tests

- Unit: citation validator rejects quotes not present in page text.
- Unit: gating skips GPT when similarity is high.
