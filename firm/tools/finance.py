"""Finance calculators. The agent decides what goes in (which file, which columns,
which accounts are revenue, which rows to exclude). These functions only do the
arithmetic and record a receipt for every number they return.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ops.receipts import Receipts

LINES = ["revenue", "cogs", "opex", "depreciation_amortization", "interest", "income_tax",
         "other_non_operating", "balance_sheet"]


def read_table(path: Path, sheet: str | None = None) -> pd.DataFrame:
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path, sheet_name=sheet or 0, dtype=str)
    return pd.read_csv(path, dtype=str)


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(r"[,$\s]", "", regex=True).str.replace(r"^\((.*)\)$", r"-\1", regex=True),
                         errors="coerce").fillna(0.0)


class Ledger:
    """The client's general ledger, normalized from whatever format their system exported."""

    def __init__(self, workspace: Path, receipts: Receipts):
        self.ws = workspace
        self.rc = receipts
        self.file = workspace / "work" / "ledger.pkl"
        self.map_file = workspace / "work" / "account_map.json"
        self.df: pd.DataFrame | None = pd.read_pickle(self.file) if self.file.exists() else None
        self.map: dict[str, str] = json.loads(self.map_file.read_text()) if self.map_file.exists() else {}

    # -------- loading
    def load(self, file: str, columns: dict, sign_convention: str = "debit_positive", sheet: str | None = None) -> dict:
        """columns maps our fields to the file's column names:
        entry_id, date, account, account_name, location, description, reference, and either
        (debit and credit) or amount."""
        src = self.ws / file
        raw = read_table(src, sheet)
        missing = [v for v in columns.values() if v and v not in raw.columns]
        if missing:
            return {"error": f"Columns not in file: {missing}. File columns are {list(raw.columns)}"}
        df = pd.DataFrame({k: raw[v] for k, v in columns.items() if v and k not in ("debit", "credit", "amount")})
        if columns.get("amount"):
            amt = _num(raw[columns["amount"]])
            df["net_debit"] = amt if sign_convention == "debit_positive" else -amt
        else:
            df["net_debit"] = _num(raw[columns["debit"]]) - _num(raw[columns["credit"]])
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        df["month"] = df["date"].str[:7]
        for k in ("location", "description", "reference", "account_name"):
            if k not in df:
                df[k] = ""
        df["account"] = df["account"].astype(str)
        df["entry_id"] = df["entry_id"].astype(str)
        df["source_file"] = file
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.df = df
        df.to_pickle(self.file)
        accts = (df.groupby(["account", "account_name"]).net_debit.agg(["sum", "count"]).reset_index()
                 .rename(columns={"sum": "net_debit_total", "count": "lines"}))
        return {"rows": len(df), "date_range": [df.date.min(), df.date.max()],
                "months": sorted(df.month.unique().tolist()),
                "locations": df.location.value_counts().to_dict(),
                "debits_minus_credits": round(float(df.net_debit.sum()), 2),
                "accounts": accts.round(2).to_dict("records")}

    def set_map(self, mapping: dict[str, str]) -> dict:
        bad = {a: l for a, l in mapping.items() if l not in LINES}
        if bad:
            return {"error": f"Unknown lines {bad}. Use one of {LINES}"}
        self.map.update(mapping)
        self.map_file.write_text(json.dumps(self.map, indent=1))
        unmapped = sorted(set(self.df.account) - set(self.map)) if self.df is not None else []
        return {"mapped": len(self.map), "unmapped_accounts_in_ledger": unmapped,
                "note": "Mapping saved to client memory as pending CPA approval."}

    def _need(self):
        if self.df is None:
            raise ValueError("Load the ledger first with ledger_load.")
        unmapped = sorted(set(self.df.account) - set(self.map))
        if unmapped:
            raise ValueError(f"Map these accounts first: {unmapped}")

    # -------- calculators
    def pl(self, start_month: str, end_month: str, by_location: bool = False, exclude_entry_ids: list[str] | None = None,
           label: str = "") -> dict:
        self._need()
        ex = set(exclude_entry_ids or [])
        d = self.df[(self.df.month >= start_month) & (self.df.month <= end_month)].copy()
        d["line"] = d.account.map(self.map)
        d = d[d.line != "balance_sheet"]
        d["excluded"] = d.entry_id.isin(ex)
        tag = label or f"{start_month} to {end_month}"
        groups = {"Total": d} if not by_location else {loc: g for loc, g in d.groupby("location")}
        out = {}
        for gname, g in groups.items():
            kept = g[~g.excluded]
            sums = {ln: float(kept[kept.line == ln].net_debit.sum()) for ln in LINES[:-1]}
            res = {}

            def rec(name, value, rows):
                src = [{"file": self.df.source_file.iloc[0], "entry_ids": rows.entry_id.tolist(),
                        "filter": f"months {start_month}..{end_month}" + (f", location {gname}" if by_location else "")
                        + (f", excluding {sorted(ex)}" if ex else "")}]
                res[name] = {"value": round(value, 2), "receipt": self.rc.add(f"{name} ({tag}, {gname})", value,
                                                                               "ledger rollup by account map", src)}
            rec("revenue", -sums["revenue"], kept[kept.line == "revenue"])
            rec("cogs", sums["cogs"], kept[kept.line == "cogs"])
            rec("gross_profit", -sums["revenue"] - sums["cogs"], kept[kept.line.isin(["revenue", "cogs"])])
            rec("opex", sums["opex"], kept[kept.line == "opex"])
            rec("ebitda", -sums["revenue"] - sums["cogs"] - sums["opex"], kept[kept.line.isin(["revenue", "cogs", "opex"])])
            rec("depreciation_amortization", sums["depreciation_amortization"], kept[kept.line == "depreciation_amortization"])
            rec("interest", sums["interest"], kept[kept.line == "interest"])
            rec("income_tax", sums["income_tax"], kept[kept.line == "income_tax"])
            rec("net_income", -sum(sums.values()), kept)
            out[gname] = res
        return {"period": tag, "excluded_entry_ids": sorted(ex), "results": out}

    def account_activity(self, accounts: list[str], start_month: str, end_month: str, label: str) -> dict:
        self._need()
        d = self.df[(self.df.month >= start_month) & (self.df.month <= end_month) & self.df.account.isin(accounts)]
        v = float(d.net_debit.sum())
        rid = self.rc.add(label, v, "net debits on accounts", [{"file": d.source_file.iloc[0] if len(d) else "",
                          "entry_ids": d.entry_id.tolist(), "filter": f"accounts {accounts}, {start_month}..{end_month}"}])
        return {"value": round(v, 2), "receipt": rid, "lines": len(d)}

    def search(self, text: str = "", reference: str = "", min_amount: float = 0, start_month: str = "",
               end_month: str = "", limit: int = 40) -> dict:
        if self.df is None:
            return {"error": "Load the ledger first."}
        d = self.df
        if start_month:
            d = d[d.month >= start_month]
        if end_month:
            d = d[d.month <= end_month]
        if text:
            d = d[d.description.str.contains(text, case=False, na=False) | d.account_name.str.contains(text, case=False, na=False)]
        if reference:
            d = d[d.reference.str.contains(reference, case=False, na=False)]
        if min_amount:
            d = d[d.net_debit.abs() >= min_amount]
        cols = ["entry_id", "date", "account", "account_name", "location", "description", "reference", "net_debit"]
        return {"matches": len(d), "rows": d[cols].head(limit).to_dict("records")}

    def duplicates(self, start_month: str, end_month: str) -> dict:
        if self.df is None:
            return {"error": "Load the ledger first."}
        d = self.df[(self.df.month >= start_month) & (self.df.month <= end_month)]
        same_ref = d[d.reference.astype(str).str.len() > 0].groupby(["reference", "account", "net_debit"]).filter(lambda g: len(g) > 1)
        same_amt = d.assign(r=d.net_debit.round(2)).groupby(["account", "r", "description"]).filter(lambda g: len(g) > 1)
        groups = []
        for (ref, acct, amt), g in same_ref.groupby(["reference", "account", "net_debit"]):
            groups.append({"match_on": "same reference, account and amount", "reference": ref, "account": acct,
                           "amount": amt, "entry_ids": g.entry_id.tolist(), "dates": g.date.tolist(),
                           "descriptions": g.description.unique().tolist()})
        seen = {tuple(sorted(x["entry_ids"])) for x in groups}
        for (acct, amt, desc), g in same_amt.groupby(["account", "r", "description"]):
            if tuple(sorted(g.entry_id)) not in seen:
                groups.append({"match_on": "same account, amount and description", "account": acct, "amount": amt,
                               "description": desc, "entry_ids": g.entry_id.tolist(), "dates": g.date.tolist()})
        return {"candidate_groups": groups, "note": "Candidates only. Decide which are real duplicates."}


