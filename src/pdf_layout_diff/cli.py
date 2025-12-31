from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .config import Settings
from .pipeline import run_diff


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf-layout-diff",
        description="Guideline-oriented PDF diff PoC (TOC + alignment + GPT).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    diff_parser = subparsers.add_parser(
        "diff",
        help="Compare two PDFs (order is auto-detected when GPT is enabled)",
    )
    diff_parser.add_argument("pdf_a", type=Path, help="Path to PDF A")
    diff_parser.add_argument("pdf_b", type=Path, help="Path to PDF B")
    diff_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for artifacts (default: output)",
    )
    diff_parser.add_argument(
        "--no-gpt",
        action="store_true",
        help="Skip OpenAI calls (no version detection, no updates parsing, no AI change extraction)",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    parser = _build_parser()
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    use_gpt = not bool(args.no_gpt)

    result = run_diff(
        pdf_a=args.pdf_a,
        pdf_b=args.pdf_b,
        output_dir=args.output_dir,
        settings=settings,
        use_gpt=use_gpt,
    )

    num_changed = sum(1 for d in result.page_diffs if d.has_diff)

    print(f"Old PDF: {result.old_path}")
    print(f"New PDF: {result.new_path}")
    print(f"Compared {len(result.page_diffs)} aligned page ops.")
    print(f"Changed page ops: {num_changed}.")
    print(f"Artifacts written to: {args.output_dir}")
    print(f"Summary JSON: {args.output_dir / 'summary.json'}")
    if use_gpt and result.summary_text:
        print("\n--- AI Summary (truncated) ---")
        print(result.summary_text[:1000])
        if len(result.summary_text) > 1000:
            print("... [truncated]")


if __name__ == "__main__":  # pragma: no cover
    main()
