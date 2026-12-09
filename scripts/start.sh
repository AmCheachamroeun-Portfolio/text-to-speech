#!/usr/bin/env bash
# Starts the app: one server on http://localhost:8000 serving both the API and the built web interface.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv; load_env
[ -f "$FRONTEND/dist/index.html" ] || { say "Building the web interface first"; (cd "$FRONTEND" && npm run build); }
say "Voice Cloning Studio: http://localhost:$PORT   (only reachable from this computer; Ctrl+C to stop)"
cd "$BACKEND"
exec "$PY" -m uvicorn app.main:app --host "$HOST" --port "$PORT" --timeout-graceful-shutdown 3
