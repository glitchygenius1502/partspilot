#!/usr/bin/env bash
# Load test against a throwaway loopback server (no LLM key: offline agent, nothing billed).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT=8020
cd "$ROOT/backend"
GEMINI_API_KEY= PP_SESSION_RATE_PER_CLIENT=100 uv run uvicorn app.main:app --host 127.0.0.1 --port "$PORT" >/dev/null 2>&1 &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null || true' EXIT
for _ in $(seq 1 40); do
  curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break
  sleep 0.5
done
uv run python scripts/load_test.py --base "http://127.0.0.1:$PORT" "$@"
