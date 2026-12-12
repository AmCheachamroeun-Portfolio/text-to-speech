#!/usr/bin/env bash
# Runs Tech Video Studio's OWN importer on a narration package exported by this app. It does a real import, but into a
# temporary folder that is removed afterwards.
#
#   ./scripts/verify-tvs-import.sh <path-to-tech-video-studio> [package-folder-or-zip]
#
# Without a package it uses the newest export in ./exports. Requires `npm install` to have been run in Tech Video
# Studio. This script never modifies Tech Video Studio.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
TVS="${1:-}"; PKG="${2:-}"
[ -n "$TVS" ] || die "Usage: ./scripts/verify-tvs-import.sh <path-to-tech-video-studio> [package-folder-or-zip]"
[ -f "$TVS/package.json" ] || die "$TVS does not look like Tech Video Studio (no package.json)."
[ -d "$TVS/node_modules" ] || die "Run 'npm install' inside $TVS first."
need npm "Install Node.js ($(install_hint node))."
if [ -z "$PKG" ]; then
  PKG="$(ls -1dt "$ROOT"/exports/* 2>/dev/null | head -n 1 || true)"
  [ -n "$PKG" ] || die "No export found in $ROOT/exports. Export a narration from Batch Studio first."
fi
[ -e "$PKG" ] || die "$PKG does not exist."
PKG="$(cd "$(dirname "$PKG")" && pwd)/$(basename "$PKG")"   # the importer runs from inside Tech Video Studio
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
say "Importing into a temporary folder: $PKG"
cd "$TVS" && npm run --silent narration:import -- "$PKG" --out "$OUT"
say "Import succeeded. (Studio's message names public/videos, but this check wrote only to a temporary folder.)"
