"""Receipts: every number that can appear in a deliverable is produced by code that
read a source file, and remembers exactly which rows it used.

The model can ask for a number. It can never type one into the pack.
"""
from __future__ import annotations

import ast
import json
import operator
import threading
from pathlib import Path

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg}


class Receipts:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.items: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}

    def add(self, label: str, value: float, method: str, sources: list[dict] | None = None,
            inputs: list[str] | None = None, unit: str = "usd") -> str:
        with self._lock:
            rid = f"R{len(self.items) + 1}"
            self.items[rid] = {"id": rid, "label": label, "value": float(value), "unit": unit, "method": method,
                               "sources": sources or [], "inputs": inputs or []}
            self.path.write_text(json.dumps(self.items, indent=1, default=str))
            return rid

    def get(self, rid: str) -> dict:
        if rid not in self.items:
            raise KeyError(f"Unknown receipt {rid}")
        return self.items[rid]

    def combine(self, label: str, expression: str, unit: str = "usd") -> tuple[str, float]:
        """Arithmetic over receipt ids, e.g. 'R3 + R7 - R9' or '(R2 - R4) / R5'."""
        used: list[str] = []

        def ev(node):
            if isinstance(node, ast.Expression):
                return ev(node.body)
            if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
                return _OPS[type(node.op)](ev(node.left), ev(node.right))
            if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
                return _OPS[type(node.op)](ev(node.operand))
            if isinstance(node, ast.Name):
                used.append(node.id)
                return self.get(node.id)["value"]
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            raise ValueError("Only receipt ids, numbers and + - * / ( ) are allowed")

        value = ev(ast.parse(expression, mode="eval"))
        return self.add(label, value, f"= {expression}", inputs=used, unit=unit), value

    def trace(self, rid: str, depth: int = 0) -> list[dict]:
        """The full chain behind a number, down to source rows."""
        r = self.get(rid)
        out = [{**r, "depth": depth}]
        for i in r["inputs"]:
            out += self.trace(i, depth + 1)
        return out


def fmt(value: float, unit: str, style: str | None = None) -> str:
    style = style or {"usd": "$", "ratio": "x", "pct": "%", "count": "n"}.get(unit, "$")
    if style == "$m":
        return f"${value / 1e6:,.1f}M"
    if style == "$k":
        return f"${value / 1e3:,.0f}K"
    if style == "$":
        return f"${value:,.0f}" if value >= 0 else f"(${-value:,.0f})"
    if style == "x":
        return f"{value:.2f}x"
    if style == "%":
        return f"{value * 100:.1f}%"
    if style == "n":
        return f"{value:,.0f}"
    return f"{value:,.2f}"
