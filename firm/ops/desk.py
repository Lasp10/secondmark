"""The client desk: takes requests and answers status. It never does the work and
never states numbers. Every reply is written by the model from the facts it is given."""
from __future__ import annotations

import threading
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from config import CLIENTS, EFFORT, FIRM_NAME, REVIEWER, ROOT, TODAY
from harness.models import Claude
from ops import jobs


class Ticket(BaseModel):
    kind: Literal["new_work", "status_question", "other"]
    deliverable: str = Field(description="What they want, in a few words")
    period: str = Field(description="Reporting month as YYYY-MM, or empty if not about a period")
    due: str = Field(description="When they need it, in their words, or 'standard'")
    audience: list[str]
    special_requests: list[str]
    reply: str = Field(description="The desk's reply to the client")


class Note(BaseModel):
    reply: str


def _system(client: str) -> str:
    p = yaml.safe_load((CLIENTS / client / "profile.yaml").read_text())
    return (ROOT / "agents" / "desk.md").read_text().format(firm=FIRM_NAME, reviewer=REVIEWER, today=TODAY,
                                                            company=p["company"], sponsor=p["sponsor"], lender=p["lender"])


def _status(client: str) -> str:
    js = jobs.all_jobs(client)
    if not js:
        return "No jobs on file for this client."
    lines = []
    for j in js[:3]:
        prog = "; ".join(p["msg"] for p in j.get("progress", [])[-3:])
        lines.append(f"Job {j['id']} ({j['ticket'].get('deliverable')}, {j['ticket'].get('period')}): status "
                     f"{j['status']}. Latest updates: {prog or 'none yet'}.")
    return "\n".join(lines)


def handle(client: str, text: str, start_job) -> None:
    """Called in a background thread for each client message."""
    jobs.set_typing(client, True)
    try:
        t = Claude(EFFORT["desk"]).parse(_system(client), f"Client message:\n{text}\n\nCurrent status of their work:\n"
                                         f"{_status(client)}\n\nClassify the message, fill in the ticket and write the "
                                         f"reply. For new work, confirm what we will deliver, by when, and that "
                                         f"{REVIEWER} reviews it first.", Ticket)
        jid = None
        if t.kind == "new_work":
            jid = jobs.new_job(client, t.model_dump(exclude={"reply"}))
            threading.Thread(target=start_job, args=(jid,), daemon=True).start()
        jobs.post(client, "desk", t.reply, job=jid)
    except Exception as e:
        jobs.post(client, "system", f"Desk unavailable: {e}")
    finally:
        jobs.set_typing(client, False)


def notify(client: str, jid: str, fact: str, attachment: str | None = None) -> None:
    try:
        n = Claude(EFFORT["desk"]).parse(_system(client), f"Tell the client this update about job {jid}: {fact}\n"
                                         "Write the reply only.", Note)
        text = n.reply
    except Exception:
        text = fact
    jobs.post(client, "desk", text, job=jid, attachment=attachment)
