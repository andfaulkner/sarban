#!/usr/bin/env bash
# Hook: redirect bg-agent notifications to terminal-notifier with a click
# action that runs `claude attach <job>` in a new iTerm2 tab.
#
# Registered on:
#   - PreToolUse (matcher "PushNotification") → exit 1 blocks the default
#   - Notification (fallback)                 → exit 1 is post-hoc, advisory only
#
# Non-bg sessions: exit 0 → default behaviour unchanged.
# Bg sessions:     fire via terminal-notifier, exit 1 → block default.

set -uo pipefail

LOG="/tmp/notification-redirect-debug.log"

JOB_DIR="${CLAUDE_JOB_DIR:-}"

if [[ -z "$JOB_DIR" ]]; then
  exit 0
fi

command -v terminal-notifier >/dev/null 2>&1 || exit 0

# Read stdin JSON — shape differs by hook event:
#   PreToolUse:  {tool_input: {message, status}, hook_event_name: "PreToolUse", ...}
#   Notification: {message, notification_type, hook_event_name: "Notification", ...}
stdin_json="$(cat)"

hook_event="$(printf '%s' "$stdin_json" | python3 -c "
import json, sys
d = json.load(sys.stdin)
print(d.get('hook_event_name', ''))" 2>/dev/null || true)"

message="$(printf '%s' "$stdin_json" | python3 -c "
import json, sys
d = json.load(sys.stdin)
if d.get('hook_event_name') == 'PreToolUse':
    ti = d.get('tool_input', {})
    print(ti.get('message', ''))
else:
    print(d.get('message', ''))" 2>/dev/null || true)"

[[ -z "$message" ]] && exit 0

# If the Notification hook fires AFTER a successful PreToolUse block,
# skip the duplicate terminal-notifier call.
if [[ "$hook_event" == "Notification" ]]; then
  marker="/tmp/.claude-notif-sent-$(basename "$JOB_DIR")"
  if [[ -f "$marker" ]]; then
    rm -f "$marker"
    exit 1
  fi
fi

job_id="$(basename "$JOB_DIR")"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENER="$SCRIPT_DIR/notification-open-job.sh"

job_name=""
if [[ -f "$JOB_DIR/state.json" ]]; then
  job_name="$(python3 -c "
import json, sys
with open(sys.argv[1]) as f:
    print(json.load(f).get('name', ''))
" "$JOB_DIR/state.json" 2>/dev/null || true)"
fi

args=(
  -title "Claude Code"
  -message "$message"
  -execute "'$OPENER' '$job_id' '$PROJECT_DIR'"
  -group "claude-bg-${job_id}"
)

[[ -n "$job_name" ]] && args+=(-subtitle "$job_name")

echo "$(date): [$hook_event] sending: ${args[*]}" >> "$LOG"

terminal-notifier "${args[@]}" >> "$LOG" 2>&1 &
disown

# Leave a marker so the Notification hook (which fires after) skips the dupe.
if [[ "$hook_event" == "PreToolUse" ]]; then
  touch "/tmp/.claude-notif-sent-$(basename "$JOB_DIR")" 2>/dev/null || true
fi

exit 1
