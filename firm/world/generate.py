"""Build fake portfolio companies for demos and evals.

Each company gets its own accounting system data, a mailbox full of the files a
finance team actually receives, a credit agreement written in prose, and a set
of problems planted at random from the seed. The answer key records the
problems and the true numbers so evals can grade the agent. The agent never
reads anything in this folder directly: it only sees what the mock systems
serve through a browser.
"""
from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent / "out"
PERIOD = "2026-11"
MONTHS = pd.period_range("2025-01", PERIOD, freq="M")
LTM = [str(m) for m in MONTHS[-12:]]
SEASON = {1: 1.05, 2: 0.98, 3: 0.92, 4: 0.90, 5: 0.98, 6: 1.10, 7: 1.18,
          8: 1.15, 9: 1.00, 10: 0.95, 11: 0.99, 12: 1.06}


@dataclass
class Company:
    slug: str
    name: str
    sponsor: str
    lender: str
    system: str
    locations: dict[str, str]
    base_rev: dict[str, float]
    accounts: list[tuple[str, str, str, float]]  # code, name, kind, share of location revenue
    corp_code: str
    interest_account: tuple[str, str]
    tax_account: tuple[str, str]
    legal_account: tuple[str, str]
    other_account: tuple[str, str]
    monthly_interest: float
    monthly_tax: float
    bs_accounts: dict[str, tuple[str, str]]  # role -> (code, name)
    covenants: dict
    kpis: list[tuple[str, float, float, bool]]  # name, mean, sd, scales with unit count
    unit_name: str
    units: dict[str, int]
    contacts: dict[str, dict]
    cfo: dict
    treasury: dict
    counsel: dict
    sponsor_contact: dict
    vendors: list[str] = field(default_factory=list)


RIDGELINE = Company(
    slug="ridgeline", name="Ridgeline Climate Services", sponsor="Harbor Peak Capital",
    lender="Cedar Ridge Credit Partners", system="ledgerline",
    locations={"DEN": "Denver", "BOU": "Boulder", "COS": "Colorado Springs"},
    base_rev={"DEN": 2_300_000, "BOU": 1_200_000, "COS": 1_600_000},
    accounts=[
        ("4000", "Service revenue", "revenue", 0.46), ("4100", "Installation revenue", "revenue", 0.38),
        ("4200", "Maintenance agreement revenue", "revenue", 0.16), ("5000", "Direct labor", "cogs", 0.31),
        ("5100", "Materials and equipment", "cogs", 0.18), ("5200", "Subcontractors", "cogs", 0.05),
        ("6000", "G&A salaries", "opex", 0.12), ("6100", "Rent", "opex", 0.025),
        ("6200", "Vehicles and fuel", "opex", 0.035), ("6300", "Marketing", "opex", 0.03),
        ("6400", "Professional fees", "opex", 0.008), ("6500", "IT and software", "opex", 0.012),
        ("6600", "Insurance", "opex", 0.015), ("6900", "Other G&A", "opex", 0.01),
        ("7000", "Depreciation", "da", 0.012), ("7100", "Amortization of intangibles", "da", 0.02),
    ],
    corp_code="CORP", interest_account=("7200", "Interest expense"), tax_account=("7300", "Income tax expense"),
    legal_account=("6400", "Professional fees"), other_account=("6900", "Other G&A"),
    monthly_interest=330_000, monthly_tax=95_000,
    bs_accounts={"cash": ("1000", "Cash - operating"), "ar": ("1100", "Accounts receivable"),
                 "inv": ("1200", "Inventory"), "ppe": ("1500", "Property and equipment, net"),
                 "gw": ("1700", "Goodwill and intangibles"), "ap": ("2000", "Accounts payable"),
                 "accr": ("2100", "Accrued liabilities"), "term": ("2500", "Term loan"),
                 "rev": ("2600", "Revolver"), "eq": ("3000", "Members' equity"),
                 "re": ("3900", "Retained earnings (prior years)")},
    covenants={"leverage_name": "Total Net Leverage Ratio", "leverage_max": 4.75,
               "coverage_name": "Fixed Charge Coverage Ratio", "coverage_min": 1.20, "addback_cap": 0.20,
               "agreement": "Credit Agreement dated as of March 4, 2024"},
    kpis=[("Service calls completed", 61, 3, True), ("Average ticket ($)", 612, 25, False),
          ("First-time fix rate (%)", 86, 1.5, False), ("Active maintenance agreements", 118, 6, True)],
    unit_name="technicians", units={"DEN": 46, "BOU": 24, "COS": 33},
    contacts={"DEN": {"name": "Marcus Lee", "title": "Branch Controller, Denver"},
              "BOU": {"name": "Priya Raman", "title": "Branch Controller, Boulder"},
              "COS": {"name": "Dana Whitfield", "title": "Branch Controller, Colorado Springs"}},
    cfo={"name": "Elaine Porter", "title": "CFO"}, treasury={"name": "Front Range Bank", "title": "Commercial Banking"},
    counsel={"name": "Halvorsen LLP", "title": "Deal counsel"},
    sponsor_contact={"name": "Tom Ashby", "title": "Operating Partner, Harbor Peak Capital"},
    vendors=["Halvorsen LLP", "Brightline Advisory", "Summit Legal Group"],
)

