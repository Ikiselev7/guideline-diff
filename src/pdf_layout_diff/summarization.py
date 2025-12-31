from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any, Iterable

from .models import PageChangeReport
from .openai_client import OpenAIClient


def summarize_change_reports(
    change_reports: Iterable[Any] | Iterable[PageChangeReport],
    *,
    client: OpenAIClient,
    user_prompt: str | None = None,
) -> str:
    """Summarise extracted change reports with GPT.

    Accepts either full PageChangeReport objects or pre-serialised dicts.
    """
    payload = [
        asdict(r) if is_dataclass(r) else r for r in change_reports
    ]
    return client.summarize_change_reports(payload, user_prompt=user_prompt)


def attach_summary_text(
    summary_json: dict[str, Any], text: str | None
) -> dict[str, Any]:
    summary_json["summary_text"] = text
    return summary_json
