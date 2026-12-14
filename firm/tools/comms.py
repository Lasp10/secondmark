"""Email drafts and client memory.

Drafts never leave on their own. A person releases each one from the ops view
(the demo can auto-release after a short pause, and the log says so).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import requests

MAIL_SEND_URL = "http://127.0.0.1:5073/api/send"


class Outbox:
    def __init__(self, ws: Path, tenant: str, contacts: list[dict], on_event):
        self.file = ws / "work" / "outbox.json"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.tenant = tenant
        self.allowed = {c["email"].lower(): c for c in contacts}
        self.on_event = on_event
        self.items: list[dict] = json.loads(self.file.read_text()) if self.file.exists() else []

    def _save(self):
        self.file.write_text(json.dumps(self.items, indent=1))

    def draft(self, to: str, subject: str, body: str, why: str) -> dict:
        if to.lower() not in self.allowed:
            return {"error": f"{to} is not a contact on this client's profile. Contacts: {list(self.allowed)}"}
        item = {"id": len(self.items) + 1, "to": to.lower(), "subject": subject, "body": body, "why": why,
                "status": "awaiting_release", "created": time.time()}
        self.items.append(item)
        self._save()
        self.on_event("draft", item)
        return {"draft_id": item["id"], "status": "Queued for a person to release. It has not been sent."}

    def release(self, draft_id: int, by: str) -> dict:
        item = next(i for i in self.items if i["id"] == draft_id)
        if item["status"] != "awaiting_release":
            return item
        requests.post(MAIL_SEND_URL, json={"tenant": self.tenant, "to": item["to"], "subject": item["subject"],
                                           "body": item["body"]}, timeout=10)
        item.update(status="sent", released_by=by, sent=time.time())
        self._save()
        self.on_event("sent", item)
        return item

    def auto_release(self, draft_id: int, delay: float):
        threading.Timer(delay, lambda: self.release(draft_id, "operator (demo auto-release)")).start()


class Memory:
    """What we know about a client that should carry into next month. Agent writes, CPA approves."""

    def __init__(self, client_dir: Path):
        self.file = client_dir / "memory.json"
        self.data = json.loads(self.file.read_text()) if self.file.exists() else {"notes": []}

    def read(self) -> dict:
        return self.data

    def note(self, topic: str, text: str) -> dict:
        self.data["notes"].append({"topic": topic, "text": text, "status": "pending_cpa_approval", "t": time.time()})
        self.file.write_text(json.dumps(self.data, indent=1))
        return {"saved": True, "status": "pending CPA approval"}
