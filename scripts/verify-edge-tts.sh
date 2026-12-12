#!/usr/bin/env bash
# Real Microsoft Edge TTS check: voices, Khmer, English, mixed technical terms, batch, regeneration and Studio export.
# Needs internet access to Microsoft's speech service. Uses a temporary data folder; your projects are not touched.
#
#   ./scripts/verify-edge-tts.sh
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
load_env
require_venv
need ffmpeg "Install it with: $(install_hint ffmpeg)"
"$PY" -c 'import edge_tts' 2>/dev/null || die "Microsoft Edge TTS is not installed here. Run ./start.sh --setup --lite (or --setup --full)."
exec "$PY" "$ROOT/scripts/verify_edge_tts.py"
