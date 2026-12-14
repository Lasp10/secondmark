"""Generate a fictional PE-backed company for the demo.

Ridgeline Climate Services is a made-up HVAC services company with three
branches, owned by the made-up sponsor Harbor Peak Capital. Every number here
is synthetic. The data is built so the pipeline has real work to do:

- a general ledger that lives behind a login in the mock accounting system
- a budget, branch KPI files that arrive by email (one branch is late)
- a bank statement with checks that have not cleared yet
- a duplicated legal invoice in the reporting month
- credit agreement covenants with leverage headroom under 10%
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent / "data" / "ridgeline"
SEED = 7
PERIOD = "2026-11"
MONTHS = pd.period_range("2025-01", PERIOD, freq="M")
BRANCHES = {"DEN": "Denver", "BOU": "Boulder", "COS": "Colorado Springs"}
BASE_REV = {"DEN": 2_300_000, "BOU": 1_200_000, "COS": 1_600_000}

# account, name, type, share of branch revenue (P&L lines only)
PL_ACCOUNTS = [
    ("4000", "Service revenue", "revenue", 0.46),
    ("4100", "Installation revenue", "revenue", 0.38),
    ("4200", "Maintenance agreement revenue", "revenue", 0.16),
    ("5000", "Direct labor", "cogs", 0.31),
    ("5100", "Materials and equipment", "cogs", 0.18),
    ("5200", "Subcontractors", "cogs", 0.05),
    ("6000", "G&A salaries", "opex", 0.12),
    ("6100", "Rent", "opex", 0.025),
    ("6200", "Vehicles and fuel", "opex", 0.035),
    ("6300", "Marketing", "opex", 0.03),
    ("6400", "Professional fees", "opex", 0.008),
    ("6500", "IT and software", "opex", 0.012),
    ("6600", "Insurance", "opex", 0.015),
    ("6900", "Other G&A", "opex", 0.01),
    ("7000", "Depreciation", "da", 0.012),
    ("7100", "Amortization of intangibles", "da", 0.02),
    ("7200", "Interest expense", "interest", 0.0),
    ("7300", "Income tax expense", "tax", 0.0),
]
SEASON = {1: 1.05, 2: 0.98, 3: 0.92, 4: 0.90, 5: 0.98, 6: 1.10, 7: 1.18,
          8: 1.15, 9: 1.00, 10: 0.95, 11: 0.99, 12: 1.06}


def _gl(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    eid = 100000
    growth = {m: 1 + 0.006 * i for i, m in enumerate(MONTHS)}
    for m in MONTHS:
        d = m.end_time.date().isoformat()
        for code, br in BRANCHES.items():
            rev = BASE_REV[code] * SEASON[m.month] * growth[m]
            if str(m) == PERIOD and code == "COS":
                rev *= 0.93  # Colorado Springs misses budget in November
            for acct, name, typ, share in PL_ACCOUNTS:
                if typ in ("interest", "tax"):
                    continue
                amt = round(rev * share * rng.normal(1, 0.03), 2)
                if typ == "da" and acct == "7100":
                    amt = round(rev * share, 2)
                eid += 1
                credit = typ == "revenue"
                rows.append(dict(entry_id=f"JE{eid}", date=d, account=acct, account_name=name,
                                 branch=code, description=f"{name} - {br} - {m.strftime('%b %Y')}",
                                 reference=f"{code}-{m.strftime('%Y%m')}-{acct}",
                                 debit=0.0 if credit else amt, credit=amt if credit else 0.0))
        # corporate entries: interest and taxes
        for acct, name, amt in (("7200", "Interest expense", 330_000), ("7300", "Income tax expense", 95_000)):
            eid += 1
            rows.append(dict(entry_id=f"JE{eid}", date=d, account=acct, account_name=name, branch="CORP",
                             description=f"{name} - {m.strftime('%b %Y')}", reference=f"CORP-{m.strftime('%Y%m')}-{acct}",
                             debit=float(amt), credit=0.0))
        # quarterly sponsor monitoring fee (a permitted add-back)
        if m.month in (3, 6, 9, 12):
            eid += 1
            rows.append(dict(entry_id=f"JE{eid}", date=d, account="6400", account_name="Professional fees", branch="CORP",
                             description="Sponsor monitoring fee - Harbor Peak Capital", reference=f"HPC-MF-{m.strftime('%Y%m')}",
                             debit=50_000.0, credit=0.0))
    # November specials: add-on legal fees posted twice (same invoice), one-time recruiting
    for _ in range(2):
        eid += 1
        rows.append(dict(entry_id=f"JE{eid}", date="2026-11-18", account="6400", account_name="Professional fees",
                         branch="CORP", description="Legal fees - Alpine Air add-on acquisition (Halvorsen LLP)",
                         reference="INV-HL-20931", debit=85_000.0, credit=0.0))
    eid += 1
    rows.append(dict(entry_id=f"JE{eid}", date="2026-11-22", account="6900", account_name="Other G&A", branch="CORP",
                     description="Executive search fee - VP Operations (one-time)", reference="INV-SRCH-4410",
                     debit=40_000.0, credit=0.0))
    return pd.DataFrame(rows)


def _budget(gl: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    g = gl[gl.branch != "CORP"].copy()
    g["month"] = g.date.str[:7]
    g["amount"] = g.credit + g.debit
    b = g[g.month.str.startswith("2026")].groupby(["month", "branch", "account"], as_index=False).amount.sum()
    b["budget"] = (b.amount * rng.normal(1.02, 0.015, len(b))).round(-2)
    nov_cos_rev = (b.month == PERIOD) & (b.branch == "COS") & b.account.str.startswith("4")
    b.loc[nov_cos_rev, "budget"] = (b.loc[nov_cos_rev, "amount"] / 0.93 * 1.02).round(-2)
    return b.drop(columns="amount")


def _kpis(rng: np.random.Generator) -> dict[str, pd.DataFrame]:
    out = {}
    for code, br in BRANCHES.items():
        techs = {"DEN": 46, "BOU": 24, "COS": 33}[code]
        calls = int(techs * rng.normal(61, 3))
        out[code] = pd.DataFrame([
            ["Technicians (end of month)", techs],
            ["Service calls completed", calls],
            ["Average ticket ($)", round(float(rng.normal(612, 25)), 0)],
            ["First-time fix rate (%)", round(float(rng.normal(86 if code != "COS" else 79, 1.5)), 1)],
            ["Active maintenance agreements", int(techs * rng.normal(118, 6))],
            ["Open service backlog (jobs)", int(rng.normal(140 if code != "COS" else 260, 15))],
        ], columns=["KPI", f"{br} - Nov 2026"])
    return out


def _trial_balance(gl: pd.DataFrame, net_debt_target: float) -> pd.DataFrame:
    ytd = gl[gl.date.str.startswith("2026")]
    pl = ytd.groupby(["account", "account_name"], as_index=False)[["debit", "credit"]].sum()
    pl["debit"], pl["credit"] = (pl.debit - pl.credit).clip(lower=0), (pl.credit - pl.debit).clip(lower=0)
    cash = 2_850_000.0
    revolver = 2_000_000.0
    term_loan = round(net_debt_target + cash - revolver, -3)
    bs = pd.DataFrame([
        ("1000", "Cash - operating", cash, 0.0),
        ("1100", "Accounts receivable", 7_420_000.0, 0.0),
        ("1200", "Inventory", 1_180_000.0, 0.0),
        ("1500", "Property and equipment, net", 3_960_000.0, 0.0),
        ("1700", "Goodwill and intangibles", 108_400_000.0, 0.0),
        ("2000", "Accounts payable", 0.0, 3_310_000.0),
        ("2100", "Accrued liabilities", 0.0, 2_240_000.0),
        ("2500", "Term loan", 0.0, term_loan),
        ("2600", "Revolver", 0.0, revolver),
        ("3900", "Retained earnings (prior years)", 0.0, 2_140_000.0),
    ], columns=["account", "account_name", "debit", "credit"])
    tb = pd.concat([bs, pl], ignore_index=True)
    plug = tb.debit.sum() - tb.credit.sum()
    tb = pd.concat([tb, pd.DataFrame([("3000", "Members' equity", max(-plug, 0.0), max(plug, 0.0))],
                                     columns=tb.columns)], ignore_index=True)
    tb[["debit", "credit"]] = tb[["debit", "credit"]].round(2)
    return tb.sort_values("account").reset_index(drop=True)


def build() -> dict:
    rng = np.random.default_rng(SEED)
    ROOT.mkdir(parents=True, exist_ok=True)
    gl = _gl(rng)
    budget = _budget(gl, rng)

    # size the debt so covenant leverage lands just under the limit
    g = gl.copy()
    g["month"] = g.date.str[:7]
    ltm = g[g.month > "2025-11"]
    sign = np.where(ltm.account.str.startswith("4"), 1, -1)
    ebitda = float(((ltm.credit + ltm.debit) * sign)[ltm.account.str[:1].isin(["4", "5", "6"])].sum())
    # LTM add-backs (780K) plus the duplicate legal entry the checks will reverse (85K)
    net_debt_target = (ebitda + 780_000 + 85_000) * 4.44

    tb = _trial_balance(gl, net_debt_target)
    sys_dir = ROOT / "accounting_system"
    sys_dir.mkdir(exist_ok=True)
    gl.to_csv(sys_dir / "general_ledger.csv", index=False)
    tb.to_csv(sys_dir / "trial_balance_2026-11.csv", index=False)
    budget.to_csv(ROOT / "budget_2026.csv", index=False)

    inbox = ROOT / "inbox"
    late = ROOT / "late_mail"
    inbox.mkdir(exist_ok=True)
    late.mkdir(exist_ok=True)
    for code, df in _kpis(rng).items():
        target = late if code == "COS" else inbox
        df.to_excel(target / f"{BRANCHES[code].replace(' ', '')}_KPIs_Nov2026.xlsx", index=False)

    checks = [("1184", 61_250.0, True), ("1185", 48_900.0, True), ("1186", 112_300.0, False),
              ("1187", 50_100.0, False), ("1188", 27_640.0, True)]
    uncleared = sum(a for _, a, c in checks if not c)
    pd.DataFrame({"check_no": [c for c, _, _ in checks], "amount": [a for _, a, _ in checks],
                  "issued": "2026-11-26"}).to_csv(sys_dir / "checks_issued_2026-11.csv", index=False)
    bank = pd.DataFrame([
        ("2026-11-01", "Opening balance", None, 3_104_000.00),
        ("2026-11-28", "Check 1184", -61_250.0, None),
        ("2026-11-28", "Check 1185", -48_900.0, None),
        ("2026-11-29", "Check 1188", -27_640.0, None),
        ("2026-11-30", "Closing balance", None, 2_850_000.0 + uncleared),
    ], columns=["date", "description", "amount", "balance"])
    bank.to_csv(ROOT / "bank_statement_2026-11.csv", index=False)

    covenants = {
        "agreement": "Credit Agreement dated March 4, 2024 (Unitranche, Cedar Ridge Credit Partners as agent)",
        "test_period": "LTM ending November 30, 2026",
        "max_total_net_leverage": 4.75,
        "min_fixed_charge_coverage": 1.20,
        "addback_cap_pct_of_ebitda": 0.20,
        "permitted_addbacks": ["Sponsor monitoring fees", "Transaction costs for permitted acquisitions",
                               "Non-recurring recruiting and severance"],
        "ltm_capex": 742_000.0,
        "ltm_scheduled_principal": 415_000.0,
        "ltm_cash_taxes": 1_140_000.0,
    }
    (ROOT / "credit_agreement_covenants.json").write_text(json.dumps(covenants, indent=2))
    addbacks = pd.DataFrame([
        ("2025-12", "Sponsor monitoring fee", 50_000.0, "Sponsor monitoring fees", "HPC-MF-202512"),
        ("2026-03", "Sponsor monitoring fee", 50_000.0, "Sponsor monitoring fees", "HPC-MF-202603"),
        ("2026-06", "Sponsor monitoring fee", 50_000.0, "Sponsor monitoring fees", "HPC-MF-202606"),
        ("2026-09", "Sponsor monitoring fee", 50_000.0, "Sponsor monitoring fees", "HPC-MF-202609"),
        ("2026-04", "Integration costs - Peak Comfort add-on", 310_000.0, "Transaction costs for permitted acquisitions", "INT-PC-0426"),
        ("2026-08", "Severance - branch consolidation", 145_000.0, "Non-recurring recruiting and severance", "HR-SEV-0826"),
        ("2026-11", "Legal fees - Alpine Air add-on", 85_000.0, "Transaction costs for permitted acquisitions", "INV-HL-20931"),
        ("2026-11", "Executive search - VP Operations", 40_000.0, "Non-recurring recruiting and severance", "INV-SRCH-4410"),
    ], columns=["month", "description", "amount", "category", "support_ref"])
    addbacks.to_csv(ROOT / "addbacks_schedule.csv", index=False)
    return {"gl_rows": len(gl), "ltm_ebitda_unadjusted": round(ebitda), "net_debt_target": round(net_debt_target)}


if __name__ == "__main__":
    print(build())
