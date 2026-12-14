"""Start the mock client systems: Ledgerline :5071, Booksmith :5072, Mailroom :5073."""
from __future__ import annotations

import threading

from werkzeug.serving import make_server

from apps import booksmith, ledgerline, mailroom

PORTS = {"ledgerline": 5071, "booksmith": 5072, "mailroom": 5073}


def start(block: bool = True):
    servers = []
    for app, port in ((ledgerline, 5071), (booksmith, 5072), (mailroom, 5073)):
        srv = make_server("127.0.0.1", port, app, threaded=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
    print("world up: ledgerline :5071, booksmith :5072, mailroom :5073", flush=True)
    if block:
        threading.Event().wait()
    return servers


if __name__ == "__main__":
    start()
