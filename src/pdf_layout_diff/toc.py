from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from .models import TocEntry


def extract_outline_toc(pdf_path: Path) -> list[TocEntry]:
    """Extract a TOC from the PDF outline/bookmarks using pypdf.

    Returns a flat list of :class:`TocEntry` where `level` is inferred from the
    outline nesting.

    Notes:
    - NCCN-style guidelines typically include useful bookmarks such as:
      "Updates", "Table of Contents", and section/page anchors like "NSCL-19".
    """
    reader = PdfReader(str(pdf_path))
    outline = getattr(reader, "outline", [])
    entries: list[TocEntry] = []

    def walk(nodes: Iterable[Any], level: int) -> None:
        for node in nodes:
            if isinstance(node, list):
                walk(node, level + 1)
                continue

            title = _get_outline_title(node)
            try:
                page_index = reader.get_destination_page_number(node)
            except Exception:
                # Some outline items are non-destinations (rare). Skip them.
                continue

            entries.append(TocEntry(title=title, page_index=page_index, level=level))

    walk(outline, level=1)

    # Normalise: stable sort by page then by level
    entries = [e for e in entries if e.page_index is not None]
    entries.sort(key=lambda e: (e.page_index, e.level, e.title or ""))
    return entries


def _get_outline_title(node: Any) -> str:
    if isinstance(node, dict):
        return str(node.get("/Title", "")).strip()
    title = getattr(node, "title", None)
    if title:
        return str(title).strip()
    return str(node).strip()


def find_outline_entry(
    toc: list[TocEntry],
    *,
    contains: str,
) -> TocEntry | None:
    """Find the first TOC entry whose title contains a substring (case-insensitive)."""
    needle = contains.lower()
    for entry in toc:
        if needle in entry.title.lower():
            return entry
    return None


def toc_to_jsonable(toc: list[TocEntry]) -> list[dict[str, Any]]:
    return [asdict(e) for e in toc]
