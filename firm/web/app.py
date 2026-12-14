"""The firm's screens.

/demo/<client>     split screen for demos: the client's desk on the left, our ops floor on the right
/desk/<client>     what the client sees: ask, get status, receive the pack
/ops/<job>         live trace of a job: every screen, step and receipt
/review/<job>      the CPA console: flags, receipts, click replay, approve or return
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from flask import Flask, abort, jsonify, render_template, request, send_from_directory  # noqa: E402

from config import CLIENTS, FIRM_NAME, REVIEWER, TAGLINE  # noqa: E402
from harness.models import available  # noqa: E402
from ops import desk, jobs, runner  # noqa: E402
from ops.pack import cell_text, prose  # noqa: E402
from ops.receipts import Receipts  # noqa: E402
from tools.comms import Outbox  # noqa: E402

app = Flask(__name__)


def clients() -> list[dict]:
    out = []
    for d in sorted(CLIENTS.iterdir()):
        if (d / "profile.yaml").exists():
            p = yaml.safe_load((d / "profile.yaml").read_text())
            out.append({"slug": d.name, "company": p["company"], "sponsor": p["sponsor"]})
    return out


@app.context_processor
def firm():
    return {"firm": FIRM_NAME, "tagline": TAGLINE, "reviewer": REVIEWER}


@app.route("/")
def index():
    return render_template("index.html", clients=clients(), jobs=jobs.all_jobs()[:12], key=available())


@app.route("/demo/<client>")
def demo(client):
    return render_template("demo.html", client=client, profile=runner.load_profile(client))


@app.route("/desk/<client>")
def desk_view(client):
    return render_template("desk.html", client=client, profile=runner.load_profile(client))


@app.route("/ops/<jid>")
def ops_view(jid):
    return render_template("ops.html", job=jobs.load(jid))


@app.route("/review/<jid>")
def review_view(jid):
    job = jobs.load(jid)
    ws = jobs.job_dir(jid)
    if not (ws / "work" / "pack.json").exists():
        abort(404)
    rc = Receipts(ws / "work" / "receipts.json")
    pack = json.loads((ws / "work" / "pack.json").read_text())
    review = json.loads((ws / "work" / "review.json").read_text()) if (ws / "work" / "review.json").exists() else None
    screens = sorted(p.name for p in (ws / "screens").glob("*.png"))
    outbox = json.loads((ws / "work" / "outbox.json").read_text()) if (ws / "work" / "outbox.json").exists() else []
    mapping = json.loads((ws / "work" / "account_map.json").read_text()) if (ws / "work" / "account_map.json").exists() else {}
    return render_template("review.html", job=job, pack=pack, review=review, rc=rc, screens=screens, outbox=outbox,
                           mapping=mapping, cell=lambda c: cell_text(c, rc), prose=lambda t: prose(t, rc, link=True))


# ------------------------------------------------------------------ API
@app.get("/api/thread/<client>")
def api_thread(client):
    t = jobs.thread(client)
    latest = next(iter(jobs.all_jobs(client)), None)
    return jsonify(t | {"latest_job": latest})


@app.post("/api/thread/<client>")
def api_post(client):
    text = (request.get_json(force=True).get("text") or "").strip()
    if not text:
        abort(400)
    jobs.post(client, "client", text)
    threading.Thread(target=desk.handle, args=(client, text, runner.run_job), daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/job/<jid>")
def api_job(jid):
    after = int(request.args.get("after", 0))
    ws = jobs.job_dir(jid)
    outbox = json.loads((ws / "work" / "outbox.json").read_text()) if (ws / "work" / "outbox.json").exists() else []
    nrec = len(json.loads((ws / "work" / "receipts.json").read_text())) if (ws / "work" / "receipts.json").exists() else 0
    return jsonify(job=jobs.load(jid), events=jobs.events(jid, after), outbox=outbox, receipts=nrec)


@app.post("/api/job/<jid>/release/<int:draft_id>")
def api_release(jid, draft_id):
    job = jobs.load(jid)
    profile = runner.load_profile(job["client"])
    ob = Outbox(jobs.job_dir(jid), job["client"], profile["contacts"], lambda k, i: jobs.event(jid, "outbox", k, i))
    return jsonify(ob.release(draft_id, "operator"))


@app.get("/api/job/<jid>/receipt/<rid>")
def api_receipt(jid, rid):
    ws = jobs.job_dir(jid)
    rc = Receipts(ws / "work" / "receipts.json")
    chain = rc.trace(rid)
    ledger = pd.read_pickle(ws / "work" / "ledger.pkl") if (ws / "work" / "ledger.pkl").exists() else None
    for node in chain:
        for src in node["sources"]:
            if src.get("entry_ids") and ledger is not None:
                rows = ledger[ledger.entry_id.isin(src["entry_ids"])]
                src["count"] = len(rows)
                src["preview"] = rows[["entry_id", "date", "account", "account_name", "location", "description",
                                       "reference", "net_debit"]].head(60).to_dict("records")
                del src["entry_ids"]
            elif src.get("rows") and src.get("file"):
                from tools.finance import read_table
                df = read_table(ws / src["file"])
                idx = [r - 2 for r in src["rows"] if 0 <= r - 2 < len(df)]
                src["count"] = len(idx)
                src["preview"] = df.iloc[idx[:60]].fillna("").to_dict("records")
                del src["rows"]
    return jsonify(chain)


@app.post("/api/job/<jid>/approve")
def api_approve(jid):
    return jsonify(runner.approve(jid, request.get_json(force=True).get("note", "")))


@app.post("/api/job/<jid>/return")
def api_return(jid):
    runner.send_back(jid, request.get_json(force=True).get("note", ""))
    return jsonify(ok=True)


@app.post("/api/reset/<client>")
def api_reset(client):
    """Fresh demo: new world for this client, empty conversation."""
    seed = int(request.get_json(force=True).get("seed", 7))
    subprocess.run([sys.executable, str(ROOT / "world" / "generate.py"), "--company", client, "--seed", str(seed)],
                   check=True, capture_output=True)
    jobs.thread_file(client).unlink(missing_ok=True)
    mem = CLIENTS / client / "memory.json"
    mem.unlink(missing_ok=True)
    return jsonify(ok=True)


@app.route("/jobs/<jid>/<path:f>")
def job_file(jid, f):
    return send_from_directory(jobs.job_dir(jid), f)


if __name__ == "__main__":
    app.run(port=8060, threaded=True)
