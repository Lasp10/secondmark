"""Read files in the job workspace: spreadsheets, CSVs, PDFs, text."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd

SKIP = {"screens", "work"}


def list_files(ws: Path) -> list[dict]:
    out = []
    for p in sorted(ws.rglob("*")):
        rel = p.relative_to(ws)
        if p.is_file() and rel.parts[0] not in SKIP and not p.name.startswith("."):
            out.append({"path": str(rel), "bytes": p.stat().st_size})
    return out


def read_file(ws: Path, path: str, sheet: str | None = None, max_rows: int = 30, query: str = "") -> str:
    p = (ws / path).resolve()
    if ws.resolve() not in p.parents or not p.exists():
        return f"No such file in workspace: {path}"
    suf = p.suffix.lower()
    if suf == ".pdf":
        import pdfplumber
        with pdfplumber.open(p) as pdf:
            return "\n\n".join((pg.extract_text() or "") for pg in pdf.pages)[:20000]
    if suf in (".csv", ".xlsx", ".xls"):
        if suf == ".csv":
            df = pd.read_csv(p, dtype=str)
            sheets = None
        else:
            xl = pd.ExcelFile(p)
            sheets = xl.sheet_names
            df = pd.read_excel(p, sheet_name=sheet or sheets[0], dtype=str)
        head = f"FILE {path}: {len(df)} rows x {len(df.columns)} columns" + (f"; sheets {sheets}" if sheets else "")
        head += f"\nCOLUMNS: {list(df.columns)}"
        if query:
            try:
                df = df.query(query, engine="python")
                head += f"\nQUERY {query!r} matched {len(df)} rows"
            except Exception as e:
                return head + f"\nBad query: {e}"
        with pd.option_context("display.max_columns", 50, "display.width", 250, "display.max_colwidth", 60):
            body = df.head(max_rows).to_string()
        more = f"\n... {len(df) - max_rows} more rows" if len(df) > max_rows else ""
        return f"{head}\n{body}{more}"
    return p.read_text(errors="replace")[:20000]


def run_python(ws: Path, code: str, timeout: int = 60) -> str:
    """Scratch analysis. Output is for the agent's understanding only: numbers that go into a
    deliverable must come from the calculators, which leave receipts."""
    script = ws / "work" / "sandbox.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import pandas as pd\nimport numpy as np\npd.set_option('display.width', 220)\n"
                      "pd.set_option('display.max_columns', 40)\n" + code)
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(ws), "HTTPS_PROXY": "http://0.0.0.0:9",
           "HTTP_PROXY": "http://0.0.0.0:9", "NO_PROXY": ""}
    try:
        r = subprocess.run([sys.executable, "-I", str(script)], cwd=ws, capture_output=True, text=True,
                           timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return f"Timed out after {timeout}s"
    out = (r.stdout + ("\nSTDERR:\n" + r.stderr if r.returncode else ""))
    return out[-12000:] or "(no output)"
