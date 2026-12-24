#!/usr/bin/env bash
# Deploy dry-run: public-mode smoke test against a local uvicorn process.
# Does not require Docker. Exit non-zero on failure.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PORT:-18002}"
BASE="http://127.0.0.1:${PORT}"
CODE="dry-run-access-code"
SECRET="dry-run-auth-secret-not-for-production-use"

PYTHON="${PYTHON:-python3}"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
fi

echo "==> Checking publish bundle layout"
test -f Dockerfile
test -f render.yaml
test -d gui-maya/dist
test -f gui-maya/dist/index.html

echo "==> Starting API on port ${PORT}"
export MAYA_MEMORY_ENABLED=0
export MAYA_TEAM2_ENABLED=1
export MAYA_RATE_LIMIT_ENABLED=0
export MAYA_SITE_ACCESS_CODE="$CODE"
export MAYA_SITE_AUTH_SECRET="$SECRET"
export MAYA_MCP_COMMAND="python -m maya_papers_mcp"
export PYTHONUNBUFFERED=1

"$PYTHON" -m uvicorn maya.conductor.api.server:app --host 127.0.0.1 --port "$PORT" &
PID=$!
cleanup() { kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; }
trap cleanup EXIT

for _ in $(seq 1 40); do
  if curl -sf "$BASE/api/health" >/dev/null; then
    break
  fi
  sleep 0.25
done

echo "==> Health (public)"
curl -sf "$BASE/api/health" | grep -q '"status":"ok"'

echo "==> Auth required on readiness"
code="$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/conductor/readiness")"
test "$code" = "401"

echo "==> Login + cookie unlock"
curl -sf -c /tmp/maya-dry-run.cookies -H 'Content-Type: application/json' \
  -d "{\"access_code\":\"$CODE\"}" "$BASE/api/auth/login" | grep -q '"authenticated":true'
curl -sf -b /tmp/maya-dry-run.cookies "$BASE/api/conductor/readiness" | grep -q '"client_credentials_only":true'

echo "==> Dry-run OK"
