"""Download the SEC's structured BDC schedule-of-investments data sets.

Source: https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets
Each monthly zip holds soi.tsv: one row per investment fact from every BDC 10-Q/10-K
filed that month. Q3 10-Qs (period 9/30) land mostly in the November file.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

import requests

BASE = "https://www.sec.gov"
INDEX = f"{BASE}/data-research/sec-markets-data/bdc-data-sets"
# The SEC asks automated clients to declare themselves. Set SEC_USER_AGENT to your own contact.
import os

UA = os.environ.get("SEC_USER_AGENT", "SecondMark research research@example.com")
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


def list_zips() -> list[str]:
    html = requests.get(INDEX, headers={"User-Agent": UA}, timeout=60).text
    return re.findall(r'href="([^"]*_bdc\.zip)"', html)


def download(month: str) -> Path:
    """month like '2026_11' or '2025q4'. Returns the unzipped folder."""
    href = next(h for h in list_zips() if h.endswith(f"{month}_bdc.zip"))
    RAW.mkdir(parents=True, exist_ok=True)
    zpath = RAW / f"{month}_bdc.zip"
    out = RAW / f"{month}_bdc"
    if not zpath.exists():
        r = requests.get(BASE + href, headers={"User-Agent": UA}, timeout=600)
        r.raise_for_status()
        zpath.write_bytes(r.content)
    if not (out / "soi.tsv").exists():
        with zipfile.ZipFile(zpath) as z:
            z.extractall(out)
    return out
