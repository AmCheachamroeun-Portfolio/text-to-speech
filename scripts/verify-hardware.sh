#!/usr/bin/env bash
# Prints what the app detects about this computer (no model needed).
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv
cd "$BACKEND" && "$PY" - <<'PYEOF'
import json
from pathlib import Path
from app.services import hardware
print(json.dumps(hardware.detect(Path("."), "auto"), indent=2, default=str))
PYEOF
