from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF


@dataclass
class Link:
    page_index: int  # Page containing the link (0-based)
    page_ref: str  # Target page ref or URL
    position: int  # Start index of link text within the page text
    name: str  # Visible link text


LinkMap = dict[str, list[Link]]


def _find_position(page_text: str, snippet: str) -> int:
    """Find the start index of snippet in the page text with lenient whitespace matching."""
    if not snippet:
        return -1

    direct = page_text.find(snippet)
    if direct != -1:
        return direct

    # Allow flexible whitespace differences
    pattern = r"\s+".join(re.escape(part) for part in snippet.split())
    match = re.search(pattern, page_text, flags=re.IGNORECASE)
    if match:
        return match.start()

    return -1


def _extract_visible_text(page: fitz.Page, rect: Any, *, pad: float = 1.0) -> str:
    """Best-effort visible text inside a link rectangle using word positions."""
    try:
        r = fitz.Rect(rect).inflate(pad)
    except Exception:
        return ""

    words = page.get_text("words", clip=r) or []
    if not words:
        return ""
    # words: [x0, y0, x1, y1, "text", block_no, line_no, word_no]
    words = sorted(words, key=lambda w: (round(w[1], 3), w[0]))
    text = " ".join(w[4] for w in words if len(w) >= 5)
    return re.sub(r"\s+", " ", text).strip()


def extract_links(pdf_path: Path) -> LinkMap:
    """Extract internal and external links for each page in a PDF."""
    link_map: LinkMap = {}

    with fitz.open(str(pdf_path)) as doc:
        for page_index in range(len(doc)):
            page = doc.load_page(page_index)
            page_text = page.get_text() or ""
            page_links: list[Link] = []

            for raw_link in page.get_links() or []:
                # Internal links carry a 0-based destination page in "page"; external links carry "uri".
                target_page = raw_link.get("page")
                target_uri = raw_link.get("uri")
                target = (
                    str(int(target_page))
                    if target_page is not None
                    else (str(target_uri) if target_uri is not None else None)
                )
                if target is None:
                    continue

                rect = raw_link.get("from")
                visible = _extract_visible_text(page, rect) if rect else ""
                position = _find_position(page_text, visible)

                page_links.append(
                    Link(
                        page_index=page_index,
                        page_ref=target,
                        position=position,
                        name=visible or target,
                    )
                )

            if page_links:
                link_map[str(page_index)] = page_links

    return link_map
