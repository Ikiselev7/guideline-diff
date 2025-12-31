---
name: "Extract page text + render page image (for multimodal diff)"
description: "Use when you need reliable page-level inputs for comparison: cleaned text (header/footer stripped) and a rendered page image for GPT multimodal understanding."
---

# Extract page text + render page image (for multimodal diff)

## Goal

For a given PDF page, produce:
- `raw_text` (as extracted)
- `clean_text` (header/footer/page number stripped)
- `image_png` (rendered at a standard DPI)
- `layout_hints` (optional): detected blocks, list depth hints, table hints

This is the core input to:
- page alignment scoring
- updates section parsing (needs image + text)
- multimodal page diff extraction

## When to use

- Any time you need to send a page to GPT.
- Any time you need stable text for rapidfuzz alignment.

## Inputs

- `pdf_path`
- `page_index` (0-based)
- config: dpi, max_image_size, header/footer stripping rules

## Outputs

Files:
- `cache/pages/<doc_id>/<page_index>.json`
- `cache/pages/<doc_id>/<page_index>.png`

JSON example:

```json
{
  "page_index": 12,
  "raw_text": "…",
  "clean_text": "…",
  "detected_header": "…",
  "detected_footer": "…",
  "page_number": 13,
  "image_path": "cache/pages/…/12.png"
}
```

## Procedure

### Text extraction

Prefer a deterministic extractor:
- `pypdf` text extraction is fast but can be brittle.
- If text quality is poor, use `pdfplumber` (pdfminer) or `pymupdf` (fitz) as an optional backend.

### Header/footer stripping

Guidelines often have:
- running headers (guideline title, version)
- footers (copyright, “NCCN”, page number)

Practical approach:
1. Detect the first line and last 1–3 lines that repeat across adjacent pages.
2. Remove them when:
   - they are identical or highly similar across pages
   - they match patterns like `^\d+$` or `^Page\s+\d+`
3. Keep the stripped strings for audit.

### Page rendering

Render a single page to an image:
- target 150–200 DPI for balance
- cap dimensions (e.g., max 2000px wide) to control token + upload size
- store PNG (lossless) or high-quality JPEG (if huge)

### Safety checks

- Ensure page_index within bounds.
- Ensure image render succeeded; if not, proceed with text-only and mark `image_missing=true`.

## Repo pointers

- `src/pdf_layout_diff/pdf_io.py` — likely place for page text/image extraction
- `src/pdf_layout_diff/text_utils.py` — header/footer stripping helpers

## Tests

- Unit: stripping removes a synthetic footer and keeps body.
- Integration: rendering produces a non-empty image file for a 1-page fixture.
