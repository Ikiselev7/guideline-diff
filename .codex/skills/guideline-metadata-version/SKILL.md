---
name: "Extract guideline version/date from first page (text + image)"
description: "Use when you need to determine which PDF is newer/older (version ordering) by extracting guideline name and version/date using GPT with page text and image."
---

# Extract guideline version/date from first page (text + image)

## Goal

Determine which guideline PDF is **newer** vs **older** by extracting:
- guideline name / cancer type
- guideline ID (if present)
- version string (e.g., “Version 2.2023”)
- publication / update date (month/year, if present)

Because PDFs can be messy, do:
1) cheap heuristics first
2) GPT (multimodal) only if needed

## When to use

- Before aligning pages and generating diffs.
- When filenames are unreliable.
- When the first page is mostly a cover with structured metadata.

## Inputs

- `page1_text`: extracted text from page 1
- `page1_image`: rendered PNG/JPG of page 1

## Outputs (JSON)

```json
{
  "guideline_title": "Non-Small Cell Lung Cancer",
  "guideline_id": "NSCLC",
  "version_raw": "Version 2.2023",
  "version_date": "2023-04-01",
  "confidence": 0.86,
  "evidence": {
    "text_spans": ["Version 2.2023", "04/2023"],
    "notes": "Version found in header block"
  }
}
```

`version_date` should be normalized to `YYYY-MM-01` when only month/year is available.

## Procedure

### Step 1 — Heuristic parse (no GPT)

Try regex patterns on `page1_text`:
- `Version\s+\d+(?:\.\d+)?\s*\.?\s*(\d{4})`
- `(\d{1,2})/(\d{4})` or `(January|Feb|…|Dec)\s+(\d{4})`
- NCCN often includes “Version X.YYYY” and month/year blocks.

If you can extract a plausible date with confidence ≥ 0.8, stop.

### Step 2 — Multimodal GPT fallback

Send BOTH:
- page text
- page image

Use a **strict JSON schema** and instruct:
- do not hallucinate if not visible
- include an evidence block listing exact strings seen

Prompt skeleton (conceptual):

- System: "You extract document metadata; only use visible evidence."
- User: Provide text and image; ask for JSON.

### Step 3 — Ordering

Compare `version_date`:
- newer = max date
- if tie/missing: compare `version_raw` numerically
- if still tie: keep original order and mark `order_confidence` low

## Repo pointers

- `src/pdf_layout_diff/metadata.py` — metadata extraction entry point
- `src/pdf_layout_diff/openai_client.py` — multimodal call helper
- `src/pdf_layout_diff/models.py` — `GuidelineMetadata`

## Tests

- Unit test: regex-based extraction succeeds on a synthetic cover text.
- Integration test (optional): runs GPT extraction only when heuristics fail, using cached fixture responses.
