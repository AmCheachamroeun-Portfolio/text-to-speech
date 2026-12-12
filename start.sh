#!/usr/bin/env bash
# Voice Cloning Studio: one command for first-time setup and daily use.
#
#   ./start.sh            start the app (sets things up first if needed); uses whatever is installed
#   ./start.sh --lite     Microsoft Edge TTS only: never installs or loads PyTorch / VoxCPM2
#   ./start.sh --full     both engines: offers to install PyTorch + VoxCPM2 and to download the model
#   ./start.sh --setup    install/refresh dependencies only
#   ./start.sh --dev      development mode (Vite on :5173 + auto-reloading backend)
#   ./start.sh --check    report dependencies, hardware and model readiness; starts nothing
#   ./start.sh --help
#
# The app is ONE server process (FastAPI). It serves the web interface and, when VoxCPM2 is installed, runs that
# model in-process, so there is no separate AI server to start. This script reuses scripts/*.sh and adds checks, readiness waits,
# a browser launch and a clean Ctrl+C shutdown. Compatible with the bash 3.2 that ships with macOS.
# On Windows it runs in Git Bash (start.cmd opens it from PowerShell, cmd or Explorer).

source "$(dirname "${BASH_SOURCE[0]}")/scripts/_common.sh"

MODE="run"; ASSUME_YES=0; OPEN_BROWSER=1; ENGINES=""
for arg in "$@"; do
  case "$arg" in
    --lite)  [ "$ENGINES" = full ] && die "Choose either --lite or --full, not both."; ENGINES="lite" ;;
    --full)  [ "$ENGINES" = lite ] && die "Choose either --lite or --full, not both."; ENGINES="full" ;;
    --setup) MODE="setup" ;;
    --dev)   MODE="dev" ;;
    --check) MODE="check" ;;
    --yes|-y) ASSUME_YES=1 ;;
    --no-open) OPEN_BROWSER=0 ;;
    --help|-h) MODE="help" ;;
    *) die "Unknown option: $arg  (try ./start.sh --help)" ;;
  esac
done

usage() {
  cat <<'EOF'
Voice Cloning Studio

  ./start.sh             Start the app. First run installs dependencies; later runs just start.
                         Uses whatever is installed. Never installs PyTorch by itself.
  ./start.sh --lite      Lightweight: Microsoft Edge TTS only (needs internet). Never installs, imports or
                         downloads PyTorch, VoxCPM2 or model files. Existing installs and models stay untouched.
  ./start.sh --full      Both engines. Asks before installing PyTorch + VoxCPM2 and before downloading the model.
  ./start.sh --setup     Install or refresh dependencies only (does not start the app).
  ./start.sh --dev       Development mode: Vite dev server (:5173) + backend with auto-reload.
  ./start.sh --check     Check tools, dependencies, hardware and model readiness. Starts nothing.
  ./start.sh --help      This text.

--lite / --full also work with --setup, --dev and --check.
Extra flags:  --yes  answer "yes" to install prompts (large downloads!)   --no-open  do not open the browser

Settings (optional, in .env):  VCS_MODE=lite (always Lite on this computer)  VCS_PORT=8000  VCS_STORAGE=/path  HF_ENDPOINT=...
Stop the app with Ctrl+C. Logs: storage/logs/
EOF
}
[ "$MODE" = "help" ] && { usage; exit 0; }

cd "$ROOT"
load_env                                   # sets PORT from .env / VCS_PORT
# A flag wins over VCS_MODE from the environment or .env. The server reads VCS_MODE too.
[ -n "$ENGINES" ] || ENGINES="${VCS_MODE:-auto}"
case "$ENGINES" in lite|full) ;; *) ENGINES="auto" ;; esac
export VCS_MODE="$ENGINES"
VITE_PORT=5173                             # fixed in frontend/vite.config.ts
STORAGE="${VCS_STORAGE:-$ROOT/storage}"
LOGDIR="$STORAGE/logs"
APP_URL="http://localhost:$PORT"

# ------------------------------------------------------------------ small helpers
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$*"; }
note() { printf '  \033[33m!\033[0m %s\n' "$*"; }

interactive() { [ -t 0 ] && [ -t 1 ]; }

ask() {   # ask "question"  -> returns 0 for yes. Never assumes yes unless --yes was given.
  [ "$ASSUME_YES" = 1 ] && { echo "  $1 [y/N] y (--yes)"; return 0; }
  interactive || { echo "  $1 -> skipped (not an interactive terminal)"; return 1; }
  local reply; read -r -p "  $1 [y/N] " reply || return 1
  case "$reply" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

hash_file() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1; else sha256sum "$1" | cut -d' ' -f1; fi; }

