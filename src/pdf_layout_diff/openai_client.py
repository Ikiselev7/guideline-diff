from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Iterable

from openai import OpenAI

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# JSON Schemas
# ---------------------------------------------------------------------------
METADATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "guideline_title": {"type": ["string", "null"]},
        "version_label": {"type": ["string", "null"]},
        "release_date": {"type": ["string", "null"]},
    },
    "required": ["guideline_title", "version_label", "release_date"],
    "additionalProperties": False,
}

UPDATE_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "description": {"type": ["string", "null"]},
        "updated_page_ref": {"type": ["string", "null"]},
    },
    "required": ["description", "updated_page_ref"],
    "additionalProperties": False,
}

UPDATES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "updates": {
            "type": "array",
            "items": UPDATE_ITEM_SCHEMA,
        },
        "updated_page_refs": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["updates", "updated_page_refs"],
    "additionalProperties": False,
}

CITATION_OBJECT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "page_ref": {"type": ["string", "null"]},
        "page_index": {"type": ["integer", "string", "null"]},
        "quote": {"type": ["string", "null"]},
    },
    "required": ["page_ref", "page_index", "quote"],
    "additionalProperties": False,
}

CITATION_SCHEMA: dict[str, Any] = {
    # Allow null or a single citation object (array form removed to satisfy strict schema validation).
    "type": ["null", "object"],
    "properties": CITATION_OBJECT_SCHEMA["properties"],
    "required": CITATION_OBJECT_SCHEMA["required"],
    "additionalProperties": False,
}

PAGE_SIDE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "page_ref": {"type": ["string", "null"]},
        "page_index": {"type": ["integer", "string", "null"]},
        # Keep structure loosely defined but avoid object schemas to satisfy strict mode requirements.
        "structure": {"type": ["string", "null"]},
    },
    "required": ["page_ref", "page_index", "structure"],
    "additionalProperties": False,
}

CHANGE_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": ["string", "null"]},
        "old_citation": CITATION_SCHEMA,
        "new_citation": CITATION_SCHEMA,
        "interpretation": {"type": ["string", "null"]},
        "therapy_type": {"type": ["string", "null"]},
        "therapy_line": {"type": ["string", "null"]},
        "drugs": {"type": "array", "items": {"type": "string"}},
        "assets": {"type": "array", "items": {"type": "string"}},
        "discussion_refs": {"type": "array", "items": {"type": "string"}},
        "confidence": {
            "type": ["number", "null"],
            "minimum": 0,
            "maximum": 1,
        },
    },
    "required": [
        "summary",
        "old_citation",
        "new_citation",
        "interpretation",
        "therapy_type",
        "therapy_line",
        "drugs",
        "assets",
        "discussion_refs",
        "confidence",
    ],
    "additionalProperties": False,
}

PAGE_CHANGES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "old": PAGE_SIDE_SCHEMA,
        "new": PAGE_SIDE_SCHEMA,
        "changes": {
            "type": "array",
            "items": CHANGE_ITEM_SCHEMA,
        },
    },
    "required": ["old", "new", "changes"],
    "additionalProperties": False,
}


