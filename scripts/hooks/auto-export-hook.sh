#!/usr/bin/env bash
# Stop hook: auto-export the current session to docs/claude-sessions/
# Reads session_id from stdin JSON, runs the export.
# If the session has no AI-generated title, outputs a nudge so Claude suggests /title.

set -uo pipefail

STDIN_JSON=$(cat)
SESSION_ID=$(echo "$STDIN_JSON" | jq -r '.session_id // .sessionId // empty' 2>/dev/null)

if [[ -z "${SESSION_ID:-}" ]]; then
  exit 0
fi

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

node "$SCRIPT_DIR/auto-export-session.js" "$SESSION_ID" "$PROJECT_DIR" >/dev/null 2>&1
EXIT_CODE=$?

if [[ $EXIT_CODE -eq 2 ]]; then
  echo "This session has no title yet — run /title to generate one for the auto-export filename."
fi

exit 0
