#!/usr/bin/env bash
# Remove the morning briefing launchd daemon.
# Preserves ~/briefings/ archives.

set -euo pipefail

PLIST_NAME="com.cloudbeds.morning-briefing"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"

GREEN=$'\033[32m' YELLOW=$'\033[33m' RESET=$'\033[0m'
ok()   { echo -e "  ${GREEN}✓${RESET} $*"; }
warn() { echo -e "  ${YELLOW}⚠${RESET} $*"; }

echo ""

if launchctl list 2>/dev/null | grep -q "$PLIST_NAME"; then
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
  ok "Daemon unloaded"
else
  warn "Daemon was not loaded"
fi

if [[ -f "$PLIST_PATH" ]]; then
  rm "$PLIST_PATH"
  ok "Plist removed from $PLIST_PATH"
else
  warn "No plist found at $PLIST_PATH"
fi

echo ""
echo "  Briefing archives preserved at ~/briefings/"
echo "  To reinstall: ./cb briefing --install"
