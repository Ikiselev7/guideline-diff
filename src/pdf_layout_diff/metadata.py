from __future__ import annotations

import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import DocumentMetadata
from .openai_client import OpenAIClient
from .pdf_io import render_page_image

_VERSION_RE = re.compile(r"(\d+)\.(\d{4})")


def parse_version_sort_key(version_label: str | None) -> tuple[int, int] | None:
    """Parse labels like 'Version 3.2020' -> (2020, 3).

    Returns None if the version cannot be parsed.
    """
    if not version_label:
        return None
    m = _VERSION_RE.search(version_label)
    if not m:
        return None
    seq = int(m.group(1))
    year = int(m.group(2))
    return (year, seq)


def extract_document_metadata(
    pdf_path: Path,
    first_page_text: str,
    *,
    output_dir: Path,
    client: OpenAIClient | None,
    render_dpi: int = 175,
    user_prompt: str | None = None,
) -> DocumentMetadata:
    """Extract document metadata, preferably via GPT (vision + text).

    If `client` is None, uses regex heuristics.
    """
    raw: dict[str, Any] = {}

    if client is not None:
        img_path = render_page_image(
            pdf_path, 0, output_dir / "images" / "meta", dpi=render_dpi
        )
        with img_path.open("rb") as f:
            img_bytes = f.read()
        raw = client.extract_document_metadata(
            page_text=first_page_text,
            image_bytes=img_bytes,
            user_prompt=user_prompt,
        )

    guideline_title = (raw.get("guideline_title") if raw else None) or None
    version_label = (raw.get("version_label") if raw else None) or None
    release_date = (raw.get("release_date") if raw else None) or None

    version_key = parse_version_sort_key(version_label)

    # Regex fallback if GPT was not used or didn't return a version.
    if version_key is None:
        version_key = parse_version_sort_key(first_page_text)
        if version_label is None:
            m = _VERSION_RE.search(first_page_text)
            if m:
                version_label = f"Version {m.group(0)}"

    return DocumentMetadata(
        guideline_title=str(guideline_title).strip() if guideline_title else None,
        version_label=str(version_label).strip() if version_label else None,
        release_date=str(release_date).strip() if release_date else None,
        version_sort_key=version_key,
        source_page_index=0,
        raw=raw,
    )


def metadata_to_jsonable(meta: DocumentMetadata | None) -> dict[str, Any] | None:
    return asdict(meta) if meta else None
