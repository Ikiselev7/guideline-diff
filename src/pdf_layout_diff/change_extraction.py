from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import ChangeCitation, ChangeItem, PageChangeReport, PageContent
from .openai_client import OpenAIClient
from .pdf_io import render_page_image
from .text_utils import extract_primary_page_ref


def first_citation(cits: list[ChangeCitation] | None) -> ChangeCitation | None:
    if not cits:
        return None
    return cits[0]

def parse_citation(raw: list[dict] | None) -> list[ChangeCitation] | None:
    if raw is None:
        return None

    # Allow either dict or list-of-dicts
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return None

    out = []
    for c in raw:
        if not isinstance(c, dict):
            continue

        page_index_raw = c.get("page_index")
        page_index = None
        page_ref = None

        # Accept numeric page_index; otherwise treat as a page ref like "MS-34"
        if isinstance(page_index_raw, int):
            page_index = page_index_raw
        elif isinstance(page_index_raw, str):
            s = page_index_raw.strip()
            if s.isdigit():
                page_index = int(s)
            else:
                page_ref = s  # e.g. "MS-34"

        # Also accept explicit "page_ref" field if present
        if isinstance(c.get("page_ref"), str) and c["page_ref"].strip():
            page_ref = c["page_ref"].strip()

        out.append(
            ChangeCitation(
                quote=(c.get("quote") or "").strip(),
                page_index=page_index,  # int | None
                page_ref=page_ref,      # str | None
                # bbox=c.get("bbox") if "bbox" in c else None,     # keep as-is if you have it
                # note=c.get("note") if "note" in c else None,     # optional
            )
        )

    return out


def _validate_quote_in_text(quote: str | None, text: str | None) -> bool:
    if not quote or not text:
        return False
    # Normalise whitespace for a forgiving match
    q = " ".join(quote.split())
    t = " ".join(text.split())
    return q in t


def extract_page_changes(
    *,
    old_pdf: Path,
    new_pdf: Path,
    old_page: PageContent | None,
    new_page: PageContent | None,
    similarity: float,
    discussion_context: list[dict[str, Any]],
    output_dir: Path,
    client: OpenAIClient,
    render_dpi: int = 175,
    user_prompt: str | None = None,
) -> PageChangeReport:
    """Call GPT on a changed page pair and parse structured changes.

    Inputs:
    - old_page/new_page: PageContent for each side
    - discussion_context: list of dicts with keys {page_ref, page_index, text}

    Output:
    - PageChangeReport with `changes` and optional `old_structure`/`new_structure`.
    """
    img_dir = output_dir / "images" / "changes"
    img_dir.mkdir(parents=True, exist_ok=True)

    old_text = old_page.text if old_page else ""
    new_text = new_page.text if new_page else ""

    old_img_bytes: bytes | None = None
    new_img_bytes: bytes | None = None

    if old_page is not None:
        old_img_path = render_page_image(
            old_pdf, old_page.page_index, img_dir, dpi=render_dpi
        )
        old_page.image_path = old_img_path
        old_img_bytes = old_img_path.read_bytes()

    if new_page is not None:
        new_img_path = render_page_image(
            new_pdf, new_page.page_index, img_dir, dpi=render_dpi
        )
        new_page.image_path = new_img_path
        new_img_bytes = new_img_path.read_bytes()

    raw = client.extract_page_changes(
        old_page_text=old_text,
        old_image_bytes=old_img_bytes,
        new_page_text=new_text,
        new_image_bytes=new_img_bytes,
        discussion_context=discussion_context,
        user_prompt=user_prompt,
    )

    # Persist raw for debugging
    out_changes_dir = output_dir / "changes"
    out_changes_dir.mkdir(parents=True, exist_ok=True)
    tag_old = f"old_{old_page.page_index+1}" if old_page else "old_none"
    tag_new = f"new_{new_page.page_index+1}" if new_page else "new_none"
    raw_path = out_changes_dir / f"changes_{tag_new}_vs_{tag_old}.json"
    raw_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    old_ref = extract_primary_page_ref(old_text) if old_text else None
    new_ref = extract_primary_page_ref(new_text) if new_text else None

    changes: list[ChangeItem] = []
    for item in raw.get("changes", []) or []:
        summary = str(item.get("summary") or item.get("change_summary") or "").strip()
        interp = (
            str(item.get("interpretation") or item.get("explanation") or "").strip()
            or None
        )
        therapy_type = item.get("therapy_type") or None
        therapy_line = item.get("therapy_line") or None
        drugs = [str(d) for d in (item.get("drugs") or [])]
        assets = [str(a) for a in (item.get("assets") or [])]
        drefs = [str(r) for r in (item.get("discussion_refs") or [])]
        conf = item.get("confidence")

        old_cits = parse_citation(item.get("old_citation"))
        new_cits = parse_citation(item.get("new_citation"))
        
        old_cit = first_citation(old_cits)
        new_cit = first_citation(new_cits)
        
        validations: dict[str, Any] = {}
        if old_cit:
            validations["old_quote_in_old_text"] = _validate_quote_in_text(
                old_cit.quote, old_text
            )
        if new_cit:
            validations["new_quote_in_new_text"] = _validate_quote_in_text(
                new_cit.quote, new_text
            )

        changes.append(
            ChangeItem(
                summary=summary or "(no summary)",
                old_citation=old_cit,
                new_citation=new_cit,
                interpretation=interp,
                therapy_type=str(therapy_type) if therapy_type else None,
                therapy_line=str(therapy_line) if therapy_line else None,
                drugs=drugs,
                assets=assets,
                discussion_refs=drefs,
                confidence=float(conf) if isinstance(conf, (int, float)) else None,
                validations=validations,
                raw=dict(item),
            )
        )

    report = PageChangeReport(
        old_page_index=old_page.page_index if old_page else None,
        new_page_index=new_page.page_index if new_page else None,
        old_page_ref=old_ref,
        new_page_ref=new_ref,
        similarity=float(similarity),
        old_structure=(raw.get("old") or {}).get("structure"),
        new_structure=(raw.get("new") or {}).get("structure"),
        changes=changes,
        discussion_context_refs=[
            page_ref
            for c in discussion_context
            for page_ref in [c.get("page_ref")]
            if isinstance(page_ref, str) and page_ref
        ],
        raw=raw,
    )

    return report


def change_report_to_jsonable(rep: PageChangeReport) -> dict[str, Any]:
    return asdict(rep)
