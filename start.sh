#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Starting FreshKeep Python Backend on http://127.0.0.1:8000 ..."
"$ROOT_DIR/backend/.venv/bin/uvicorn" backend.app.main:app --host 127.0.0.1 --port 8000 --reload &
BACKEND_PID=$!

cleanup() {
  echo ""
  echo "Shutting down FreshKeep..."
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting FreshKeep React Frontend on http://localhost:5173 ..."
npm --prefix "$ROOT_DIR/frontend" run dev
