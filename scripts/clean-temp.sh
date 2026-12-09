#!/usr/bin/env bash
# Deletes temporary files older than 1 hour from the app's temporary folder ONLY (the same routine as
# Settings > Maintenance > "Clean temporary files"). Never touches voices, history, projects or exports.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_venv; load_env
cd "$BACKEND" && "$PY" - <<'PYEOF'
from app.context import cleanup_temp
from app.core.settings import SettingsStore, project_root, resolve_paths

root = project_root()
settings = SettingsStore(resolve_paths(root).settings_file).load()
temp = resolve_paths(root, settings).temp
removed = cleanup_temp(temp, 1) if temp.is_dir() else 0
print(f"Removed {removed} temporary file(s) from {temp}")
PYEOF
