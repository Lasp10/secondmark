"""Mock systems the agent has to operate through a browser.

- Ledgerline: a plain cloud accounting app (Ridgeline uses it)
- Booksmith: a different accounting app with a two-step login, a collapsible menu,
  report cards and a parameters page (Keystone uses it)
- Mailroom: webmail for the firm's client inboxes; replies arrive after we email someone

None of these know anything about the agent. They behave like the software a client
actually runs, so the agent has to find its own way through them.
"""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pandas as pd
from flask import Flask, abort, jsonify, redirect, render_template_string, request, send_file, session, url_for

OUT = Path(__file__).resolve().parent / "out"

LOGINS = {
    "ledgerline": {"ridgeline": ("ops.readonly", "ll-demo-2026")},
    "booksmith": {"keystone": ("finance-ops@northpass.example", "418-227")},
    "mailroom": {"ridgeline": ("ridgeline@desk.northpass.example", "mail-demo"),
                 "keystone": ("keystone@desk.northpass.example", "mail-demo")},
}


def _period_rows(df: pd.DataFrame, date_col: str, start: str, end: str) -> pd.DataFrame:
    d = df[date_col].astype(str).str[:10]
    return df[(d >= start) & (d <= end)]


# ------------------------------------------------------------------ Ledgerline
ledgerline = Flask("ledgerline")
ledgerline.secret_key = "ledgerline-mock"
LL_TENANT = "ridgeline"
LL_CSS = """body{font-family:Arial,sans-serif;margin:0;background:#eef1f5;color:#222}
nav{background:#1f4e79;color:#fff;padding:0 24px;display:flex;gap:22px;align-items:center;height:48px}
nav b{margin-right:24px}nav a{color:#dfe9f5;text-decoration:none;font-size:14px}
main{max-width:760px;margin:36px auto;background:#fff;padding:26px 32px;border:1px solid #d5dbe3}
label{display:block;font-size:13px;margin:14px 0 4px}input,select{padding:8px;width:100%;box-sizing:border-box}
button{margin-top:18px;background:#1f4e79;color:#fff;border:0;padding:10px 18px;cursor:pointer}
.muted{color:#777;font-size:12px}fieldset{border:1px solid #dde3ea;margin-top:14px}"""


def ll_page(body: str, nav: bool = True):
    links = ('<a href="/home">Dashboard</a><a href="/transactions">Transactions</a>'
             '<a href="/reports">Reports</a><a href="/settings">Settings</a><a href="/logout">Sign out</a>') if nav else ""
    return render_template_string(
        "<!doctype html><title>Ledgerline</title><style>{{c}}</style><nav><b>Ledgerline</b>{{l|safe}}</nav>"
        "<main>{{b|safe}}</main>", c=LL_CSS, l=links, b=body)


def ll_auth():
    if session.get("u") != LOGINS["ledgerline"][LL_TENANT][0]:
        abort(redirect("/"))


@ledgerline.route("/", methods=["GET", "POST"])
def ll_login():
    err = ""
    if request.method == "POST":
        if (request.form.get("user"), request.form.get("pw")) == LOGINS["ledgerline"][LL_TENANT]:
            session["u"] = request.form["user"]
            return redirect("/home")
        err = "<p style=color:#b00>That user ID and password don't match.</p>"
    return ll_page(f"""<h2>Sign in to Ledgerline</h2>{err}<form method=post>
      <label for=user>User ID</label><input id=user name=user autocomplete=off>
      <label for=pw>Password</label><input id=pw name=pw type=password>
      <button type=submit>Sign in</button></form>""", nav=False)


@ledgerline.route("/logout")
def ll_logout():
    session.clear()
    return redirect("/")


@ledgerline.route("/home")
def ll_home():
    ll_auth()
    return ll_page("<h2>Dashboard</h2><p>Ridgeline Climate Services</p><p class=muted>Books closed through "
                   "November 30, 2026. 3 bank feeds connected.</p>")


@ledgerline.route("/transactions")
def ll_tx():
    ll_auth()
    return ll_page("<h2>Transactions</h2><p class=muted>Read-only users cannot create or edit transactions.</p>")


@ledgerline.route("/settings")
def ll_settings():
    ll_auth()
    return ll_page("<h2>Settings</h2><p class=muted>Your role: Read-only (external accountant).</p>")


