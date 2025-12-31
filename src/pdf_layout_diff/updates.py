from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

from .link_extractor import Link, LinkMap
from .models import PageContent, TocEntry, UpdateItem, UpdatesExtraction
from .openai_client import OpenAIClient
from .parallel import parallel_map
from .pdf_io import render_page_image
from .text_utils import extract_page_refs, normalize_page_ref, resolve_page_ref
from .toc import find_outline_entry


def locate_updates_page_range(
    toc: list[TocEntry],
    *,
    max_pages: int = 8,
) -> tuple[int, int] | None:
    """Find the Updates section page range in a TOC.

    Returns (start_index, end_exclusive).
    """
    entry = find_outline_entry(toc, contains="updates")
    if entry is None:
        # Sometimes the title is "Summary of Guidelines Updates"; still includes 'updates'.
        return None

    start = entry.page_index
    level = entry.level

    # Find next entry at same or higher hierarchy level to approximate the end of the section.
    end = None
    for other in toc:
        if other.page_index <= start:
            continue
        if other.level <= level:
            end = other.page_index
            break

    if end is None:
        end = start + max_pages

    end_excl = max(start + 1, end)
    return start, end_excl


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


@dataclass
class UpdatePageLink:
    """Lightweight representation of a hyperlink found on an Updates page."""

    source_page_index: int
    target_page_index: int | None
    text: str
    nameddest: str | None
    raw: dict[str, Any]


@dataclass
class UpdateResolution:
    """Mapping of an UpdateItem to a resolved target page via hyperlinks."""

    item: UpdateItem
    target_page_index: int | None
    source_page_index: int | None = None
    match_kind: str | None = None
    matched_text: str | None = None
    link_nameddest: str | None = None
    link_text: str | None = None


def page_indices_from_link(
    link: Link, ref_index: dict[str, list[int]], num_pages: int
) -> set[int]:
    """Resolve page indices from a hyperlink target."""
    out: set[int] = set()
    target = (link.page_ref or "").strip()
    if not target:
        return out

    if target.isdigit():
        idx = int(target)
        if 0 <= idx < num_pages:
            out.add(idx)
        if 1 <= idx <= num_pages:
            out.add(idx - 1)

    out.update(resolve_page_ref(target, ref_index))
    return out


def _links_for_refs(refs: list[str], link_map: LinkMap | None) -> list[Link]:
    """Find hyperlinks whose visible text or target matches the given refs."""
    if not refs or not link_map:
        return []

    found: list[Link] = []
    seen: set[tuple[int, int, str, str]] = set()

    for ref in refs:
        ref_norm = normalize_page_ref(ref)
        ref_plain = ref.strip().lower()
        for links in link_map.values():
            for link in links:
                page_ref_norm = normalize_page_ref(link.page_ref)
                name_norm = normalize_page_ref(link.name)
                if ref_norm and (ref_norm == page_ref_norm or ref_norm == name_norm):
                    key = (link.page_index, link.position, link.page_ref, link.name)
                    if key not in seen:
                        found.append(link)
                        seen.add(key)
                    continue
                # Fallback: plain-text comparison when normalization is empty (e.g., numeric)
                if not ref_norm and ref_plain:
                    if ref_plain == (link.name or "").strip().lower():
                        key = (link.page_index, link.position, link.page_ref, link.name)
                        if key not in seen:
                            found.append(link)
                            seen.add(key)
    return found


def build_primary_page_ref_index(
    pages: list[PageContent], *, skip_page_indices: set[int] | None = None
) -> dict[str, int]:
    """Map primary page_ref labels to their page indices.

    Later occurrences win (algorithm pages often appear after Updates/front matter).
    """
    skip_page_indices = skip_page_indices or set()
    idx: dict[str, int] = {}
    for page in pages:
        if page.page_ref and page.page_index not in skip_page_indices:
            ref = normalize_page_ref(page.page_ref)
            if ref:
                # Prefer the later occurrence of a ref (real algorithm pages tend to
                # appear after front-matter/updates pages).
                prev = idx.get(ref)
                if prev is None or page.page_index > prev:
                    idx[ref] = page.page_index
    return idx


