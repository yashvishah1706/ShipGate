#!/bin/bash
# Run ShipGate's console and API on a Mac (also works on Linux).
#   ./run_mac.sh            the console at http://localhost:8000
#   ./run_mac.sh --full     the whole stack (Kafka, Redis, gateway, Prometheus) with Docker Desktop
set -e
cd "$(dirname "$0")"

if [ "$1" = "--full" ]; then
  command -v docker >/dev/null || { echo "Install Docker Desktop first: https://www.docker.com/products/docker-desktop/"; exit 1; }
  docker compose up --build
  exit 0
fi

PY=""
for c in python3.13 python3.12 python3.11; do
  if command -v $c >/dev/null; then PY=$c; break; fi
done
if [ -z "$PY" ]; then
  echo "ShipGate needs Python 3.11 or newer. Install it with:  brew install python@3.12"
  echo "(no Homebrew? see https://brew.sh, or get Python from https://www.python.org/downloads/macos/)"
  exit 1
fi

[ -d .venv ] || $PY -m venv .venv
. .venv/bin/activate
echo "Installing packages (first run only takes a few minutes)..."
pip install -q --upgrade pip
pip install -q -r requirements.txt

(sleep 5; open http://localhost:8000 2>/dev/null || xdg-open http://localhost:8000 2>/dev/null || true) &
echo "ShipGate is starting at http://localhost:8000  (press Control-C to stop)"
uvicorn shipgate.api:app --port 8000
