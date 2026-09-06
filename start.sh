#!/usr/bin/env bash
# MAYA launcher (macOS / Linux)
# Usage:  ./start.sh
set -e
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  if [ -f .env.example ]; then
    cp .env.example .env
    echo "Created .env from .env.example — add your LLM and Unpaywall email, then run ./start.sh again."
    exit 1
  fi
  echo "Missing .env — copy .env.example to .env and configure it first."
  exit 1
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

PORT="${PORT:-8002}"
echo "Starting MAYA on http://0.0.0.0:${PORT} ..."
exec "$PY" -m uvicorn maya.conductor.api.server:app --host 0.0.0.0 --port "$PORT"
