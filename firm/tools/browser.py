"""Browser tool. The agent sees the page as numbered elements plus text, and picks
every action itself. Nothing here knows any website.

Credentials never enter the model's context: the agent asks to fill a login
field with a named system's username or password and this tool inserts it.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent


class Browser:
    def __init__(self, workspace: Path, allowed_hosts: set[str], secrets: dict[str, dict]):
        self.workspace = workspace
        self.downloads = workspace / "downloads"
        self.shots = workspace / "screens"
        self.allowed = allowed_hosts
        self.secrets = secrets  # system name -> {"username":..., "password":...}
        self._n = 0
        self.last_elements: dict[str, str] = {}
        self._lock = threading.Lock()
        env = {**os.environ, "NODE_PATH": subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()}
        self.proc = subprocess.Popen(["node", str(HERE / "browser_server.js"), str(self.downloads), str(self.shots)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)

    def _call(self, op: str, label: str = "", **args) -> dict:
        with self._lock:
            self._n += 1
            self.proc.stdin.write(json.dumps({"id": self._n, "op": op, "args": args, "label": label or op}) + "\n")
            self.proc.stdin.flush()
            reply = json.loads(self.proc.stdout.readline())
            if reply.get("snapshot"):
                self.last_elements = {e.split("]")[0][1:]: e.split("] ", 1)[1] for e in reply["snapshot"]["elements"]}
            return reply

    def label(self, ref: str) -> str:
        """Role and visible name only, e.g. 'button "Sign in"'."""
        full = self.last_elements.get(ref, ref)
        parts = full.split('"')
        return f'{parts[0]}"{parts[1]}"' if len(parts) > 2 else full

    # ---- actions the agent can take ----
    def goto(self, url: str) -> dict:
        host = urlparse(url).netloc
        if host not in self.allowed:
            return {"ok": False, "error": f"Blocked by policy: {host} is not one of this client's systems."}
        return self._call("goto", "goto", url=url)

    def look(self) -> dict:
        return self._call("look", "look")

    def click(self, ref: str) -> dict:
        return self._call("click", f"click_{ref}", ref=ref)

    def type(self, ref: str, text: str) -> dict:
        return self._call("type", f"type_{ref}", ref=ref, text=text)

    def fill_credential(self, ref: str, system: str, field: str) -> dict:
        sec = self.secrets.get(system)
        if not sec or field not in ("username", "password"):
            return {"ok": False, "error": f"No stored {field} for system '{system}'. Known systems: {list(self.secrets)}"}
        r = self._call("type", f"credential_{field}", ref=ref, text=sec[field])
        return r

    def select(self, ref: str, option: str) -> dict:
        return self._call("select", f"select_{ref}", ref=ref, option=option)

    def press(self, key: str) -> dict:
        return self._call("press", f"press_{key}", key=key)

    def back(self) -> dict:
        return self._call("back", "back")

    def close(self):
        try:
            self._call("close")
            self.proc.terminate()
        except Exception:
            pass


def render(result: dict) -> str:
    """Turn a browser reply into the text the model reads."""
    if not result.get("snapshot"):
        return f"ERROR: {result.get('error', 'no page')}"
    s = result["snapshot"]
    lines = []
    if not result.get("ok", True):
        lines.append(f"ACTION FAILED: {result.get('error')}")
    lines += [f"URL: {s['url']}", f"TITLE: {s['title']}"]
    if s.get("downloads"):
        lines.append("DOWNLOADED: " + ", ".join(f"downloads/{d}" for d in s["downloads"]))
    lines.append("ELEMENTS:")
    lines += s["elements"] or ["(none)"]
    lines.append("PAGE TEXT:")
    lines.append(s["text"])
    return "\n".join(lines)
