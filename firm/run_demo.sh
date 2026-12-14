#!/usr/bin/env bash
# Start the demo: fake client systems, then the firm's screens.
set -e
cd "$(dirname "$0")"
[ -d world/out/ridgeline ] || python world/generate.py
(cd world && python serve.py) &
python web/app.py &
sleep 2
echo "Open http://127.0.0.1:8060  (demo view: /demo/ridgeline or /demo/keystone)"
wait
