"""Render the instructions an outside operator session works from.

    python -m harness.brief <jid> lead       # lead instructions, tool schemas, progress so far
    python -m harness.brief <jid> reviewer   # reviewer instructions with the submitted pack

The text is the same the API runner gives its agents, so a headless session plays the same role.
"""
from __future__ import annotations

import json
import sys

import yaml

from config import FIRM_NAME, TODAY
from ops import jobs
from ops.pack import as_text
from ops.receipts import Receipts
from ops.runner import ROOT, load_profile, redacted
from tools.registry import LEAD_TOOLS, REVIEWER_TOOLS, SCHEMAS, SUBMIT_PACK, SUBMIT_REVIEW


def _schemas(names):
    by = {s["name"]: s for s in [*SCHEMAS, SUBMIT_PACK, SUBMIT_REVIEW]}
    return json.dumps([by[n] for n in names if n in by], indent=1)


def _progress(jid, limit=400):
    lines = []
    for e in jobs.events(jid):
        if e.get("agent") != "lead":
            continue
        if e.get("kind") == "tool":
            d = e["data"]
            lines.append(f"- called {d['name']} {json.dumps(d['input'])[:200]}")
        elif e.get("kind") == "result":
            d = e["data"]
            lines.append(f"  -> {'ERROR ' if d['error'] else ''}{d['preview'][:limit].replace(chr(10), ' ')}")
    return "\n".join(lines)


def main():
    jid, role = sys.argv[1], sys.argv[2]
    job = jobs.load(jid)
    profile = load_profile(job["client"])
    red = yaml.safe_dump(redacted(profile), sort_keys=False)
    if role == "lead":
        fill = dict(firm=FIRM_NAME, today=TODAY, ticket=json.dumps(job["ticket"], indent=1), profile=red,
                    deliverable=yaml.safe_dump(profile["standing_deliverables"], sort_keys=False))
        print((ROOT / "agents" / "lead.md").read_text().format(**fill))
        print("\n# TOOLS (call each with python -m harness.opcli <name> '<json input>')\n")
        print(_schemas(LEAD_TOOLS))
        print("\n# WORK ALREADY DONE ON THIS JOB (files, ledger and receipts persist; the browser restarted)\n")
        print(_progress(jid))
    else:
        ws = jobs.job_dir(jid)
        pack = json.loads((ws / "work" / "pack.json").read_text())
        rc = Receipts(ws / "work" / "receipts.json")
        print((ROOT / "agents" / "reviewer.md").read_text().format(
            firm=FIRM_NAME, today=TODAY, profile=red, pack=as_text(pack, rc)))
        print("\n# TOOLS (call each with python -m harness.opcli <name> '<json input>' --agent reviewer)\n")
        print(_schemas(REVIEWER_TOOLS))


if __name__ == "__main__":
    main()
