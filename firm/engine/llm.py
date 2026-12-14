"""Thin wrapper around the Claude API. Every Claude call in the demo goes through here.

If no API credential is available the demo still runs: callers fall back to a
deterministic template, and the activity log says so.
"""
from __future__ import annotations

import os
from typing import TypeVar

from pydantic import BaseModel

from config import MODEL

T = TypeVar("T", bound=BaseModel)
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def parse(system: str, prompt: str, schema: type[T], effort: str = "medium", max_tokens: int = 16000) -> T:
    """Ask Claude for a structured answer that validates against `schema`."""
    import anthropic

    client = anthropic.Anthropic()
    resp = client.beta.messages.parse(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_format=schema,
        thinking={"type": "adaptive"},
        output_config={"effort": effort},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    if resp.parsed_output is None:
        raise RuntimeError(f"No structured output (stop_reason={resp.stop_reason})")
    return resp.parsed_output
