"""Signals: where lenders disagree, and which loans are sliding."""
from __future__ import annotations

import pandas as pd


def fund_level(pos: pd.DataFrame) -> pd.DataFrame:
    """One row per (borrower, tranche, fund): principal-weighted mark. Positions that fail
    the units check are dropped, since their marks are not comparable."""
    pos = pos[pos.unit_ok]
    pos = pos.assign(tranche=pos.instrument + ":" + pos.maturity_year.fillna(0).astype(int).astype(str))
    g = pos.groupby(["borrower", "instrument", "tranche", "manager", "fund", "cik"], dropna=True)
    out = g.agg(
        principal=("principal", "sum"),
        fv=("fv", "sum"),
        pik=("pik", "any"),
        nonaccrual_text=("nonaccrual_text", "any"),
        liens=("lien", lambda s: ",".join(sorted(set(s)))),
        example=("ident", "first"),
        url=("url", "first"),
    ).reset_index()
    out["mark"] = 100 * out.fv / out.principal
    return out


COMPARABLE = {"term", "first_out", "last_out", "junior"}


def dispersion(fl: pd.DataFrame, min_principal: float = 1e6) -> pd.DataFrame:
    """Borrowers held by 2+ managers, ranked by how far apart their marks are.

    Within one manager we take the median mark (sister funds usually mark alike).
    Only first-lien-or-unknown positions are compared, to avoid comparing a senior
    loan with a junior one.
    """
    # Revolvers and delayed-draw lines are often reported at commitment size with tiny fair
    # values; they create fake disagreement. Compare funded term tranches only.
    x = fl[(fl.principal >= min_principal) & fl.instrument.isin(COMPARABLE)]
    # Same borrower, same tranche class. Maturity year must match when both sides know it.
    x = x.assign(key=x.borrower + " | " + x.instrument)
    m = (
        x.groupby(["key", "manager"])
        .agg(mark=("mark", "median"), principal=("principal", "sum"), funds=("fund", "nunique"),
             pik=("pik", "any"), nonaccrual_text=("nonaccrual_text", "any"))
        .reset_index()
    )
    agg = m.groupby("key").agg(
        managers=("manager", "nunique"),
        lo=("mark", "min"),
        hi=("mark", "max"),
        median=("mark", "median"),
        principal=("principal", "sum"),
        pik_any=("pik", "any"),
        nonaccrual_any=("nonaccrual_text", "any"),
    )
    agg = agg[agg.managers >= 2].copy()
    agg["spread_pts"] = agg.hi - agg.lo
    detail = (
        m.sort_values("mark")
        .groupby("key")
        .apply(lambda d: "; ".join(f"{r.manager} {r.mark:.1f}" for r in d.itertuples()), include_groups=False)
    )
    agg["marks_by_manager"] = detail
    return agg.sort_values("spread_pts", ascending=False).reset_index()


def drift(prev: pd.DataFrame, cur: pd.DataFrame) -> pd.DataFrame:
    """Quarter-over-quarter mark change per (borrower, fund). Big drops = early warning."""
    a = prev[["borrower", "tranche", "fund", "mark", "pik"]].rename(columns={"mark": "mark_prev", "pik": "pik_prev"})
    b = cur[["borrower", "tranche", "manager", "fund", "mark", "pik", "principal"]]
    j = b.merge(a, on=["borrower", "tranche", "fund"], how="inner")
    j["change_pts"] = j.mark - j.mark_prev
    j["new_pik"] = j.pik & ~j.pik_prev
    return j.sort_values("change_pts")
