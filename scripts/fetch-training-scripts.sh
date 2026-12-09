#!/usr/bin/env bash
# Optional: fetches the OFFICIAL OpenBMB training script (pinned tag) into vendor/VoxCPM. Needed only for fine-tuning.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
TAG="2.0.3"
DEST="$ROOT/vendor/VoxCPM"
need git "Install git."
if [ -d "$DEST/.git" ]; then
  say "Already present at $DEST"; git -C "$DEST" describe --tags --always; exit 0
fi
mkdir -p "$ROOT/vendor"
say "Cloning OpenBMB/VoxCPM at tag $TAG"
git clone --depth 1 --branch "$TAG" https://github.com/OpenBMB/VoxCPM.git "$DEST" \
  || die "Clone failed. Check that tag $TAG exists at https://github.com/OpenBMB/VoxCPM/tags and that GitHub is reachable."
ls "$DEST/scripts" 2>/dev/null | head -20
echo "Done. Training also needs a CUDA GPU; the app tells you on the Fine-tuning page whether this computer qualifies."
