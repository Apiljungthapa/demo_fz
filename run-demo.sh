#!/usr/bin/env bash
# Start the ForthPOS demo on this computer (Linux or Mac). Needs only Python 3.12 or newer.
#   ./run-demo.sh                  start
#   ./run-demo.sh --fresh          start again with a new sample hotel
#   ./run-demo.sh --host 0.0.0.0   phones and other computers on the same network can open it too
set -euo pipefail
cd "$(dirname "$0")/backend"
if [ ! -x .venv/bin/uvicorn ]; then
    echo "First start: installing (a few minutes)…"
    python3 -m venv .venv
    .venv/bin/pip install --quiet -r requirements.txt
fi
exec .venv/bin/python -W ignore -m app.demo "$@"
