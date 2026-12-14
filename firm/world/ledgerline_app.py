"""A mock cloud accounting system ("Ledgerline") for the demo.

It stands in for the client's real ERP. Our collector agent logs in with a
read-only user and exports reports, the same way a person would.
"""
from __future__ import annotations

from flask import Flask, redirect, render_template_string, request, send_file, session, url_for

from config import DATA, PORTAL_PASS, PORTAL_USER

app = Flask(__name__)
app.secret_key = "mock-portal-only"
SYS = DATA / "accounting_system"
REPORTS = {
    "gl": ("General ledger detail", "general_ledger.csv"),
    "tb": ("Trial balance", "trial_balance_2026-11.csv"),
    "checks": ("Checks issued", "checks_issued_2026-11.csv"),
}

BASE = """<!doctype html><html><head><title>Ledgerline</title><style>
body{font-family:Arial,Helvetica,sans-serif;margin:0;background:#eef1f5;color:#222}
header{background:#1f4e79;color:#fff;padding:12px 24px;font-weight:bold;letter-spacing:.5px}
header span{font-weight:normal;opacity:.8;margin-left:12px;font-size:13px}
main{max-width:720px;margin:40px auto;background:#fff;padding:28px 32px;border:1px solid #d5dbe3}
label{display:block;font-size:13px;margin:14px 0 4px}input,select{padding:8px;width:100%;box-sizing:border-box;border:1px solid #b8c2cf}
button{margin-top:18px;background:#1f4e79;color:#fff;border:0;padding:10px 18px;cursor:pointer}
table{width:100%;border-collapse:collapse;margin-top:12px}td,th{border-bottom:1px solid #e3e7ed;padding:8px;text-align:left;font-size:14px}
.muted{color:#777;font-size:12px}
</style></head><body><header>Ledgerline<span>Ridgeline Climate Services</span></header><main>{{ body|safe }}</main></body></html>"""


def page(body: str):
    return render_template_string(BASE, body=body)


@app.route("/", methods=["GET", "POST"])
def login():
    err = ""
    if request.method == "POST":
        if request.form.get("username") == PORTAL_USER and request.form.get("password") == PORTAL_PASS:
            session["user"] = PORTAL_USER
            return redirect(url_for("reports"))
        err = "<p style='color:#b00'>Invalid login</p>"
    return page(f"""<h2>Sign in</h2>{err}<form method=post>
      <label for=username>Username</label><input id=username name=username>
      <label for=password>Password</label><input id=password name=password type=password>
      <button id=signin type=submit>Sign in</button></form>""")


@app.route("/reports")
def reports():
    if "user" not in session:
        return redirect(url_for("login"))
    opts = "".join(f"<option value={k}>{v[0]}</option>" for k, v in REPORTS.items())
    return page(f"""<h2>Reports</h2><p class=muted>Signed in as {session['user']} (read-only)</p>
      <form method=get action="/reports/export">
      <label for=report>Report</label><select id=report name=report>{opts}</select>
      <label for=period>Period</label><select id=period name=period><option>2026-11</option><option>2026-10</option></select>
      <button id=export type=submit>Export CSV</button></form>""")


@app.route("/reports/export")
def export():
    if "user" not in session:
        return redirect(url_for("login"))
    key = request.args.get("report", "gl")
    name = REPORTS[key][1]
    return send_file(SYS / name, as_attachment=True, download_name=name)


if __name__ == "__main__":
    app.run(port=5070)