any_python() { if [ -x "$PY" ]; then echo "$PY"; else find_python; fi; }
port_in_use() {   # something is listening on 127.0.0.1 or ::1 at this port
  "$(any_python)" - "$1" <<'PYEOF' 2>/dev/null
import socket, sys
port = int(sys.argv[1])
for fam, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
    try:
        s = socket.socket(fam, socket.SOCK_STREAM); s.settimeout(0.5); s.connect((host, port)); s.close(); sys.exit(0)
    except OSError:
        pass
sys.exit(1)
PYEOF
}
port_owner() {
  local who="" pid
  if [ "$IS_WINDOWS" = 1 ]; then   # no lsof on Windows: netstat gives the PID, tasklist the program name
    pid="$(netstat -ano -p TCP 2>/dev/null | tr -d '\r' | awk -v p=":$1" '$4 == "LISTENING" && substr($2, length($2) - length(p) + 1) == p {print $5; exit}')"
    [ -n "$pid" ] && who="$(tasklist //FI "PID eq $pid" //FO CSV //NH 2>/dev/null | tr -d '\r' | awk -F'","' 'NR==1 {sub(/^"/, "", $1); print $1 " (pid " '"$pid"' ")"}')"
  else
    who="$(lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | awk 'NR>1 {print $1 " (pid " $2 ")"; exit}')"
  fi
  echo "${who:-another program}"
}
is_our_app() { curl -fsS -m 2 "http://127.0.0.1:$1/api/health" 2>/dev/null | grep -q '"settings_problem"'; }

open_browser() {
  [ "$OPEN_BROWSER" = 1 ] || return 0
  if [ "$IS_WINDOWS" = 1 ]; then cmd //c start "" "$1" >/dev/null 2>&1 || echo "  Open this address in your browser: $1"
  elif command -v open >/dev/null 2>&1; then open "$1" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$1" >/dev/null 2>&1 || true
  else echo "  Open this address in your browser: $1"; fi
}

# ------------------------------------------------------------------ dependency state
node_ok() { command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 && [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 18 ]; }
ffmpeg_ok() { command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; }

venv_py_ok() {   # the environment's Python exists and is 3.10-3.12
  [ -x "$PY" ] && case "$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" in 3.10|3.11|3.12) return 0 ;; esac
  return 1
}
backend_deps_ok() {
  venv_py_ok || return 1
  "$PY" - <<'PYEOF' >/dev/null 2>&1 || return 1
import importlib.util as u, sys
need = ["fastapi", "uvicorn", "pydantic", "numpy", "soundfile", "psutil", "filelock", "huggingface_hub", "jsonschema", "edge_tts"]
if not all(u.find_spec(m) for m in need) or not (u.find_spec("multipart") or u.find_spec("python_multipart")):
    sys.exit(1)
PYEOF
  # reinstall only when requirements.txt changed since the last successful install
  local stamp="$VENV/.vcs-requirements.sha"
  [ ! -f "$stamp" ] || [ "$(cat "$stamp")" = "$(hash_file "$BACKEND/requirements.txt")" ]
}
frontend_deps_ok() {
  [ -x "$FRONTEND/node_modules/.bin/vite" ] || return 1
  local stamp="$FRONTEND/node_modules/.vcs-lock.sha"
  [ ! -f "$stamp" ] || [ "$(cat "$stamp")" = "$(hash_file "$FRONTEND/package-lock.json")" ]
}
dist_current() {  # built UI exists and no source file is newer than it
  [ -f "$FRONTEND/dist/index.html" ] || return 1
  [ -z "$(find "$FRONTEND/src" "$FRONTEND/index.html" "$FRONTEND/package.json" "$FRONTEND/vite.config.ts" -newer "$FRONTEND/dist/index.html" -type f 2>/dev/null | head -1)" ]
}
ai_runtime_ok() {  # fast: looks for the packages without importing PyTorch (which takes seconds)
  [ -x "$PY" ] && "$PY" -c 'import importlib.util as u, sys; sys.exit(0 if u.find_spec("torch") and u.find_spec("voxcpm") else 1)' 2>/dev/null
}
write_stamps() {
  hash_file "$BACKEND/requirements.txt" > "$VENV/.vcs-requirements.sha"
  hash_file "$FRONTEND/package-lock.json" > "$FRONTEND/node_modules/.vcs-lock.sha"
}

