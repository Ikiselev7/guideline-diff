from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List

from pdf2image import convert_from_path
from PIL import Image
from pypdf import PdfReader

from .models import PageContent


def extract_text_per_page(
    pdf_path: Path, doc_id: str | None = None
) -> List[PageContent]:
    """Extract text for each page in a PDF.

    Returns a list of :class:`PageContent` objects with text and a stable hash.
    """
    if doc_id is None:
        doc_id = pdf_path.stem

    reader = PdfReader(str(pdf_path))
    pages: list[PageContent] = []
    for index, page in enumerate(reader.pages):
        raw_text = page.extract_text() or ""
        # Normalise text a bit
        text = raw_text.replace("\x00", "").strip()
        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        pages.append(
            PageContent(
                doc_id=doc_id,
                page_index=index,
                text=text,
                text_hash=text_hash,
            )
        )
    return pages


def render_page_image(
    pdf_path: Path, page_index: int, output_dir: Path, dpi: int = 150
) -> Path:
    """Render a single page of a PDF to a PNG image.

    The page_index is 0-based. The output file path is returned.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    page_number = page_index + 1
    images = convert_from_path(
        str(pdf_path),
        dpi=dpi,
        first_page=page_number,
        last_page=page_number,
    )
    if not images:
        raise RuntimeError(f"No image rendered for {pdf_path} page {page_number}")

    image: Image.Image = images[0]
    out_path = output_dir / f"{pdf_path.stem}_page_{page_number}.png"
    image.save(out_path)
    return out_path
