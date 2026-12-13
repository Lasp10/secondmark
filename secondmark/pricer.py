"""Fund pricer: turn a fund's loan book into a per-share value range.

Three views of the loan book:
  stated  : the fund's own marks (what the fund reports).
  peer    : each loan that other managers also hold is re-marked at their median mark.
  stress  : peer view, plus explicit haircuts on watch-list loans and a small haircut on the rest.

Changes in the loan book flow to net asset value (NAV) one for one in dollars, so a fund
with $2 of assets per $1 of equity moves about 2x in percentage terms per share.

Every haircut is a stated assumption, printed in the memo, so a reader can disagree with
a number instead of with a black box.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .peer_gap import fund_positions_with_peers


@dataclass
class Assumptions:
    watch_haircut_pts: float = 20.0  # points of principal off each watch-list loan in the stress view
    other_haircut_pts: float = 1.0  # points off every other loan in the stress view
    watch_mark_below: float = 90.0  # a loan marked under this is on the watch list
    watch_drop_pts: float = 5.0  # a quarter-over-quarter drop of this much puts a loan on the list


@dataclass
class FundFacts:
    name: str
    cik: int
    period: str
    filing_url: str
    investments_fv: float
    investments_cost: float
    assets: float
    liabilities: float
    net_assets: float
    nav_per_share: float
    nav_per_share_prior_ye: float | None = None
    dist_ytd_per_share: float | None = None
    dist_months: int = 9
    buybacks_ytd: float | None = None
    buybacks_prior_ytd: float | None = None
    extra: dict = field(default_factory=dict)

    @property
    def leverage(self) -> float:
        return self.assets / self.net_assets

    @property
    def annual_dist(self) -> float | None:
        if self.dist_ytd_per_share is None:
            return None
        return self.dist_ytd_per_share * 12 / self.dist_months


def fund_facts(num: pd.DataFrame, sub: pd.DataFrame, cik: int, period: str) -> FundFacts:
    """Read headline balance-sheet facts for one fund from the SEC num/sub tables."""
    s = sub[(sub.cik.astype(int) == cik) & (sub.period == period.replace("-", ""))].sort_values("filed").iloc[-1]
    n = num[num.adsh == s.adsh]
    dd = period.replace("-", "")

    def val(tag: str, ddate: str = dd, qtrs: str = "0") -> float | None:
        x = n[(n.tag == tag) & (n.ddate == ddate) & (n.qtrs == qtrs) & n.segments.isna()]
        return float(x.value.iloc[0]) if len(x) else None

    def nav(ddate: str) -> float | None:
        x = n[(n.tag == "NetAssetValuePerShare") & (n.ddate == ddate)]
        return float(x.value.astype(float).max()) if len(x) else None

    prior_ye = f"{int(dd[:4]) - 1}1231"
    prior_q = f"{int(dd[:4]) - 1}{dd[4:]}"
    return FundFacts(
        name=s["name"],
        cik=cik,
        period=period,
        filing_url=s.inlineurl,
        investments_fv=val("InvestmentOwnedAtFairValue"),
        investments_cost=val("InvestmentOwnedAtCost"),
        assets=val("Assets"),
        liabilities=val("Liabilities"),
        net_assets=val("StockholdersEquity"),
        nav_per_share=nav(dd),
        nav_per_share_prior_ye=nav(prior_ye),
        dist_ytd_per_share=val("CommonStockDividendsPerShareDeclared", dd, "3"),
        buybacks_ytd=val("StockRepurchasedDuringPeriodValue", dd, "3"),
        buybacks_prior_ytd=val("StockRepurchasedDuringPeriodValue", prior_q, "3"),
    )


def load_review(path) -> set[str]:
    """Borrower keys a reviewer rejected as false matches. Their peer marks are ignored."""
    try:
        r = pd.read_csv(path)
    except FileNotFoundError:
        return set()
    return set(r.loc[r.verdict == "reject", "borrower_key"])


def price_fund(fl: pd.DataFrame, drift: pd.DataFrame, fund: str, facts: FundFacts,
               a: Assumptions = Assumptions(), rejected: set[str] = frozenset()) -> dict:
    """Value one fund's loan book under the three views and translate to NAV per share."""
    own = fl[fl.fund == fund].copy()
    peers = fund_positions_with_peers(fl)
    peers = peers[peers.fund == fund][["borrower", "instrument", "tranche", "peer_mark", "peer_n"]]
    own = own.merge(peers, on=["borrower", "instrument", "tranche"], how="left")
    own["peer_n"] = own.peer_n.fillna(0).astype(int)
    own.loc[own.borrower.isin(rejected), ["peer_n", "peer_mark"]] = [0, float("nan")]

    # The fund's own joint ventures and loan funds are not third-party borrowers.
    own = own[~own.borrower.str.contains(r"senior loan fund|\bslf\b|\bjv\b|joint venture", regex=True)]
    d = drift[drift.fund == fund][["borrower", "tranche", "mark_prev", "change_pts", "new_pik"]]
    own = own.merge(d, on=["borrower", "tranche"], how="left")

    own["value_stated"] = own.fv
    own["value_peer"] = own.fv.where(own.peer_n == 0, own.peer_mark / 100 * own.principal)
    # PIK by design (agreed at signing, loan at par) is not distress. A switch to PIK, or PIK on a
    # loan already marked below 95, is.
    own["new_pik"] = own.new_pik.fillna(False).astype(bool)
    own["watch"] = (
        own.new_pik
        | (own.pik & (own.mark < 95))
        | (own.mark < a.watch_mark_below)
        | (own.change_pts.fillna(0) <= -a.watch_drop_pts)
        | own.nonaccrual_text
    )
    hair = (a.watch_haircut_pts * own.watch + a.other_haircut_pts * ~own.watch) / 100 * own.principal
    own["value_stress"] = (own.value_peer - hair).clip(lower=0)

    book = own.value_stated.sum()
    out = {
        "positions": own,
        "book_stated": book,
        "book_peer": own.value_peer.sum(),
        "book_stress": own.value_stress.sum(),
        "peer_coverage": own.loc[own.peer_n > 0, "fv"].sum() / book,
        "watch_fv": own.loc[own.watch, "fv"].sum(),
        "watch_n": int(own.loc[own.watch, "borrower"].nunique()),
        "borrowers": int(own.borrower.nunique()),
        "assumptions": a,
    }
    for view in ("peer", "stress"):
        delta = out[f"book_{view}"] - book
        out[f"nav_{view}"] = facts.nav_per_share * (1 + delta / facts.net_assets)
        out[f"delta_{view}"] = delta
    out["nav_stated"] = facts.nav_per_share
    return out


def irr(price: float, dist: float, exit_value: float, years: int) -> float:
    """Annual return from buying at `price`, collecting `dist` a year, and exiting at `exit_value`."""
    lo, hi = -0.99, 1.0
    for _ in range(200):
        r = (lo + hi) / 2
        pv = sum(dist / (1 + r) ** t for t in range(1, years + 1)) + exit_value / (1 + r) ** years
        lo, hi = (r, hi) if pv > price else (lo, r)
    return r
