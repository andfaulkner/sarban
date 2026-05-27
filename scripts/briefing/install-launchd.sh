#!/usr/bin/env bash
# Install the morning briefing launchd daemon.
# Creates a plist at ~/Library/LaunchAgents/ and loads it.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/../.." && pwd)"
PLIST_NAME="com.cloudbeds.morning-briefing"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"
GENERATOR="$SCRIPT_DIR/generate-briefing.sh"
BRIEFING_DIR="$HOME/briefings"

BOLD=$'\033[1m' GREEN=$'\033[32m' YELLOW=$'\033[33m' RESET=$'\033[0m'
ok()   { echo -e "  ${GREEN}✓${RESET} $*"; }
warn() { echo -e "  ${YELLOW}⚠${RESET} $*"; }

# Detect node path (for launchd PATH env)
NODE_DIR=""
if command -v node &>/dev/null; then
  NODE_DIR="$(dirname "$(which node)")"
fi

echo ""
echo -e "${BOLD}Installing Morning Briefing Daemon${RESET}"
echo ""

# Unload existing if present
if launchctl list 2>/dev/null | grep -q "$PLIST_NAME"; then
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
fi

mkdir -p "$BRIEFING_DIR"
mkdir -p "$(dirname "$PLIST_PATH")"

# Build PATH for launchd
LAUNCHD_PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
[[ -n "$NODE_DIR" ]] && LAUNCHD_PATH="${NODE_DIR}:${LAUNCHD_PATH}"

cat > "$PLIST_PATH" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_NAME}</string>

    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>${GENERATOR}</string>
    </array>

    <key>WorkingDirectory</key>
    <string>${WORKSPACE}</string>

    <key>StartCalendarInterval</key>
    <array>
        <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>15</integer></dict>
        <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>15</integer></dict>
        <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>15</integer></dict>
        <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>15</integer></dict>
        <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>15</integer></dict>
    </array>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>${LAUNCHD_PATH}</string>
        <key>HOME</key>
        <string>${HOME}</string>
    </dict>

    <key>StandardOutPath</key>
    <string>${BRIEFING_DIR}/.launchd-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>${BRIEFING_DIR}/.launchd-stderr.log</string>

    <key>Nice</key>
    <integer>10</integer>
</dict>
</plist>
PLIST

ok "Plist written to $PLIST_PATH"

launchctl load "$PLIST_PATH"

if launchctl list 2>/dev/null | grep -q "$PLIST_NAME"; then
  ok "Daemon loaded successfully"
else
  warn "Daemon may not have loaded — check: launchctl list | grep $PLIST_NAME"
fi

echo ""
echo "  Schedule: 8:15 AM EST, Monday–Friday"
echo "  Output:   ~/briefings/YYYY-MM-DD.md"
echo "  Logs:     ~/briefings/.launchd-stdout.log"
echo ""
echo "  To test now:  ./cb briefing"
echo "  To uninstall: ./cb briefing --uninstall"
