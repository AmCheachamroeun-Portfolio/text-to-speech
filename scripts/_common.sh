#!/usr/bin/env bash
# Shared helpers. Sourced by the other scripts; not run directly.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$BACKEND/.venv"
PY="$VENV/bin/python"
export VCS_ROOT="${VCS_ROOT:-$ROOT}"
HOST="127.0.0.1"                      # never bind to anything but this computer
PORT="${VCS_PORT:-8000}"

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "$1 is not installed. $2"; }

find_python() {
  # The official VoxCPM runtime supports Python 3.10 to 3.12; prefer the newest of those.
  for c in python3.12 python3.11 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1; then
      v="$("$c" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
      case "$v" in 3.10|3.11|3.12) echo "$c"; return 0 ;; esac
    fi
  done
  return 1
}

require_venv() { [ -x "$PY" ] || die "Backend environment missing. Run ./scripts/setup.sh first."; }

load_env() {
  # Optional settings file; plain KEY=VALUE lines, read as text (never executed as code). Only VCS_* and HF_* are used.
  if [ -f "$ROOT/.env" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      case "$line" in ''|\#*) continue ;; esac
      k="${line%%=*}"; v="${line#*=}"; v="${v%\"}"; v="${v#\"}"
      case "$k" in VCS_*|HF_*) export "$k=$v" ;; esac
    done < "$ROOT/.env"
  fi
  PORT="${VCS_PORT:-8000}"
}
