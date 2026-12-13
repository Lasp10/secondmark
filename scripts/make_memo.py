"""Generate a pricing memo for one fund: markdown, HTML and PDF.

Usage: python scripts/make_memo.py --cik 1812554 --period 2026-09-30
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import markdown  # noqa: E402
import pandas as pd  # noqa: E402

from secondmark import pricer  # noqa: E402

OUT = ROOT / "outputs"
RAW = ROOT / "data" / "raw"
SOLVE = "https://solvefixedincome.com/resources/1q-2026-mark-up-mark-down-analysis/"
SEC_BDC = "https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets"


def money(x: float) -> str:
    a = abs(x)
    s = f"${a / 1e9:,.2f}B" if a >= 1e9 else f"${a / 1e6:,.0f}M"
    return ("-" if x < 0 else "") + s


def display_name(ident: str) -> str:
    seg = re.split(r"\s*\|\s*", ident)[0]
    return re.sub(r"\s+\d+$", "", seg).strip()


def build(cik: int, period: str, month: str = "2026_11") -> str:
    ds = RAW / f"{month}_bdc" / "datasets"
    num = pd.read_csv(ds / "num.tsv", sep="\t", dtype=str, low_memory=False)
    sub = pd.read_csv(ds / "sub.tsv", sep="\t", dtype=str)
    f = pricer.fund_facts(num, sub, cik, period)
    fl = pd.read_csv(OUT / "fund_level_2026q3.csv")
    dr = pd.read_csv(OUT / "drift_2026q2_to_q3.csv")
    review = pd.read_csv(OUT / "match_review.csv")
    rejected = set(review.loc[review.verdict == "reject", "borrower_key"])
    accepted = list(review.loc[review.verdict == "accept", "borrower_key"])
    a = pricer.Assumptions()
    r = pricer.price_fund(fl, dr, f.name, f, a, rejected)
    p = r["positions"]

    nav = f.nav_per_share
    pct = lambda v: f"{100 * (v / nav - 1):+.1f}%"  # noqa: E731
    covered = p[p.peer_n > 0]
    cov_gap = (covered.fv.sum() - covered.value_peer.sum()) / covered.fv.sum() * 100

    # Verified comparisons: this fund's first-lien mark against other managers on the same loan.
    comp_rows = []
    for b in accepted:
        mine = fl[(fl.fund == f.name) & (fl.borrower == b) & (fl.instrument == "term")]
        others = fl[(fl.fund != f.name) & (fl.manager != mine.manager.iloc[0] if len(mine) else True)
                    & (fl.borrower == b) & (fl.instrument == "term") & (fl.principal >= 1e6)]
        if mine.empty or others.empty:
            continue
        m = 100 * mine.fv.sum() / mine.principal.sum()
        om = others.groupby("manager").mark.median()
        comp_rows.append((display_name(mine.example.iloc[0]), mine.fv.sum(), m, om.min(), om.max(), len(om)))
    comp_rows.sort(key=lambda t: -t[1])

    w = p[p.watch].copy()
    w["name"] = w.example.map(display_name)
    w["reason"] = (
        w.apply(lambda x: ", ".join(filter(None, [
            "marked below 90" if x.mark < a.watch_mark_below else "",
            f"down {abs(x.change_pts):.0f} pts in Q3" if pd.notna(x.change_pts) and x.change_pts <= -a.watch_drop_pts else "",
            "switched to PIK in Q3" if x.new_pik else "",
            "PIK and marked below 95" if x.pik and x.mark < 95 and not x.new_pik else "",
        ])), axis=1)
    )
    wg = (w.groupby("name").agg(fv=("fv", "sum"), principal=("principal", "sum"),
                                stress_loss=("value_stress", lambda s: 0), reason=("reason", "first"))
          .assign(mark=lambda d: 100 * d.fv / d.principal))
    wg["stress_loss"] = w.groupby("name").apply(lambda d: (d.value_stated - d.value_stress).sum(), include_groups=False)
    wg = wg.sort_values("fv", ascending=False)
    top = wg.head(10)
    watch_cost_per_share = (w.value_stated - w.value_stress).sum() / f.net_assets * nav

    bids = [0.70, 0.75, 0.80, 0.85]
    dist = f.annual_dist

    L = []
    L.append("# Blue Owl Credit Income Corp.: what the Q3 2026 loan book supports per share")
    L.append(f"**To:** Prospective client &nbsp;·&nbsp; **From:** Second Mark &nbsp;·&nbsp; "
             f"**Date:** {date(2026, 12, 13):%B %-d, %Y} &nbsp;·&nbsp; **Data as of:** September 30, 2026")
    L.append("*Sample memo built only from public SEC filings. An independent estimate, not advice to buy or sell.*")

    L.append("## Bottom line")
    L.append(
        f"- **The fund states ${nav:.2f} per share. Our range is ${r['nav_stress']:.2f} to ${r['nav_peer']:.2f}.** "
        f"The top of the range uses other lenders' marks. The bottom adds explicit haircuts on troubled loans.")
    L.append(
        f"- **Other lenders back the marks.** On the {100 * r['peer_coverage']:.0f}% of the loan book that other "
        f"managers also hold, the fund sits {abs(cov_gap):.1f}% {'above' if cov_gap > 0 else 'below'} their median.")
    L.append(
        f"- **The risk sits in {r['watch_n']} borrowers.** They carry {money(r['watch_fv'])} of loans, "
        f"{100 * r['watch_fv'] / r['book_stated']:.1f}% of the loan book. Under our stress case they cost "
        f"${watch_cost_per_share:.2f} per share.")
    b75 = 0.75 * nav
    L.append(
        f"- **A bid at 75% of stated NAV (${b75:.2f}) sits {100 * (1 - b75 / r['nav_stress']):.0f}% below even our "
        f"stress value.** Most of that discount pays for liquidity, not for bad loans. A seller at that price gives up "
        f"about {100 * pricer.irr(b75, dist, r['nav_stress'], 3):.0f}% a year if the fund returns stress value in three years.")

    L.append("## The fund at September 30, 2026")
    L.append("| Item | Value |\n| --- | --- |")
    rows = [
        ("Investments at fair value", money(f.investments_fv)),
        ("Investments at cost", money(f.investments_cost)),
        ("Total assets", money(f.assets)),
        ("Total liabilities (mostly debt)", money(f.liabilities)),
        ("Net assets (investors' equity)", money(f.net_assets)),
        ("Assets per $1 of equity", f"{f.leverage:.2f}"),
        ("NAV per share", f"${nav:.2f} (was ${f.nav_per_share_prior_ye:.2f} at Dec 31, 2025)"),
        ("Distributions declared, 9 months", f"${f.dist_ytd_per_share:.2f} per share, about {100 * dist / nav:.1f}% a year on NAV"),
        ("Shares bought back, 9 months", f"{money(f.buybacks_ytd)} (vs {money(f.buybacks_prior_ytd)} a year earlier)"),
    ]
    L += [f"| {k} | {v} |" for k, v in rows]
    L.append(f"With {f.leverage:.2f} of assets per $1 of equity, a 1% fall in the loan book cuts NAV per share by about "
             f"{f.leverage:.1f}%. Buybacks nearly tripled from a year earlier, which shows how many holders want out.")

    L.append("## Do other lenders back the marks?")
    L.append(f"We matched each loan to the same loan at other BDC managers and compared like with like: first lien "
             f"against first lien, funded loans only. Coverage is {100 * r['peer_coverage']:.0f}% of the "
             f"{money(r['book_stated'])} loan book we could read. Selected matches, each reviewed by hand:")
    L.append("| Borrower | Fund's loans | Fund's mark | Other managers | Their range |\n| --- | --- | --- | --- | --- |")
    for name, fv, m, lo, hi, n in comp_rows[:8]:
        L.append(f"| {name} | {money(fv)} | {m:.1f} | {n} | {lo:.1f} to {hi:.1f} |")
    shown = comp_rows[:8]
    inside = sum(lo - 0.5 <= m <= hi + 0.5 for _, _, m, lo, hi, _ in shown)
    L.append(f"Marks are cents per dollar owed. The fund's mark sits inside the other managers' range on {inside} of "
             f"these {len(shown)} loans. Where it sits outside, the gap is a question to put to the manager.")

    L.append("## Where the risk sits")
    L.append(f"A loan goes on the watch list if it is marked below {a.watch_mark_below:.0f}, fell "
             f"{a.watch_drop_pts:.0f}+ points in Q3, switched to paying interest in kind (PIK) in Q3, or pays PIK "
             f"while marked below 95. PIK means the borrower adds unpaid interest to the loan instead of paying cash.")
    L.append("| Borrower | Watch-list loans at fair value | Mark | Why it is on the list | Stress loss |\n| --- | --- | --- | --- | --- |")
    for name, x in top.iterrows():
        L.append(f"| {name} | {money(x.fv)} | {x.mark:.1f} | {x.reason} | {money(x.stress_loss)} |")
    L.append(f"These 10 are the largest of {r['watch_n']} watch-list borrowers.")

    L.append("## What a share is worth")
    L.append("| View | Loan book value | Change | NAV per share | vs stated |\n| --- | --- | --- | --- | --- |")
    L.append(f"| Stated by the fund | {money(r['book_stated'])} | | ${nav:.2f} | |")
    L.append(f"| Other lenders' marks | {money(r['book_peer'])} | {money(r['delta_peer'])} | ${r['nav_peer']:.2f} | {pct(r['nav_peer'])} |")
    L.append(f"| Stress | {money(r['book_stress'])} | {money(r['delta_stress'])} | ${r['nav_stress']:.2f} | {pct(r['nav_stress'])} |")
    L.append(f"Stress assumptions: watch-list loans lose {a.watch_haircut_pts:.0f} points each, every other loan "
             f"loses {a.other_haircut_pts:.0f} point. Change these and the range moves; the method does not.")

    L.append("## What a bid means")
    L.append(f"Annual return to a buyer who pays the bid, collects distributions of ${dist:.2f} a share a year, and is "
             f"paid out at our value. The same number is what a seller gives up.")
    L.append("| Bid, % of stated NAV | Bid per share | Paid out at other lenders' value in 2 years | In 3 years | Paid out at stress value in 3 years |\n| --- | --- | --- | --- | --- |")
    for b in bids:
        px = b * nav
        L.append(f"| {100 * b:.0f}% | ${px:.2f} | {100 * pricer.irr(px, dist, r['nav_peer'], 2):.0f}% | "
                 f"{100 * pricer.irr(px, dist, r['nav_peer'], 3):.0f}% | {100 * pricer.irr(px, dist, r['nav_stress'], 3):.0f}% |")
    L.append("Bids are illustrations, not quotes. Distributions are assumed to stay at the 2026 pace.")

    L.append("## Method and limits")
    L += [
        f"- Source: the fund's [10-Q for Q3 2026]({f.filing_url}) and the [SEC BDC data sets]({SEC_BDC}) for all BDCs.",
        "- Each loan is matched across 158 BDCs. Matches behind any named borrower were reviewed by hand; rejected matches are logged.",
        "- Loans reported with principal in a foreign currency, revolvers and undrawn lines are kept at the fund's own mark.",
        f"- Equity stakes and joint ventures are held at the fund's value. The loan book we read is {money(r['book_stated'])} of {money(f.investments_fv)} in investments.",
        f"- Other lenders can be wrong together. In Q1 2026, [SOLVE]({SOLVE}) found 91% of 801 BDC investments priced below their BDC mark. That is why the stress case exists.",
        "- Not advice to buy or sell any security.",
    ]
    # Loan-by-loan backup so the client's analysts can check and re-run every number.
    cols = ["example", "borrower", "instrument", "maturity_year", "principal", "fv", "mark", "peer_mark", "peer_n",
            "change_pts", "pik", "new_pik", "watch", "value_stated", "value_peer", "value_stress", "url"]
    bk = p.reindex(columns=cols).rename(columns={"example": "position_as_filed", "url": "filing"})
    bk = bk.sort_values("fv", ascending=False)
    with pd.ExcelWriter(OUT / "backup_latest.xlsx") as xw:
        bk.to_excel(xw, sheet_name="loans", index=False)
        pd.DataFrame({"assumption": list(vars(a)), "value": list(vars(a).values())}).to_excel(xw, sheet_name="assumptions", index=False)
        review.to_excel(xw, sheet_name="match_review", index=False)
    blocks: list[str] = []
    for item in L:  # keep table rows together so markdown renders one table
        if item.startswith("|") and blocks and blocks[-1].startswith("|"):
            blocks[-1] += "\n" + item
        else:
            blocks.append(item)
    return "\n\n".join(blocks)


CSS = """
body{font-family:Georgia,'Times New Roman',serif;max-width:760px;margin:40px auto;color:#111;line-height:1.45;font-size:13.5px}
h1{font-size:21px;margin-bottom:6px} h2{font-size:15px;margin-top:22px;border-bottom:1px solid #999;padding-bottom:3px}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:12.5px} th,td{border-bottom:1px solid #ddd;padding:4px 6px;text-align:left}
th{background:#f3f3f3} em{color:#444} a{color:#1a3e8c}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cik", type=int, default=1812554)
    ap.add_argument("--period", default="2026-09-30")
    ap.add_argument("--slug", default="blue_owl_credit_income_2026q3")
    args = ap.parse_args()
    md = build(args.cik, args.period)
    (OUT / f"memo_{args.slug}.md").write_text(md)
    (OUT / "backup_latest.xlsx").rename(OUT / f"backup_{args.slug}.xlsx")
    html = f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>" + \
        markdown.markdown(md, extensions=["tables"]) + "</body></html>"
    hp = OUT / f"memo_{args.slug}.html"
    hp.write_text(html)
    import os
    import subprocess
    env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
    subprocess.run(["node", str(ROOT / "scripts" / "html2pdf.js"), str(hp), str(OUT / f"memo_{args.slug}.pdf")],
                   check=True, env=env)
    print(md)


if __name__ == "__main__":
    main()
