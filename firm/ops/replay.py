"""Export a job as a self-contained replay: a player page, the step log and every screen.

    python -m ops.replay <job_id> <out_dir>

The output folder can be hosted anywhere as static files.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from config import FIRM_NAME  # noqa: E402
from ops import jobs  # noqa: E402

PLAYER = ROOT / "web" / "replay.html"
LABEL = {"lead": "Associate agent", "reviewer": "Reviewer agent", "gates": "Gates", "system": "Firm",
         "outbox": "Outbox", "cpa": "CPA", "browser": "Browser"}


def export(jid: str, out: Path) -> dict:
    job = jobs.load(jid)
    ws = jobs.job_dir(jid)
    (out / "screens").mkdir(parents=True, exist_ok=True)
    steps, screen = [], None
    for e in jobs.events(jid):
        k, d = e["kind"], e["data"]
        if k == "screen":
            name = Path(d["file"]).stem + ".jpg"
            dest = out / "screens" / name
            if not dest.exists():
                im = Image.open(ws / d["file"]).convert("RGB")
                im.thumbnail((1200, 1200))
                im.save(dest, "JPEG", quality=72)
            screen = {"src": f"screens/{name}", "url": d["url"]}
            if steps and steps[-1]["kind"] == "tool" and not steps[-1].get("own_screen"):
                steps[-1].update(screen=screen, own_screen=True)
            continue
        text = None
        if k == "tool" and d["name"] != "report_progress":
            text = d["says"]
        elif k == "result" and d["error"]:
            k, text = "error", d["preview"][:300]
        elif k in ("thinking", "says", "progress", "stage"):
            text = d
        elif k == "rejected":
            text = "Gates rejected the pack: " + "; ".join(d)
        elif k == "draft":
            text = f"Drafted email to {d['to']}: {d['subject']}\n\n{d['body']}"
        elif k == "sent":
            text = f"Email released by {d['released_by']} and sent to {d['to']}"
        elif k == "approved":
            text = f"Approved by {d['by']}"
        if text:
            steps.append({"t": e["t"], "agent": LABEL.get(e["agent"], e["agent"]), "kind": k, "text": text,
                          "screen": screen})
    for s in steps:
        s.pop("own_screen", None)
    receipts = ws / "work" / "receipts.json"
    meta = {"job": jid, "firm": FIRM_NAME, "client": job["client"], "status": job["status"],
            "mode": job.get("mode", "autonomous"), "progress": job.get("progress", []),
            "receipts": len(json.loads(receipts.read_text())) if receipts.exists() else 0,
            "exported": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "steps": steps}
    (out / "replay.json").write_text(json.dumps(meta))
    shutil.copy(PLAYER, out / "index.html")
    return {"steps": len(steps), "screens": len(list((out / "screens").glob("*.jpg")))}


if __name__ == "__main__":
    print(export(sys.argv[1], Path(sys.argv[2])))