def _extract_text_from_rect(page: fitz.Page, rect: Any, *, pad: float = 1.5) -> str:
    """Extract visible text inside/near a rectangle."""
    try:
        r = fitz.Rect(rect).inflate(pad)
    except Exception:
        return ""

    words = page.get_text("words", clip=r) or []
    if not words:
        return ""
    words = sorted(words, key=lambda w: (round(w[1], 3), w[0]))
    text = " ".join(w[4] for w in words if len(w) >= 5)
    return text.strip()


def _json_safe(val: Any) -> Any:
    """Convert PyMuPDF objects to JSON-serialisable primitives."""
    if isinstance(val, fitz.Rect):
        return [float(val.x0), float(val.y0), float(val.x1), float(val.y1)]
    if isinstance(val, fitz.Point):
        return [float(val.x), float(val.y)]
    if isinstance(val, (list, tuple)):
        return [_json_safe(v) for v in val]
    if isinstance(val, dict):
        return {k: _json_safe(v) for k, v in val.items()}
    return val


def extract_updates_page_links(
    pdf_path: Path, start: int, end_excl: int, *, pad: float = 1.5
) -> list[UpdatePageLink]:
    """Collect non-URI hyperlinks from the Updates page range."""
    links: list[UpdatePageLink] = []
    with fitz.open(str(pdf_path)) as doc:
        end_excl = min(end_excl, len(doc))
        for page_idx in range(max(0, start), end_excl):
            page = doc.load_page(page_idx)
            for raw_link in page.get_links() or []:
                if raw_link.get("uri"):
                    continue
                try:
                    target_page = (
                        int(raw_link["page"]) if raw_link.get("page") is not None else None
                    )
                except Exception:
                    target_page = None
                rect = raw_link.get("from")
                text = _extract_text_from_rect(page, rect, pad=pad) if rect else ""
                links.append(
                    UpdatePageLink(
                        source_page_index=page_idx,
                        target_page_index=target_page,
                        text=text,
                        nameddest=raw_link.get("nameddest"),
                        raw=_json_safe(dict(raw_link)),
                    )
                )
    return links


def _nameddest_tokens(nameddest: str | None) -> list[str]:
    if not nameddest:
        return []
    return [tok.strip() for tok in str(nameddest).split(":") if tok and tok.strip()]


def _text_tokens(text: str) -> list[str]:
    tokens = extract_page_refs(text)
    if not tokens and text:
        tokens = [text.strip()]
    return [t for t in tokens if t]


def resolve_updates_with_links(
    updates: UpdatesExtraction,
    links: list[UpdatePageLink],
) -> tuple[list[UpdateResolution], list[UpdatePageLink]]:
    """Match UpdateItems to hyperlinks found on Updates pages.

    Priority:
    1) Exact match between rect text and GPT page_ref.
    2) Exact match on any nameddest segment.

    Returns (resolutions, unused_links).
    """
    available: list[UpdatePageLink] = list(links)
    resolutions: list[UpdateResolution] = []

    for item in updates.items:
        ref_norm = normalize_page_ref(item.updated_page_ref) if item.updated_page_ref else None
        chosen: UpdatePageLink | None = None
        match_kind = None
        matched_text = None

        if ref_norm:
            # 1) Visible text in the link rectangle
            for idx, link in enumerate(available):
                for token in _text_tokens(link.text):
                    if normalize_page_ref(token) == ref_norm:
                        chosen = available.pop(idx)
                        match_kind = "rect_text"
                        matched_text = token
                        break
                if chosen:
                    break

        if not chosen and ref_norm:
            # 2) Exact match on named destination segments
            for idx, link in enumerate(available):
                for token in _nameddest_tokens(link.nameddest):
                    if normalize_page_ref(token) == ref_norm:
                        chosen = available.pop(idx)
                        match_kind = "nameddest_exact"
                        matched_text = token
                        break
                if chosen:
                    break

        resolutions.append(
            UpdateResolution(
                item=item,
                target_page_index=chosen.target_page_index if chosen else None,
                source_page_index=chosen.source_page_index if chosen else None,
                match_kind=match_kind,
                matched_text=matched_text,
                link_nameddest=chosen.nameddest if chosen else None,
                link_text=chosen.text if chosen else None,
            )
        )

    return resolutions, available


