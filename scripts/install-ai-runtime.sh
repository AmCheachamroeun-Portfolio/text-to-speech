#!/usr/bin/env bash
# Installs PyTorch and the official voxcpm package into the backend environment (a large download).
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv
say "Installing the VoxCPM runtime (this can take several minutes)"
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