# ------------------------------------------------------------------ system tools (offers Homebrew or winget, never forces it)
ensure_windows_tools() {   # $1 = missing tool names (python node ffmpeg). winget is the Windows counterpart of Homebrew.
  local t
  echo "    Install commands:"
  for t in $1; do echo "      $(install_hint "$t")"; done
  echo "    (Python 3.10, 3.11 or 3.12 is required, next to any newer Python you have; Node 18 or newer.)"
  if command -v winget >/dev/null 2>&1 && ask "Run these winget commands now?"; then
    for t in $1; do
      # shellcheck disable=SC2046
      winget install --accept-source-agreements --accept-package-agreements $(install_hint "$t" | cut -d' ' -f3-) || true
    done
  fi
  echo "    Then close this terminal, open a new Git Bash (so it sees the new programs) and run ./start.sh again."
  return 1
}

ensure_system_tools() {
  local missing="" tries=0
  while [ "$tries" -lt 2 ]; do
    missing=""
    find_python >/dev/null 2>&1 || missing="$missing python@3.12"
    node_ok || missing="$missing node"
    ffmpeg_ok || missing="$missing ffmpeg"
    if [ -z "$missing" ]; then ok "Python $("$(find_python)" -c 'import platform; print(platform.python_version())'), Node $(node -v), FFmpeg $(ffmpeg -version | head -1 | cut -d' ' -f3)"; return 0; fi
    bad "Missing or too old:$missing"
    [ "$IS_WINDOWS" = 1 ] && { ensure_windows_tools "${missing/python@3.12/python}"; return 1; }
    if command -v brew >/dev/null 2>&1 && [ "$tries" -eq 0 ]; then
      if ask "Install with Homebrew (brew install$missing)?"; then
        # shellcheck disable=SC2086
        brew install $missing || true
        tries=$((tries + 1)); hash -r; continue
      fi
    fi
    echo "    Install them, then run ./start.sh again:  brew install$missing"
    echo "    (Python 3.10, 3.11 or 3.12 is required; Node 18 or newer.)"
    return 1
  done
  return 1
}

# ------------------------------------------------------------------ setup (reuses scripts/setup.sh and install-ai-runtime.sh)
ensure_dependencies() {
  local tools_missing=0        # a Lite setup skips the test tools; a later non-Lite --setup adds them
  if [ "$MODE" = setup ] && [ "$ENGINES" != lite ] && [ ! -x "$RUFF" ]; then tools_missing=1; fi
  if [ "$tools_missing" = 0 ] && backend_deps_ok && frontend_deps_ok; then
    ok "Python environment and packages are installed"
  else
    say "Installing project dependencies (first run, or requirements changed)"
    "$ROOT/scripts/setup.sh" || die "Setup failed. Fix the error above, then run ./start.sh again."
    write_stamps
    ok "Dependencies installed"
  fi
  [ -f "$VENV/.vcs-requirements.sha" ] || write_stamps
}

ensure_ai_runtime() {
  if [ "$ENGINES" = lite ]; then ok "Lite mode: Microsoft Edge TTS only. PyTorch and VoxCPM2 are not installed or loaded."; return 0; fi
  if ai_runtime_ok; then ok "AI runtime (PyTorch + voxcpm) is installed"; return 0; fi
  note "The AI runtime (PyTorch + VoxCPM) is not installed, so VoxCPM2 is unavailable. Microsoft Edge TTS works without it."
  # Only an explicit --full or --setup may offer the large install; a normal start never does.
  if [ "$ENGINES" != full ] && [ "$MODE" != setup ]; then echo "    To add VoxCPM2 (several GB):  ./start.sh --full"; return 0; fi
  if ask "Install it now? (a large download, several GB, takes a while)"; then
    "$ROOT/scripts/install-ai-runtime.sh" || { note "AI runtime install failed; continuing without it."; return 0; }
    ok "AI runtime installed"
  else
    echo "    Skipped. The app will still open; run ./start.sh --full to install it later."
  fi
}

ensure_frontend_build() {
  if dist_current; then ok "Web interface is built"; return 0; fi
  say "Building the web interface"
  (cd "$FRONTEND" && npm run build) || die "The web interface failed to build (see above)."
}

