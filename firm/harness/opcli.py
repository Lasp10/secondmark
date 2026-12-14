"""Call one tool through the operator server and print what the agent would see.

    python -m harness.opcli browser_goto '{"url": "http://127.0.0.1:5071"}'
    python -m harness.opcli think 'Need the LTM window, not just November.'
"""
from __future__ import annotations

import argparse
import json

import requests

BASE = "http://127.0.0.1:8070"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("payload", nargs="?", default="{}")
    ap.add_argument("--agent", default="lead")
    ap.add_argument("--max", type=int, default=6000)
    a = ap.parse_args()
    if a.name in ("think", "says"):
        requests.post(f"{BASE}/note", json={"agent": a.agent, "kind": "thinking" if a.name == "think" else "says",
                                            "text": a.payload}, timeout=30)
        print("noted")
    else:
        r = requests.post(f"{BASE}/call", json={"name": a.name, "input": json.loads(a.payload), "agent": a.agent},
                          timeout=300).json()
        print(("ERROR " if r["error"] else "") + r["content"][: a.max])


if __name__ == "__main__":
    try:
        main()
    except requests.ConnectionError:
        raise SystemExit("operator server is not running (python -m harness.operator)")
