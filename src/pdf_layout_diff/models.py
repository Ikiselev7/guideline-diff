from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from .link_extractor import Link, LinkMap

# ------------------------------
# PDF primitives
# ------------------------------


@dataclass
class PageContent:
    doc_id: str
    page_index: int  # 0-based
    text: str
    text_hash: str
    image_path: Path | None = None

    # Optional helpers filled later in the pipeline
    normalized_text: str | None = None
    page_ref: str | None = None  # e.g., "NSCL-19", "MS-4", "NSCL-I"


@dataclass
class TocEntry:
    title: str
    page_index: int  # 0-based
    level: int


@dataclass
class DocumentMetadata:
    """Metadata extracted from a guideline PDF.

    This is typically extracted from the first page via GPT (vision + text),
    but may fall back to a regex-based parse.
    """

    guideline_title: str | None = None
    version_label: str | None = None  # e.g., "Version 3.2020"
    release_date: str | None = None  # free-form (kept as text)

    # Sort key used to determine older vs newer.
    # Expected form: (year, sequence)
    version_sort_key: tuple[int, int] | None = None

    source_page_index: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


# ------------------------------
# Alignment + diffs
# ------------------------------


AlignmentKind = Literal["match", "insert", "delete"]


@dataclass
class PageAlignment:
    old_page_index: int | None
    new_page_index: int | None
    similarity: float
    kind: AlignmentKind


@dataclass
class PageDiff:
    """A diff for an aligned page pair."""

    alignment: PageAlignment
    old: PageContent | None = None
    new: PageContent | None = None
    has_diff: bool = True


# ------------------------------
# GPT-extracted structure + changes
# ------------------------------


@dataclass
class Section:
    title: str
    level: int
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class PageStructure:
    doc_id: str
    page_index: int
    sections: list[Section] = field(default_factory=list)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)
    notes: str | None = None


@dataclass
class UpdateItem:
    description: str
    updated_page_ref: str | None = None
    updated_links: list["Link"] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class UpdatesExtraction:
    start_page_index: int
    end_page_index_exclusive: int
    items: list[UpdateItem] = field(default_factory=list)
    updated_page_refs: list[str] = field(default_factory=list)
    links: "LinkMap | None" = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChangeCitation:
    page_ref: str | None
    page_index: int | None
    quote: str | None


@dataclass
class ChangeItem:
    summary: str
    old_citation: ChangeCitation | None = None
    new_citation: ChangeCitation | None = None
    interpretation: str | None = None

    therapy_type: str | None = None
    therapy_line: str | None = None
    drugs: list[str] = field(default_factory=list)

    assets: list[str] = field(default_factory=list)
    discussion_refs: list[str] = field(default_factory=list)

    confidence: float | None = None
    validations: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class PageChangeReport:
    old_page_index: int | None
    new_page_index: int | None
    old_page_ref: str | None
    new_page_ref: str | None
    similarity: float

    old_structure: dict[str, Any] | None = None
    new_structure: dict[str, Any] | None = None

    changes: list[ChangeItem] = field(default_factory=list)
    discussion_context_refs: list[str] = field(default_factory=list)

    raw: dict[str, Any] = field(default_factory=dict)


# ------------------------------
# Final report
# ------------------------------


@dataclass
class DocumentDiffSummary:
    old_path: Path
    new_path: Path

    old_metadata: DocumentMetadata | None = None
    new_metadata: DocumentMetadata | None = None

    toc_old: list[TocEntry] = field(default_factory=list)
    toc_new: list[TocEntry] = field(default_factory=list)

    alignment: list[PageAlignment] = field(default_factory=list)
    page_diffs: list[PageDiff] = field(default_factory=list)

    updates: UpdatesExtraction | None = None
    change_reports: list[PageChangeReport] = field(default_factory=list)

    summary_text: str | None = None
