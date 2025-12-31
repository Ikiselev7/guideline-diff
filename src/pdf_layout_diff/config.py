from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass
class Settings:
    """Configuration for the guideline diff pipeline.

    Values are primarily read from environment variables so they are easy to
    override without changing code.

    Environment variables (most commonly used):

    - OPENAI_API_KEY
    - PDF_LAYOUT_DIFF_MODEL
    - PDF_LAYOUT_DIFF_THRESHOLD
    - PDF_LAYOUT_DIFF_ALIGNMENT_GAP
    - PDF_LAYOUT_DIFF_RENDER_DPI
    - PDF_LAYOUT_DIFF_PAGE_WORKERS
    - PDF_LAYOUT_DIFF_CHANGE_WORKERS

    Prompt overrides:

    - PDF_LAYOUT_DIFF_METADATA_PROMPT
    - PDF_LAYOUT_DIFF_UPDATES_PROMPT
    - PDF_LAYOUT_DIFF_CHANGE_PROMPT
    - PDF_LAYOUT_DIFF_SUMMARY_PROMPT

    Caching:
    - PDF_LAYOUT_DIFF_CACHE_DIR (empty string disables caching)
    """

    # OpenAI
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_cache_dir: Path | None = Path(".cache/openai")

    # Text similarity
    page_diff_threshold: float = 0.98

    # Alignment
    alignment_gap_penalty: float = 0.30

    # Rendering
    render_dpi: int = 175

    # Updates section
    max_updates_pages: int = 8

    # Discussion context
    max_discussion_pages_per_change: int = 3

    # Concurrency
    page_processing_workers: int = 4
    change_extraction_workers: int = 4

    # Prompt hooks
    metadata_prompt: str | None = None
    updates_prompt: str | None = None
    change_prompt: str | None = None
    summary_prompt: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(override=False)
        return cls(
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            openai_model=os.getenv("PDF_LAYOUT_DIFF_MODEL", "gpt-4.1-mini"),
            openai_cache_dir=_resolve_cache_dir(
                os.getenv("PDF_LAYOUT_DIFF_CACHE_DIR")
            ),
            page_diff_threshold=float(os.getenv("PDF_LAYOUT_DIFF_THRESHOLD", "0.98")),
            alignment_gap_penalty=float(
                os.getenv("PDF_LAYOUT_DIFF_ALIGNMENT_GAP", "0.30")
            ),
            render_dpi=int(os.getenv("PDF_LAYOUT_DIFF_RENDER_DPI", "175")),
            max_updates_pages=int(os.getenv("PDF_LAYOUT_DIFF_MAX_UPDATES_PAGES", "8")),
            max_discussion_pages_per_change=int(
                os.getenv("PDF_LAYOUT_DIFF_MAX_DISCUSSION_PAGES", "3")
            ),
            page_processing_workers=int(
                os.getenv("PDF_LAYOUT_DIFF_PAGE_WORKERS", "4")
            ),
            change_extraction_workers=int(
                os.getenv("PDF_LAYOUT_DIFF_CHANGE_WORKERS", "4")
            ),
            metadata_prompt=os.getenv("PDF_LAYOUT_DIFF_METADATA_PROMPT"),
            updates_prompt=os.getenv("PDF_LAYOUT_DIFF_UPDATES_PROMPT"),
            change_prompt=os.getenv("PDF_LAYOUT_DIFF_CHANGE_PROMPT"),
            summary_prompt=os.getenv("PDF_LAYOUT_DIFF_SUMMARY_PROMPT"),
        )


def ensure_output_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _resolve_cache_dir(value: str | None) -> Path | None:
    if value is None:
        return Path(".cache/openai")
    if value.strip() == "":
        return None
    return Path(value)
