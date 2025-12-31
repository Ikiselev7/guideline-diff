from __future__ import annotations

from dataclasses import asdict
from typing import Any

import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.process import cdist
from .models import PageAlignment, PageContent
from .text_utils import (
    compute_boilerplate_lines,
    normalize_page_ref,
    normalize_page_text,
)


def build_similarity_matrix(
    old_pages: list[PageContent],
    new_pages: list[PageContent],
    *,
    normalize: bool = True,
    page_ref_boost: float = 0.15,
) -> np.ndarray:
    """Compute an (new x old) similarity matrix.

    Uses rapidfuzz similarity and scipy.spatial.distance.cdist to build the matrix efficiently.

    Returned matrix values are in [0, 1], where 1 is identical.
    """
    old_texts = [p.text for p in old_pages]
    new_texts = [p.text for p in new_pages]

    boiler_old: set[str] = set()
    boiler_new: set[str] = set()
    if normalize:
        boiler_old = compute_boilerplate_lines(old_texts)
        boiler_new = compute_boilerplate_lines(new_texts)

    old_norm = [
        normalize_page_text(t, boiler_old if normalize else None) for t in old_texts
    ]
    new_norm = [
        normalize_page_text(t, boiler_new if normalize else None) for t in new_texts
    ]

    for p, nt in zip(old_pages, old_norm, strict=False):
        p.normalized_text = nt
    for p, nt in zip(new_pages, new_norm, strict=False):
        p.normalized_text = nt

    # cdist requires 2D arrays; we pass each string as a 1-element object array.
    X = np.array(new_norm, dtype=object)
    Y = np.array(old_norm, dtype=object)

    sim = cdist(X, Y, scorer=fuzz.ratio)

    # rapidfuzz scores are 0–100; guard against unexpected ranges and clip to [0, 1].
    if sim.size:
        max_val = float(sim.max())
        if max_val > 1.0:
            sim = sim / 100.0
    sim = np.clip(sim.astype(float), 0.0, 1.0)

    # Optional bump for exact page_ref matches to stabilise alignment on labeled pages.
    if page_ref_boost > 0.0:
        boost = float(page_ref_boost)
        for i, new_p in enumerate(new_pages):
            new_ref = normalize_page_ref(new_p.page_ref) if new_p.page_ref else None
            if not new_ref:
                continue
            for j, old_p in enumerate(old_pages):
                old_ref = (
                    normalize_page_ref(old_p.page_ref) if old_p.page_ref else None
                )
                if old_ref and old_ref == new_ref:
                    sim[i, j] = min(1.0, sim[i, j] + boost)
    return sim


def monotonic_align(
    similarity: np.ndarray,
    *,
    gap_penalty: float = 0.30,
    band_width: int | None = None,
) -> list[PageAlignment]:
    """Monotonic alignment of pages given a similarity matrix.

    The similarity matrix is shaped (N_new, N_old).

    We solve a classic sequence alignment / edit-distance style DP that preserves order.
    Each match has cost (1 - similarity). Each gap has constant cost gap_penalty.

    Output is a list of :class:`PageAlignment` operations in document order.
    """
    n_new, n_old = similarity.shape

    # DP cost matrix
    cost = np.full((n_new + 1, n_old + 1), np.inf)
    move = np.zeros((n_new + 1, n_old + 1), dtype=np.int8)
    # move codes: 0=diag(match), 1=up(insert new), 2=left(delete old)

    cost[0, 0] = 0.0
    for i in range(1, n_new + 1):
        cost[i, 0] = cost[i - 1, 0] + gap_penalty
        move[i, 0] = 1
    for j in range(1, n_old + 1):
        cost[0, j] = cost[0, j - 1] + gap_penalty
        move[0, j] = 2

    for i in range(1, n_new + 1):
        for j in range(1, n_old + 1):
            if band_width is not None and abs((i - 1) - (j - 1)) > band_width:
                match_cost = np.inf  # outside allowed band
            else:
                match_cost = cost[i - 1, j - 1] + (
                    1.0 - float(similarity[i - 1, j - 1])
                )
            insert_cost = cost[i - 1, j] + gap_penalty
            delete_cost = cost[i, j - 1] + gap_penalty

            best = match_cost
            best_move = 0
            if insert_cost < best:
                best = insert_cost
                best_move = 1
            if delete_cost < best:
                best = delete_cost
                best_move = 2

            cost[i, j] = best
            move[i, j] = best_move

    # Traceback
    i, j = n_new, n_old
    ops: list[PageAlignment] = []
    while i > 0 or j > 0:
        m = int(move[i, j])
        if i > 0 and j > 0 and m == 0:
            sim = float(similarity[i - 1, j - 1])
            ops.append(
                PageAlignment(
                    old_page_index=j - 1,
                    new_page_index=i - 1,
                    similarity=sim,
                    kind="match",
                )
            )
            i -= 1
            j -= 1
        elif i > 0 and (j == 0 or m == 1):
            ops.append(
                PageAlignment(
                    old_page_index=None,
                    new_page_index=i - 1,
                    similarity=0.0,
                    kind="insert",
                )
            )
            i -= 1
        else:
            ops.append(
                PageAlignment(
                    old_page_index=j - 1,
                    new_page_index=None,
                    similarity=0.0,
                    kind="delete",
                )
            )
            j -= 1

    ops.reverse()
    return ops


def align_pages(
    old_pages: list[PageContent],
    new_pages: list[PageContent],
    *,
    gap_penalty: float = 0.30,
    normalize: bool = True,
    band_width: int | None = None,
    page_ref_boost: float = 0.15,
) -> tuple[list[PageAlignment], np.ndarray]:
    """Convenience wrapper: build similarity matrix then compute monotonic alignment."""
    sim = build_similarity_matrix(
        old_pages,
        new_pages,
        normalize=normalize,
        page_ref_boost=page_ref_boost,
    )
    alignment = monotonic_align(
        sim, gap_penalty=gap_penalty, band_width=band_width
    )
    return alignment, sim


def alignment_to_jsonable(alignment: list[PageAlignment]) -> list[dict[str, Any]]:
    return [asdict(a) for a in alignment]
