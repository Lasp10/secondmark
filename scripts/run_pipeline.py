"""End-to-end: SEC data -> positions -> borrower matching -> disagreement + drift tables.

Usage:  python scripts/run_pipeline.py
Outputs land in outputs/.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from secondmark import analytics, entities, ingest, positions  # noqa: E402

QUARTERS = [("2026_08", "2026-06-30"), ("2026_11", "2026-09-30")]
OUT = ROOT / "outputs"


def build(month: str, period: str) -> pd.DataFrame:
    folder = ingest.download(month)
    pos = positions.load_positions(folder / "soi.tsv", period)
    return pos


def main() -> None:
    OUT.mkdir(exist_ok=True)
    (prev_m, prev_p), (cur_m, cur_p) = QUARTERS
    prev, cur = build(prev_m, prev_p), build(cur_m, cur_p)
    # Resolve names on both quarters together so keys are consistent.
    both = entities.resolve(pd.concat([prev, cur], ignore_index=True))
    prev, cur = both[both.period == prev_p], both[both.period == cur_p]

    fl_prev, fl_cur = analytics.fund_level(prev), analytics.fund_level(cur)
    disp = analytics.dispersion(fl_cur)
    dr = analytics.drift(fl_prev, fl_cur)

    cur.to_parquet(OUT / "positions_2026q3.parquet")
    fl_cur.to_csv(OUT / "fund_level_2026q3.csv", index=False)
    disp.to_csv(OUT / "disagreement_2026q3.csv", index=False)
    dr.to_csv(OUT / "drift_2026q2_to_q3.csv", index=False)

    print(f"positions Q3: {len(cur):,} across {cur.fund.nunique()} funds / {cur.manager.nunique()} managers")
    print(f"matched borrowers: {cur.borrower.nunique():,}; held by 2+ managers: {len(disp):,}")
    print(f"borrowers with 20+ pt disagreement: {(disp.spread_pts >= 20).sum()}")
    print(f"fund positions down 10+ pts in a quarter: {(dr.change_pts <= -10).sum()}")


if __name__ == "__main__":
    main()