class OpenAIClient:
    """Thin wrapper around the OpenAI Python SDK.

    This class centralises:
    - Model selection
    - API key configuration
    - Common prompting patterns (JSON-schema structured responses)

    It is deliberately small so it can be mocked in tests.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gpt-4.1-mini",
        cache_dir: str | Path | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Please export it or pass api_key explicitly."
            )
        self.model = model or os.environ.get("PDF_LAYOUT_DIFF_MODEL", "gpt-4.1-mini")
        self.cache_dir = self._resolve_cache_dir(cache_dir)
        self._client = OpenAI(api_key=self.api_key)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _b64_png(image_bytes: bytes) -> str:
        return base64.b64encode(image_bytes).decode("ascii")

    @staticmethod
    def _prompt_preview(messages: list[dict[str, Any]], limit: int = 50) -> str:
        text_parts: list[str] = []
        for message in messages:
            content = message.get("content")
            if isinstance(content, str):
                text_parts.append(content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        text = part.get("text")
                        if text:
                            text_parts.append(text)
        combined = " ".join(text_parts).replace("\n", " ").strip()
        if len(combined) <= limit:
            return combined
        return combined[:limit] + "..."

    @staticmethod
    def _usage_to_dict(usage: Any) -> Any:
        if usage is None:
            return None

        for attr in ("model_dump", "to_dict"):
            fn = getattr(usage, attr, None)
            if callable(fn):
                try:
                    return fn()
                except Exception:
                    continue

        try:
            return dict(usage)
        except Exception:
            return usage

    def _resolve_cache_dir(self, cache_dir: str | Path | None) -> Path | None:
        """Resolve the cache directory, allowing env overrides and disablement."""
        value: str | Path | None = cache_dir
        if value is None:
            value = os.environ.get("PDF_LAYOUT_DIFF_CACHE_DIR", ".cache/openai")

        if isinstance(value, str):
            if value.strip() == "":
                return None
            path = Path(value)
        else:
            path = value

        return path.expanduser()

    @staticmethod
    def _json_default(value: Any) -> Any:
        if isinstance(value, (bytes, bytearray)):
            return base64.b64encode(value).decode("ascii")
        if isinstance(value, Path):
            return str(value)
        return repr(value)

    @staticmethod
    def _response_to_dict(resp: Any) -> Any:
        if resp is None or isinstance(
            resp, (dict, list, str, int, float, bool, type(None))
        ):
            return resp

        for attr in ("model_dump", "to_dict"):
            fn = getattr(resp, attr, None)
            if callable(fn):
                try:
                    return fn()
                except Exception:
                    continue

        for attr in ("model_dump_json",):
            fn = getattr(resp, attr, None)
            if callable(fn):
                try:
                    return json.loads(fn())
                except Exception:
                    continue

        try:
            return dict(resp)
        except Exception:
            return resp

    def _hash_request(self, payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=self._json_default,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _cache_key_and_path(
        self, payload: dict[str, Any], *, create_dir: bool = False
    ) -> tuple[str | None, Path | None]:
        if self.cache_dir is None:
            return None, None
        cache_hash = self._hash_request(payload)
        cache_path = self.cache_dir / f"{cache_hash}.json"
        if create_dir:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
        return cache_hash, cache_path

    def _cache_lookup(
        self, payload: dict[str, Any]
    ) -> tuple[Any | None, str | None, Path | None]:
        cache_hash, cache_path = self._cache_key_and_path(payload, create_dir=False)
        if cache_hash is None or cache_path is None:
            return None, None, None
        if not cache_path.exists():
            return None, cache_hash, cache_path
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            logger.info("OpenAI cache hit (hash=%s)", cache_hash)
            return cached.get("result"), cache_hash, cache_path
        except Exception as exc:
            logger.warning("Failed to read OpenAI cache file %s: %s", cache_path, exc)
            return None, cache_hash, cache_path

    def _cache_store(
        self,
        payload: dict[str, Any],
        response: Any,
        result: Any,
        *,
        cache_hash: str | None = None,
        cache_path: Path | None = None,
        duration: float | None = None,
    ) -> None:
        if cache_hash is None or cache_path is None:
            cache_hash, cache_path = self._cache_key_and_path(
                payload, create_dir=True
            )
        elif cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
        if cache_hash is None or cache_path is None:
            return

        record = {
            "request_hash": cache_hash,
            "request": payload,
            "response": self._response_to_dict(response),
            "result": result,
            "cached_at": time.time(),
        }
        if duration is not None:
            record["duration_s"] = duration

        tmp_path = cache_path.with_name(cache_path.name + ".tmp")
        try:
            tmp_path.write_text(
                json.dumps(
                    record, indent=2, ensure_ascii=True, default=self._json_default
                ),
                encoding="utf-8",
            )
            os.replace(tmp_path, cache_path)
        except Exception as exc:
            logger.warning("Failed to write OpenAI cache file %s: %s", cache_path, exc)

    def _log_request(
        self, *, messages: list[dict[str, Any]], duration_s: float, usage: Any
    ) -> None:
        usage_dict = self._usage_to_dict(usage)
        logger.info(
            "OpenAI request model=%s duration=%.2fs prompt_preview=%r usage=%s",
            self.model,
            duration_s,
            self._prompt_preview(messages),
            usage_dict,
        )

    def _chat_json(
        self,
        messages: list[dict[str, Any]],
        *,
        schema: dict[str, Any],
        schema_name: str,
    ) -> dict[str, Any]:
        request_payload = {
            "kind": "chat_json",
            "model": self.model,
            "messages": messages,
            "schema_name": schema_name,
            "schema": schema,
        }
        cached, cache_hash, cache_path = self._cache_lookup(request_payload)
        if cached is not None:
            return cached

        start_time = time.perf_counter()
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "schema": schema,
                    "strict": True,
                },
            },
        )
        duration = time.perf_counter() - start_time
        self._log_request(
            messages=messages, duration_s=duration, usage=getattr(resp, "usage", None)
        )
        message = resp.choices[0].message
        parsed = getattr(message, "parsed", None)
        if parsed is None:
            content = message.content
            if not content:
                raise RuntimeError("Empty response from OpenAI.")
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as e:
                raise RuntimeError(
                    f"OpenAI did not return valid JSON: {e}\nRaw: {content}"
                ) from e

        self._cache_store(
            request_payload,
            resp,
            parsed,
            cache_hash=cache_hash,
            cache_path=cache_path,
            duration=duration,
        )
        return parsed

    def _chat_text(self, messages: list[dict[str, Any]]) -> str:
        request_payload = {
            "kind": "chat_text",
            "model": self.model,
            "messages": messages,
        }
        cached, cache_hash, cache_path = self._cache_lookup(request_payload)
        if cached is not None:
            return cached

        start_time = time.perf_counter()
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
        )
        duration = time.perf_counter() - start_time
        self._log_request(
            messages=messages, duration_s=duration, usage=getattr(resp, "usage", None)
        )
        content = resp.choices[0].message.content
        if not content:
            raise RuntimeError("Empty response from OpenAI.")
        self._cache_store(
            request_payload,
            resp,
            content,
            cache_hash=cache_hash,
            cache_path=cache_path,
            duration=duration,
        )
        return content

    # ------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------
    def extract_document_metadata(
        self,
        *,
        page_text: str,
        image_bytes: bytes,
        user_prompt: str | None = None,
    ) -> dict[str, Any]:
        """Extract guideline title + version info from the first page (text + image)."""
        base_prompt = (
            "You are extracting metadata from the first page of a clinical guideline PDF. "
            "Return ONLY JSON with keys:\n"
            "- guideline_title: string | null\n"
            "- version_label: string | null (example: 'Version 3.2020')\n"
            "- release_date: string | null (free-form text date if present)\n\n"
            "Rules:\n"
            "- Prefer what you see on the page image if text extraction is messy.\n"
            "- Do not guess; if not present, use null.\n"
            "- Output must be valid JSON only."
        )
        if user_prompt:
            base_prompt += "\n\nUser instructions:\n" + user_prompt

        img_b64 = self._b64_png(image_bytes)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": "You return strict JSON only."},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": base_prompt + "\n\nPAGE TEXT:\n" + page_text,
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{img_b64}"},
                    },
                ],
            },
        ]

        return self._chat_json(
            messages, schema=METADATA_SCHEMA, schema_name="document_metadata"
        )

    # ------------------------------------------------------------------
    # Updates section extraction
    # ------------------------------------------------------------------
    def extract_updates(
        self,
        *,
        pages_text: list[str],
        page_images: list[bytes],
        user_prompt: str | None = None,
    ) -> dict[str, Any]:
        """Extract structured updates from the guideline "Updates" section.

        The input typically contains a handful of pages.
        """
        base_prompt = (
            "You are extracting the 'Updates' section from a clinical guideline PDF. "
            "You will receive the text + image for one or more consecutive pages from the Updates section.\n\n"
            "Return ONLY valid JSON with keys:\n"
            "- updates: array of update items\n"
            "- updated_page_refs: array of strings (deduplicated)\n\n"
            "Each update item must include:\n"
            "- description: string (one-sentence or bullet-style summary)\n"
            "- updated_page_ref: string | null (single page id like 'NSCL-19', 'PREV-1', or 'NSCL-I 1 of 2')\n\n"
            "Rules:\n"
            "- Do NOT invent page ids. Only extract ids that appear on the pages.\n"
            "- Keep page ids exactly as written, preserving prefixes and numbers/roman numerals.\n"
            "- Each update item should reference at most ONE page id.\n"
            "- Output JSON only (no markdown)."
        )
        if user_prompt:
            base_prompt += "\n\nUser instructions:\n" + user_prompt

        content: list[dict[str, Any]] = [{"type": "text", "text": base_prompt}]
        for i, (t, img) in enumerate(
            zip(pages_text, page_images, strict=False), start=1
        ):
            img_b64 = self._b64_png(img)
            content.append(
                {"type": "text", "text": f"\n\n--- UPDATES PAGE {i} TEXT ---\n{t}"}
            )
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{img_b64}"},
                }
            )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": "You return strict JSON only."},
            {"role": "user", "content": content},
        ]

        return self._chat_json(
            messages, schema=UPDATES_SCHEMA, schema_name="updates_extraction"
        )

    # ------------------------------------------------------------------
    # Page-level change extraction
    # ------------------------------------------------------------------
    def extract_page_changes(
        self,
        *,
        old_page_text: str,
        old_image_bytes: bytes | None,
        new_page_text: str,
        new_image_bytes: bytes | None,
        discussion_context: list[dict[str, Any]] | None = None,
        user_prompt: str | None = None,
    ) -> dict[str, Any]:
        """Extract structured changes between an old and new page.

        The model receives BOTH page images and BOTH extracted texts.
        """
        discussion_context = discussion_context or []

        base_prompt = (
            "You are comparing two versions of the SAME guideline page (old vs new). "
            "The pages may include tables, nested lists, and flowcharts. "
            "Your job is to extract a STRUCTURED diff with citations.\n\n"
            "Return ONLY valid JSON with keys:\n"
            "- old: { page_ref: string|null, page_index: integer|null, structure: string|null }\n"
            "- new: { page_ref: string|null, page_index: integer|null, structure: string|null }\n"
            "- changes: array of change items\n\n"
            "Structure guidance (for old/new.structure):\n"
            "- Provide a brief JSON-like string that sketches the hierarchy (blocks, lists, tables) if helpful; otherwise null.\n\n"
            "Each change item must include:\n"
            "- summary: string\n"
            "- old_citation: {page_ref, page_index, quote} | null\n"
            "- new_citation: {page_ref, page_index, quote} | null\n"
            "- interpretation: string | null (why this matters clinically)\n"
            "- therapy_type: string | null (e.g., immunotherapy, chemotherapy, targeted therapy, surgery, radiation, supportive care)\n"
            "- therapy_line: string | null (e.g., 1L, 2L, adjuvant, neoadjuvant, maintenance, refractory)\n"
            "- drugs: array of strings\n"
            "- assets: array of strings (e.g., 'flowchart', 'table', 'footnote', 'algorithm box')\n"
            "- discussion_refs: array of strings (e.g., ['MS-15']) if relevant\n"
            "- confidence: number between 0 and 1\n\n"
            "Citation rules:\n"
            "- The quote fields MUST be short verbatim snippets copied from the provided page text (not paraphrases).\n"
            "- If you cannot find a verbatim snippet in the text, set quote to null.\n\n"
            "Do not invent content. Do not reference information outside of the provided pages and discussion context."
        )
        if user_prompt:
            base_prompt += "\n\nUser instructions:\n" + user_prompt

        content: list[dict[str, Any]] = [{"type": "text", "text": base_prompt}]

        # Old page
        content.append(
            {
                "type": "text",
                "text": "\n\n--- OLD PAGE TEXT ---\n" + (old_page_text or ""),
            }
        )
        if old_image_bytes is not None:
            old_b64 = self._b64_png(old_image_bytes)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{old_b64}"},
                }
            )

        # New page
        content.append(
            {
                "type": "text",
                "text": "\n\n--- NEW PAGE TEXT ---\n" + (new_page_text or ""),
            }
        )
        if new_image_bytes is not None:
            new_b64 = self._b64_png(new_image_bytes)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{new_b64}"},
                }
            )

        # Optional discussion context (text only to reduce cost; images can be added later)
        if discussion_context:
            ctx_lines = []
            for ctx in discussion_context:
                page_ref = ctx.get("page_ref")
                page_index = ctx.get("page_index")
                doc_label = ctx.get("doc")
                txt = ctx.get("text") or ""
                header = f"[DISCUSSION {page_ref} page_index={page_index}"
                if doc_label:
                    header += f" doc={doc_label}"
                header += "]"
                ctx_lines.append(f"\n{header}\n{txt}")
            content.append(
                {
                    "type": "text",
                    "text": "\n\n--- DISCUSSION CONTEXT ---\n" + "\n".join(ctx_lines),
                }
            )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": "You return strict JSON only."},
            {"role": "user", "content": content},
        ]

        return self._chat_json(
            messages, schema=PAGE_CHANGES_SCHEMA, schema_name="page_changes"
        )

    # ------------------------------------------------------------------
    # Summarisation
    # ------------------------------------------------------------------
    def summarize_change_reports(
        self,
        change_reports: Iterable[dict[str, Any]],
        *,
        user_prompt: str | None = None,
    ) -> str:
        """Summarise a set of PageChangeReports into a clinician-friendly narrative."""
        base_prompt = (
            "You are summarising differences between two versions of a clinical guideline. "
            "You will receive concise change summaries extracted from page pairs. "
            "Each entry will include a change `summary` and may include an `interpretation` plus optional page references "
            "(`page_ref`, `new_page_index`, `old_page_index`). Ignore any raw metadata that may also be present.\n\n"
            "Write a concise clinician-focused summary that highlights clinically meaningful changes. "
            "Group by therapy line / setting when possible. Use bullet points. "
            "Do not repeat boilerplate. If uncertainty exists, note it briefly."
        )
        if user_prompt:
            base_prompt += "\n\nUser instructions:\n" + user_prompt

        payload = json.dumps(list(change_reports), indent=2)
        messages = [
            {"role": "system", "content": "You summarise clinical guideline diffs."},
            {
                "role": "user",
                "content": base_prompt + "\n\nCHANGE REPORTS JSON:\n" + payload,
            },
        ]
        return self._chat_text(messages)
