#!/usr/bin/env bash
# MAYA launcher (macOS / Linux)
# Usage:  ./start.sh
set -e
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  if [ ! -f .env.example ]; then
    echo "Missing .env and .env.example — download MAYA again, or create .env yourself."
    exit 1
  fi
  cp .env.example .env
  echo "Created .env with the default settings. Add your keys in the app."
fi

VENV=".venv"
PY="$VENV/bin/python"

if [ ! -x "$PY" ]; then
  echo "Creating virtual environment (.venv)..."
  python3 -m venv "$VENV"
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r requirements.txt
  "$PY" -m pip install -e . --no-deps
  "$PY" -m pip install -e ./mcp-servers/maya-papers --no-deps
fi

# This computer only. To share on your network, set HOST=0.0.0.0 and an access code
# (MAYA_SITE_ACCESS_CODE in .env); MAYA refuses to start without one.
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8002}"
echo "Starting MAYA on http://${HOST}:${PORT} ..."
exec "$PY" -m uvicorn maya.conductor.api.server:app --host "$HOST" --port "$PORT"
