from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import numpy as np

from .alignment import align_pages, alignment_to_jsonable
from .change_extraction import extract_page_changes
from .config import Settings, ensure_output_dir
from .diffing import diffs_to_jsonable
from .link_extractor import LinkMap, extract_links
from .metadata import extract_document_metadata, metadata_to_jsonable
from .models import (
    DocumentDiffSummary,
    PageAlignment,
    PageChangeReport,
    PageContent,
    PageDiff,
)
from .openai_client import OpenAIClient
from .parallel import parallel_map
from .pdf_io import extract_text_per_page
from .summarization import summarize_change_reports
from .text_utils import (
    build_page_ref_index,
    extract_discussion_refs,
    extract_page_refs,
    extract_primary_page_ref,
    normalize_page_ref,
    resolve_page_ref,
)
from .toc import extract_outline_toc, toc_to_jsonable
from .updates import (
    extract_updates_section,
    extract_updates_page_links,
    resolve_updates_with_links,
    updates_to_jsonable,
)

logger = logging.getLogger(__name__)


def _infer_corner_page_refs(
    pdf_path: Path,
    *,
    width_fraction: float = 0.4,
    height_points: float = 120.0,
) -> tuple[list[str | None], dict[int, str]]:
    """Extract page labels from the bottom-right corner of each page.

    Uses word bounding boxes for stability (multi-line / broken tokens).
    Returns (list of refs aligned to page indices, and a mapping of page_index -> ref).
    """
    refs: list[str | None] = []
    ref_map: dict[int, str] = {}
    corner_debug: dict[int, dict[str, Any]] = {}
    try:
        with fitz.open(str(pdf_path)) as doc:
            for page in doc:
                rect = page.rect
                clip = fitz.Rect(
                    rect.x1 - rect.width * width_fraction,
                    rect.y1 - height_points,
                    rect.x1,
                    rect.y1,
                )
                words = page.get_text("words", clip=clip) or []
                # word tuple: x0, y0, x1, y1, text, block_no, line_no, word_no
                words = sorted(words, key=lambda w: (round(w[3], 3), round(w[0], 3)))
                text = " ".join(w[4] for w in words if len(w) >= 5)
                page_refs = extract_page_refs(text)
                ref = None
                if len(page_refs) == 1:
                    candidate = page_refs[0]
                    remainder = text.replace(candidate, "").strip()
                    # Only accept if the corner text is mostly just the page ref.
                    if len(remainder.split()) <= 4 and len(remainder) <= 40:
                        ref = candidate
                refs.append(ref)
                if ref:
                    ref_map[page.number] = ref
                corner_debug[page.number] = {"text": text, "refs": page_refs}
    except Exception as exc:
        logger.warning("Failed to infer corner page refs from %s: %s", pdf_path, exc)
        return [], {}

    debug_path = pdf_path.parent / f"{pdf_path.stem}_corner_refs.json"
    try:
        debug_path.write_text(json.dumps(corner_debug, indent=2), encoding="utf-8")
    except Exception:
        pass

    return refs, ref_map


def _choose_old_new(
    pdf_a: Path,
    pdf_b: Path,
    meta_a: Any,
    meta_b: Any,
) -> tuple[Path, Path, str]:
    """Return (old_pdf, new_pdf, reason)."""
    key_a = getattr(meta_a, "version_sort_key", None)
    key_b = getattr(meta_b, "version_sort_key", None)

    if key_a is not None and key_b is not None and key_a != key_b:
        if key_a < key_b:
            return pdf_a, pdf_b, "version_sort_key"
        return pdf_b, pdf_a, "version_sort_key"

    # Fallback: assume argument order
    return pdf_a, pdf_b, "fallback_argument_order"


