#!/usr/bin/env bash
# Build the Booking Engine Dev Tools extension and copy the result into the
# folder Chrome loads it from (Load unpacked -> repos/booking-engine-dev-tools).
#
# Chrome derives an unpacked extension's ID from the folder path, so the load
# folder must stay where it is; this script keeps it in sync with the source
# repo's build/ output instead of moving it.
#
# Usage: ./scripts/be-extension-deploy-local.sh [--no-build]

set -euo pipefail

WORKSPACE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE_REPO="$WORKSPACE_ROOT/repos/bookingengine-extension"
LOAD_DIR="$WORKSPACE_ROOT/repos/booking-engine-dev-tools"

if [ ! -f "$SOURCE_REPO/package.json" ]; then
  echo "Source repo not found: $SOURCE_REPO" >&2
  exit 1
fi

if [ ! -d "$LOAD_DIR" ]; then
  echo "Chrome load folder not found: $LOAD_DIR" >&2
  echo "Load the extension once via chrome://extensions -> Load unpacked, pointing at that path." >&2
  exit 1
fi

if [ "${1:-}" != "--no-build" ]; then
  (cd "$SOURCE_REPO" && npm run build)
fi

rsync -a --delete --exclude .DS_Store "$SOURCE_REPO/build/" "$LOAD_DIR/"

version="$(grep -E '"version"' "$LOAD_DIR/manifest.json" | head -1 | sed -E 's/.*"version": *"([^"]+)".*/\1/')"
echo "Deployed Booking Engine Dev Tools $version to $LOAD_DIR"
echo "Now open chrome://extensions and click Reload on the Booking Engine Dev Tools card."
