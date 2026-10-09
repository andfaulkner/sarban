#!/usr/bin/env bash
# Notification hook: for bg-agent sessions, send a replacement notification via
# terminal-notifier whose click action opens the job via `cb agents --open` in iTerm2.
#
# This is a belt-and-suspenders complement to ~/scripts/claude-resume-fix.sh
# (the shell wrapper that intercepts `claude --resume` for bg agents).
# The shell wrapper is the primary fix; this hook provides a better notification
# subtitle (job name) and click-to-attach for terminal-notifier users.
#
# Non-bg sessions: exit 0 → default notification fires unchanged.
# Bg sessions:     send replacement via terminal-notifier, exit 0 (can't suppress default).
#
# The click action (notification-open-job.sh) opens the job in a new TAB of
# the frontmost iTerm2 window. The native notification's click goes through
# the ~/.local/bin/claude wrapper, which calls the same script.

set -uo pipefail

JOB_DIR="${CLAUDE_JOB_DIR:-}"

[[ -z "$JOB_DIR" ]] && exit 0
command -v terminal-notifier >/dev/null 2>&1 || exit 0

stdin_json="$(cat)"
# Notification events carry `message` at the top level; the PreToolUse
# (PushNotification) event nests it under tool_input.
message="$(printf '%s' "$stdin_json" | python3 -c "
import json, sys
d = json.load(sys.stdin)
print(d.get('message') or (d.get('tool_input') or {}).get('message') or '')" 2>/dev/null || true)"

[[ -z "$message" ]] && exit 0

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

HELPER="${CB_AGENTS_HELPER:-$SCRIPT_DIR/../cb-agents-helper.py}"
pr_url="$(python3 "$HELPER" pr-for "$job_id" 2>/dev/null | head -n1 || true)"
pr_label=""
if [[ "$pr_url" =~ ^https://github\.com/[^/]+/([^/]+)/pull/([0-9]+)$ ]]; then
  pr_label="${BASH_REMATCH[1]}#${BASH_REMATCH[2]}"
else
  pr_url=""
fi

execute="'$OPENER' '$job_id' '$PROJECT_DIR'"
[[ -n "$pr_url" ]] && execute+=" '$pr_url'"

args=(
  -title "Claude Code"
  -message "$message"
  -execute "$execute"
  -group "claude-bg-${job_id}"
)

if [[ -n "$pr_label" && -n "$job_name" ]]; then
  args+=(-subtitle "$pr_label · $job_name")
elif [[ -n "$pr_label" ]]; then
  args+=(-subtitle "$pr_label")
elif [[ -n "$job_name" ]]; then
  args+=(-subtitle "$job_name")
fi

terminal-notifier "${args[@]}" &>/dev/null &
disown

exit 0