@ledgerline.route("/reports")
def ll_reports():
    ll_auth()
    months = [str(m) for m in pd.period_range("2025-01", "2026-11", freq="M")][::-1]
    opts = "".join(f"<option>{m}</option>" for m in months)
    return ll_page(f"""<h2>Reports</h2><form method=get action=/reports/run>
      <fieldset><legend>Report</legend>
      <label><input type=radio name=r value=gl style=width:auto checked> General ledger detail</label>
      <label><input type=radio name=r value=tb style=width:auto> Trial balance</label>
      <label><input type=radio name=r value=chk style=width:auto> Check register</label></fieldset>
      <label for=from>From period</label><select id=from name=from>{opts}</select>
      <label for=to>To period</label><select id=to name=to>{opts}</select>
      <p class=muted>Trial balance and check register use the To period.</p>
      <button type=submit>Export CSV</button></form>""")


@ledgerline.route("/reports/run")
def ll_run():
    ll_auth()
    sysdir = OUT / LL_TENANT / "system"
    r, f, t = request.args.get("r", "gl"), request.args.get("from", "2026-11"), request.args.get("to", "2026-11")
    if r == "gl":
        df = _period_rows(pd.read_csv(sysdir / "gl.csv", dtype=str), "date", f + "-01", t + "-31")
        name = f"GL_detail_{f}_to_{t}.csv"
    elif r == "tb":
        df = pd.read_csv(sysdir / "tb.csv", dtype=str)
        name = f"Trial_balance_{t}.csv"
    else:
        df = _period_rows(pd.read_csv(sysdir / "checks.csv", dtype=str), "issued", t + "-01", t + "-31")
        name = f"Check_register_{t}.csv"
    buf = io.BytesIO(df.to_csv(index=False).encode())
    return send_file(buf, as_attachment=True, download_name=name, mimetype="text/csv")


# ------------------------------------------------------------------ Booksmith
booksmith = Flask("booksmith")
booksmith.secret_key = "booksmith-mock"
BS_TENANT = "keystone"
BS_CSS = """body{font-family:'Segoe UI',Helvetica,sans-serif;margin:0;display:flex;min-height:100vh;color:#1d2433}
aside{width:210px;background:#0f2a1d;color:#cfe3d6;padding:18px 0}aside h1{font-size:18px;margin:0 20px 22px;color:#fff}
aside a,aside summary{display:block;padding:9px 20px;color:#cfe3d6;text-decoration:none;cursor:pointer;font-size:14px}
aside details a{padding-left:36px;font-size:13px}section{flex:1;padding:28px 36px;background:#f7f8f6}
.cards{display:grid;grid-template-columns:repeat(2,1fr);gap:16px}.card{background:#fff;border:1px solid #dfe4dc;padding:16px}
.card h3{margin:0 0 6px;font-size:15px}.btn{display:inline-block;background:#2f7d4f;color:#fff;padding:7px 14px;
text-decoration:none;border:0;cursor:pointer;font-size:13px;margin-top:8px}label{display:block;margin:12px 0 4px;font-size:13px}
input,select{padding:7px;width:260px}table{border-collapse:collapse;background:#fff;font-size:12px}
td,th{border:1px solid #e3e6e1;padding:4px 7px}.box{max-width:380px;margin:90px auto;background:#fff;padding:28px;border:1px solid #dfe4dc}"""


def bs_page(body: str, shell: bool = True):
    side = """<aside><h1>Booksmith</h1><a href=/app>Home</a><a href=/app/banking>Banking</a>
      <details><summary>Accounting</summary><a href=/app/coa>Chart of accounts</a><a href=/app/journal>Journal entries</a>
      <a href=/app/reports>Reports</a></details><a href=/app/payroll>Payroll</a><a href=/signout>Sign out</a></aside>"""
    inner = f"{side}<section>{body}</section>" if shell else f"<section>{body}</section>"
    return render_template_string("<!doctype html><title>Booksmith</title><style>{{c}}</style>{{b|safe}}", c=BS_CSS, b=inner)


def bs_auth():
    if not session.get("ok"):
        abort(redirect("/"))


@booksmith.route("/", methods=["GET", "POST"])
def bs_login():
    if request.method == "POST":
        session["email"] = request.form.get("email", "")
        return redirect("/passcode")
    return bs_page("""<div class=box><h2>Sign in</h2><form method=post><label for=email>Work email</label>
      <input id=email name=email type=email><br><button class=btn type=submit>Continue</button></form></div>""", False)


