"""Operator mode: a person or an outside AI session acts as the agents' brain.

Same tools, same gates, same receipts, same trace as the automated runner. The only
difference is who chooses the next tool call. Every job run this way is marked
mode=operator so nobody mistakes it for an autonomous run.

    python -m harness.operator            # serves on 127.0.0.1:8070
    python -m harness.opcli <tool> '<json input>' [--agent reviewer]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flask import Flask, jsonify, request  # noqa: E402

from config import CLIENTS, DEMO_AUTO_RELEASE_SECONDS, FIRM_NAME, REVIEWER  # noqa: E402
from ops import gates, jobs, runner  # noqa: E402
from ops.pack import write_excel  # noqa: E402
import jsonschema  # noqa: E402

from tools.registry import LEAD_TOOLS, REVIEWER_TOOLS, SCHEMAS, SUBMIT_PACK, SUBMIT_REVIEW, Toolbox  # noqa: E402

INPUT_SCHEMAS = {t["name"]: t["input_schema"] for t in [*SCHEMAS, SUBMIT_PACK, SUBMIT_REVIEW]}

app = Flask(__name__)
STATE: dict = {}


def _emitter(jid):
    def emit(kind, *data):
        if kind == "progress":
            j = jobs.load(jid)
            jobs.update(jid, progress=j["progress"] + [{"t": time.time(), "msg": data[0]}])
            jobs.event(jid, "lead", "progress", data[0])
        elif kind == "screen":
            jobs.event(jid, "browser", "screen", {"file": str(data[0]).split(f"{jid}/")[-1], "url": data[1]})
        elif kind == "email":
            jobs.event(jid, "outbox", data[0], data[1])
        elif kind == "gate":
            jobs.event(jid, "gates", "rejected", data[0])
    return emit


@app.post("/start")
def start():
    a = request.get_json(force=True)
    client = a["client"]
    if a.get("request_text"):
        jobs.post(client, "client", a["request_text"])
    jid = jobs.new_job(client, a["ticket"])
    jobs.update(jid, status="working", mode="operator")
    if a.get("desk_reply"):
        jobs.post(client, "desk", a["desk_reply"], job=jid)
    profile = runner.load_profile(client)
    tb = Toolbox(jobs.job_dir(jid), profile, CLIENTS / client, client, _emitter(jid), gates.check,
                 DEMO_AUTO_RELEASE_SECONDS)
    STATE.update(jid=jid, tb=tb, client=client, profile=profile)
    return jsonify(jid=jid, profile=runner.redacted(profile))


@app.post("/attach")
def attach():
    """Resume an existing job after a restart. Files, ledger, receipts and outbox persist; the browser
    starts a fresh session, so the agent signs in again."""
    jid = request.get_json(force=True)["jid"]
    job = jobs.load(jid)
    profile = runner.load_profile(job["client"])
    tb = Toolbox(jobs.job_dir(jid), profile, CLIENTS / job["client"], job["client"], _emitter(jid), gates.check,
                 DEMO_AUTO_RELEASE_SECONDS)
    STATE.update(jid=jid, tb=tb, client=job["client"], profile=profile)
    jobs.event(jid, "system", "stage", "Operator session reattached. Browser session restarted.")
    return jsonify(jid=jid, status=job["status"])


@app.post("/call")
def call():
    a = request.get_json(force=True)
    tb: Toolbox = STATE["tb"]
    jid, agent, name, inp = STATE["jid"], a.get("agent", "lead"), a["name"], a.get("input", {})
    allowed = LEAD_TOOLS if agent == "lead" else REVIEWER_TOOLS
    if name not in allowed:
        return jsonify(content=f"ERROR: {agent} does not have the tool {name}", error=True)
    try:  # the API enforces tool schemas before a call; an outside operator gets the same check here
        jsonschema.validate(inp, INPUT_SCHEMAS[name])
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.absolute_path) or "input"
        return jsonify(content=f"ERROR: input does not match the {name} schema at {where}: {e.message}", error=True)
    jobs.event(jid, agent, "tool", {"name": name, "input": inp, "says": tb.describe(name, inp)})
    content, err = tb.call(name, inp)
    text = content if isinstance(content, str) else "[screenshot shown to the operator]"
    jobs.event(jid, agent, "result", {"name": name, "error": err, "preview": text[:1500]})
    ws = jobs.job_dir(jid)
    if name == "submit_pack" and text.startswith("ACCEPTED"):
        (ws / "work" / "pack.json").write_text(json.dumps(tb.submitted, indent=1))
        jobs.update(jid, status="independent_review")
        jobs.event(jid, "system", "stage", "Pack passed the gates. Independent review started.")
    if name == "submit_review":
        (ws / "work" / "review.json").write_text(json.dumps(tb.submitted, indent=1))
    return jsonify(content=text, error=err)


@app.post("/note")
def note():
    a = request.get_json(force=True)
    jobs.event(STATE["jid"], a.get("agent", "lead"), a.get("kind", "thinking"), a["text"])
    return jsonify(ok=True)


@app.post("/finalize")
def finalize():
    a = request.get_json(force=True)
    jid, tb = STATE["jid"], STATE["tb"]
    ws = jobs.job_dir(jid)
    pack = json.loads((ws / "work" / "pack.json").read_text())
    review = json.loads((ws / "work" / "review.json").read_text())
    write_excel(pack, tb.rc, ws / "out" / "draft_pack.xlsx", FIRM_NAME, STATE["profile"]["company"], review, None)
    jobs.update(jid, status="awaiting_cpa")
    jobs.event(jid, "system", "stage", f"Ready for CPA review by {REVIEWER}.")
    if a.get("desk_message"):
        jobs.post(STATE["client"], "desk", a["desk_message"], job=jid)
    tb.close()
    return jsonify(ok=True, review=f"/review/{jid}")


if __name__ == "__main__":
    app.run(port=8070, threaded=False)
