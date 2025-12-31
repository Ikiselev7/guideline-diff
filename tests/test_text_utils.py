from __future__ import annotations

from pdf_layout_diff.text_utils import extract_primary_page_ref


def test_primary_prefers_numeric_over_part() -> None:
    text = "Lorem NSCL-31 ipsum\nsomething NSCL-K 4 OF 5"
    assert extract_primary_page_ref(text) == "NSCL-31"


def test_primary_prefers_later_numeric_when_multiple() -> None:
    text = "Header NSCL-20 body\nFooter NSCL-31"
    assert extract_primary_page_ref(text) == "NSCL-31"


def test_primary_returns_part_when_only_part_available() -> None:
    text = "Only NSCL-K 4 of 5 here"
    assert extract_primary_page_ref(text) == "NSCL-K 4 of 5"