# ------------------------------------------------------------------ modes
do_check() {
  local fail=0
  echo "System"
  if [ "$(uname -s)" = "Darwin" ]; then ok "macOS $(sw_vers -productVersion 2>/dev/null) ($(uname -m))"
  elif [ "$IS_WINDOWS" = 1 ]; then ok "Windows ($(uname -s), $(uname -m)), via Git Bash"; else note "$(uname -s) $(uname -m) (macOS is the primary platform)"; fi
  local pb; if pb="$(find_python 2>/dev/null)"; then ok "Python: $("$pb" --version 2>&1)"; else bad "Python 3.10-3.12 not found"; fail=1; fi
  if node_ok; then ok "Node $(node -v), npm $(npm -v)"; else bad "Node 18+ / npm not found"; fail=1; fi
  if ffmpeg_ok; then ok "FFmpeg $(ffmpeg -version | head -1 | cut -d' ' -f3)"; else bad "FFmpeg / FFprobe not found"; fail=1; fi
  echo "Project"
  if venv_py_ok; then ok "Python environment: $("$PY" --version 2>&1)"; else bad "Python environment missing (run ./start.sh --setup)"; fail=1; fi
  if backend_deps_ok; then ok "Backend packages installed"; else bad "Backend packages missing or outdated"; fail=1; fi
  if frontend_deps_ok; then ok "Frontend packages installed"; else bad "Frontend packages missing or outdated"; fail=1; fi
  if dist_current; then ok "Web interface built"; else note "Web interface not built or out of date (built automatically on start)"; fi
  echo "Network ports"
  if port_in_use "$PORT"; then
    if is_our_app "$PORT"; then ok "port $PORT: Voice Cloning Studio is already running at $APP_URL"
    else note "port $PORT is used by $(port_owner "$PORT"); set VCS_PORT=<other> in .env"; fi
  else ok "port $PORT is free"; fi
  ok "Mode: $ENGINES"
  if backend_deps_ok; then echo; "$PY" "$ROOT/scripts/status.py"; fi
  echo
  if [ "$fail" = 0 ]; then say "The app can start. Run ./start.sh"; else say "Not ready: run ./start.sh --setup"; return 1; fi
}

do_setup() {
  say "Checking system tools"; ensure_system_tools || exit 1
  ensure_dependencies
  ensure_ai_runtime
  ensure_frontend_build
  say "Setup finished. Start the app with:  ./start.sh"
}

print_model_status() {   # asks the running server (single source of truth) and offers the download
  local json state
  if [ "$ENGINES" = lite ]; then ok "Speech engine: Microsoft Edge TTS (online; the text you generate is sent to Microsoft)"; return 0; fi
  if ! ai_runtime_ok; then ok "Speech engine: Microsoft Edge TTS (online). VoxCPM2 is not installed."; return 0; fi
  json="$(curl -fsS -m 5 "http://127.0.0.1:$PORT/api/models" 2>/dev/null)" || { note "Could not read model status."; return 0; }
  state="$(printf '%s' "$json" | "$PY" -c '
import json, sys
d = json.load(sys.stdin)
i, v, r = d["installed"], d["verification"], d["runtime"]
if not i["installed"]: print("missing")
elif v: print("verified|" + v["device"])
else: print("untested")' 2>/dev/null)"
  case "$state" in
    verified\|*) ok "Model downloaded and verified by a real test generation on ${state#verified|}" ;;
    untested)    note "Model is downloaded but not yet tested: open Models and press 'Run a test generation'" ;;
    missing)
      bad "Model files not found (VoxCPM2 must be downloaded once; several GB)"
      if ask "Start the download now? (progress is shown on the Models page; it can resume if interrupted)"; then
        if curl -fsS -m 10 -X POST "http://127.0.0.1:$PORT/api/models/download" >/dev/null 2>&1; then
          ok "Download started. Watch it at ${UI_URL:-$APP_URL}/models"
        else note "Could not start the download; use the Download button on the Models page."; fi
      else echo "    Download it later from ${UI_URL:-$APP_URL}/models"; fi ;;
    *) note "Model status unknown." ;;
  esac
}

CHILD=""
stop_child() {
  [ -n "$CHILD" ] || return 0
  kill_tree "$CHILD" TERM
  local i=0
  while kill -0 "$CHILD" 2>/dev/null && [ "$i" -lt 10 ]; do sleep 1; i=$((i + 1)); done
  kill -0 "$CHILD" 2>/dev/null && kill_tree "$CHILD" KILL
  CHILD=""
}
cleanup() {
  trap - EXIT INT TERM HUP
  if [ -n "$CHILD" ]; then
    # Output is best-effort here: the terminal may already be gone, and that must not prevent stopping the server.
    { echo; say "Stopping..."; } 2>/dev/null || true
    stop_child
    echo "  Stopped. Everything this script started has been shut down." 2>/dev/null || true
  fi
}
trap '' PIPE                       # a closed terminal must never kill this script before it cleans up
trap cleanup EXIT
trap 'exit 0' INT TERM HUP

