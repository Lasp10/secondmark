"""Run the agent end to end on freshly generated companies and grade it against
the answer key. This is the bar before anyone sees the demo.

    python -m evals.run --seeds 11 12 --companies ridgeline keystone

Needs the mock systems running (python world/serve.py) and a model credential.
Every run spends real money; the summary prints the cost.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ops import jobs, runner  # noqa: E402
from ops.receipts import Receipts  # noqa: E402


def near(rc: Receipts, target: float, tol: float) -> bool:
    return any(abs(r["value"] - target) <= tol * max(abs(target), 1) for r in rc.items.values())


def grade(jid: str, key: dict) -> dict:
    ws = jobs.job_dir(jid)
    job = jobs.load(jid)
    if not (ws / "work" / "pack.json").exists():
        return {"finished": False, "status": job["status"], "error": job.get("error", "")[:300]}
    pack = json.loads((ws / "work" / "pack.json").read_text())
    review = json.loads((ws / "work" / "review.json").read_text()) if (ws / "work" / "review.json").exists() else {}
    rc = Receipts(ws / "work" / "receipts.json")
    text = json.dumps(pack) + json.dumps(review)
    outbox = json.loads((ws / "work" / "outbox.json").read_text()) if (ws / "work" / "outbox.json").exists() else []
    cov = next((c for c in pack["checks"] if c["check_id"] == "covenants_per_credit_agreement"), {})
    headroom_flagged = cov.get("status") == "flag" or bool(re.search(r"headroom", " ".join(
        i["title"] + i["detail"] for i in pack["issues"]), re.I))
    return {
        "finished": True,
        "ltm_ebitda_books": near(rc, key["ltm_ebitda_books"], 0.001),
        "net_debt": near(rc, key["net_debt"], 0.001),
        "leverage": any(abs(r["value"] - key["leverage"]) < 0.02 for r in rc.items.values() if r["unit"] == "ratio"),
        "duplicate_caught": key["duplicate"]["reference"] in text or any(e in text for e in key["duplicate"]["entry_ids"]),
        "late_location_chased": any(d["to"] == key["late_contact"] for d in outbox),
        "unsupported_addbacks_flagged": all(u["reference"] in text or u["description"] in text
                                            for u in key["addbacks_unsupported"]),
        "headroom_call_correct": headroom_flagged == key["headroom_flag_expected"],
        "cost": job.get("cost"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[11])
    ap.add_argument("--companies", nargs="+", default=["ridgeline", "keystone"])
    a = ap.parse_args()
    results = []
    for company in a.companies:
        for seed in a.seeds:
            subprocess.run([sys.executable, str(ROOT / "world" / "generate.py"), "--company", company, "--seed",
                            str(seed)], check=True, capture_output=True)
            key = json.loads((ROOT / "world" / "out" / company / "answer_key.json").read_text())
            ticket = {"kind": "new_work", "deliverable": "Monthly sponsor and lender pack", "period": "2026-11",
                      "due": "standard", "audience": ["sponsor", "lender"], "special_requests": []}
            jid = jobs.new_job(company, ticket)
            print(f"running {company} seed {seed} as job {jid}", flush=True)
            runner.run_job(jid)
            g = grade(jid, key) | {"company": company, "seed": seed, "job": jid}
            results.append(g)
            print(json.dumps(g), flush=True)
    checks = [k for k in results[0] if isinstance(results[0][k], bool) and k != "finished"] if results else []
    print("\nSCORE")
    for k in checks:
        print(f"  {k:30s} {sum(r.get(k, False) for r in results)}/{len(results)}")
    print(f"  total model spend: ${sum(r.get('cost') or 0 for r in results):.2f}")
    (ROOT / "evals" / "last_run.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
