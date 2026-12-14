"""Model adapter. The only file that knows which AI provider we use.

To switch providers or run a self-hosted model, write another class with the same
two methods (step, parse) and point config.MODEL at it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TypeVar

from pydantic import BaseModel

from config import MODEL

T = TypeVar("T", bound=BaseModel)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PRICE_IN, PRICE_OUT, PRICE_CACHE_READ = 4.0 / 1e6, 20.0 / 1e6, 0.20 / 1e6


class ModelRefused(RuntimeError):
    pass


@dataclass
class Usage:
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    calls: int = 0
    by_model: dict = field(default_factory=dict)

    def add(self, u, model: str):
        self.calls += 1
        self.input += u.input_tokens or 0
        self.output += u.output_tokens or 0
        self.cache_read += getattr(u, "cache_read_input_tokens", 0) or 0
        self.cache_write += getattr(u, "cache_creation_input_tokens", 0) or 0
        self.by_model[model] = self.by_model.get(model, 0) + 1

    @property
    def cost(self) -> float:
        return ((self.input + self.cache_write * 1.25) * PRICE_IN + self.output * PRICE_OUT
                + self.cache_read * PRICE_CACHE_READ)


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


class Claude:
    def __init__(self, effort: str = "high", usage: Usage | None = None):
        import anthropic

        self.client = anthropic.Anthropic(max_retries=5, timeout=600)
        self.effort = effort
        self.usage = usage or Usage()

    def step(self, system: str, messages: list, tools: list[dict], max_tokens: int = 16000):
        resp = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            tools=tools,
            thinking={"type": "adaptive", "display": "summarized"},
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        self.usage.add(resp.usage, getattr(resp, "model", MODEL))
        if resp.stop_reason == "refusal":
            raise ModelRefused(f"Model declined: {getattr(resp, 'stop_details', None)}")
        return resp

    def parse(self, system: str, prompt: str, schema: type[T], max_tokens: int = 8000) -> T:
        resp = self.client.beta.messages.parse(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        self.usage.add(resp.usage, getattr(resp, "model", MODEL))
        if resp.stop_reason == "refusal":
            raise ModelRefused("Model declined this request")
        if resp.parsed_output is None:
            raise RuntimeError(f"No structured output (stop_reason={resp.stop_reason})")
        return resp.parsed_output
