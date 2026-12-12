#!/usr/bin/env bash
# Installs PyTorch and the official voxcpm package into the backend environment (a large download).
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv
say "Installing the VoxCPM runtime (this can take several minutes)"
# PyTorch from PyPI is CPU-only on Windows. With an NVIDIA driver present, install the CUDA build first; voxcpm then
# keeps it. VCS_TORCH_INDEX picks another build (for example .../whl/cu128 for the newest GPUs, or .../whl/cpu).
if [ "$IS_WINDOWS" = 1 ] && { [ -n "${VCS_TORCH_INDEX:-}" ] || command -v nvidia-smi >/dev/null 2>&1; }; then
  TORCH_INDEX="${VCS_TORCH_INDEX:-https://download.pytorch.org/whl/cu126}"
  say "Installing PyTorch from $TORCH_INDEX"
  "$PY" -m pip install torch torchaudio --index-url "$TORCH_INDEX"
fi
"$PY" -m pip install -r "$BACKEND/requirements-ai.txt"
say "Checking the install"
"$PY" - <<'PYEOF'
import importlib.metadata as md, torch
print("torch   :", torch.__version__)
print("voxcpm  :", md.version("voxcpm"))
print("CUDA    :", torch.cuda.is_available())
print("MPS     :", bool(getattr(torch.backends, "mps", None) and torch.backends.mps.is_available()))
print("\nThis only shows the packages import. Whether a device really works is proven by a real test generation:")
print("  open the Models page and press 'Run a test generation', or run ./scripts/verify-real-inference.sh")
PYEOF
