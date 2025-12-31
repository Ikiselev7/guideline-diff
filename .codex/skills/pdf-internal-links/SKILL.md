---
name: "Extract internal PDF links and resolve to target pages"
description: "Use when you need to interpret update bullets that link to changed pages or to MS discussion pages by extracting PDF link annotations and mapping them to page indices."
---

# Extract internal PDF links (annotations) and resolve targets

## Goal

Many guideline PDFs embed internal links (e.g., from updates bullets to “NSCL-19” pages).
This skill extracts link annotations and resolves them to target page indices.

## When to use

- When parsing Updates section bullets that include clickable page links.
- When building context graphs (page → referenced MS pages).
- When validating that a cited change is actually on the linked page.

## Inputs

- `pdf_path`

## Outputs (JSON)

```json
{
  "page_links": {
    "3": [
      {"rect":[…], "dest_page_index": 40, "dest_type":"GoTo", "raw":"…"}
    ]
  }
}
```

## Procedure

1. Load with `pypdf.PdfReader`.
2. For each page, inspect `/Annots`.
3. For each annotation:
   - keep only subtype `/Link`
   - resolve action:
     - `/A` with `/S /GoTo`
     - or direct `/Dest`
4. Convert destination into page index:
   - pypdf destination objects can be tricky; handle:
     - explicit page object
     - named destination table
5. Save per-page link list.

## Practical notes

- Links sometimes point to a page *object* rather than an integer.
- Some PDFs store named destinations in `/Dests`.
- Keep unresolved entries with raw objects for debugging.

## Repo pointers

- `src/pdf_layout_diff/pdf_io.py` — good place for annotation parsing utilities
- `src/pdf_layout_diff/updates.py` — consumes links for updates parsing

## Tests

- Unit test with a tiny PDF fixture containing a single internal GoTo link (can be generated during test).
