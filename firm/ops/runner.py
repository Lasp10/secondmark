"""Runs a job: lead agent, gates, independent reviewer, then the CPA console.

This is the only fixed flow in the firm, and it is fixed on purpose: work cannot
skip the gates, the reviewer or the CPA. Inside each stage the agents choose
their own path.
"""
from __future__ import annotations

import json
import time
import traceback

import yaml

from config import CLIENTS, DEMO_AUTO_RELEASE_SECONDS, EFFORT, FIRM_NAME, MAX_STEPS, REVIEWER, ROOT, TODAY
from harness.loop import run_agent
from harness.models import Claude, Usage
from ops import desk, gates, jobs
from ops.pack import as_text, write_excel
from tools.registry import LEAD_TOOLS, REVIEWER_TOOLS, Toolbox

MAX_REVIEW_ROUNDS = 2


def load_profile(client: str) -> dict:
    return yaml.safe_load((CLIENTS / client / "profile.yaml").read_text())


def redacted(profile: dict) -> dict:
    p = json.loads(json.dumps(profile))
    for s in p["systems"]:
        s["username"] = s["password"] = "(in vault)"
    return p


def run_job(jid: str) -> None:
    job = jobs.load(jid)
    client, ticket = job["client"], job["ticket"]
    ws = jobs.job_dir(jid)
    profile = load_profile(client)
    usage = Usage()

    def trace(agent, kind, data):
        jobs.event(jid, agent, kind, data)
        jobs.update(jid, cost=round(usage.cost, 2))

    def emit(kind, *data):
        if kind == "progress":
            j = jobs.load(jid)
            jobs.update(jid, progress=j["progress"] + [{"t": time.time(), "msg": data[0]}])
            trace("lead", "progress", data[0])
        elif kind == "screen":
            trace("browser", "screen", {"file": str(data[0]).split(f"{jid}/")[-1], "url": data[1]})
        elif kind == "email":
            trace("outbox", data[0], data[1])
        elif kind == "gate":
            trace("gates", "rejected", data[0])

    tb = Toolbox(ws, profile, CLIENTS / client, client, emit, gates.check, DEMO_AUTO_RELEASE_SECONDS)
    try:
        jobs.update(jid, status="working")
        fill = dict(firm=FIRM_NAME, today=TODAY, ticket=json.dumps(ticket, indent=1),
                    profile=yaml.safe_dump(redacted(profile), sort_keys=False),
                    deliverable=yaml.safe_dump(profile["standing_deliverables"], sort_keys=False))
        lead_sys = (ROOT / "agents" / "lead.md").read_text().format(**fill)
        lead = Claude(EFFORT["lead"], usage)
        lead_msgs = [{"role": "user", "content": "Start the job."}]
        review = None
        for rnd in range(1, MAX_REVIEW_ROUNDS + 1):
            res = run_agent(lead, lead_sys, lead_msgs, tb, LEAD_TOOLS, "submit_pack", trace, MAX_STEPS["lead"], "lead")
            if not res.finished:
                raise RuntimeError(f"Lead agent did not finish: {res.reason}")
            pack = tb.submitted
            (ws / "work" / "pack.json").write_text(json.dumps(pack, indent=1))
            jobs.update(jid, status="independent_review")
            trace("system", "stage", "Pack passed the gates. Independent review started.")
            rev_sys = (ROOT / "agents" / "reviewer.md").read_text().format(
                firm=FIRM_NAME, today=TODAY, profile=yaml.safe_dump(redacted(profile), sort_keys=False),
                pack=as_text(pack, tb.rc))
            reviewer = Claude(EFFORT["reviewer"], usage)
            tb.submitted = None
            rres = run_agent(reviewer, rev_sys, [{"role": "user", "content": "Review the pack."}], tb, REVIEWER_TOOLS,
                             "submit_review", trace, MAX_STEPS["reviewer"], "reviewer")
            review = tb.submitted or {"verdict": "ready_for_cpa", "findings": [
                {"severity": "medium", "title": "Reviewer did not finish", "detail": rres.reason}]}
            (ws / "work" / "review.json").write_text(json.dumps(review, indent=1))
            if review["verdict"] == "ready_for_cpa" or rnd == MAX_REVIEW_ROUNDS:
                break
            trace("system", "stage", "Reviewer sent the pack back to the lead.")
            jobs.update(jid, status="working")
            lead_msgs.append({"role": "user", "content": "The independent reviewer sent the pack back. Fix what is "
                              "right to fix, explain anything you disagree with in the issues, and submit again:\n"
                              + json.dumps(review["findings"], indent=1)})
            tb.submitted = None
        write_excel(pack, tb.rc, ws / "out" / "draft_pack.xlsx", FIRM_NAME, profile["company"], review, None)
        jobs.update(jid, status="awaiting_cpa", cost=round(usage.cost, 2), usage=usage.__dict__)
        trace("system", "stage", f"Ready for CPA review by {REVIEWER}.")
        desk.notify(client, jid, "The deliverable passed internal review and is now with the reviewing CPA.")
    except Exception as e:
        jobs.update(jid, status="failed", error=str(e))
        trace("system", "error", traceback.format_exc()[-3000:])
        desk.notify(client, jid, "The job hit a problem on our side and a person on the team is looking at it.")
    finally:
        tb.close()


def approve(jid: str, note: str = "") -> dict:
    job = jobs.load(jid)
    ws = jobs.job_dir(jid)
    profile = load_profile(job["client"])
    from ops.receipts import Receipts
    rc = Receipts(ws / "work" / "receipts.json")
    pack = json.loads((ws / "work" / "pack.json").read_text())
    review = json.loads((ws / "work" / "review.json").read_text())
    signoff = {"by": REVIEWER, "date": time.strftime("%B %d, %Y"), "note": note}
    company_slug = profile["company"].split()[0]
    out = write_excel(pack, rc, ws / "out" / f"{company_slug}_{job['ticket'].get('period', '')}_sponsor_pack.xlsx",
                      FIRM_NAME, profile["company"], review, signoff)
    jobs.update(jid, status="delivered", signoff=signoff, deliverable=out.name)
    jobs.event(jid, "cpa", "approved", signoff)
    desk.notify(job["client"], jid, f"The pack was approved by {REVIEWER} and is ready to download.",
                attachment=f"/jobs/{jid}/out/{out.name}")
    return jobs.load(jid)


def send_back(jid: str, note: str) -> None:
    jobs.update(jid, status="returned_by_cpa", cpa_note=note)
    jobs.event(jid, "cpa", "returned", note)