def cite(ws: Path, rc: Receipts, label: str, file: str, column: str, query: str = "", agg: str = "sum",
         sheet: str | None = None, unit: str = "usd") -> dict:
    """Read a number straight out of a source file. query is a pandas query over the file's columns
    (use backticks for names with spaces). agg: sum, value (exactly one row), count, max, min."""
    df = read_table(ws / file, sheet)
    if column not in df.columns:
        return {"error": f"No column {column!r}. Columns: {list(df.columns)}"}
    work = df.copy()
    for c in df.columns:  # let the query compare numbers as numbers
        nonblank = df[c].dropna().astype(str).str.strip()
        nonblank = nonblank[nonblank != ""]
        cleaned = nonblank.str.replace(r"[,$\s]", "", regex=True).str.replace(r"^\((.*)\)$", r"-\1", regex=True)
        if len(nonblank) and pd.to_numeric(cleaned, errors="coerce").notna().mean() > 0.8:
            work[c] = _num(df[c].fillna(""))
    if query:
        # try numbers-as-numbers first, then everything-as-text (account codes, ids)
        idx, err = None, None
        for frame in (work, df):
            try:
                hit = frame.query(query, engine="python").index
            except Exception as e:
                err = e
                continue
            if idx is None or (len(idx) == 0 and len(hit) > 0):
                idx = hit
        if idx is None:
            return {"error": f"Bad query: {err}. Columns: {list(df.columns)}"}
    else:
        idx = df.index
    vals = _num(df.loc[idx, column])
    if agg == "value":
        if len(vals) != 1:
            return {"error": f"Query matched {len(vals)} rows; 'value' needs exactly one.", "rows": df.loc[idx].head(10).to_dict("records")}
        v = float(vals.iloc[0])
    else:
        v = float({"sum": vals.sum, "count": lambda: len(vals), "max": vals.max, "min": vals.min}[agg]())
    rid = rc.add(label, v, f"{agg} of '{column}' in {file}" + (f" where {query}" if query else ""),
                 [{"file": file, "rows": [int(i) + 2 for i in idx[:500]], "filter": query or "all rows"}],
                 unit=unit if agg != "count" else "count")
    return {"value": round(v, 4), "receipt": rid, "rows_used": len(idx)}