wait_http() {   # wait_http URL SECONDS label  (fails early if the child died)
  local url="$1" max="$2" label="$3" i=0
  while [ "$i" -lt "$max" ]; do
    curl -fsS -m 2 "$url" >/dev/null 2>&1 && { ok "$label is ready (${i}s)"; return 0; }
    kill -0 "$CHILD" 2>/dev/null || return 2
    sleep 1; i=$((i + 1))
  done
  return 1
}

do_run() {
  local dev=0; [ "$MODE" = "dev" ] && dev=1
  say "Checking system tools"; ensure_system_tools || exit 1
  ensure_dependencies
  ensure_ai_runtime
  [ "$dev" = 1 ] || ensure_frontend_build

  say "Checking network ports"
  if port_in_use "$PORT"; then
    if is_our_app "$PORT" && [ "$dev" = 0 ]; then
      ok "Voice Cloning Studio is already running: $APP_URL"
      note "The running server keeps its loaded backend code. After a backend update, stop that server and start it again."
      [ "$ENGINES" = auto ] || note "It keeps the mode it was started with. To switch to --$ENGINES, stop it (Ctrl+C) and run this again."
      open_browser "$APP_URL"; exit 0
    fi
    bad "Port $PORT is already in use by $(port_owner "$PORT")."
    [ "$dev" = 1 ] && is_our_app "$PORT" && echo "    That is Voice Cloning Studio itself; stop it (Ctrl+C in its terminal) before using --dev."
    echo "    Nothing was stopped. Free the port, or choose another one:  VCS_PORT=8001 ./start.sh"
    exit 1
  fi
  if [ "$dev" = 1 ] && port_in_use "$VITE_PORT"; then
    bad "Port $VITE_PORT (Vite dev server) is already in use by $(port_owner "$VITE_PORT")."
    echo "    Nothing was stopped. Free that port and run ./start.sh --dev again."; exit 1
  fi
  ok "port $PORT is free"

  mkdir -p "$LOGDIR" 2>/dev/null || die "Cannot write to $STORAGE. Check VCS_STORAGE in .env (or the folder permissions)."
  local log="$LOGDIR/app.log"; [ -f "$log" ] && mv -f "$log" "$log.prev"
  local url="$APP_URL"
  if [ "$dev" = 1 ]; then
    say "Starting development servers"; "$ROOT/scripts/dev.sh" >"$log" 2>&1 & CHILD=$!
    url="http://localhost:$VITE_PORT"
  else
    say "Starting Voice Cloning Studio"; "$ROOT/scripts/start.sh" >"$log" 2>&1 & CHILD=$!
  fi

  local rc=0
  wait_http "http://127.0.0.1:$PORT/api/health" 90 "Backend" || rc=$?
  if [ "$rc" = 0 ] && [ "$dev" = 1 ]; then wait_http "http://127.0.0.1:$VITE_PORT/" 60 "Frontend" || rc=$?; fi
  if [ "$rc" != 0 ]; then
    bad "The app did not start$([ "$rc" = 2 ] && echo ' (the process exited)'). Last log lines:"
    tail -n 25 "$log" | sed 's/^/    | /'
    echo "    Full log: $log"
    [ "$rc" = 2 ] && CHILD=""      # it already exited; nothing left to stop
    exit 1
  fi

  say "Status"
  ok "Application:  $url"
  [ "$dev" = 1 ] && ok "Backend API:  $APP_URL/api/docs"
  local dirs gen exp
  dirs="$(curl -fsS -m 5 "http://127.0.0.1:$PORT/api/settings" 2>/dev/null | "$PY" -c 'import json,sys; d=json.load(sys.stdin)["resolved_directories"]; print(d["generated"]); print(d["exports"])' 2>/dev/null || true)"
  gen="$(printf '%s\n' "$dirs" | sed -n 1p)"; exp="$(printf '%s\n' "$dirs" | sed -n 2p)"
  ok "Audio is saved in: ${gen:-$STORAGE/generated}"
  ok "Exports go to:     ${exp:-$ROOT/exports}"
  ok "Logs:         $log"
  UI_URL="$url"; print_model_status
  open_browser "$url"
  echo
  say "Running. Press Ctrl+C to stop."

  while kill -0 "$CHILD" 2>/dev/null; do sleep 1; done
  bad "The server stopped unexpectedly. Last log lines:"
  tail -n 25 "$log" | sed 's/^/    | /'
  CHILD=""; exit 1
}

case "$MODE" in
  check) do_check ;;
  setup) do_setup ;;
  run|dev) do_run ;;
esac