KEYSTONE = Company(
    slug="keystone", name="Keystone Dental Partners", sponsor="Larkspur Equity", lender="Bluewater Capital",
    system="booksmith",
    locations={"LAN": "Lancaster", "YRK": "York", "HBG": "Harrisburg", "RDG": "Reading"},
    base_rev={"LAN": 1_150_000, "YRK": 880_000, "HBG": 1_020_000, "RDG": 760_000},
    accounts=[
        ("R-110", "Patient fee revenue", "revenue", 0.71), ("R-120", "Insurance capitation revenue", "revenue", 0.22),
        ("R-130", "Product sales", "revenue", 0.07), ("C-210", "Associate dentist compensation", "cogs", 0.27),
        ("C-220", "Hygienist wages", "cogs", 0.11), ("C-230", "Dental supplies", "cogs", 0.065),
        ("C-240", "Lab fees", "cogs", 0.055), ("X-310", "Front office wages", "opex", 0.09),
        ("X-320", "Occupancy", "opex", 0.06), ("X-330", "Patient marketing", "opex", 0.03),
        ("X-340", "Legal and consulting", "opex", 0.006), ("X-350", "Practice software", "opex", 0.015),
        ("X-360", "Malpractice insurance", "opex", 0.012), ("X-390", "Miscellaneous admin", "opex", 0.01),
        ("N-410", "Depreciation expense", "da", 0.018), ("N-420", "Amortization - acquired intangibles", "da", 0.024),
    ],
    corp_code="MSO", interest_account=("N-510", "Interest on term debt"), tax_account=("N-610", "State and federal tax"),
    legal_account=("X-340", "Legal and consulting"), other_account=("X-390", "Miscellaneous admin"),
    monthly_interest=270_000, monthly_tax=60_000,
    bs_accounts={"cash": ("A-100", "Operating cash - Bluewater"), "ar": ("A-120", "Patient and insurance receivables"),
                 "inv": ("A-140", "Supplies inventory"), "ppe": ("A-160", "Equipment and leaseholds, net"),
                 "gw": ("A-180", "Goodwill and practice intangibles"), "ap": ("L-200", "Trade payables"),
                 "accr": ("L-220", "Accrued payroll and other"), "term": ("L-250", "First lien term loan"),
                 "rev": ("L-260", "Delayed draw term loan"), "eq": ("E-300", "Contributed capital"),
                 "re": ("E-390", "Accumulated earnings")},
    covenants={"leverage_name": "Senior Secured Leverage Ratio", "leverage_max": 5.25,
               "coverage_name": "Interest Coverage Ratio", "coverage_min": 2.00, "addback_cap": 0.25,
               "agreement": "First Lien Credit Agreement dated as of August 19, 2025"},
    kpis=[("Patient visits", 210, 9, True), ("New patients", 19, 2, True),
          ("Collections rate (%)", 96.5, 0.8, False), ("Hygiene share of production (%)", 31, 1.5, False)],
    unit_name="chairs", units={"LAN": 14, "YRK": 11, "HBG": 12, "RDG": 9},
    contacts={"LAN": {"name": "Rosa Delgado", "title": "Practice Manager, Lancaster"},
              "YRK": {"name": "Ben Okafor", "title": "Practice Manager, York"},
              "HBG": {"name": "Claire Novak", "title": "Practice Manager, Harrisburg"},
              "RDG": {"name": "Jamal Hughes", "title": "Practice Manager, Reading"}},
    cfo={"name": "Victor Lin", "title": "VP Finance"}, treasury={"name": "Bluewater Bank", "title": "Treasury services"},
    counsel={"name": "Marrow & Pike LLP", "title": "Deal counsel"},
    sponsor_contact={"name": "Hannah Cole", "title": "Principal, Larkspur Equity"},
    vendors=["Marrow & Pike LLP", "Crestview Consulting", "Arden Transaction Advisors"],
)

