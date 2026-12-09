#!/usr/bin/env bash
# Development mode: backend with auto-reload on :8000 and the Vite dev server on :5173 (open http://localhost:5173).
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv; load_env
trap 'kill 0' EXIT INT TERM
(cd "$BACKEND" && exec "$PY" -m uvicorn app.main:app --host "$HOST" --port "$PORT" --reload) &
(cd "$FRONTEND" && exec npm run dev -- --host "$HOST") &
wait
