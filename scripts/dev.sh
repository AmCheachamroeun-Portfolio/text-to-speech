#!/usr/bin/env bash
# Development mode: backend with auto-reload on :8000 and the Vite dev server on :5173 (open http://localhost:5173).
# Normally started through ./start.sh --dev, which also checks dependencies and ports.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv; load_env
VITE="$FRONTEND/node_modules/.bin/vite"
[ -x "$VITE" ] || die "Frontend packages are missing. Run ./start.sh --setup first."
export VCS_BACKEND="http://127.0.0.1:$PORT"      # the Vite proxy follows VCS_PORT

BACK=""; FRONT=""
stop_all() {
  trap - EXIT INT TERM HUP
  for p in $BACK $FRONT; do kill_tree "$p" TERM; done
  sleep 1
  for p in $BACK $FRONT; do kill_tree "$p" KILL; done
}
trap stop_all EXIT
trap '' PIPE
trap 'exit 0' INT TERM HUP

(cd "$BACKEND" && exec "$PY" -m uvicorn app.main:app --host "$HOST" --port "$PORT" --reload --timeout-graceful-shutdown 3) & BACK=$!
(cd "$FRONTEND" && exec "$VITE" --host "$HOST") & FRONT=$!

# If either half dies, stop the other one too so nothing is left running half-alive.
while kill -0 "$BACK" 2>/dev/null && kill -0 "$FRONT" 2>/dev/null; do sleep 1; done
warn "A development process stopped; shutting the other one down."
exit 1
