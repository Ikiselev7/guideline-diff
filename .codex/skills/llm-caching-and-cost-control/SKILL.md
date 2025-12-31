---
name: "Cache multimodal GPT calls and control cost/performance"
description: "Use when you implement GPT calls for page parsing/diffing and need deterministic caching, retries, and token/image size controls for performance."
---

# Cache multimodal GPT calls + cost controls

## Goal

LLM calls are the most expensive part of the pipeline. This skill ensures:
- calls are only made when necessary (diff gate)
- requests/responses are cached on disk (or SQLite)
- retries are safe and idempotent
- image sizes are capped
- prompts are versioned to avoid stale cache bugs

## When to use

- Whenever you add a new GPT step:
  - metadata extraction
  - updates parsing
  - page structure parsing
  - page diff extraction
  - summarization

## Inputs

- request payload (prompt + model + inputs)
- prompt_version string
- deterministic hash function

## Outputs

- cached JSON response
- cache index (sqlite or filesystem)

## Procedure

1. Canonicalize inputs for hashing:
   - normalize text whitespace
   - image: hash bytes (or stable thumbnail hash)
   - include model name + prompt_version + temperature

2. Cache key:
   - `sha256(canonical_payload)`

3. Storage:
   - filesystem: `cache/llm/<key>.json`
   - or sqlite table: `(key TEXT PRIMARY KEY, response_json TEXT, created_at, meta_json)`

4. Retry policy:
   - exponential backoff
   - never retry non-retryable errors (400s)
   - cap attempts (e.g., 3)

5. Guardrails:
   - skip GPT if similarity > threshold
   - cap max pages per run
   - cap image dimensions and JPEG quality

## Repo pointers

- `src/pdf_layout_diff/openai_client.py` — add caching layer here
- `src/pdf_layout_diff/config.py` — centralize thresholds + max limits

## Tests

- Unit: same input yields same cache key.
- Unit: prompt_version change invalidates cache.
