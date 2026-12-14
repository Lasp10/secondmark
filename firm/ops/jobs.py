"""Job records and the client conversation.

One folder per job: job.json (ticket and state), events.jsonl (everything every
agent did, in order), downloads/, screens/, work/ (ledger, receipts, outbox), out/.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from config import JOBS

_lock = threading.Lock()


def _write(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str))
    tmp.replace(path)


def thread_file(client: str) -> Path:
    return JOBS / f"thread_{client}.json"


def new_job(client: str, ticket: dict) -> str:
    jid = time.strftime("%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    d = JOBS / jid
    for sub in ("downloads", "screens", "work", "out"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    _write(d / "job.json", {"id": jid, "client": client, "status": "queued", "ticket": ticket,
                            "created": time.time(), "progress": [], "cost": 0.0})
    return jid


def job_dir(jid: str) -> Path:
    return JOBS / jid


def load(jid: str) -> dict:
    return json.loads((JOBS / jid / "job.json").read_text())


def update(jid: str, **fields) -> dict:
    with _lock:
        job = load(jid)
        job.update(fields)
        _write(JOBS / jid / "job.json", job)
        return job


def event(jid: str, agent: str, kind: str, data) -> None:
    rec = {"t": time.time(), "agent": agent, "kind": kind, "data": data}
    with _lock, open(JOBS / jid / "events.jsonl", "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def events(jid: str, after: int = 0) -> list[dict]:
    p = JOBS / jid / "events.jsonl"
    if not p.exists():
        return []
    lines = p.read_text().splitlines()
    return [json.loads(x) | {"i": i} for i, x in enumerate(lines) if i >= after]


def all_jobs(client: str | None = None) -> list[dict]:
    if not JOBS.exists():
        return []
    out = []
    for d in sorted(JOBS.iterdir(), reverse=True):
        if (d / "job.json").exists():
            j = json.loads((d / "job.json").read_text())
            if client is None or j["client"] == client:
                out.append(j)
    return out


def thread(client: str) -> dict:
    p = thread_file(client)
    if not p.exists():
        JOBS.mkdir(parents=True, exist_ok=True)
        _write(p, {"messages": [], "typing": False})
    return json.loads(p.read_text())


def post(client: str, sender: str, text: str, **extra) -> None:
    with _lock:
        t = thread(client)
        t["messages"].append({"t": time.time(), "from": sender, "text": text, **extra})
        _write(thread_file(client), t)


def set_typing(client: str, typing: bool) -> None:
    with _lock:
        t = thread(client)
        t["typing"] = typing
        _write(thread_file(client), t)
