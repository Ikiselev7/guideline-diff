from __future__ import annotations

from pdf_layout_diff.diffing import diffs_from_alignment
from pdf_layout_diff.models import PageAlignment, PageContent


def _page(doc: str, idx: int, text: str) -> PageContent:
    return PageContent(doc_id=doc, page_index=idx, text=text, text_hash=str(idx))


def test_diffs_from_alignment_threshold() -> None:
    old_pages = [_page("old", 0, "A"), _page("old", 1, "B")]
    new_pages = [_page("new", 0, "A"), _page("new", 1, "B changed")]

    alignment = [
        PageAlignment(old_page_index=0, new_page_index=0, similarity=1.0, kind="match"),
        PageAlignment(old_page_index=1, new_page_index=1, similarity=0.5, kind="match"),
    ]

    diffs = diffs_from_alignment(alignment, old_pages, new_pages, diff_threshold=0.98)
    assert len(diffs) == 2
    assert diffs[0].has_diff is False
    assert diffs[1].has_diff is True


def test_diffs_from_alignment_insert_delete() -> None:
    old_pages = [_page("old", 0, "A")]
    new_pages = [_page("new", 0, "A"), _page("new", 1, "NEW")]

    alignment = [
        PageAlignment(old_page_index=0, new_page_index=0, similarity=1.0, kind="match"),
        PageAlignment(
            old_page_index=None, new_page_index=1, similarity=0.0, kind="insert"
        ),
    ]

    diffs = diffs_from_alignment(alignment, old_pages, new_pages, diff_threshold=0.98)
    assert diffs[0].has_diff is False
    assert diffs[1].has_diff is True