def ratio(rc: Receipts, label: str, numerator: str, denominator: str, limit: float, kind: str) -> dict:
    """Covenant test. kind 'max': ratio must be at or below limit. kind 'min': at or above."""
    n, d = rc.get(numerator)["value"], rc.get(denominator)["value"]
    r = n / d
    passes = r <= limit if kind == "max" else r >= limit
    headroom = (limit - r) / limit if kind == "max" else (r - limit) / limit
    # how far the denominator (usually EBITDA) could fall before breach, for a max test
    cushion = d - n / limit if kind == "max" else None
    rid = rc.add(label, r, f"{numerator} / {denominator}", inputs=[numerator, denominator], unit="ratio")
    hid = rc.add(f"{label} headroom", headroom, f"({'limit - ratio' if kind == 'max' else 'ratio - limit'}) / limit, limit {limit}",
                 inputs=[rid], unit="pct")
    out = {"ratio": round(r, 4), "receipt": rid, "limit": limit, "passes": passes, "headroom_pct": round(headroom, 4),
           "headroom_receipt": hid}
    if cushion is not None:
        out["denominator_cushion"] = round(cushion, 2)
        out["denominator_cushion_receipt"] = rc.add(f"{label}: decline in denominator before breach", cushion,
                                                    f"{denominator} - {numerator} / {limit}", inputs=[numerator, denominator])
    return out
