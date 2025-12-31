# PDF Guideline Diff PoC (Python)

PoC backend for comparing two guideline-like PDFs with:

- **TOC extraction** from PDF outline (pypdf)
- **Page alignment** using rapidfuzz similarity + a cdist-built distance matrix
- **Updates section parsing** (GPT, text + page images)
- **Layout-aware page comparison** (GPT, text + page images), only on pages detected as changed
- **Summarisation** of extracted change items (GPT)

## Quick start

### Option A — Poetry (recommended)

```bash
# Ensure Poetry is using Python 3.12
poetry env use python3.12
poetry install --with dev

export OPENAI_API_KEY="sk-..."
export PDF_LAYOUT_DIFF_MODEL="gpt-4.1-mini"

poetry run pdf-layout-diff diff /path/to/A.pdf /path/to/B.pdf --output-dir output
```

### Option B — venv + pip

```bash
python -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements-dev.txt
pip install -e .

export OPENAI_API_KEY="sk-..."
export PDF_LAYOUT_DIFF_MODEL="gpt-4.1-mini"

python -m pdf_layout_diff.cli diff /path/to/A.pdf /path/to/B.pdf --output-dir output
```

## Running tests and linters

```bash
pytest
ruff check src tests
black --check src tests
mypy src
```

Helper scripts:

```bash
./scripts/test.sh
./scripts/format.sh
```

## Output

The pipeline writes structured artifacts under the output directory (JSON + rendered page images).
These artifacts are intended to be consumed later by a web UI for visualisation.

See `AGENTS.md` for the detailed design, tasks, and coding-agent guidance.