def _change_summaries_for_llm(
    change_reports: list[PageChangeReport],
) -> list[dict[str, Any]]:
    """Flatten change reports down to summary + interpretation for LLM summarisation."""
    summaries: list[dict[str, Any]] = []
    for rep in change_reports:
        if not rep.changes:
            continue

        page_label = rep.new_page_ref or rep.old_page_ref
        if page_label is None:
            if rep.new_page_index is not None:
                page_label = f"new_page_{rep.new_page_index}"
            elif rep.old_page_index is not None:
                page_label = f"old_page_{rep.old_page_index}"

        for change in rep.changes:
            summaries.append(
                {
                    "page_ref": page_label,
                    "new_page_index": rep.new_page_index,
                    "old_page_index": rep.old_page_index,
                    "summary": change.summary,
                    "interpretation": change.interpretation,
                }
            )

    return summaries


def _discussion_refs_for_page(
    page: PageContent | None, links: LinkMap | None
) -> list[str]:
    """Collect discussion (MS-…) refs from page text and hyperlinks."""
    refs: list[str] = []
    if page is None:
        return refs

    if page.text:
        for ref in extract_discussion_refs(page.text):
            if ref not in refs:
                refs.append(ref)

    if links:
        for link in links.get(str(page.page_index), []):
            for candidate in (link.name, link.page_ref):
                for ref in extract_discussion_refs(candidate or ""):
                    if ref not in refs:
                        refs.append(ref)

    return refs


def _resolve_discussion_ref_pages(
    ref: str,
    *,
    ref_index: dict[str, list[int]],
    link_map: LinkMap | None,
    num_pages: int,
    source_page_index: int | None = None,
) -> list[int]:
    """Resolve a discussion ref to page indices using LinkMap first, then text index."""
    pages: list[int] = []
    seen: set[int] = set()
    ref_norm = normalize_page_ref(ref)

    def _add(indices: set[int] | list[int]) -> None:
        for idx in indices:
            if 0 <= idx < num_pages and idx not in seen:
                seen.add(idx)
                pages.append(idx)

    if link_map:
        candidates = link_map.get(str(source_page_index), []) if source_page_index is not None else []
        if not candidates:
            for links in link_map.values():
                candidates.extend(links)

        for link in candidates:
            link_refs = []
            if link.page_ref:
                link_refs.extend(extract_discussion_refs(link.page_ref))
            if link.name:
                link_refs.extend(extract_discussion_refs(link.name))
            if any(normalize_page_ref(r) == ref_norm for r in link_refs):
                _add(page_indices_from_link(link, ref_index, num_pages))

    _add(resolve_page_ref(ref, ref_index))
    return pages


