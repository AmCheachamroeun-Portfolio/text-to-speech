#!/usr/bin/env bash
# Runs every automated check: lint, types, unit/API tests, frontend tests and the production build.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv
say "Backend: ruff";   (cd "$BACKEND" && "$VENV/bin/ruff" check app tests)
say "Backend: pytest"; (cd "$BACKEND" && "$PY" -m pytest)
say "Frontend: tsc";   (cd "$FRONTEND" && npx tsc --noEmit)
say "Frontend: eslint";(cd "$FRONTEND" && npm run lint)
say "Frontend: vitest";(cd "$FRONTEND" && npm test)
say "Frontend: build"; (cd "$FRONTEND" && npm run build)
echo
echo "All automated checks passed."
echo "These tests use a labelled FAKE engine. They do NOT prove speech quality or GPU/MPS acceleration."
echo "Run ./scripts/verify-real-inference.sh for that."