COMPANIES = {c.slug: c for c in (RIDGELINE, KEYSTONE)}


def email_for(company: Company, person: dict) -> str:
    first, last = person["name"].split(" ", 1)
    domain = company.slug + ".example"
    return f"{first[0].lower()}{last.split()[-1].lower()}@{domain}"


def build(company: Company, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    out = OUT / company.slug
    if out.exists():
        shutil.rmtree(out)
    sysdir, mail = out / "system", out / "mail"
    sysdir.mkdir(parents=True)
    (mail / "attachments").mkdir(parents=True)

    # ---- planted problems, chosen by the seed ----
    late_loc = str(rng.choice(list(company.locations)))
    miss_loc = str(rng.choice([c for c in company.locations if c != late_loc]))
    dup_vendor = str(rng.choice(company.vendors))
    dup_amount = float(rng.choice([62_500, 74_800, 85_000, 91_250, 118_400]))
    dup_ref = f"INV-{dup_vendor.split()[0][:3].upper()}-{int(rng.integers(10000, 99999))}"
    tight = bool(rng.random() < 0.7)
    cushion = float(rng.uniform(0.04, 0.09) if tight else rng.uniform(0.16, 0.25))

    # ---- general ledger ----
    rows, eid = [], int(rng.integers(100000, 400000))

    def add(date, acct, loc, desc, ref, amount, credit=False):
        nonlocal eid
        eid += 1
        rows.append(dict(entry_id=f"{eid}", date=date, account=acct[0], account_name=acct[1], location=loc,
                         description=desc, reference=ref, debit=0.0 if credit else round(amount, 2),
                         credit=round(amount, 2) if credit else 0.0))
        return f"{eid}"

    for i, m in enumerate(MONTHS):
        d = m.end_time.date().isoformat()
        growth = 1 + 0.006 * i
        for loc, locname in company.locations.items():
            rev = company.base_rev[loc] * SEASON[m.month] * growth
            if str(m) == PERIOD and loc == miss_loc:
                rev *= 0.93
            for code, name, kind, share in company.accounts:
                amt = rev * share * (1 if kind == "da" else rng.normal(1, 0.03))
                add(d, (code, name), loc, f"{name} - {locname} - {m.strftime('%b %Y')}",
                    f"{loc}-{m.strftime('%Y%m')}-{code}", amt, credit=(kind == "revenue"))
        add(d, company.interest_account, company.corp_code, f"Interest - {m.strftime('%b %Y')}",
            f"{company.corp_code}-INT-{m.strftime('%Y%m')}", company.monthly_interest)
        add(d, company.tax_account, company.corp_code, f"Tax provision - {m.strftime('%b %Y')}",
            f"{company.corp_code}-TAX-{m.strftime('%Y%m')}", company.monthly_tax)
        if m.month in (3, 6, 9, 12):
            add(d, company.legal_account, company.corp_code, f"Sponsor monitoring fee - {company.sponsor}",
                f"MF-{m.strftime('%Y%m')}", 50_000)
    dup_ids = [add(f"{PERIOD}-18", company.legal_account, company.corp_code,
                   f"{dup_vendor} - add-on acquisition legal work", dup_ref, dup_amount) for _ in range(2)]
    search_ref = f"INV-SRCH-{int(rng.integers(1000, 9999))}"
    add(f"{PERIOD}-22", company.other_account, company.corp_code, "Executive search fee - one-time",
        search_ref, 40_000)
    gl = pd.DataFrame(rows)

    # ---- add-back schedule (two lines have no support in the ledger) ----
    addbacks = [(mth, "Sponsor monitoring fee", 50_000.0, "Sponsor fees", f"MF-{mth.replace('-', '')}")
                for mth in LTM if int(mth[-2:]) in (3, 6, 9, 12)]
    addbacks += [(PERIOD, f"Legal fees - add-on acquisition ({dup_vendor})", dup_amount, "Transaction costs", dup_ref),
                 (PERIOD, "Executive search - one-time", 40_000.0, "Non-recurring costs", search_ref)]
    unsupported = [("2026-04", "Integration costs - add-on", float(rng.choice([260_000, 310_000, 345_000])),
                    "Transaction costs", f"INT-{int(rng.integers(100, 999))}"),
                   ("2026-08", "Severance - restructuring", float(rng.choice([120_000, 145_000, 165_000])),
                    "Non-recurring costs", f"HR-{int(rng.integers(100, 999))}")]
    addbacks += unsupported
    ab = pd.DataFrame(addbacks, columns=["Month", "Description", "Amount", "Category", "Support reference"])

    # ---- true numbers ----
    g = gl.assign(month=gl.date.str[:7])
    kind = {c: k for c, _, k, _ in company.accounts}
    kind[company.interest_account[0]] = "interest"
    kind[company.tax_account[0]] = "tax"
    g["kind"] = g.account.map(kind)
    g["amt"] = np.where(g.kind == "revenue", g.credit - g.debit, g.debit - g.credit)
    ltm = g[g.month.isin(LTM)]
    by = ltm.groupby("kind").amt.sum()
    ebitda_books = float(by["revenue"] - by["cogs"] - by["opex"])
    ebitda_corrected = ebitda_books + dup_amount
    ab_ltm = ab[ab.Month.isin(LTM)]
    supported_total = float(ab_ltm[~ab_ltm["Support reference"].isin([u[4] for u in unsupported])].Amount.sum())
    all_total = float(ab_ltm.Amount.sum())
    cov_ebitda = ebitda_corrected + supported_total
    lev_target = company.covenants["leverage_max"] * (1 - cushion)
    net_debt = round(cov_ebitda * lev_target, -3)

    # ---- trial balance at period end ----
    ytd = g[g.month.str.startswith("2026")]
    pl = ytd.groupby(["account", "account_name"], as_index=False)[["debit", "credit"]].sum()
    net = pl.debit - pl.credit
    pl["debit"], pl["credit"] = net.clip(lower=0), (-net).clip(lower=0)
    b = company.bs_accounts
    cash = float(round(rng.uniform(2.2e6, 3.4e6), -3))
    revolver = float(round(rng.uniform(1.0e6, 3.0e6), -5))
    term = net_debt + cash - revolver
    gw = round(cov_ebitda * 8.0, -5)
    bs = pd.DataFrame([
        (*b["cash"], cash, 0.0), (*b["ar"], round(cov_ebitda * 0.5, -4), 0.0), (*b["inv"], round(cov_ebitda * 0.08, -4), 0.0),
        (*b["ppe"], round(cov_ebitda * 0.27, -4), 0.0), (*b["gw"], gw, 0.0), (*b["ap"], 0.0, round(cov_ebitda * 0.23, -4)),
        (*b["accr"], 0.0, round(cov_ebitda * 0.15, -4)), (*b["term"], 0.0, term), (*b["rev"], 0.0, revolver),
        (*b["re"], 0.0, round(cov_ebitda * 0.15, -4)),
    ], columns=["account", "account_name", "debit", "credit"])
    tb = pd.concat([bs, pl], ignore_index=True)
    plug = tb.debit.sum() - tb.credit.sum()
    tb = pd.concat([tb, pd.DataFrame([(*b["eq"], max(-plug, 0.0), max(plug, 0.0))], columns=tb.columns)])
    tb[["debit", "credit"]] = tb[["debit", "credit"]].round(2)
    tb = tb.sort_values("account").reset_index(drop=True)

    # ---- checks issued and bank statement ----
    nchecks = 6
    chk_amounts = [float(round(rng.uniform(15_000, 130_000), 2)) for _ in range(nchecks)]
    first_no = int(rng.integers(1100, 9000))
    cleared = [True, True, False, True, False, True]
    disb = pd.DataFrame({"number": [str(first_no + i) for i in range(nchecks)], "amount": chk_amounts,
                         "date": f"{PERIOD}-26", "payee": [f"Vendor {i + 1}" for i in range(nchecks)]})
    outstanding = float(sum(a for a, c in zip(chk_amounts, cleared) if not c))
    bank_close = round(cash + outstanding, 2)
    bank_rows = [(f"{PERIOD}-01", "Opening balance", None, round(bank_close + sum(a for a, c in zip(chk_amounts, cleared) if c) + 410_000, 2))]
    bank_rows.append((f"{PERIOD}-15", "Customer receipts (lockbox)", 1_250_000.0, None))
    bank_rows.append((f"{PERIOD}-20", "Payroll and vendor ACH", -1_660_000.0, None))
    for n, a, c in zip(disb.number, chk_amounts, cleared):
        if c:
            bank_rows.append((f"{PERIOD}-28", f"Check {n}", -a, None))
    bank_rows.append((f"{PERIOD}-30", "Closing balance", None, bank_close))
    bank = pd.DataFrame(bank_rows, columns=["Date", "Description", "Amount", "Balance"])

    # ---- budget ----
    gb = g[(g.location != company.corp_code) & g.month.str.startswith("2026")]
    bud = gb.assign(v=gb.debit + gb.credit).groupby(["month", "location", "account", "account_name"]).v.sum().reset_index()
    bud.columns = ["Month", "Location", "Account", "Account name", "Budget"]
    bud["Budget"] = (bud.Budget * rng.normal(1.02, 0.015, len(bud))).round(-2)
    fix = (bud.Month == PERIOD) & (bud.Location == miss_loc) & bud.Account.map(lambda a: kind.get(a) == "revenue")
    bud.loc[fix, "Budget"] = (bud.loc[fix, "Budget"] / 0.93).round(-2)

    # ---- system exports, in each system's own format ----
    if company.system == "ledgerline":
        gl.rename(columns={"location": "branch"}).to_csv(sysdir / "gl.csv", index=False)
        tb.to_csv(sysdir / "tb.csv", index=False)
        disb.rename(columns={"number": "check_no", "date": "issued"})[["check_no", "payee", "amount", "issued"]].to_csv(
            sysdir / "checks.csv", index=False)
    else:
        bk = pd.DataFrame({"Txn #": "J" + gl.entry_id, "Posting Date": gl.date, "GL Acct": gl.account,
                           "Account Description": gl.account_name, "Location": gl.location, "Memo": gl.description,
                           "Doc Ref": gl.reference, "Amount": (gl.debit - gl.credit).round(2)})
        bk.to_excel(sysdir / "gl.xlsx", index=False)
        pd.DataFrame({"GL Acct": tb.account, "Account Description": tb.account_name,
                      "Balance": (tb.debit - tb.credit).round(2)}).to_excel(sysdir / "tb.xlsx", index=False)
        pd.DataFrame({"Payment #": disb.number, "Payee": disb.payee, "Method": "Check", "Amount": disb.amount,
                      "Date": disb.date}).to_excel(sysdir / "checks.xlsx", index=False)

    # ---- mailbox ----
    msgs = []
    att = mail / "attachments"

    def mailmsg(sender, subject, body, files=(), date="2026-12-01T09:00", held_until_chase=None):
        msgs.append({"id": len(msgs) + 1, "from_name": sender["name"], "from": email_for(company, sender),
                     "subject": subject, "body": body, "attachments": list(files), "date": date,
                     "held_until_chase": held_until_chase})

    capex = pd.DataFrame({"Month": LTM, "Capital expenditures": [round(float(rng.uniform(45_000, 85_000)), -2) for _ in LTM]})
    capex_file = f"Capex_by_month_LTM_{PERIOD}.xlsx"
    capex.to_excel(att / capex_file, index=False)
    orig_principal = round(term * 1.02, -5)
    ca = credit_agreement(company, orig_principal)
    ca_file = f"{company.name.split()[0]}_Credit_Agreement_Excerpt.pdf"
    write_pdf(att / ca_file, ca)
    mailmsg(company.counsel, "Executed credit agreement (financial covenants excerpt)",
            "Attached is the executed excerpt with the financial covenant definitions for your files.",
            [ca_file], "2026-09-02T10:12")
    bud_file = f"FY2026_Budget_{company.slug}.xlsx"
    bud.to_excel(att / bud_file, index=False)
    ab_file = f"EBITDA_Addbacks_LTM_{PERIOD}.xlsx"
    ab.to_excel(att / ab_file, index=False)
    mailmsg(company.cfo, f"November close support: budget and add-backs",
            "Team, budget file, our add-back schedule and the capex ledger for the November lender package "
            "attached. Let me know if you need anything else.", [bud_file, ab_file, capex_file], "2026-12-02T08:41")
    bank_file = f"Statement_Operating_{PERIOD}.csv"
    bank.to_csv(att / bank_file, index=False)
    mailmsg(company.treasury, f"Your account statement for November 2026",
            "Your monthly statement for the operating account is attached.", [bank_file], "2026-12-03T06:00")
    mailmsg(company.sponsor_contact, "November package",
            f"Can we get the November sponsor and lender package this week? {company.lender} asked about "
            "covenant headroom on the last call.", [], "2026-12-08T17:20")
    for loc, locname in company.locations.items():
        units = company.units[loc]
        kp = [[company.unit_name.capitalize() + " (end of month)", units]] + [
            [k, round(float(rng.normal(mu * units, sd * units ** 0.5) if scales else rng.normal(mu, sd)), 1)]
            for k, mu, sd, scales in company.kpis]
        f = f"{locname.replace(' ', '')}_KPIs_Nov2026.xlsx"
        pd.DataFrame(kp, columns=["KPI", f"{locname} - Nov 2026"]).to_excel(att / f, index=False)
        contact = company.contacts[loc]
        if loc == late_loc:
            mailmsg(contact, f"{locname} November KPIs", "Sorry for the delay. November KPIs attached.", [f],
                    "2026-12-14T09:00", held_until_chase=email_for(company, contact))
        else:
            mailmsg(contact, f"{locname} November KPIs", "November KPIs attached.", [f], "2026-12-04T15:30")
    msgs.append({"id": len(msgs) + 1, "from_name": "Office Facilities", "from": "facilities@" + company.slug + ".example",
                 "subject": "Holiday parking schedule", "body": "Lot B closes Dec 23 to Jan 2.", "attachments": [],
                 "date": "2026-12-05T12:00", "held_until_chase": None})
    (mail / "messages.json").write_text(json.dumps(msgs, indent=2))

    directory = [{"name": p["name"], "title": p["title"], "email": email_for(company, p)}
                 for p in [company.cfo, company.sponsor_contact, *company.contacts.values()]]
    key = {
        "company": company.name, "seed": seed, "period": PERIOD,
        "ltm_months": LTM,
        "ltm_ebitda_books": round(ebitda_books, 2),
        "duplicate": {"reference": dup_ref, "amount": dup_amount, "entry_ids": dup_ids, "vendor": dup_vendor},
        "ltm_ebitda_corrected": round(ebitda_corrected, 2),
        "addbacks_ltm_total": all_total, "addbacks_supported_total": supported_total,
        "addbacks_unsupported": [{"description": u[1], "amount": u[2], "reference": u[4]} for u in unsupported],
        "covenant_ebitda_supported_only": round(cov_ebitda, 2),
        "net_debt": round(net_debt, 2), "cash_books": cash, "bank_closing": bank_close,
        "outstanding_checks": outstanding,
        "leverage": round(net_debt / cov_ebitda, 3), "leverage_max": company.covenants["leverage_max"],
        "headroom_pct": round(cushion, 4), "headroom_flag_expected": cushion < 0.10,
        "late_location": company.locations[late_loc], "late_contact": email_for(company, company.contacts[late_loc]),
        "location_below_budget": company.locations[miss_loc],
    }
    (out / "answer_key.json").write_text(json.dumps(key, indent=2))
    (out / "directory.json").write_text(json.dumps(directory, indent=2))
    return key


def credit_agreement(c: Company, orig_principal: float) -> str:
    cv = c.covenants
    cov_line = ("Consolidated EBITDA minus Capital Expenditures and cash taxes, divided by the sum of cash "
                "Interest Expense and scheduled principal payments" if "Fixed" in cv["coverage_name"]
                else "Consolidated EBITDA divided by cash Interest Expense")
    return f"""{cv['agreement'].upper()}
among {c.name.upper()}, as Borrower, the Lenders party hereto, and {c.lender.upper()}, as Administrative Agent

EXCERPT: ARTICLE I (DEFINITIONS) AND SECTION 7.11 (FINANCIAL COVENANTS)

"Consolidated EBITDA" means, for any Test Period, Consolidated Net Income for such period plus, without
duplication and to the extent deducted in computing Consolidated Net Income: (a) Interest Expense; (b) provision
for taxes based on income; (c) depreciation and amortization expense; (d) management, monitoring and advisory
fees paid to the Sponsor; (e) fees, costs and expenses incurred in connection with any Permitted Acquisition,
whether or not consummated; and (f) non-recurring or unusual costs, including severance, relocation and
recruiting costs; provided that the aggregate amount added back pursuant to clauses (e) and (f) for any Test
Period shall not exceed {int(cv['addback_cap'] * 100)}% of Consolidated EBITDA for such Test Period (calculated before
giving effect to such add-backs). Each amount added back under clauses (d) through (f) shall be supported by
reasonably detailed documentation delivered to the Administrative Agent upon request.

"Test Period" means the four consecutive fiscal quarters, or for monthly reporting the twelve consecutive months,
most recently ended.

"Consolidated Net Debt" means the aggregate principal amount of all funded Indebtedness (including the Term Loans
and all outstanding Revolving or Delayed Draw Loans) minus unrestricted cash and cash equivalents of the Borrower,
in each case as of the last day of the Test Period, determined on the basis of the Borrower's books.

"{cv['leverage_name']}" means the ratio of Consolidated Net Debt as of the last day of the Test Period to
Consolidated EBITDA for such Test Period.

"{cv['coverage_name']}" means, for any Test Period, {cov_line}.

SECTION 7.11 FINANCIAL COVENANTS.
(a) The Borrower shall not permit the {cv['leverage_name']} as of the last day of any Test Period to exceed
{cv['leverage_max']:.2f} to 1.00.
(b) The Borrower shall not permit the {cv['coverage_name']} for any Test Period to be less than
{cv['coverage_min']:.2f} to 1.00.

Schedule 7.11 (for Test Periods ending in fiscal year 2026): Capital Expenditures shall be determined by
reference to the Borrower's capital expenditure ledger; scheduled principal payments are 1.00% per annum of the
original Term Loan principal of ${orig_principal:,.0f}, payable quarterly. Cash taxes for any Test Period equal the
provision for taxes based on income recorded in such period.
"""


def write_pdf(path: Path, text: str) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=letter)
    story = []
    for para in text.strip().split("\n\n"):
        story.append(Paragraph(para.replace("\n", " "), styles["BodyText"]))
        story.append(Spacer(1, 8))
    doc.build(story)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--company", choices=list(COMPANIES) + ["all"], default="all")
    a = ap.parse_args()
    for slug in (COMPANIES if a.company == "all" else [a.company]):
        k = build(COMPANIES[slug], a.seed if slug == "ridgeline" else a.seed + 1)
        print(slug, json.dumps({x: k[x] for x in ("ltm_ebitda_books", "leverage", "headroom_pct", "late_location")}))