def run_diff(
    pdf_a: Path,
    pdf_b: Path,
    output_dir: Path,
    settings: Settings | None = None,
    use_gpt: bool = True,
) -> DocumentDiffSummary:
    """Run the full guideline diff pipeline.

    The function accepts PDFs in any order. When GPT is enabled, the pipeline
    attempts to detect which document is newer by extracting the guideline
    version from page 1.
    """
    if settings is None:
        settings = Settings.from_env()

    logger.info(
        "Starting guideline diff (use_gpt=%s): pdf_a=%s pdf_b=%s",
        use_gpt,
        pdf_a,
        pdf_b,
    )

    output_dir = ensure_output_dir(output_dir)
    logger.info("Artifacts will be written to %s", output_dir)

    # 1) Extract page text
    logger.info("Extracting page text for PDF A: %s", pdf_a)
    pages_a = extract_text_per_page(pdf_a, doc_id="A")
    logger.info("Extracted %d pages from PDF A", len(pages_a))

    logger.info("Extracting page text for PDF B: %s", pdf_b)
    pages_b = extract_text_per_page(pdf_b, doc_id="B")
    logger.info("Extracted %d pages from PDF B", len(pages_b))

    # 2) Best-effort page ref discovery (useful later for resolving update links)
    logger.info("Inferring primary page refs for PDF A")
    corner_refs_a, corner_map_a = _infer_corner_page_refs(pdf_a)
    refs_a = parallel_map(
        lambda p: extract_primary_page_ref(p.text),
        pages_a,
        max_workers=settings.page_processing_workers,
        desc="Page refs A",
        leave=False,
    )
    for p, corner, ref in zip(pages_a, corner_refs_a, refs_a, strict=False):
        p.page_ref = corner or ref
    logger.info("Inferring primary page refs for PDF B")
    corner_refs_b, corner_map_b = _infer_corner_page_refs(pdf_b)
    refs_b = parallel_map(
        lambda p: extract_primary_page_ref(p.text),
        pages_b,
        max_workers=settings.page_processing_workers,
        desc="Page refs B",
        leave=False,
    )
    for p, corner, ref in zip(pages_b, corner_refs_b, refs_b, strict=False):
        p.page_ref = corner or ref

    # 3) Extract TOC (outline/bookmarks)
    logger.info("Extracting outline TOC for both PDFs")
    toc_a = extract_outline_toc(pdf_a)
    toc_b = extract_outline_toc(pdf_b)
    logger.info(
        "Extracted TOC entries: PDF A=%d, PDF B=%d", len(toc_a), len(toc_b)
    )
    logger.info("Extracting links for both PDFs")
    links_a = extract_links(pdf_a)
    links_b = extract_links(pdf_b)
    logger.info(
        "Extracted links: PDF A pages with links=%d, PDF B pages with links=%d",
        len(links_a),
        len(links_b),
    )

    client: OpenAIClient | None = None
    meta_a = None
    meta_b = None
    skip_updates_pages_new: set[int] = set()
    skip_frontmatter_pages_new: set[int] = set()

    # 4) Extract versions (GPT on page 1) so we can determine ordering
    if use_gpt:
        logger.info("Extracting document metadata via GPT")
        client = OpenAIClient(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            cache_dir=settings.openai_cache_dir,
        )
        meta_a = extract_document_metadata(
            pdf_a,
            pages_a[0].text if pages_a else "",
            output_dir=output_dir,
            client=client,
            render_dpi=settings.render_dpi,
            user_prompt=settings.metadata_prompt,
        )
        meta_b = extract_document_metadata(
            pdf_b,
            pages_b[0].text if pages_b else "",
            output_dir=output_dir,
            client=client,
            render_dpi=settings.render_dpi,
            user_prompt=settings.metadata_prompt,
        )
    else:
        logger.info("Skipping metadata extraction because use_gpt=False")

    # 5) Determine old/new order
    old_pdf, new_pdf, order_reason = _choose_old_new(pdf_a, pdf_b, meta_a, meta_b)
    logger.info(
        "Ordered PDFs: old=%s new=%s (reason=%s)", old_pdf, new_pdf, order_reason
    )
    if old_pdf == pdf_a:
        old_pages, new_pages = pages_a, pages_b
        toc_old, toc_new = toc_a, toc_b
        meta_old, meta_new = meta_a, meta_b
        links_old, links_new = links_a, links_b
    else:
        old_pages, new_pages = pages_b, pages_a
        toc_old, toc_new = toc_b, toc_a
        meta_old, meta_new = meta_b, meta_a
        links_old, links_new = links_b, links_a

    # Build page ref indexes for both documents
    ref_index_old = build_page_ref_index([p.text for p in old_pages])
    ref_index_new = build_page_ref_index([p.text for p in new_pages])

    # 6) Align pages (rapidfuzz + cdist + monotonic DP)
    logger.info(
        "Aligning pages (old=%d, new=%d, gap_penalty=%.2f)",
        len(old_pages),
        len(new_pages),
        settings.alignment_gap_penalty,
    )
    alignment, similarity_matrix = align_pages(
        old_pages,
        new_pages,
        gap_penalty=settings.alignment_gap_penalty,
        normalize=True,
    )
    logger.info("Alignment produced %d operations", len(alignment))

    # Persist similarity matrix for debugging / future UI alignment inspection
    sim_matrix_path = output_dir / "similarity_matrix.npy"
    np.save(sim_matrix_path, similarity_matrix)
    logger.debug("Saved similarity matrix to %s", sim_matrix_path)

    def _alignment_key(al: PageAlignment) -> tuple[int | None, int | None]:
        return (al.old_page_index, al.new_page_index)

    def _build_page_diff(al: PageAlignment) -> PageDiff:
        old_page = (
            old_pages[al.old_page_index] if al.old_page_index is not None else None
        )
        new_page = (
            new_pages[al.new_page_index] if al.new_page_index is not None else None
        )
        has_diff = al.kind != "match" or al.similarity < settings.page_diff_threshold
        return PageDiff(alignment=al, old=old_page, new=new_page, has_diff=has_diff)

    precomputed_diffs: dict[tuple[int | None, int | None], PageDiff] = {}
    selected_new_pages: set[int] = set()
    update_refs_by_page_index: dict[int, set[str]] = defaultdict(set)

    def _precompute_diffs_for_pages(page_indices: set[int], desc: str) -> None:
        if not page_indices:
            return

        alignments_to_diff = [
            a for a in alignment if a.new_page_index in page_indices
        ]
        if not alignments_to_diff:
            return

        computed = parallel_map(
            _build_page_diff,
            alignments_to_diff,
            max_workers=settings.page_processing_workers,
            desc=desc,
            leave=False,
        )
        for diff in computed:
            key = _alignment_key(diff.alignment)
            if key not in precomputed_diffs:
                precomputed_diffs[key] = diff

    # 7) Extract Updates section from NEW doc (GPT, text + images)
    updates = None
    if use_gpt and client is not None:
        logger.info(
            "Extracting Updates section via GPT (max_pages=%d)",
            settings.max_updates_pages,
        )
        updates = extract_updates_section(
            new_pdf,
            new_pages,
            toc_new,
            output_dir=output_dir,
            client=client,
            render_dpi=settings.render_dpi,
            max_pages=settings.max_updates_pages,
            user_prompt=settings.updates_prompt,
            page_links=links_new,
            page_workers=settings.page_processing_workers,
        )
        if updates is not None:
            logger.info(
                "Updates extraction finished: %d items, %d referenced pages",
                len(updates.items),
                len(updates.updated_page_refs),
            )
        else:
            logger.info("Updates extraction returned no results")
    else:
        logger.info("Skipping Updates extraction (use_gpt=%s)", use_gpt)

    # 9) Resolve Updates references and precompute diffs for those pages
    if updates is not None:
        logger.info(
            "Resolving Updates items to page indices (workers=%d)",
            settings.page_processing_workers,
        )
        if (
            updates.start_page_index is not None
            and updates.end_page_index_exclusive is not None
        ):
            skip_updates_pages_new = set(
                range(updates.start_page_index, updates.end_page_index_exclusive)
            )
            # Heuristic: skip all pages from the start of the document through
            # the end of the Updates block for change extraction. These are
            # front-matter pages and are not algorithm content.
            skip_frontmatter_pages_new = set(range(0, updates.end_page_index_exclusive))
        links_for_updates = extract_updates_page_links(
            new_pdf,
            updates.start_page_index or 0,
            updates.end_page_index_exclusive or 0,
        )
        logger.info(
            "Found %d non-URI hyperlinks on Updates pages", len(links_for_updates)
        )

        resolved_items, unresolved_links = resolve_updates_with_links(
            updates, links_for_updates
        )
        resolved_page_indices: set[int] = {
            res.target_page_index
            for res in resolved_items
            if res.target_page_index is not None
        }

        for res in resolved_items:
            if res.target_page_index is not None:
                selected_new_pages.add(res.target_page_index)
                update_refs_by_page_index[res.target_page_index].add(
                    res.item.updated_page_ref or "(unknown_ref)"
                )

        if resolved_page_indices:
            logger.info(
                "Update items resolved to %d unique pages via hyperlinks",
                len(resolved_page_indices),
            )
            _precompute_diffs_for_pages(
                resolved_page_indices,
                desc="Diff update items",
            )
        else:
            logger.info("No page indices resolved from update items via hyperlinks")

        unresolved_items = [res for res in resolved_items if res.target_page_index is None]
        if unresolved_items:
            logger.info(
                "Update items without resolved hyperlinks: %d", len(unresolved_items)
            )
        if unresolved_links:
            logger.info(
                "Unresolved hyperlinks on Updates pages (no matched update ref): %d",
                len(unresolved_links),
            )

        logger.info(
            "Resolved Updates references to %d unique pages", len(selected_new_pages)
        )

        # Enrich raw Updates payload with resolved page/alignment info for summary JSON.
        if updates.raw and isinstance(updates.raw.get("updates"), list):
            alignment_by_new: dict[int, PageAlignment] = {
                a.new_page_index: a for a in alignment if a.new_page_index is not None
            }
            # We collect discussion page refs from the resolved new pages (MS-… pages).
            for raw_item, res in zip(updates.raw["updates"], resolved_items, strict=False):
                if not isinstance(raw_item, dict):
                    continue
                resolved_indices = (
                    [res.target_page_index] if res.target_page_index is not None else []
                )
                new_page_index = res.target_page_index

                old_page_index = None
                old_page_ref = None
                if new_page_index is not None:
                    aligned = alignment_by_new.get(new_page_index)
                    if aligned:
                        old_page_index = aligned.old_page_index
                        if (
                            old_page_index is not None
                            and 0 <= old_page_index < len(old_pages)
                        ):
                            old_page_ref = old_pages[old_page_index].page_ref

                discussion_pages: list[dict[str, Any]] = []
                seen_disc: set[str] = set()
                for idx in resolved_indices:
                    if 0 <= idx < len(new_pages):
                        for ref in _discussion_refs_for_page(
                            new_pages[idx], links_new
                        ):
                            if ref in seen_disc:
                                continue
                            seen_disc.add(ref)
                            ref_indices = _resolve_discussion_ref_pages(
                                ref,
                                ref_index=ref_index_new,
                                link_map=links_new,
                                num_pages=len(new_pages),
                                source_page_index=idx,
                            )
                            discussion_pages.append(
                                {
                                    "ref": ref,
                                    "page_index": ref_indices[0] if ref_indices else None,
                                    "page_indices": ref_indices,
                                }
                            )

                raw_item["updated_page_indices"] = resolved_indices
                raw_item["updated_page_index"] = new_page_index
                raw_item["corresponding_old_page_index"] = old_page_index
                raw_item["corresponding_old_page_ref"] = old_page_ref
                raw_item["discussion_pages"] = discussion_pages
                raw_item["link_match_kind"] = res.match_kind
                raw_item["link_text"] = res.link_text
                raw_item["link_nameddest"] = res.link_nameddest
                raw_item["link_source_page_index"] = res.source_page_index

            updates.raw["link_resolutions"] = [
                {
                    "updated_page_ref": res.item.updated_page_ref,
                    "description": res.item.description,
                    "target_page_index": res.target_page_index,
                    "source_page_index": res.source_page_index,
                    "match_kind": res.match_kind,
                    "matched_text": res.matched_text,
                    "link_text": res.link_text,
                    "link_nameddest": res.link_nameddest,
                }
                for res in resolved_items
            ]
            updates.raw["unresolved_links"] = [
                {
                    "source_page_index": link.source_page_index,
                    "target_page_index": link.target_page_index,
                    "text": link.text,
                    "nameddest": link.nameddest,
                    "raw": link.raw,
                }
                for link in unresolved_links
            ]

    # 10) Compute diffs on aligned pairs (optionally filtered to update pages)
    alignment_for_diff = alignment
    if updates is not None and selected_new_pages:
        alignment_for_diff = [
            a for a in alignment if a.new_page_index in selected_new_pages
        ]
        logger.info(
            "Filtering alignment to Updates pages: %d -> %d entries",
            len(alignment),
            len(alignment_for_diff),
        )

    logger.info(
        "Computing page diffs (threshold=%.2f) for %d alignments",
        settings.page_diff_threshold,
        len(alignment_for_diff),
    )
    page_diffs = parallel_map(
        lambda a: precomputed_diffs.get(_alignment_key(a)) or _build_page_diff(a),
        alignment_for_diff,
        max_workers=settings.page_processing_workers,
        desc="Page diffs",
        leave=False,
    )
    num_changed = sum(1 for d in page_diffs if d.has_diff)
    logger.info(
        "Computed %d page diffs (%d marked as changed)", len(page_diffs), num_changed
    )

    # 11) Decide which aligned diffs should be sent to GPT
    #     - Always include diffs (has_diff == True)
    diffs_to_process: list[PageDiff] = [
        d
        for d in page_diffs
        if d.has_diff
        and not (
            skip_updates_pages_new
            and d.new is not None
            and d.new.page_index in skip_updates_pages_new
        )
        and not (
            skip_frontmatter_pages_new
            and d.new is not None
            and d.new.page_index in skip_frontmatter_pages_new
        )
    ]
    logger.info(
        "Change extraction candidates (has_diff=True): %d", len(diffs_to_process)
    )

    # 11) GPT change extraction (page pairs + optional Discussion context)
    change_reports: list[PageChangeReport] = []
    if use_gpt and client is not None:
        logger.info(
            "Running GPT change extraction on %d page pairs", len(diffs_to_process)
        )
        def _extract_changes(d: PageDiff) -> tuple[PageChangeReport | None, dict[str, Any]]:
            if (
                skip_updates_pages_new
                and d.new is not None
                and d.new.page_index in skip_updates_pages_new
            ):
                return None, None
            if (
                skip_frontmatter_pages_new
                and d.new is not None
                and d.new.page_index in skip_frontmatter_pages_new
            ):
                return None, None
            # If Updates extraction succeeded, skip non-referenced pages ONLY if they are very similar.
            # This keeps performance reasonable while still catching unlisted changes.
            if selected_new_pages and d.new is not None:
                if d.new.page_index not in selected_new_pages:
                    # With a known Updates set, ignore non-updated pages to avoid noisy front-matter.
                    return None, None

            discussion_ctx: list[dict[str, Any]] = []
            seen_discussion: set[tuple[str, int]] = set()

            # Collect discussion references from both pages (text + hyperlinks)
            ms_refs: list[str] = []
            if d.new is not None:
                for ref in _discussion_refs_for_page(d.new, links_new):
                    if ref not in ms_refs:
                        ms_refs.append(ref)
            if d.old is not None:
                for ref in _discussion_refs_for_page(d.old, links_old):
                    if ref not in ms_refs:
                        ms_refs.append(ref)

            for ms in ms_refs:
                if len(discussion_ctx) >= settings.max_discussion_pages_per_change:
                    break

                def _add_ctx(doc_label: str, page_idx: int, pages: list[PageContent]) -> bool:
                    if len(discussion_ctx) >= settings.max_discussion_pages_per_change:
                        return False
                    if page_idx < 0 or page_idx >= len(pages):
                        return True
                    key = (doc_label, page_idx)
                    if key in seen_discussion:
                        return True
                    seen_discussion.add(key)
                    discussion_ctx.append(
                        {
                            "page_ref": ms,
                            "page_index": page_idx,
                            "doc": doc_label,
                            "text": pages[page_idx].text[:8000],
                        }
                    )
                    return True

                ms_indices_new = _resolve_discussion_ref_pages(
                    ms,
                    ref_index=ref_index_new,
                    link_map=links_new,
                    num_pages=len(new_pages),
                    source_page_index=d.new.page_index if d.new else None,
                )
                for ms_idx in ms_indices_new:
                    if not _add_ctx("new", ms_idx, new_pages):
                        break

                if len(discussion_ctx) < settings.max_discussion_pages_per_change:
                    ms_indices_old = _resolve_discussion_ref_pages(
                        ms,
                        ref_index=ref_index_old,
                        link_map=links_old,
                        num_pages=len(old_pages),
                        source_page_index=d.old.page_index if d.old else None,
                    )
                    for ms_idx in ms_indices_old:
                        if not _add_ctx("old", ms_idx, old_pages):
                            break

            meta: dict[str, Any] = {
                "old_page_index": d.old.page_index if d.old else None,
                "old_page_ref": d.old.page_ref if d.old else None,
                "new_page_index": d.new.page_index if d.new else None,
                "new_page_ref": d.new.page_ref if d.new else None,
                "similarity": d.alignment.similarity,
                "has_diff": d.has_diff,
                "update_refs": sorted(update_refs_by_page_index.get(d.new.page_index, []))
                if d.new and update_refs_by_page_index
                else [],
                "discussion_context_refs": [c.get("page_ref") for c in discussion_ctx if c.get("page_ref")],
            }

            rep = extract_page_changes(
                old_pdf=old_pdf,
                new_pdf=new_pdf,
                old_page=d.old,
                new_page=d.new,
                similarity=d.alignment.similarity,
                discussion_context=discussion_ctx,
                output_dir=output_dir,
                client=client,
                render_dpi=settings.render_dpi,
                user_prompt=settings.change_prompt,
            )
            return rep, meta

        change_reports_raw = parallel_map(
            _extract_changes,
            diffs_to_process,
            max_workers=settings.change_extraction_workers,
            desc="Change extraction",
            leave=False,
        )
        change_reports = [rep for rep, _ in change_reports_raw if rep is not None]
        # Persist metadata only for page pairs that were actually sent to GPT.
        change_call_metadata = [
            meta for rep, meta in change_reports_raw if rep is not None and meta
        ]
        (output_dir / "change_call_metadata.json").write_text(
            json.dumps(change_call_metadata, indent=2), encoding="utf-8"
        )
        logger.info("Completed change extraction: %d reports", len(change_reports))
    else:
        logger.info("Skipping change extraction (use_gpt=%s)", use_gpt)

    change_summaries = _change_summaries_for_llm(change_reports)

    # 11) Summarise extracted change reports
    summary_text = None
    if use_gpt and client is not None and change_summaries:
        logger.info(
            "Summarising %d change reports (%d change entries) via GPT",
            len(change_reports),
            len(change_summaries),
        )
        summary_text = summarize_change_reports(
            change_summaries,
            client=client,
            user_prompt=settings.summary_prompt,
        )
        (output_dir / "final_summary.md").write_text(summary_text, encoding="utf-8")
        logger.info("Wrote AI summary to %s", output_dir / "final_summary.md")
    else:
        logger.info(
            "Skipping summarisation (use_gpt=%s, change_summaries=%d)",
            use_gpt,
            len(change_summaries),
        )

    # 13) Persist machine-readable outputs
    summary_payload: dict[str, Any] = {
        "pdf_a": str(pdf_a),
        "pdf_b": str(pdf_b),
        "old_pdf": str(old_pdf),
        "new_pdf": str(new_pdf),
        "order_reason": order_reason,
        "page_diff_threshold": settings.page_diff_threshold,
        "alignment_gap_penalty": settings.alignment_gap_penalty,
        "num_pages_old": len(old_pages),
        "num_pages_new": len(new_pages),
        "metadata_old": metadata_to_jsonable(meta_old),
        "metadata_new": metadata_to_jsonable(meta_new),
        "toc_old": toc_to_jsonable(toc_old),
        "toc_new": toc_to_jsonable(toc_new),
        "alignment": alignment_to_jsonable(alignment),
        "page_diffs": diffs_to_jsonable(page_diffs),
        "updates": updates_to_jsonable(updates),
        "num_change_reports": len(change_reports),
        "summary_text": summary_text,
    }

    summary_json_path = output_dir / "summary.json"
    summary_json_path.write_text(
        json.dumps(summary_payload, indent=2), encoding="utf-8"
    )
    logger.info("Wrote summary JSON to %s", summary_json_path)

    return DocumentDiffSummary(
        old_path=old_pdf,
        new_path=new_pdf,
        old_metadata=meta_old,
        new_metadata=meta_new,
        toc_old=toc_old,
        toc_new=toc_new,
        alignment=alignment,
        page_diffs=page_diffs,
        updates=updates,
        change_reports=change_reports,
        summary_text=summary_text,
    )
