from __future__ import annotations

from pathlib import Path

import pytest

from pdf_layout_diff.pdf_io import extract_text_per_page


@pytest.mark.skip(reason="Integration-style test; requires real PDF files.")
def test_extract_text_per_page_sample(tmp_path: Path):
    # This is a placeholder; users can drop real PDFs into tests/resources and
    # point to them here, or generate a synthetic PDF.
    sample_pdf = Path("data/sample_docs/sample.pdf")
    if not sample_pdf.exists():
        pytest.skip("Sample PDF not available")
    pages = extract_text_per_page(sample_pdf)
    assert pages
