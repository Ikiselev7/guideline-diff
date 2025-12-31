from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .models import PageAlignment, PageContent, PageDiff


def diffs_from_alignment(
    alignment: list[PageAlignment],
    old_pages: list[PageContent],
    new_pages: list[PageContent],
    *,
    diff_threshold: float = 0.98,
) -> list[PageDiff]:
    """Convert alignment operations into page diffs.

    A page pair is considered changed if:
    - kind != "match" (insert/delete), or
    - similarity < diff_threshold
    """
    diffs: list[PageDiff] = []
    for a in alignment:
        old = old_pages[a.old_page_index] if a.old_page_index is not None else None
        new = new_pages[a.new_page_index] if a.new_page_index is not None else None
        has_diff = a.kind != "match" or a.similarity < diff_threshold
        diffs.append(PageDiff(alignment=a, old=old, new=new, has_diff=has_diff))
    return diffs


def diffs_to_jsonable(diffs: list[PageDiff]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for d in diffs:
        out.append(
            {
                "alignment": asdict(d.alignment),
                "has_diff": d.has_diff,
                "old_has_page": d.old is not None,
                "new_has_page": d.new is not None,
            }
        )
    return out
