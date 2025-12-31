"""pdf_layout_diff

Backend PoC for comparing guideline-like PDFs.

This package intentionally avoids importing heavy modules at import-time.
Use `from pdf_layout_diff.pipeline import run_diff` if you want an explicit import,
or simply call `pdf_layout_diff.run_diff(...)` which is lazily loaded.
"""

from __future__ import annotations

__version__ = "0.2.0"


def __getattr__(name: str):  # pragma: no cover
    if name == "run_diff":
        from .pipeline import run_diff

        return run_diff
    raise AttributeError(name)


__all__ = ["__version__", "run_diff"]