def resolve_update_items_to_pages(
    updates: UpdatesExtraction,
    ref_index: dict[str, list[int]],
    *,
    num_pages: int,
    pages: list[PageContent] | None = None,
    primary_page_refs: dict[str, int] | None = None,
    link_map: LinkMap | None = None,
    max_workers: int | None = None,
    desc: str | None = None,
    skip_page_indices: set[int] | None = None,
) -> list[tuple[UpdateItem, set[int]]]:
    """Resolve each UpdateItem to the set of target page indices in parallel."""
    if not updates.items:
        return []
    skip_page_indices = skip_page_indices or set()

    def _resolve(item: UpdateItem) -> tuple[UpdateItem, set[int]]:
        page_indices: set[int] = set()
        primary_idx = None
        if item.updated_page_ref:
            ref_norm = normalize_page_ref(item.updated_page_ref)
            if primary_page_refs and ref_norm in primary_page_refs:
                cand = primary_page_refs[ref_norm]
                if cand not in skip_page_indices:
                    primary_idx = cand
            # 1) Prefer direct hyperlink matches by link name/target
            matching_links: list[Link] = []
            if link_map:
                matching_links = _links_for_refs([item.updated_page_ref], link_map)
            elif item.updated_links:
                matching_links = item.updated_links

            for link in matching_links:
                page_indices.update(page_indices_from_link(link, ref_index, num_pages))

            if primary_idx is not None and len(page_indices) > 1:
                page_indices = {primary_idx}

            # 2) If no hyperlink resolved, use primary page refs or text-based resolver
            if not page_indices:
                if primary_idx is not None:
                    page_indices.add(primary_idx)
                else:
                    page_indices.update(resolve_page_ref(ref_norm, ref_index))

        if skip_page_indices and page_indices:
            page_indices = {idx for idx in page_indices if idx not in skip_page_indices}

        # 3) If multiple pages mention the ref, try to keep only those whose last ref matches.
        if pages and item.updated_page_ref and len(page_indices) > 1:
            ref_norm = normalize_page_ref(item.updated_page_ref)
            filtered: set[int] = set()
            for idx in page_indices:
                if 0 <= idx < len(pages):
                    refs = extract_page_refs(pages[idx].text)
                    if refs and normalize_page_ref(refs[-1]) == ref_norm:
                        filtered.add(idx)
            if filtered:
                page_indices = filtered

        if page_indices:
            # Prefer the single primary page when available; otherwise bias to later pages.
            chosen = primary_idx if primary_idx is not None else max(page_indices)
            page_indices = {chosen}
        return item, page_indices

    return parallel_map(
        _resolve,
        updates.items,
        max_workers=max_workers,
        desc=desc or "Resolve Updates items",
        leave=False,
    )


