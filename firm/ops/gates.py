"""Hard gates. A pack that fails any of these never reaches the reviewer or the CPA.

These are the firm's standard. They are fixed on purpose: they are the trust layer.
"""
from __future__ import annotations

import re

from ops.receipts import Receipts

REQUIRED_CHECKS = {
    "ledger_ties_to_trial_balance": "Ledger activity ties to the trial balance",
    "cash_reconciled_to_bank": "Book cash reconciles to the bank statement",
    "duplicates_reviewed": "Duplicate postings reviewed",
    "all_locations_reported": "Every location's results and KPIs are in",
    "covenants_per_credit_agreement": "Covenants calculated from the credit agreement's definitions",
    "addbacks_supported_and_capped": "Add-backs supported and within the cap",
}
NEEDS_RECEIPTS = {"ledger_ties_to_trial_balance", "cash_reconciled_to_bank", "covenants_per_credit_agreement",
                  "addbacks_supported_and_capped"}
FORMATS = {"$", "$k", "$m", "x", "%", "n"}
TOKEN = re.compile(r"\[\[(R\d+)(?:\|([^\]]+))?\]\]")
NUMBERISH = re.compile(r"^\(?-?\$?\s?[\d,]+(\.\d+)?\s?[%xXkKmM]?\)?$")


def raw_numbers(text: str) -> list[str]:
    """Numbers typed by hand. Allowed: receipt tokens, `identifiers`, years, and small counts."""
    t = TOKEN.sub(" ", text)
    t = re.sub(r"`[^`]*`", " ", t)
    bad = []
    for m in re.finditer(r"\$?\(?-?\d[\d,]*(\.\d+)?\)?(\s?(?:%|x\b|[kKmM]\b|bps))?", t):
        s = m.group(0).strip()
        start = m.start()
        if start > 0 and (t[start - 1].isalpha() or t[start - 1] in "-_/"):
            continue  # part of an identifier like INV-2041 or Q4
        end = m.end()
        if end < len(t) and (t[end].isalpha() and not m.group(2)) and t[end] not in "xX":
            continue
        digits = re.sub(r"[^\d.]", "", s)
        if re.fullmatch(r"20\d\d", digits) and not s.startswith("$"):
            continue
        if "$" not in s and not m.group(2) and "." not in s and digits.isdigit() and int(digits) <= 100:
            continue
        bad.append(s)
    return bad


def check(pack: dict, rc: Receipts) -> list[str]:
    problems: list[str] = []

    def known(rid: str, where: str):
        if rid not in rc.items:
            problems.append(f"{where}: unknown receipt {rid}")

    for i, s in enumerate(pack.get("summary", [])):
        known(s["r"], f"summary '{s['label']}'")
        if s.get("f") and s["f"] not in FORMATS:
            problems.append(f"summary '{s['label']}': format must be one of {sorted(FORMATS)}")
    for t in pack.get("tables", []):
        for ri, row in enumerate(t["rows"]):
            if len(row) != len(t["columns"]):
                problems.append(f"table '{t['title']}' row {ri + 1}: {len(row)} cells for {len(t['columns'])} columns")
            for cell in row:
                if isinstance(cell, dict):
                    known(cell["r"], f"table '{t['title']}'")
                    if cell.get("f") and cell["f"] not in FORMATS:
                        problems.append(f"table '{t['title']}': bad format {cell['f']}")
                elif NUMBERISH.match(str(cell).strip()) and str(cell).strip() not in ("", "-"):
                    problems.append(f"table '{t['title']}': typed number {cell!r}; use a receipt cell")
    seen = {c["check_id"] for c in pack.get("checks", [])}
    for cid, desc in REQUIRED_CHECKS.items():
        if cid not in seen:
            problems.append(f"missing required check '{cid}' ({desc})")
    for c in pack.get("checks", []):
        for r in c.get("receipts", []):
            known(r, f"check {c['check_id']}")
        if c["check_id"] in NEEDS_RECEIPTS and not c.get("receipts"):
            problems.append(f"check {c['check_id']} needs receipts as evidence")
    prose = [("commentary", x) for x in pack.get("commentary", [])]
    prose += [(f"issue '{x['title']}'", x["title"] + " " + x["detail"] + " " + x.get("proposed_handling", ""))
              for x in pack.get("issues", [])]
    prose += [(f"check {c['check_id']}", c["detail"]) for c in pack.get("checks", [])]
    for where, text in prose:
        for rid, f in TOKEN.findall(text):
            known(rid, where)
            if f and f not in FORMATS:
                problems.append(f"{where}: bad format {f} in [[{rid}|{f}]]")
        nums = raw_numbers(text)
        if nums:
            problems.append(f"{where}: typed numbers {nums[:5]}; write them as [[R#|fmt]] tokens")
    for x in pack.get("issues", []):
        for r in x.get("receipts", []):
            known(r, f"issue '{x['title']}'")
    if not pack.get("commentary"):
        problems.append("commentary is empty")
    return problems
