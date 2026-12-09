#!/usr/bin/env bash
# One-time setup: Python environment, backend packages, frontend packages, production build.
# Does NOT download the speech model or install the heavy AI runtime (see install-ai-runtime.sh and the Models page).
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

say "Checking tools"
PYBIN="$(find_python)" || die "Python 3.10, 3.11 or 3.12 is required. On macOS: brew install python@3.12"
need node "Install Node 18 or newer: brew install node"
need npm  "Install Node 18 or newer: brew install node"
need ffmpeg "Install FFmpeg: brew install ffmpeg"
need ffprobe "Install FFmpeg: brew install ffmpeg"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 18 ] || die "Node 18 or newer is required (found $(node -v))."
echo "python: $($PYBIN --version)   node: $(node -v)   ffmpeg: $(ffmpeg -version | head -1 | cut -d' ' -f3)"

say "Backend environment"
if [ -x "$PY" ] && ! "$PY" -m pip --version >/dev/null 2>&1; then
  warn "The existing backend environment has no pip; recreating it."
  case "$VENV" in */backend/.venv) rm -rf "$VENV" ;; *) die "Unexpected environment path: $VENV" ;; esac
fi
[ -x "$PY" ] || "$PYBIN" -m venv "$VENV"
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -r "$BACKEND/requirements.txt" -r "$BACKEND/requirements-dev.txt"

say "Frontend packages and build"
(cd "$FRONTEND" && npm install --no-audit --no-fund && npm run build)

mkdir -p "$ROOT/storage" "$ROOT/models"
[ -f "$ROOT/.env" ] || cp "$ROOT/.env.example" "$ROOT/.env"

cat <<MSG

Setup finished. Next:
  1. ./scripts/install-ai-runtime.sh   (installs PyTorch + VoxCPM; large download)
  2. ./scripts/start.sh                (then open http://localhost:$PORT and download the model on the Models page)
MSG
