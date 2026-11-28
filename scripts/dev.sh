#!/usr/bin/env bash
# Start backend (127.0.0.1:8000) and frontend (127.0.0.1:5173) together. Ctrl+C stops both.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

cleanup() { trap - INT TERM EXIT; kill 0 2>/dev/null || true; }
trap cleanup INT TERM EXIT

( cd "$ROOT/backend" && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload 2>&1 | sed -u 's/^/[api] /' ) &
( cd "$ROOT/frontend" && npm run dev --silent 2>&1 | sed -u 's/^/[web] /' ) &

echo "PartsPilot starting → open http://127.0.0.1:5173   (Ctrl+C to stop)"
wait