def extract_updates_section(
    pdf_path: Path,
    pages: list[PageContent],
    toc: list[TocEntry],
    *,
    output_dir: Path,
    client: OpenAIClient | None,
    render_dpi: int = 175,
    max_pages: int = 8,
    user_prompt: str | None = None,
    page_links: LinkMap | None = None,
    page_workers: int | None = None,
) -> UpdatesExtraction | None:
    """Extract the Updates section from the newer guideline.

    If `client` is None, a regex-based fallback is used.
    """
    page_range = locate_updates_page_range(toc, max_pages=max_pages)
    if page_range is None:
        return None

    start, end_excl = page_range
    end_excl = min(end_excl, len(pages))

    pages_text = [p.text for p in pages[start:end_excl]]
    updates_links: LinkMap | None = None
    if page_links:
        updates_links = {}
        for key, val in page_links.items():
            try:
                idx = int(key)
            except (TypeError, ValueError):
                continue
            if start <= idx < end_excl and val:
                updates_links[str(idx)] = val

    raw: dict[str, Any] = {}

    if client is not None:
        img_dir = output_dir / "images" / "updates"
        page_indices = list(range(start, end_excl))

        img_paths = parallel_map(
            lambda idx: render_page_image(pdf_path, idx, img_dir, dpi=render_dpi),
            page_indices,
            max_workers=page_workers,
            desc="Render Updates pages",
            leave=False,
        )

        images_bytes = parallel_map(
            lambda pth: pth.read_bytes(),
            img_paths,
            max_workers=page_workers,
            desc="Read Updates images",
            leave=False,
        )

        raw = client.extract_updates(
            pages_text=pages_text,
            page_images=images_bytes,
            user_prompt=user_prompt,
        )

        # Save raw payload for debugging
        (output_dir / "updates_raw.json").write_text(
            json.dumps(raw, indent=2), encoding="utf-8"
        )

    # Fallback: parse refs directly from text
    updated_page_refs: list[str] = []
    items: list[UpdateItem] = []
    seen_refs: set[str] = set()

    if raw:
        for item in raw.get("updates", []) or []:
            desc = str(item.get("description") or item.get("summary") or "").strip()
            ref_raw = (
                item.get("updated_page_ref")
                or item.get("updated_page_refs")
                or item.get("updated_pages")
            )
            updated_page_ref = None
            if isinstance(ref_raw, list):
                if ref_raw:
                    updated_page_ref = str(ref_raw[0]).strip() or None
            elif ref_raw:
                updated_page_ref = str(ref_raw).strip() or None

            if desc or updated_page_ref:
                upd_links = (
                    _links_for_refs([updated_page_ref], updates_links)
                    if updated_page_ref
                    else []
                )
                items.append(
                    UpdateItem(
                        description=desc,
                        updated_page_ref=updated_page_ref,
                        updated_links=upd_links,
                        raw=dict(item),
                    )
                )
                if updated_page_ref and updated_page_ref not in seen_refs:
                    updated_page_refs.append(updated_page_ref)
                    seen_refs.add(updated_page_ref)

        for ref in raw.get("updated_page_refs") or []:
            ref_str = str(ref).strip()
            if ref_str and ref_str not in seen_refs:
                updated_page_refs.append(ref_str)
                seen_refs.add(ref_str)

    if not updated_page_refs:
        # Heuristic: collect all page refs in updates pages
        refs: list[str] = []
        for t in pages_text:
            refs.extend(extract_page_refs(t))
        # De-duplicate while preserving order
        seen: set[str] = set()
        updated_page_refs = []
        for r in refs:
            if r not in seen:
                updated_page_refs.append(r)
                seen.add(r)

    # If GPT didn't return items, create a single coarse item
    if not items:
        if updated_page_refs:
            items = [
                UpdateItem(
                    description="(Heuristic) Extracted page references from Updates section text.",
                    updated_page_ref=ref,
                    updated_links=_links_for_refs([ref], updates_links),
                    raw={},
                )
                for ref in updated_page_refs
            ]
        else:
            items = [
                UpdateItem(
                    description="(Heuristic) Extracted page references from Updates section text.",
                    updated_page_ref=None,
                    updated_links=[],
                    raw={},
                )
            ]

    return UpdatesExtraction(
        start_page_index=start,
        end_page_index_exclusive=end_excl,
        items=items,
        updated_page_refs=updated_page_refs,
        links=updates_links,
        raw=raw,
    )


def updates_to_jsonable(upd: UpdatesExtraction | None) -> dict[str, Any] | None:
    return asdict(upd) if upd else None