@booksmith.route("/passcode", methods=["GET", "POST"])
def bs_pass():
    err = ""
    if request.method == "POST":
        if (session.get("email"), request.form.get("code")) == LOGINS["booksmith"][BS_TENANT]:
            session["ok"] = True
            return redirect("/app")
        err = "<p style=color:#b00>Incorrect passcode.</p>"
    return bs_page(f"""<div class=box><h2>Enter your passcode</h2><p>{session.get('email', '')}</p>{err}
      <form method=post><label for=code>Passcode</label><input id=code name=code type=password><br>
      <button class=btn type=submit>Sign in</button></form></div>""", False)


@booksmith.route("/signout")
def bs_signout():
    session.clear()
    return redirect("/")


@booksmith.route("/app")
def bs_home():
    bs_auth()
    return bs_page("""<h2>Keystone Dental Partners</h2><div class=cards><div class=card><h3>Cash position</h3>
      <p>Bank feed last synced Dec 14, 2026</p></div><div class=card><h3>Close status</h3><p>November 2026: closed</p></div>
      <div class=card><h3>Tasks</h3><p>No tasks assigned to you.</p></div></div>""")


@booksmith.route("/app/<page>")
def bs_misc(page):
    bs_auth()
    if page == "reports":
        cards = [("journal", "Journal Detail", "Every posted line with account, location and document reference."),
                 ("tb", "Trial Balance", "Ending balances by account as of a date."),
                 ("disb", "Disbursements Register", "Checks and payments issued in a date range."),
                 ("aging", "Aged Payables", "Open vendor bills by age.")]
        body = "".join(f"<div class=card><h3>{t}</h3><p>{d}</p><a class=btn href=/app/report/{k}>Run report</a></div>"
                       for k, t, d in cards)
        return bs_page(f"<h2>Reports</h2><div class=cards>{body}</div>")
    return bs_page(f"<h2>{page.title()}</h2><p>You have read-only access.</p>")


@booksmith.route("/app/report/<key>", methods=["GET", "POST"])
def bs_report(key):
    bs_auth()
    sysdir = OUT / BS_TENANT / "system"
    titles = {"journal": "Journal Detail", "tb": "Trial Balance", "disb": "Disbursements Register", "aging": "Aged Payables"}
    if key not in titles:
        abort(404)
    if request.method == "GET":
        dates = ("<label for=asof>As of</label><input id=asof name=asof type=date value=2026-11-30>" if key == "tb" else
                 "<label for=start>From</label><input id=start name=start type=date value=2026-11-01>"
                 "<label for=end>To</label><input id=end name=end type=date value=2026-11-30>")
        return bs_page(f"""<h2>{titles[key]}</h2><form method=post>{dates}<label for=fmt>Output</label>
          <select id=fmt name=fmt><option value=screen>Screen</option><option value=xlsx>Excel (.xlsx)</option></select><br>
          <button class=btn type=submit>Generate</button></form>""")
    if key == "aging":
        return bs_page("<h2>Aged Payables</h2><p>No open bills older than 30 days.</p>")
    if key == "journal":
        df = _period_rows(pd.read_excel(sysdir / "gl.xlsx", dtype={"GL Acct": str, "Txn #": str}), "Posting Date",
                          request.form.get("start", ""), request.form.get("end", ""))
        name = f"JournalDetail_{request.form.get('start')}_{request.form.get('end')}.xlsx"
    elif key == "tb":
        df = pd.read_excel(sysdir / "tb.xlsx", dtype={"GL Acct": str})
        name = f"TrialBalance_{request.form.get('asof')}.xlsx"
    else:
        df = _period_rows(pd.read_excel(sysdir / "checks.xlsx", dtype={"Payment #": str}), "Date",
                          request.form.get("start", ""), request.form.get("end", ""))
        name = f"Disbursements_{request.form.get('start')}_{request.form.get('end')}.xlsx"
    if request.form.get("fmt") == "xlsx":
        buf = io.BytesIO()
        df.to_excel(buf, index=False)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=name)
    return bs_page(f"<h2>{titles[key]}</h2><p>{len(df)} rows. Showing first 25. Choose Excel output to get every row.</p>"
                   + df.head(25).to_html(index=False))


# ------------------------------------------------------------------ Mailroom
mailroom = Flask("mailroom")
mailroom.secret_key = "mailroom-mock"
MR_CSS = """body{font-family:Georgia,serif;margin:0;background:#fbfaf7;color:#222}header{padding:14px 26px;border-bottom:1px solid #e5e1d8}
main{max-width:860px;margin:20px auto;padding:0 20px}a{color:#2a4b7c}table{width:100%;border-collapse:collapse}
td{padding:9px 6px;border-bottom:1px solid #eee;font-size:14px}.box{max-width:340px;margin:80px auto}
input{width:100%;padding:8px;margin:4px 0 12px;box-sizing:border-box}button{padding:8px 16px}pre{white-space:pre-wrap;font-family:inherit}"""


