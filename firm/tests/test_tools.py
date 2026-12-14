"""Tool-level test with no model in the loop.

A scripted stand-in for the agent drives the same tools the agent uses, against a
freshly generated world, and checks the calculators against the generator's answer
key. The scripted steps live only in this test. The product never runs them.

Run: python -m tests.test_tools   (with world/serve.py running)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ops import gates  # noqa: E402
from tools.registry import Toolbox  # noqa: E402
from world.generate import COMPANIES  # noqa: E402

KEY = json.loads((ROOT / "world/out/ridgeline/answer_key.json").read_text())
WS = ROOT / "jobs" / "_tooltest"


def ref(out: str, pattern: str) -> str:
    for line in out.splitlines():
        if line.startswith("[e") and re.search(pattern, line):
            return line.split("]")[0][1:]
    raise AssertionError(f"no element matching {pattern}\n{out[:1500]}")


def main():
    if WS.exists():
        shutil.rmtree(WS)
    WS.mkdir(parents=True)
    profile = yaml.safe_load((ROOT / "clients/ridgeline/profile.yaml").read_text())
    log = []
    tb = Toolbox(WS, profile, WS, "ridgeline", lambda *a: log.append(a), gates.check, auto_release=1)
    c = lambda n, **a: tb.call(n, a)[0]  # noqa: E731

    # accounting system: GL for the LTM window, trial balance, check register
    o = c("browser_goto", url=profile["systems"][0]["url"])
    c("browser_fill_login", ref=ref(o, "User ID"), system="Accounting system", field="username")
    c("browser_fill_login", ref=ref(o, "Password"), system="Accounting system", field="password")
    o = c("browser_click", ref=ref(o, "Sign in"))
    o = c("browser_click", ref=ref(o, '"Reports"'))
    for report, frm in (("General ledger", "2025-12"), ("Trial balance", "2026-11"), ("Check register", "2026-11")):
        o = c("browser_click", ref=ref(o, report))
        o = c("browser_select", ref=ref(o, '"From period"'), option=frm)
        o = c("browser_select", ref=ref(o, '"To period"'), option="2026-11")
        o = c("browser_click", ref=ref(o, "Export CSV"))
    print("downloads:", [f["path"] for f in json.loads(c("files_list"))])

    # inbox: every attachment
    o = c("browser_goto", url=profile["systems"][1]["url"])
    c("browser_fill_login", ref=ref(o, "Email address"), system=profile["systems"][1]["name"], field="username")
    c("browser_fill_login", ref=ref(o, "Password"), system=profile["systems"][1]["name"], field="password")
    o = c("browser_click", ref=ref(o, "Sign in"))
    subjects = [l for l in o.splitlines() if "href=/message/" in l]
    for s in subjects:
        o = c("browser_click", ref=s.split("]")[0][1:])
        for a in [l for l in o.splitlines() if "href=/attachment/" in l]:
            o = c("browser_click", ref=a.split("]")[0][1:])
        o = c("browser_back")
        o = c("browser_look")
    files = [f["path"] for f in json.loads(c("files_list"))]
    print("files:", files)
    assert not any("ColoradoSprings" in f for f in files), "late file should not be there yet"

    # ledger
    gl = next(f for f in files if f.startswith("downloads/GL_detail"))
    out = json.loads(c("ledger_load", file=gl, columns={"entry_id": "entry_id", "date": "date", "account": "account",
                       "account_name": "account_name", "location": "branch", "description": "description",
                       "reference": "reference", "debit": "debit", "credit": "credit"}))
    kind = {code: k for code, _, k, _ in COMPANIES["ridgeline"].accounts}
    line = {"revenue": "revenue", "cogs": "cogs", "opex": "opex", "da": "depreciation_amortization"}
    mapping = [{"account": a["account"], "line": line.get(kind.get(a["account"]), "interest" if a["account_name"].startswith("Interest") else "income_tax")}
               for a in out["accounts"]]
    print(c("ledger_map_accounts", mapping=mapping)[:200])
    pl = json.loads(c("ledger_pl", start_month="2025-12", end_month="2026-11"))
    ebitda = pl["results"]["Total"]["ebitda"]["value"]
    print("LTM EBITDA books", ebitda, "key", KEY["ltm_ebitda_books"])
    assert abs(ebitda - KEY["ltm_ebitda_books"]) < 1

    dups = json.loads(c("ledger_duplicates", start_month="2026-11", end_month="2026-11"))["candidate_groups"]
    print("duplicate candidates:", [(d["reference"], d["entry_ids"]) for d in dups])
    assert any(d.get("reference") == KEY["duplicate"]["reference"] for d in dups)
    pl2 = json.loads(c("ledger_pl", start_month="2025-12", end_month="2026-11", exclude_entry_ids=[KEY["duplicate"]["entry_ids"][1]]))
    assert abs(pl2["results"]["Total"]["ebitda"]["value"] - KEY["ltm_ebitda_corrected"]) < 1

    # bank and debt
    bank = next(f for f in files if "Statement" in f)
    bk = json.loads(c("cite", label="Bank closing balance", file=bank, column="Balance", query="Description == 'Closing balance'", agg="value"))
    assert abs(bk["value"] - KEY["bank_closing"]) < 0.01
    tbf = next(f for f in files if "Trial_balance" in f)
    debt = json.loads(c("cite", label="Funded debt", file=tbf, column="credit", query="account in ['2500', '2600']"))
    cash = json.loads(c("cite", label="Book cash", file=tbf, column="debit", query="account == '1000'", agg="value"))
    nd = json.loads(c("combine", label="Net debt", expression=f"{debt['receipt']} - {cash['receipt']}"))
    assert abs(nd["value"] - KEY["net_debt"]) < 1, (nd, KEY["net_debt"])
    abf = next(f for f in files if "Addbacks" in f)
    ab = json.loads(c("cite", label="Supported add-backs", file=abf, column="Amount",
                      query="`Support reference`.str.startswith('MF-') or `Support reference`.str.startswith('INV-')"))
    cov = json.loads(c("combine", label="Covenant EBITDA", expression=f"{pl2['results']['Total']['ebitda']['receipt']} + {ab['receipt']}"))
    lev = json.loads(c("covenant_test", label="Total Net Leverage Ratio", numerator=nd["receipt"], denominator=cov["receipt"], limit=4.75, kind="max"))
    print("leverage", lev["ratio"], "key", KEY["leverage"], "headroom", lev["headroom_pct"])
    assert abs(lev["ratio"] - KEY["leverage"]) < 0.002

    # chase the late location; the reply should land in the inbox after release
    print(c("email_draft", to=KEY["late_contact"], subject="November KPIs", body="Could you send November KPIs?", why="missing file"))
    time.sleep(12)
    o = c("browser_goto", url=profile["systems"][1]["url"] + "/inbox")
    assert "Colorado Springs November KPIs" in o, o[:800]
    print("late reply arrived")

    # gates: a pack with a typed number must be rejected; a clean one accepted
    pack = {"title": "t", "summary": [{"label": "LTM EBITDA", "r": cov["receipt"], "f": "$m"}],
            "tables": [{"title": "Covenants", "columns": ["Test", "Actual"], "rows": [["Leverage", {"r": lev["receipt"], "f": "x"}]]}],
            "checks": [{"check_id": k, "status": "pass", "detail": "ok", "receipts": [lev["receipt"]]} for k in gates.REQUIRED_CHECKS],
            "issues": [], "commentary": ["Leverage is 4.49x."]}
    assert c("submit_pack", **pack).startswith("REJECTED")
    pack["commentary"] = [f"Leverage is [[{lev['receipt']}|x]] against a maximum of 4.75x."]
    r = c("submit_pack", **pack)
    assert r.startswith("REJECTED") and "4.75x" in r
    pack["commentary"] = [f"Leverage is [[{lev['receipt']}|x]], headroom [[{lev['headroom_receipt']}|%]]."]
    assert c("submit_pack", **pack).startswith("ACCEPTED")
    tb.close()
    print("ALL TOOL TESTS PASSED")


if __name__ == "__main__":
    main()
