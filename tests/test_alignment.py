from __future__ import annotations

import numpy as np

from pdf_layout_diff.alignment import monotonic_align


def test_monotonic_align_handles_delete_prefix() -> None:
    # new has 2 pages, old has 3 pages; old[0] is extra.
    sim = np.array(
        [
            [0.1, 0.9, 0.0],
            [0.0, 0.1, 0.9],
        ],
        dtype=float,
    )

    alignment = monotonic_align(sim, gap_penalty=0.3)

    # Expect 3 operations: delete old0, then two matches
    kinds = [a.kind for a in alignment]
    assert kinds.count("delete") == 1
    assert kinds.count("match") == 2

    # The matches should be (new0->old1) and (new1->old2)
    matches = [a for a in alignment if a.kind == "match"]
    assert matches[0].new_page_index == 0
    assert matches[0].old_page_index == 1
    assert matches[1].new_page_index == 1
    assert matches[1].old_page_index == 2