def mr_state(tenant: str) -> list[dict]:
    return json.loads((OUT / tenant / "mail" / "messages.json").read_text())


def mr_save(tenant: str, msgs: list[dict]) -> None:
    (OUT / tenant / "mail" / "messages.json").write_text(json.dumps(msgs, indent=2))


def mr_visible(tenant: str) -> list[dict]:
    now = time.time()
    return [m for m in mr_state(tenant) if not m.get("held_until_chase") or (m.get("release_at") and m["release_at"] <= now)]


def mr_page(body: str):
    who = session.get("tenant")
    head = f"<header>Mailroom &nbsp; <small>{LOGINS['mailroom'][who][0]}</small> &nbsp; <a href=/inbox>Inbox</a> " \
           f"<a href=/logout>Sign out</a></header>" if who else "<header>Mailroom</header>"
    return render_template_string("<!doctype html><title>Mailroom</title><style>{{c}}</style>{{h|safe}}<main>{{b|safe}}</main>",
                                  c=MR_CSS, h=head, b=body)


@mailroom.route("/", methods=["GET", "POST"])
def mr_login():
    if request.method == "POST":
        for tenant, (u, p) in LOGINS["mailroom"].items():
            if request.form.get("address") == u and request.form.get("password") == p:
                session["tenant"] = tenant
                return redirect("/inbox")
        return mr_page("<div class=box><p>Wrong address or password.</p><a href=/>Try again</a></div>")
    return mr_page("""<div class=box><h2>Sign in</h2><form method=post><label for=address>Email address</label>
      <input id=address name=address><label for=password>Password</label><input id=password name=password type=password>
      <button type=submit>Sign in</button></form></div>""")


@mailroom.route("/logout")
def mr_logout():
    session.clear()
    return redirect("/")


@mailroom.route("/inbox")
def mr_inbox():
    t = session.get("tenant") or abort(redirect("/"))
    rows = "".join(f"<tr><td>{m['from_name']}</td><td><a href=/message/{m['id']}>{m['subject']}</a></td>"
                   f"<td>{'&#128206;' if m['attachments'] else ''}</td><td>{m['date'][:10]}</td></tr>"
                   for m in sorted(mr_visible(t), key=lambda m: m["date"], reverse=True))
    return mr_page(f"<h2>Inbox</h2><table>{rows}</table>")


@mailroom.route("/message/<int:mid>")
def mr_message(mid):
    t = session.get("tenant") or abort(redirect("/"))
    m = next((m for m in mr_visible(t) if m["id"] == mid), None) or abort(404)
    atts = "".join(f"<li><a href=/attachment/{mid}/{a}>{a}</a></li>" for a in m["attachments"])
    return mr_page(f"<h2>{m['subject']}</h2><p>From: {m['from_name']} &lt;{m['from']}&gt;<br>Date: {m['date']}</p>"
                   f"<pre>{m['body']}</pre>" + (f"<h4>Attachments</h4><ul>{atts}</ul>" if atts else ""))


@mailroom.route("/attachment/<int:mid>/<name>")
def mr_attachment(mid, name):
    t = session.get("tenant") or abort(redirect("/"))
    m = next((m for m in mr_visible(t) if m["id"] == mid), None) or abort(404)
    if name not in m["attachments"]:
        abort(404)
    return send_file(OUT / t / "mail" / "attachments" / name, as_attachment=True, download_name=name)


@mailroom.route("/api/send", methods=["POST"])
def mr_send():
    """Outbound mail from the firm. If the recipient owes us something, their reply arrives shortly after."""
    data = request.get_json(force=True)
    tenant, to = data.get("tenant"), data.get("to", "").lower()
    msgs = mr_state(tenant)
    for m in msgs:
        if m.get("held_until_chase") == to and not m.get("release_at"):
            m["release_at"] = time.time() + float(data.get("reply_delay", 8))
    msgs.append({"id": len(msgs) + 1, "sent": True, "to": to, "subject": data.get("subject"), "body": data.get("body"),
                 "date": time.strftime("%Y-%m-%dT%H:%M"), "from_name": "Northpass", "from": LOGINS["mailroom"][tenant][0],
                 "attachments": [], "held_until_chase": "__sent__"})
    mr_save(tenant, msgs)
    return jsonify(ok=True)
