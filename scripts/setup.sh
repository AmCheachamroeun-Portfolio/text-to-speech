#!/usr/bin/env bash
# One-time setup: Python environment, backend packages, frontend packages, production build.
# Does NOT download the speech model or install the heavy AI runtime (see install-ai-runtime.sh and the Models page).
# With VCS_MODE=lite (./start.sh --lite) the test tools are skipped too. Nothing already installed is ever removed.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

say "Checking tools"
PYBIN="$(find_python)" || die "Python 3.10, 3.11 or 3.12 is required: $(install_hint python)"
need node "Install Node 18 or newer: $(install_hint node)"
need npm  "Install Node 18 or newer: $(install_hint node)"
need ffmpeg "Install FFmpeg: $(install_hint ffmpeg)"
need ffprobe "Install FFmpeg: $(install_hint ffmpeg)"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 18 ] || die "Node 18 or newer is required (found $(node -v))."
echo "python: $("$PYBIN" --version)   node: $(node -v)   ffmpeg: $(ffmpeg -version | head -1 | cut -d' ' -f3)"

say "Backend environment"
if [ -x "$PY" ] && ! "$PY" -m pip --version >/dev/null 2>&1; then
  warn "The existing backend environment has no pip; recreating it."
  case "$VENV" in */backend/.venv) rm -rf "$VENV" ;; *) die "Unexpected environment path: $VENV" ;; esac
fi
[ -x "$PY" ] || "$PYBIN" -m venv "$VENV"
"$PY" -m pip install --quiet --upgrade pip
if [ "${VCS_MODE:-}" = lite ]; then
  "$PY" -m pip install --quiet -r "$BACKEND/requirements.txt"
else
  "$PY" -m pip install --quiet -r "$BACKEND/requirements.txt" -r "$BACKEND/requirements-dev.txt"
fi

say "Frontend packages and build"
(cd "$FRONTEND" && npm install --no-audit --no-fund && npm run build)

mkdir -p "$ROOT/storage" "$ROOT/models"
[ -f "$ROOT/.env" ] || cp "$ROOT/.env.example" "$ROOT/.env"

cat <<MSG

Setup finished. Next:
  ./start.sh --lite   Microsoft Edge TTS only (online voices, no model)
  ./start.sh --full   both engines (offers the PyTorch + VoxCPM2 install; download the model on the Models page)
  ./start.sh          uses whatever is already installed
Then open http://localhost:$PORT
MSG
