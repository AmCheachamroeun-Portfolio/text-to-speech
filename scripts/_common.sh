#!/usr/bin/env bash
# Shared helpers. Sourced by the other scripts; not run directly.
set -euo pipefail
# Homebrew's folders are not always on PATH (Apple Silicon: /opt/homebrew/bin). Append, never prepend.
for _d in /opt/homebrew/bin /usr/local/bin; do
  [ -d "$_d" ] && case ":$PATH:" in *":$_d:"*) ;; *) PATH="$PATH:$_d" ;; esac
done
export PATH
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$BACKEND/.venv"
# Windows (Git Bash / MSYS2) is supported too. Its virtual environments keep programs in Scripts\ with an .exe suffix.
IS_WINDOWS=0
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) IS_WINDOWS=1 ;; esac
if [ "$IS_WINDOWS" = 1 ]; then
  VENV_BIN="$VENV/Scripts"; EXE=".exe"
  export PYTHONUTF8=1                 # Python on Windows otherwise prints and reads in the legacy code page
else
  VENV_BIN="$VENV/bin"; EXE=""
fi
PY="$VENV_BIN/python$EXE"
RUFF="$VENV_BIN/ruff$EXE"
export VCS_ROOT="${VCS_ROOT:-$ROOT}"
HOST="127.0.0.1"                      # never bind to anything but this computer
PORT="${VCS_PORT:-8000}"

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "$1 is not installed. $2"; }

find_python() {
  # The official VoxCPM runtime supports Python 3.10 to 3.12; prefer the newest of those.
  local c v
  for c in python3.12 python3.11 python3.10 python3 python; do
    if command -v "$c" >/dev/null 2>&1; then
      # On Windows, python3/python may be the Microsoft Store placeholder, which fails here and is skipped.
      v="$("$c" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" || continue
      case "$v" in 3.10|3.11|3.12) echo "$c"; return 0 ;; esac
    fi
  done
  # Windows: the py launcher knows every installed version, even when none of them is on PATH.
  if [ "$IS_WINDOWS" = 1 ] && command -v py >/dev/null 2>&1; then
    for v in 3.12 3.11 3.10; do
      c="$(py "-$v" -c 'import sys; print(sys.executable)' 2>/dev/null | tr -d '\r')" || continue
      [ -n "$c" ] || continue
      command -v cygpath >/dev/null 2>&1 && c="$(cygpath -u "$c")"
      echo "$c"; return 0
    done
  fi
  return 1
}

# How to install a missing tool on this system (python | node | ffmpeg).
install_hint() {
  if [ "$IS_WINDOWS" = 1 ]; then
    case "$1" in
      python) echo "winget install -e --id Python.Python.3.12" ;;
      node)   echo "winget install -e --id OpenJS.NodeJS.LTS" ;;
      ffmpeg) echo "winget install -e --id Gyan.FFmpeg" ;;
    esac
  else
    case "$1" in python) echo "brew install python@3.12" ;; *) echo "brew install $1" ;; esac
  fi
}

# Stop a process and everything it started (npm/uvicorn spawn children). Only ever called on PIDs this app launched.
kill_tree() {
  local pid="$1" sig="${2:-TERM}" child winpid
  if [ "$IS_WINDOWS" = 1 ]; then
    # Windows has no pgrep, and Windows' own process tree does not link Git Bash to the programs it starts. Follow
    # Git Bash's parent links, then end each process's Windows tree (the venv python.exe is a launcher with the real
    # interpreter as its child). Console programs cannot be asked to close, so this is always a forced stop.
    for child in $(ps -ef 2>/dev/null | awk -v p="$pid" '$3 == p {print $2}'); do kill_tree "$child" "$sig"; done
    winpid="$(cat "/proc/$pid/winpid" 2>/dev/null || true)"
    [ -n "$winpid" ] && { taskkill //PID "$winpid" //T //F >/dev/null 2>&1 || true; }
    kill "-$sig" "$pid" 2>/dev/null || true
    return 0
  fi
  for child in $(pgrep -P "$pid" 2>/dev/null || true); do kill_tree "$child" "$sig"; done
  kill "-$sig" "$pid" 2>/dev/null || true
}

require_venv() { [ -x "$PY" ] || die "Backend environment missing. Run ./start.sh --setup first."; }

load_env() {
  # Optional settings file; plain KEY=VALUE lines, read as text (never executed as code). Only VCS_* and HF_* are used.
  if [ -f "$ROOT/.env" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      line="${line%$'\r'}"              # a .env saved by a Windows editor ends its lines with CR LF
      case "$line" in ''|\#*) continue ;; esac
      k="${line%%=*}"; v="${line#*=}"; v="${v%\"}"; v="${v#\"}"
      # A variable already set in the environment (VCS_PORT=8001 ./start.sh) wins over the .env file.
      case "$k" in VCS_*|HF_*) [ -n "$(printenv "$k" 2>/dev/null)" ] || export "$k=$v" ;; esac
    done < "$ROOT/.env"
  fi
  PORT="${VCS_PORT:-8000}"
}
