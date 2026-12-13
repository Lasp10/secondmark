"""Turn raw soi.tsv rows into clean loan positions.

One output row = one debt position held by one BDC at one quarter-end, with
principal, cost, fair value and the mark (fair value per 100 of principal).
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

COLS = {
    "adsh": "adsh",
    "cik": "cik",
    "name": "fund",
    "ddate": "date",
    "qtrs": "qtrs",
    "form": "form",
    "filed": "filed",
    "inlineurl": "url",
    "Investment, Identifier Axis": "ident",
    "Investment Owned, Balance, Principal Amount": "principal",
    "Investment Owned, Cost": "cost",
    "Investment Owned, Fair Value": "fv",
    "Investment Maturity Date": "maturity",
    "Investment, Interest Rate, Paid in Kind": "pik_rate",
    "Investment, Non-income Producing [true false]": "non_income",
}

# Several managers run many BDCs that mark the same loan identically.
# Disagreement only means something ACROSS managers, so we group funds by manager.
MANAGER_OVERRIDES = {
    "OWL ROCK": "BLUE OWL",
    "MSC": "MAIN STREET",
    "MAIN STREET": "MAIN STREET",
    "NMF": "NEW MOUNTAIN",
    "BCP": "BC PARTNERS",
    "BC PARTNERS": "BC PARTNERS",
    "KENNEDY LEWIS": "KENNEDY LEWIS",
    "JOHN HANCOCK": "MANULIFE",
    "MANULIFE": "MANULIFE",
    "BLUE OWL": "BLUE OWL",
    "NORTH HAVEN": "MORGAN STANLEY",
    "SL INVESTMENT": "MORGAN STANLEY",
    "T SERIES": "MORGAN STANLEY",
    "LGAM": "MORGAN STANLEY",
    "NC SLF": "NUVEEN CHURCHILL",
    "NUVEEN CHURCHILL": "NUVEEN CHURCHILL",
    "GOLDMAN SACHS": "GOLDMAN SACHS",
    "PHILLIP STREET": "GOLDMAN SACHS",
    "WEST BAY": "GOLDMAN SACHS",
    "MORGAN STANLEY": "MORGAN STANLEY",
    "KAYNE": "KAYNE ANDERSON",
    "FIRST EAGLE": "FIRST EAGLE",
    "SIXTH STREET": "SIXTH STREET",
    "NEW MOUNTAIN": "NEW MOUNTAIN",
    "BAIN CAPITAL": "BAIN CAPITAL",
    "OAKTREE": "OAKTREE",
    "CARLYLE": "CARLYLE",
    "TCG BDC": "CARLYLE",
    "PALMER SQUARE": "PALMER SQUARE",
    "STONE POINT": "STONE POINT",
    "FIDELITY": "FIDELITY",
    "BLACKROCK": "BLACKROCK",
    "TCP": "BLACKROCK",
    "MSD": "MSD",
    "AB PRIVATE": "ALLIANCEBERNSTEIN",
    "ANTARES": "ANTARES",
    "APOLLO": "APOLLO",
    "MIDCAP": "APOLLO",
    "MORNINGSTAR": "MORNINGSTAR",
    "LORD ABBETT": "LORD ABBETT",
    "T. ROWE": "T ROWE PRICE",
    "TPG": "TPG",
    "TWIN BROOK": "ANGELO GORDON",
    "AG TWIN": "ANGELO GORDON",
}


def manager_of(fund: str) -> str:
    f = fund.upper().replace(",", "")
    for k, v in MANAGER_OVERRIDES.items():
        if f.startswith(k):
            return v
    return f.split()[0]


PIK_RE = re.compile(r"\bPIK\b|paid[- ]in[- ]kind", re.I)
NONACCRUAL_RE = re.compile(r"non[- ]?accrual", re.I)
SECOND_LIEN_RE = re.compile(r"second lien|2nd lien|junior|subordinat|mezz|unsecured", re.I)
FIRST_LIEN_RE = re.compile(r"first lien|1st lien|senior secured|unitranche|first-lien", re.I)
NON_LOAN_RE = re.compile(
    r"\b(?:units?|shares|warrants?|common|preferred|equity|stock|membership interests?|"
    r"LP interest|partnership interest|corporate bond|notes due|CLO|subordinated notes)\b",
    re.I,
)


MAT_RE = re.compile(r"(?:Maturity|Matures?|Due)\D{0,25}?(\d{1,2}/\d{1,2}/(\d{2,4}))", re.I)


def instrument_of(ident: str) -> str:
    """Coarse tranche class. Different classes of one borrower are NOT comparable."""
    t = ident.lower()
    if "last out" in t or "last-out" in t:
        return "last_out"
    if "first out" in t or "first-out" in t:
        return "first_out"
    if "revolv" in t:
        return "revolver"
    if "delayed draw" in t or "ddtl" in t or "dd term" in t:
        return "ddtl"
    if SECOND_LIEN_RE.search(ident):
        return "junior"
    if "holdings ii" in t or "holdco" in t and "pik" in t:
        return "holdco"
    return "term"


def maturity_year_from_text(ident: str) -> float:
    m = MAT_RE.search(ident)
    if not m:
        return float("nan")
    y = int(m.group(2))
    return float(y + 2000 if y < 100 else y)


def load_positions(soi_path: Path | str, period: str) -> pd.DataFrame:
    """Debt positions at `period` (YYYY-MM-DD) from one soi.tsv."""
    raw = pd.read_csv(soi_path, sep="\t", dtype=str, usecols=list(COLS), low_memory=False)
    df = raw.rename(columns=COLS)
    df = df[df.ident.notna() & (df.date == period) & (df.qtrs == "0")]
    for c in ("principal", "cost", "fv", "pik_rate"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df.principal > 0) & df.fv.notna() & (df.fv >= 0)]
    # Drop equity-like and bond lines; we want private loans.
    df = df[~df.ident.str.contains(NON_LOAN_RE)]
    df["mark"] = 100 * df.fv / df.principal
    # Units check: cost is booked in USD like fair value. If cost/principal is far from par,
    # principal is usually in a foreign currency (EUR, GBP, CAD...) and the mark is meaningless.
    df["cost_ratio"] = df.cost / df.principal
    df["unit_ok"] = df.cost_ratio.between(0.80, 1.05)
    df = df[(df.mark <= 130)]  # above 130 is almost always a units/scale error
    df["manager"] = df.fund.map(manager_of)
    df["pik"] = df.ident.str.contains(PIK_RE) | (df.pik_rate.fillna(0) > 0)
    df["nonaccrual_text"] = df.ident.str.contains(NONACCRUAL_RE)
    df["lien"] = "unknown"
    df.loc[df.ident.str.contains(FIRST_LIEN_RE), "lien"] = "first"
    df.loc[df.ident.str.contains(SECOND_LIEN_RE), "lien"] = "junior"
    df["instrument"] = df.ident.map(instrument_of)
    mat = pd.to_datetime(df.maturity, errors="coerce").dt.year
    df["maturity_year"] = mat.fillna(df.ident.map(maturity_year_from_text))
    df["period"] = period
    # A single 10-K/10-Q can be amended; keep the latest filing per fund.
    latest = df.groupby("cik").filed.transform("max")
    df = df[df.filed == latest]
    return df.reset_index(drop=True)
