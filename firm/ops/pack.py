"""Render the submitted pack: resolved text for people, and the Excel deliverable."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ops.gates import TOKEN
from ops.receipts import Receipts, fmt

INK = "1B2A3A"


def cell_text(cell, rc: Receipts) -> str:
    if isinstance(cell, dict):
        r = rc.get(cell["r"])
        return fmt(r["value"], r["unit"], cell.get("f"))
    return str(cell)


def prose(text: str, rc: Receipts, link: bool = False) -> str:
    """Resolve [[R#|fmt]] tokens. With link=True, return safe HTML with clickable numbers."""
    import html
    import re

    def sub(m):
        r = rc.get(m.group(1))
        shown = fmt(r["value"], r["unit"], m.group(2))
        return f'<a class=rc data-r="{m.group(1)}">{shown}</a>' if link else shown
    if not link:
        return TOKEN.sub(sub, text)
    out = TOKEN.sub(sub, html.escape(text, quote=False))
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", out)


def as_text(pack: dict, rc: Receipts) -> str:
    """Plain-text rendering with receipt ids, for the reviewer agent."""
    out = [pack["title"], "", "SUMMARY"]
    out += [f"- {s['label']}: {cell_text(s, rc)} [{s['r']}]" for s in pack["summary"]]
    for t in pack["tables"]:
        out += ["", f"TABLE: {t['title']}", " | ".join(t["columns"])]
        for row in t["rows"]:
            out.append(" | ".join(cell_text(c, rc) + (f" [{c['r']}]" if isinstance(c, dict) else "") for c in row))
        if t.get("note"):
            out.append(f"note: {t['note']}")
    out += ["", "CHECKS"] + [f"- {c['check_id']}: {c['status']}: {prose(c['detail'], rc)} {c.get('receipts', [])}"
                             for c in pack["checks"]]
    out += ["", "ISSUES"] + [f"- [{i['severity']}] {prose(i['title'], rc)}: {prose(i['detail'], rc)} "
                             f"Handling: {prose(i['proposed_handling'], rc)} {i.get('receipts', [])}" for i in pack["issues"]]
    out += ["", "COMMENTARY"] + [f"- {prose(c, rc)}" for c in pack["commentary"]]
    return "\n".join(out)


def write_excel(pack: dict, rc: Receipts, path: Path, firm: str, company: str, review: dict | None,
                signoff: dict | None) -> Path:
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor=INK)
    thin = Border(bottom=Side(style="thin", color="DDDDDD"))

    ws = wb.active
    ws.title = "Cover"
    ws["A1"] = company
    ws["A1"].font = Font(size=16, bold=True)
    ws["A2"] = pack["title"]
    ws["A4"] = f"Prepared by {firm}"
    if signoff:
        ws["A5"] = f"Reviewed and approved by {signoff['by']} on {signoff['date']}"
        if signoff.get("note"):
            ws["A6"] = f"Reviewer note: {signoff['note']}"
    else:
        ws["A5"] = "DRAFT: not yet approved by the reviewing CPA"
        ws["A5"].font = Font(bold=True, color="B00020")
    r = 8
    ws.cell(r, 1, "Key figures").font = Font(bold=True)
    for s in pack["summary"]:
        r += 1
        ws.cell(r, 1, s["label"])
        ws.cell(r, 2, cell_text(s, rc))
        ws.cell(r, 3, s["r"]).font = Font(color="888888", size=9)
    r += 2
    ws.cell(r, 1, "Commentary").font = Font(bold=True)
    for c in pack["commentary"]:
        r += 1
        ws.cell(r, 1, prose(c, rc)).alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
        ws.row_dimensions[r].height = 45
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 18

    for t in pack["tables"]:
        sh = wb.create_sheet(t["title"][:31].replace("/", "-"))
        for ci, col in enumerate(t["columns"], 1):
            c = sh.cell(1, ci, col)
            c.font, c.fill = head, fill
            sh.column_dimensions[get_column_letter(ci)].width = 16 if ci > 1 else 40
        for ri, row in enumerate(t["rows"], 2):
            for ci, cell in enumerate(row, 1):
                if isinstance(cell, dict):
                    rec = rc.get(cell["r"])
                    c = sh.cell(ri, ci, rec["value"])
                    c.number_format = {"x": '0.00"x"', "%": "0.0%"}.get(cell.get("f"), '#,##0;(#,##0)')
                    c.comment = None
                else:
                    sh.cell(ri, ci, cell)
                sh.cell(ri, ci).border = thin
        if t.get("note"):
            sh.cell(len(t["rows"]) + 3, 1, t["note"]).font = Font(italic=True, color="555555")

    sh = wb.create_sheet("Checks and issues")
    rows = [["Type", "Item", "Status / severity", "Detail", "Receipts"]]
    rows += [["Check", c["check_id"], c["status"], prose(c["detail"], rc), ", ".join(c.get("receipts", []))]
             for c in pack["checks"]]
    rows += [["Issue", prose(i["title"], rc), i["severity"], prose(i["detail"], rc) + " Handling: " +
              prose(i["proposed_handling"], rc), ", ".join(i.get("receipts", []))] for i in pack["issues"]]
    if review:
        rows += [["Independent review", prose(f["title"], rc), f["severity"], prose(f["detail"], rc),
                  ", ".join(f.get("receipts", []))] for f in review.get("findings", [])]
    for ri, row in enumerate(rows, 1):
        for ci, v in enumerate(row, 1):
            c = sh.cell(ri, ci, v)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if ri == 1:
                c.font, c.fill = head, fill
    for col, w in zip("ABCDE", (18, 38, 16, 90, 18)):
        sh.column_dimensions[col].width = w

    sh = wb.create_sheet("Receipts")
    hdr = ["Receipt", "Figure", "Value", "How it was computed", "Built from", "Source file", "Source rows / entries"]
    for ci, h in enumerate(hdr, 1):
        c = sh.cell(1, ci, h)
        c.font, c.fill = head, fill
    for ri, rec in enumerate(rc.items.values(), 2):
        src = rec["sources"][0] if rec["sources"] else {}
        ids = src.get("entry_ids") or src.get("rows") or []
        vals = [rec["id"], rec["label"], rec["value"], rec["method"], ", ".join(rec["inputs"]), src.get("file", ""),
                (", ".join(map(str, ids[:40])) + (f" ... ({len(ids)} total)" if len(ids) > 40 else ""))]
        for ci, v in enumerate(vals, 1):
            sh.cell(ri, ci, v)
    for col, w in zip("ABCDEFG", (9, 48, 16, 50, 18, 34, 60)):
        sh.column_dimensions[col].width = w
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
