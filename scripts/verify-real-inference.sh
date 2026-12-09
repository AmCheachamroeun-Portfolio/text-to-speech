#!/usr/bin/env bash
# Proves the REAL model runs on this computer: downloads nothing by itself, loads VoxCPM2, generates a short test
# sentence, measures speed and records which device was used. Requires the model to be downloaded first
# (Models page) and the AI runtime installed. Exit code 0 only if real audio was produced.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv; load_env
exec "$PY" "$ROOT/scripts/verify_real_inference.py" "$@"
