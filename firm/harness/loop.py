"""The agent loop. The model chooses the next tool; we run it and hand back the result.

No fixed sequence of steps lives here. The loop stops when the agent calls its
finish tool and that call is accepted, or when a budget runs out.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from config import MAX_COST_USD
from harness.models import Claude
from tools.registry import BY_NAME, Toolbox


@dataclass
class AgentResult:
    finished: bool
    steps: int
    reason: str
    messages: list


def run_agent(model: Claude, system: str, messages: list, toolbox: Toolbox, tool_names: list[str],
              finish_tool: str, trace: Callable, max_steps: int, agent: str) -> AgentResult:
    tools = [BY_NAME[n] for n in tool_names]
    nudges = 0
    for step in range(1, max_steps + 1):
        if model.usage.cost > MAX_COST_USD:
            return AgentResult(False, step, f"spend cap of ${MAX_COST_USD:.0f} reached", messages)
        resp = model.step(system, messages, tools)
        messages.append({"role": "assistant", "content": resp.content})
        for block in resp.content:
            if block.type == "thinking" and getattr(block, "thinking", ""):
                trace(agent, "thinking", block.thinking)
            elif block.type == "text" and block.text.strip():
                trace(agent, "says", block.text)
        calls = [b for b in resp.content if b.type == "tool_use"]
        if not calls:
            if resp.stop_reason == "max_tokens":
                messages.append({"role": "user", "content": "Continue."})
                continue
            nudges += 1
            if nudges > 3:
                return AgentResult(False, step, "agent stopped without finishing", messages)
            messages.append({"role": "user", "content": f"Keep going. You finish only by calling {finish_tool}."})
            continue
        results, finished = [], False
        for c in calls:
            trace(agent, "tool", {"name": c.name, "input": c.input, "says": toolbox.describe(c.name, c.input)})
            content, is_error = toolbox.call(c.name, c.input)
            preview = content if isinstance(content, str) else "[image]"
            trace(agent, "result", {"name": c.name, "error": is_error, "preview": preview[:1500]})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": content, "is_error": is_error})
            if c.name == finish_tool and not is_error and isinstance(content, str) and not content.startswith("REJECTED"):
                finished = True
        messages.append({"role": "user", "content": results})
        if finished:
            return AgentResult(True, step, "finished", messages)
    return AgentResult(False, max_steps, "step limit reached", messages)
