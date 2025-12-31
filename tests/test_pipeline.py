from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from pdf_layout_diff.config import Settings
from pdf_layout_diff.models import (
    ChangeItem,
    DocumentMetadata,
    PageAlignment,
    PageChangeReport,
    PageContent,
)
from pdf_layout_diff.pipeline import run_diff


def _page(doc: str, idx: int, text: str) -> PageContent:
    return PageContent(doc_id=doc, page_index=idx, text=text, text_hash=str(idx))


def test_pipeline_writes_summary_json(tmp_path: Path, monkeypatch) -> None:
    pdf_a = tmp_path / "a.pdf"
    pdf_b = tmp_path / "b.pdf"
    pdf_a.write_bytes(b"%PDF-1.4\n%mock\n")
    pdf_b.write_bytes(b"%PDF-1.4\n%mock\n")

    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.extract_text_per_page",
        lambda path, doc_id=None: [_page(str(path), 0, "A"), _page(str(path), 1, "B")],
    )
    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.extract_outline_toc",
        lambda path: [],
    )
    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.extract_links",
        lambda path: {},
    )

    meta_old = DocumentMetadata(
        version_label="Version 1.2020", version_sort_key=(2020, 1)
    )
    meta_new = DocumentMetadata(
        version_label="Version 2.2020", version_sort_key=(2020, 2)
    )

    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.extract_document_metadata",
        lambda pdf_path, first_page_text, output_dir, client, render_dpi, user_prompt=None: (
            meta_old if pdf_path == pdf_a else meta_new
        ),
    )

    alignment = [
        PageAlignment(old_page_index=0, new_page_index=0, similarity=1.0, kind="match"),
        PageAlignment(old_page_index=1, new_page_index=1, similarity=0.5, kind="match"),
    ]
    sim = np.array([[1.0, 0.2], [0.2, 0.5]], dtype=float)

    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.align_pages",
        lambda old_pages, new_pages, gap_penalty, normalize: (alignment, sim),
    )

    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.extract_updates_section",
        lambda *args, **kwargs: None,
    )

    dummy_report = PageChangeReport(
        old_page_index=1,
        new_page_index=1,
        old_page_ref=None,
        new_page_ref=None,
        similarity=0.5,
        changes=[ChangeItem(summary="Updated guidance", interpretation="Clinical impact")],
    )

    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.extract_page_changes",
        lambda **kwargs: dummy_report,
    )

    monkeypatch.setattr(
        "pdf_layout_diff.pipeline.summarize_change_reports",
        lambda change_reports, client, user_prompt=None: "summary",
    )

    # Avoid creating a real OpenAI client
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr("pdf_layout_diff.pipeline.OpenAIClient", FakeClient)

    settings = Settings.from_env()
    out_dir = tmp_path / "out"
    res = run_diff(pdf_a, pdf_b, out_dir, settings=settings, use_gpt=True)

    assert (out_dir / "summary.json").exists()
    payload = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert payload["old_pdf"].endswith("a.pdf")
    assert payload["new_pdf"].endswith("b.pdf")
    assert payload["num_change_reports"] == 1
    assert res.summary_text == "summary"
