"""Peer gap: how far a fund's marks sit above what OTHER managers say the same loans are worth.

For every loan tranche a fund holds that at least one other manager also holds, the
peer mark is the median mark across the other managers. The fund's "peer-adjusted value"
replaces its own mark with the peer mark. The gap, in dollars and as a share of the
book, is the headline number for a buyer: how much of the stated value the rest of the
market does not back up.

Loans nobody else holds keep the fund's own mark here. The pricing model treats those
separately (wider uncertainty), since there is no peer evidence either way.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .analytics import COMPARABLE


def peer_marks(fl: pd.DataFrame, min_principal: float = 250e3) -> pd.DataFrame:
    """Per (borrower, instrument, manager): that manager's median mark."""
    x = fl[(fl.principal >= min_principal) & fl.instrument.isin(COMPARABLE)]
    return (
        x.groupby(["borrower", "instrument", "manager"])
        .agg(mgr_mark=("mark", "median"))
        .reset_index()
    )


def fund_positions_with_peers(fl: pd.DataFrame) -> pd.DataFrame:
    pm = peer_marks(fl)
    x = fl[fl.instrument.isin(COMPARABLE)].copy()
    # median of OTHER managers for the same borrower and instrument
    j = x.merge(pm.rename(columns={"manager": "peer_mgr"}), on=["borrower", "instrument"], how="left")
    j = j[j.peer_mgr != j.manager]
    peer = (
        j.groupby(["fund", "borrower", "instrument"])
        .agg(peer_mark=("mgr_mark", "median"), peer_n=("peer_mgr", "nunique"))
        .reset_index()
    )
    out = x.merge(peer, on=["fund", "borrower", "instrument"], how="left")
    out["peer_n"] = out.peer_n.fillna(0).astype(int)
    out["peer_mark"] = out.peer_mark.where(out.peer_n > 0)
    out["gap_pts"] = out.mark - out.peer_mark
    out["gap_usd"] = (out.gap_pts / 100 * out.principal).fillna(0)
    return out


def fund_gap_table(fl: pd.DataFrame, listed_ciks: set[int]) -> pd.DataFrame:
    p = fund_positions_with_peers(fl)
    covered = p[p.peer_n > 0]
    g = p.groupby(["fund", "cik", "manager"]).agg(book_fv=("fv", "sum"), book_principal=("principal", "sum"))
    c = covered.groupby(["fund", "cik", "manager"]).agg(
        covered_fv=("fv", "sum"),
        gap_usd=("gap_usd", "sum"),
        loans_above_peers_10=("gap_pts", lambda s: int((s >= 10).sum())),
        loans_below_peers_10=("gap_pts", lambda s: int((s <= -10).sum())),
    )
    t = g.join(c, how="left").fillna(0).reset_index()
    t["coverage"] = t.covered_fv / t.book_fv
    t["gap_pct_of_book"] = 100 * t.gap_usd / t.book_fv
    t["listed"] = t.cik.astype(int).isin(listed_ciks)
    return t.sort_values("gap_pct_of_book", ascending=False)


def listed_ciks(tickers_json: Path) -> set[int]:
    d = json.loads(Path(tickers_json).read_text())
    return {int(v["cik_str"]) for v in d.values()}
