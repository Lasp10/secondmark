"""Every tool an agent can call: its schema (what the model sees) and its handler.

Each job gets one Toolbox. Agents get subsets of it by name.
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path
from typing import Callable

from ops.receipts import Receipts
from tools import files as F
from tools.browser import Browser, render
from tools.comms import Memory, Outbox
from tools.finance import LINES, Ledger, cite, ratio

S = "string"
N = "number"


def _t(name, desc, props, required=()):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": list(required)}}


SCHEMAS = [
    _t("browser_goto", "Open a URL. Only this client's systems are allowed.", {"url": {"type": S}}, ["url"]),
    _t("browser_look", "Re-read the current page: numbered elements and visible text.", {}),
    _t("browser_click", "Click an element by its ref, e.g. e7.", {"ref": {"type": S}}, ["ref"]),
    _t("browser_type", "Type text into a field by ref. Never use this for passwords or usernames.",
       {"ref": {"type": S}, "text": {"type": S}}, ["ref", "text"]),
    _t("browser_fill_login", "Fill a login field from the vault without seeing the secret.",
       {"ref": {"type": S}, "system": {"type": S, "description": "System name exactly as in the client profile"},
        "field": {"type": S, "enum": ["username", "password"]}}, ["ref", "system", "field"]),
    _t("browser_select", "Choose an option in a dropdown by its visible text.",
       {"ref": {"type": S}, "option": {"type": S}}, ["ref", "option"]),
    _t("browser_press", "Press a key such as Enter or Tab.", {"key": {"type": S}}, ["key"]),
    _t("browser_back", "Go back one page.", {}),
    _t("browser_screenshot", "See a screenshot of the current page, when the element list is not enough.", {}),
    _t("files_list", "List files in this job's workspace (downloads land in downloads/).", {}),
    _t("file_read", "Read a file: PDF text, or a preview of a spreadsheet/CSV with optional pandas query.",
       {"path": {"type": S}, "sheet": {"type": S}, "max_rows": {"type": "integer"}, "query": {"type": S}}, ["path"]),
    _t("python_run", "Run Python (pandas available) in the workspace for exploration. Output is for your "
       "understanding only: numbers for the deliverable must come from calculators that return receipts.",
       {"code": {"type": S}}, ["code"]),
    _t("ledger_load", "Normalize the general ledger export into the working ledger. Map our fields to the file's "
       "column names: entry_id, date, account, account_name, location, description, reference, and either debit "
       "and credit, or amount.",
       {"file": {"type": S}, "sheet": {"type": S},
        "columns": {"type": "object", "additionalProperties": {"type": S}},
        "sign_convention": {"type": S, "enum": ["debit_positive", "credit_positive"],
                            "description": "Only for a single signed amount column"}}, ["file", "columns"]),
    _t("ledger_map_accounts", f"Assign every ledger account to a reporting line. Lines: {LINES}. Saved to client "
       "memory pending CPA approval.",
       {"mapping": {"type": "array", "items": {"type": "object", "properties": {
           "account": {"type": S}, "line": {"type": S, "enum": LINES}}, "required": ["account", "line"]}}},
       ["mapping"]),
    _t("ledger_search", "Find ledger lines by text, reference, size or month.",
       {"text": {"type": S}, "reference": {"type": S}, "min_amount": {"type": N}, "start_month": {"type": S},
        "end_month": {"type": S}, "limit": {"type": "integer"}}),
    _t("ledger_pl", "P&L for a month range (YYYY-MM), total or by location, with receipts on every line. "
       "exclude_entry_ids removes specific lines (for example a duplicate) and the receipt records it.",
       {"start_month": {"type": S}, "end_month": {"type": S}, "by_location": {"type": "boolean"},
        "exclude_entry_ids": {"type": "array", "items": {"type": S}}, "label": {"type": S}},
       ["start_month", "end_month"]),
    _t("ledger_account_total", "Net debits on specific accounts over a month range, with a receipt.",
       {"accounts": {"type": "array", "items": {"type": S}}, "start_month": {"type": S}, "end_month": {"type": S},
        "label": {"type": S}}, ["accounts", "start_month", "end_month", "label"]),
    _t("ledger_duplicates", "Candidate duplicate postings in a month range.",
       {"start_month": {"type": S}, "end_month": {"type": S}}, ["start_month", "end_month"]),
    _t("cite", "Read a number straight from a source file and get a receipt. query is a pandas query over the "
       "file's columns (backticks for names with spaces). agg: sum, value (exactly one row), count, max, min. "
       "unit: usd, ratio, pct (as a fraction), count.",
       {"label": {"type": S}, "file": {"type": S}, "column": {"type": S}, "query": {"type": S},
        "agg": {"type": S, "enum": ["sum", "value", "count", "max", "min"]}, "sheet": {"type": S},
        "unit": {"type": S, "enum": ["usd", "ratio", "pct", "count"]}}, ["label", "file", "column"]),
    _t("combine", "Arithmetic over receipts, e.g. 'R12 + R15 - R3'. Returns a new receipt.",
       {"label": {"type": S}, "expression": {"type": S},
        "unit": {"type": S, "enum": ["usd", "ratio", "pct", "count"]}}, ["label", "expression"]),
    _t("covenant_test", "Test a covenant: numerator receipt / denominator receipt against a limit. kind max means "
       "the ratio must not exceed the limit; min means it must not fall below.",
       {"label": {"type": S}, "numerator": {"type": S}, "denominator": {"type": S}, "limit": {"type": N},
        "kind": {"type": S, "enum": ["max", "min"]}}, ["label", "numerator", "denominator", "limit", "kind"]),
    _t("receipt_show", "Show a receipt and the chain of receipts and source rows behind it.",
       {"id": {"type": S}}, ["id"]),
    _t("email_draft", "Draft an email to a contact on the client profile. A person releases it; you never send.",
       {"to": {"type": S}, "subject": {"type": S}, "body": {"type": S},
        "why": {"type": S, "description": "One line for the person who releases it"}}, ["to", "subject", "body", "why"]),
    _t("wait", "Wait for something to arrive (for example a reply), up to 90 seconds.",
       {"seconds": {"type": "integer"}}, ["seconds"]),
    _t("client_memory_read", "What we recorded about this client in earlier months.", {}),
    _t("client_memory_note", "Record something next month's work should know. Pending CPA approval.",
       {"topic": {"type": S}, "text": {"type": S}}, ["topic", "text"]),
    _t("report_progress", "One short line for the client desk and the ops log about where the job stands.",
       {"message": {"type": S}}, ["message"]),
]

CELL = {"anyOf": [{"type": S}, {"type": "object", "properties": {"r": {"type": S}, "f": {"type": S}},
                                 "required": ["r"]}]}
SUBMIT_PACK = _t(
    "submit_pack",
    "Submit the finished deliverable. Every number must be a receipt: table cells as {\"r\": \"R12\", \"f\": "
    "\"$\"} and prose as [[R12|$m]]. Formats: $, $k, $m, x, %, n. Identifiers (entry ids, references) go in "
    "backticks. Hard gates run on submit and reject anything that breaks these rules.",
    {"title": {"type": S},
     "summary": {"type": "array", "items": {"type": "object", "properties": {
         "label": {"type": S}, "r": {"type": S}, "f": {"type": S}}, "required": ["label", "r"]}},
     "tables": {"type": "array", "items": {"type": "object", "properties": {
         "title": {"type": S}, "columns": {"type": "array", "items": {"type": S}},
         "rows": {"type": "array", "items": {"type": "array", "items": CELL}}, "note": {"type": S}},
         "required": ["title", "columns", "rows"]}},
     "checks": {"type": "array", "items": {"type": "object", "properties": {
         "check_id": {"type": S, "enum": ["ledger_ties_to_trial_balance", "cash_reconciled_to_bank",
                                          "duplicates_reviewed", "all_locations_reported",
                                          "covenants_per_credit_agreement", "addbacks_supported_and_capped"]},
         "status": {"type": S, "enum": ["pass", "flag", "fail"]}, "detail": {"type": S},
         "receipts": {"type": "array", "items": {"type": S}}}, "required": ["check_id", "status", "detail"]}},
     "issues": {"type": "array", "items": {"type": "object", "properties": {
         "title": {"type": S}, "severity": {"type": S, "enum": ["high", "medium", "low"]}, "detail": {"type": S},
         "proposed_handling": {"type": S}, "receipts": {"type": "array", "items": {"type": S}}},
         "required": ["title", "severity", "detail", "proposed_handling"]}},
     "commentary": {"type": "array", "items": {"type": S}}},
    ["title", "summary", "tables", "checks", "issues", "commentary"])

SUBMIT_REVIEW = _t(
    "submit_review", "Finish your review. send_back if anything must be fixed before a CPA sees it.",
    {"verdict": {"type": S, "enum": ["ready_for_cpa", "send_back"]},
     "findings": {"type": "array", "items": {"type": "object", "properties": {
         "severity": {"type": S, "enum": ["high", "medium", "low"]}, "title": {"type": S}, "detail": {"type": S},
         "receipts": {"type": "array", "items": {"type": S}}}, "required": ["severity", "title", "detail"]}}},
    ["verdict", "findings"])

BY_NAME = {s["name"]: s for s in SCHEMAS + [SUBMIT_PACK, SUBMIT_REVIEW]}

LEAD_TOOLS = [s["name"] for s in SCHEMAS] + ["submit_pack"]
REVIEWER_TOOLS = ["files_list", "file_read", "python_run", "ledger_search", "ledger_pl", "ledger_account_total",
                  "ledger_duplicates", "cite", "combine", "covenant_test", "receipt_show", "submit_review"]


class Toolbox:
    def __init__(self, ws: Path, profile: dict, client_dir: Path, tenant: str, emit: Callable, gate: Callable,
                 auto_release: float | None = None):
        self.ws = ws
        self.rc = Receipts(ws / "work" / "receipts.json")
        self.ledger = Ledger(ws, self.rc)
        self.emit = emit
        self.gate = gate
        self.auto_release = auto_release
        hosts = {s["url"].split("//", 1)[1].split("/")[0] for s in profile["systems"]}
        secrets = {s["name"]: {"username": s["username"], "password": s["password"]} for s in profile["systems"]}
        self._browser_args = (ws, hosts, secrets)
        self._browser: Browser | None = None
        self.outbox = Outbox(ws, tenant, profile["contacts"], lambda kind, item: emit("email", kind, item))
        self.memory = Memory(client_dir)
        self.submitted: dict | None = None

    @property
    def browser(self) -> Browser:
        if self._browser is None:
            self._browser = Browser(*self._browser_args)
        return self._browser

    def close(self):
        if self._browser:
            self._browser.close()

    def _b(self, r: dict) -> str:
        if r.get("screenshot"):
            self.emit("screen", r["screenshot"], r.get("snapshot", {}).get("url", ""))
        return render(r)

    def describe(self, name: str, a: dict) -> str:
        """Plain-language line for the ops log."""
        lab = lambda: self._browser.label(a.get("ref", "")) if self._browser else a.get("ref", "")  # noqa: E731
        return {
            "browser_goto": lambda: f"Opened {a.get('url')}",
            "browser_click": lambda: f"Clicked {lab()}",
            "browser_type": lambda: f"Typed \"{a.get('text')}\" into {lab()}",
            "browser_fill_login": lambda: f"Filled {a.get('field')} for {a.get('system')} from the vault",
            "browser_select": lambda: f"Chose \"{a.get('option')}\" in {lab()}",
            "browser_press": lambda: f"Pressed {a.get('key')}",
            "browser_look": lambda: "Re-read the page",
            "browser_back": lambda: "Went back",
            "browser_screenshot": lambda: "Looked at a screenshot",
            "files_list": lambda: "Listed collected files",
            "file_read": lambda: f"Read {a.get('path')}" + (f" (where {a['query']})" if a.get("query") else ""),
            "python_run": lambda: "Ran an analysis in Python",
            "ledger_load": lambda: f"Loaded the ledger from {a.get('file')}",
            "ledger_map_accounts": lambda: f"Mapped {len(a.get('mapping', []))} accounts to reporting lines",
            "ledger_search": lambda: "Searched the ledger" + "".join(f" {k}={v}" for k, v in a.items()),
            "ledger_pl": lambda: f"Built P&L {a.get('start_month')} to {a.get('end_month')}"
                                 + (" by location" if a.get("by_location") else "")
                                 + (f" excluding {len(a['exclude_entry_ids'])} lines" if a.get("exclude_entry_ids") else ""),
            "ledger_account_total": lambda: f"Totaled {a.get('label')}",
            "ledger_duplicates": lambda: f"Scanned {a.get('start_month')} to {a.get('end_month')} for duplicates",
            "cite": lambda: f"Pulled {a.get('label')} from {a.get('file')}",
            "combine": lambda: f"Computed {a.get('label')} = {a.get('expression')}",
            "covenant_test": lambda: f"Tested {a.get('label')} against {a.get('limit')} ({a.get('kind')})",
            "receipt_show": lambda: f"Traced receipt {a.get('id')}",
            "email_draft": lambda: f"Drafted an email to {a.get('to')}: {a.get('subject')}",
            "wait": lambda: f"Waited {a.get('seconds')}s for a reply",
            "client_memory_read": lambda: "Read client memory",
            "client_memory_note": lambda: f"Noted for next month: {a.get('topic')}",
            "report_progress": lambda: a.get("message", ""),
            "submit_pack": lambda: "Submitted the pack to the gates",
            "submit_review": lambda: f"Submitted review: {a.get('verdict')}",
        }.get(name, lambda: name)()

    def call(self, name: str, a: dict):
        """Returns (content, is_error). content is a string or a list of content blocks."""
        try:
            return self._dispatch(name, a), False
        except Exception as e:  # tool errors go back to the model so it can adjust
            return f"ERROR: {type(e).__name__}: {e}", True

    def _dispatch(self, name: str, a: dict):
        b = lambda: self.browser  # noqa: E731
        j = lambda o: json.dumps(o, indent=1, default=str)  # noqa: E731
        if name == "browser_goto":
            return self._b(b().goto(a["url"]))
        if name == "browser_look":
            return self._b(b().look())
        if name == "browser_click":
            return self._b(b().click(a["ref"]))
        if name == "browser_type":
            return self._b(b().type(a["ref"], a["text"]))
        if name == "browser_fill_login":
            return self._b(b().fill_credential(a["ref"], a["system"], a["field"]))
        if name == "browser_select":
            return self._b(b().select(a["ref"], a["option"]))
        if name == "browser_press":
            return self._b(b().press(a["key"]))
        if name == "browser_back":
            return self._b(b().back())
        if name == "browser_screenshot":
            r = b().look()
            self.emit("screen", r["screenshot"], r["snapshot"]["url"])
            data = base64.b64encode(Path(r["screenshot"]).read_bytes()).decode()
            return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                    {"type": "text", "text": f"Screenshot of {r['snapshot']['url']}"}]
        if name == "files_list":
            return j(F.list_files(self.ws))
        if name == "file_read":
            return F.read_file(self.ws, a["path"], a.get("sheet"), a.get("max_rows", 30), a.get("query", ""))
        if name == "python_run":
            return F.run_python(self.ws, a["code"])
        if name == "ledger_load":
            return j(self.ledger.load(a["file"], a["columns"], a.get("sign_convention", "debit_positive"), a.get("sheet")))
        if name == "ledger_map_accounts":
            out = self.ledger.set_map({m["account"]: m["line"] for m in a["mapping"]})
            self.memory.note("account_map", json.dumps(self.ledger.map))
            return j(out)
        if name == "ledger_search":
            return j(self.ledger.search(**a))
        if name == "ledger_pl":
            return j(self.ledger.pl(a["start_month"], a["end_month"], a.get("by_location", False),
                                    a.get("exclude_entry_ids"), a.get("label", "")))
        if name == "ledger_account_total":
            return j(self.ledger.account_activity(a["accounts"], a["start_month"], a["end_month"], a["label"]))
        if name == "ledger_duplicates":
            return j(self.ledger.duplicates(a["start_month"], a["end_month"]))
        if name == "cite":
            return j(cite(self.ws, self.rc, a["label"], a["file"], a["column"], a.get("query", ""), a.get("agg", "sum"),
                          a.get("sheet"), a.get("unit", "usd")))
        if name == "combine":
            rid, v = self.rc.combine(a["label"], a["expression"], a.get("unit", "usd"))
            return j({"receipt": rid, "value": round(v, 4)})
        if name == "covenant_test":
            return j(ratio(self.rc, a["label"], a["numerator"], a["denominator"], a["limit"], a["kind"]))
        if name == "receipt_show":
            chain = self.rc.trace(a["id"])
            for c in chain:
                for s in c["sources"]:
                    for k in ("entry_ids", "rows"):
                        if k in s and len(s[k]) > 12:
                            s[k] = s[k][:12] + [f"... {len(s[k]) - 12} more"]
            return j(chain)
        if name == "email_draft":
            out = self.outbox.draft(a["to"], a["subject"], a["body"], a["why"])
            if "draft_id" in out and self.auto_release:
                self.outbox.auto_release(out["draft_id"], self.auto_release)
            return j(out)
        if name == "wait":
            time.sleep(max(1, min(int(a["seconds"]), 90)))
            return "Done waiting."
        if name == "client_memory_read":
            return j(self.memory.read())
        if name == "client_memory_note":
            return j(self.memory.note(a["topic"], a["text"]))
        if name == "report_progress":
            self.emit("progress", a["message"])
            return "Noted."
        if name == "submit_pack":
            problems = self.gate(a, self.rc)
            if problems:
                self.emit("gate", problems)
                return "REJECTED by gates. Fix these and submit again:\n- " + "\n- ".join(problems)
            self.submitted = a
            return "ACCEPTED. The pack passed the gates and goes to independent review."
        if name == "submit_review":
            self.submitted = a
            return "Review recorded."
        raise ValueError(f"Unknown tool {name}")
