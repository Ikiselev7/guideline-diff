from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

PAGE_REF_NUMERIC_RE = re.compile(r"\b[A-Z]{2,6}(?:-[A-Z])?-\d+\b")
PAGE_REF_ROMAN_RE = re.compile(r"\b[A-Z]{2,6}-[IVX]+\b")
PAGE_REF_PART_RE = re.compile(r"\b([A-Z]{2,6}-[IVX]+)\s+(\d+)\s*(?:OF|of)\s*(\d+)\b")
PAGE_REF_PART_ALPHA_RE = re.compile(r"\b([A-Z]{2,6}-[A-Z]+)\s+(\d+)\s*(?:OF|of)\s*(\d+)\b")
DISCUSSION_REF_RE = re.compile(r"\bMS-\d+\b")


def split_lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def compute_boilerplate_lines(
    pages_text: Iterable[str], min_fraction: float = 0.8
) -> set[str]:
    """Identify likely header/footer boilerplate lines.

    Strategy:
    - Split each page into stripped lines.
    - Count how many pages each unique line appears in (at most once per page).
    - Return lines that appear in >= min_fraction of pages.

    This is a conservative, document-agnostic way to remove repeated headers/footers.
    """
    page_lines = [set(split_lines(t)) for t in pages_text]
    if not page_lines:
        return set()

    counts: Counter[str] = Counter()
    for lines in page_lines:
        for ln in lines:
            counts[ln] += 1

    threshold = max(1, int(len(page_lines) * min_fraction))
    return {ln for ln, c in counts.items() if c >= threshold}


def normalize_page_text(text: str, boilerplate_lines: set[str] | None = None) -> str:
    """Normalize a page's extracted text for similarity comparison."""
    boilerplate_lines = boilerplate_lines or set()
    lines = [ln for ln in split_lines(text) if ln not in boilerplate_lines]
    # Collapse whitespace and lower-case for robust fuzzy matching
    collapsed = " ".join(lines)
    collapsed = re.sub(r"\s+", " ", collapsed).strip().lower()
    return collapsed


def extract_page_refs(text: str) -> list[str]:
    """Extract page reference tokens found on a page.

    Examples seen in NCCN-like guidelines:
    - "NSCL-19"
    - "MS-4"
    - "NSCL-I" and sometimes "NSCL-I 1 OF 2"

    Returns a de-duplicated list in stable order of appearance.
    """
    out: list[str] = []

    def add(ref: str) -> None:
        ref_n = normalize_page_ref(ref)
        if ref_n and ref_n not in out:
            out.append(ref_n)

    for m in PAGE_REF_NUMERIC_RE.finditer(text):
        add(m.group(0))
    for m in PAGE_REF_ROMAN_RE.finditer(text):
        add(m.group(0))
    for m in PAGE_REF_PART_RE.finditer(text):
        base, part, total = m.group(1), m.group(2), m.group(3)
        add(f"{base} {part} of {total}")
    for m in PAGE_REF_PART_ALPHA_RE.finditer(text):
        base, part, total = m.group(1), m.group(2), m.group(3)
        add(f"{base} {part} of {total}")

    return out


def extract_primary_page_ref(text: str) -> str | None:
    """Best-effort guess of the primary page reference label for a page.

    Heuristic: prefer a simple numeric ref (e.g., NSCL-31) near the end of the
    text over part-of refs (e.g., NSCL-K 4 of 5) when both appear.
    """
    if not text:
        return None

    patterns: list[tuple[int, re.Pattern[str]]] = [
        (0, PAGE_REF_NUMERIC_RE),
        (1, PAGE_REF_ROMAN_RE),
        (2, PAGE_REF_PART_RE),
        (3, PAGE_REF_PART_ALPHA_RE),
    ]

    best_ref: str | None = None
    best_pri = 10
    best_pos = -1

    for pri, pat in patterns:
        for m in pat.finditer(text):
            ref = m.group(0)
            pos = m.start()
            # Prefer higher-priority pattern; within the same priority take the
            # match closest to the end of the text.
            if pri < best_pri or (pri == best_pri and pos > best_pos):
                best_pri = pri
                best_pos = pos
                # Recreate ref for part patterns to keep normalised form
                if pat is PAGE_REF_PART_RE or pat is PAGE_REF_PART_ALPHA_RE:
                    base, part, total = m.group(1), m.group(2), m.group(3)
                    ref = f"{base} {part} of {total}"
                best_ref = normalize_page_ref(ref)

    return best_ref


def extract_discussion_refs(text: str) -> list[str]:
    out: list[str] = []
    for m in DISCUSSION_REF_RE.finditer(text):
        ref = normalize_page_ref(m.group(0))
        if ref not in out:
            out.append(ref)
    return out


def normalize_page_ref(ref: str) -> str:
    ref = re.sub(r"\s+", " ", ref.strip())
    # Normalise casing
    ref = ref.upper()
    # Normalise the "OF" token for part refs
    ref = re.sub(r"\bOF\b", "of", ref)
    return ref


def build_page_ref_index(pages_text: Iterable[str]) -> dict[str, list[int]]:
    """Map page reference tokens (e.g., NSCL-19) to page indices."""
    index: dict[str, list[int]] = {}
    for i, text in enumerate(pages_text):
        for ref in extract_page_refs(text):
            index.setdefault(ref, []).append(i)
    return index


def resolve_page_ref(
    ref: str,
    page_ref_index: dict[str, list[int]],
) -> list[int]:
    """Resolve a page ref string into page indices.

    This is best-effort:
    - tries exact match
    - tries normalised match
    """
    ref_n = normalize_page_ref(ref)
    if ref_n in page_ref_index:
        return page_ref_index[ref_n]

    # Some update references may omit part information (e.g., NSCL-I vs NSCL-I 1 of 2).
    # If the ref is a prefix of some key, return all matching pages.
    candidates = [k for k in page_ref_index.keys() if k.startswith(ref_n)]
    pages: list[int] = []
    for k in sorted(candidates):
        pages.extend(page_ref_index[k])
    # Stable unique
    seen: set[int] = set()
    uniq: list[int] = []
    for p in pages:
        if p not in seen:
            uniq.append(p)
            seen.add(p)
    return uniq
