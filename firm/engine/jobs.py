"""Job records. One folder per job holds the job ticket, the activity log,
everything collected, and everything produced."""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from config import JOBS

_lock = threading.Lock()
THREAD = JOBS / "thread.json"


def _write(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=str))
    tmp.replace(path)


def new_job(spec: dict) -> str:
    jid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    d = JOBS / jid
    for sub in ("source", "screens", "outputs"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    _write(d / "job.json", {"id": jid, "status": "queued", "spec": spec, "events": [], "checks": [],
                            "created": time.time(), "outputs": {}})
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


def event(jid: str, stage: str, actor: str, msg: str, level: str = "info", **data) -> None:
    with _lock:
        job = load(jid)
        job["events"].append({"t": time.time(), "stage": stage, "actor": actor, "msg": msg, "level": level, **data})
        _write(JOBS / jid / "job.json", job)


# The client conversation (one thread per client in the demo)
def thread() -> dict:
    if not THREAD.exists():
        JOBS.mkdir(parents=True, exist_ok=True)
        _write(THREAD, {"messages": [], "typing": False, "active_job": None})
    return json.loads(THREAD.read_text())


def post(sender: str, text: str, **extra) -> None:
    with _lock:
        t = thread()
        t["messages"].append({"t": time.time(), "from": sender, "text": text, **extra})
        _write(THREAD, t)


def set_thread(**fields) -> None:
    with _lock:
        t = thread()
        t.update(fields)
        _write(THREAD, t)
