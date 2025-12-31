from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable, Sequence, TypeVar, cast

from tqdm.auto import tqdm

T = TypeVar("T")
R = TypeVar("R")


def _resolve_workers(max_workers: int | None, total_tasks: int) -> int:
    """Choose a sensible worker count given the requested limit and workload."""
    if total_tasks <= 0:
        return 0
    if max_workers is None or max_workers <= 0:
        cpu_default = os.cpu_count() or 1
        return max(1, min(cpu_default, total_tasks))
    return max(1, min(max_workers, total_tasks))


def parallel_map(
    func: Callable[[T], R],
    items: Sequence[T] | Iterable[T],
    *,
    max_workers: int | None = None,
    desc: str | None = None,
    leave: bool = False,
) -> list[R]:
    """Run `func` over `items` in parallel while preserving input order."""
    seq = list(items)
    total = len(seq)
    if total == 0:
        return []

    workers = _resolve_workers(max_workers, total)
    results: list[R | None] = [None] * total

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(func, item): idx for idx, item in enumerate(seq)
        }
        for fut in tqdm(
            as_completed(futures),
            total=total,
            desc=desc,
            leave=leave,
        ):
            idx = futures[fut]
            results[idx] = fut.result()

    return cast(list[R], results)
