#!/usr/bin/env bash
# Runs every automated check: lint, types, unit/API tests, frontend tests and the production build.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv
[ -x "$VENV/bin/ruff" ] || die "The test tools are not installed (a Lite setup skips them). Run ./start.sh --setup first."
unset VCS_MODE                      # tests choose their own mode
say "Backend: ruff";   (cd "$BACKEND" && "$VENV/bin/ruff" check app tests)
say "Backend: pytest"; (cd "$BACKEND" && "$PY" -m pytest)
say "Frontend: tsc";   (cd "$FRONTEND" && npx tsc --noEmit)
say "Frontend: eslint";(cd "$FRONTEND" && npm run lint)
say "Frontend: vitest";(cd "$FRONTEND" && npm test)
say "Frontend: build"; (cd "$FRONTEND" && npm run build)
echo
echo "All automated checks passed."
echo "These tests use labelled FAKE engines. They do NOT prove speech quality, GPU/MPS acceleration or that"
echo "Microsoft's service answers. Run ./scripts/verify-real-inference.sh (VoxCPM2) and ./scripts/verify-edge-tts.sh (Edge)."
