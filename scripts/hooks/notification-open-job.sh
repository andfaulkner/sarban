#!/usr/bin/env bash
# Called by terminal-notifier -execute when a bg-agent notification is clicked.
# Opens a new iTerm2 tab and runs `claude attach <job_id>`.
#
# Usage: notification-open-job.sh <job_id> <project_dir>

set -uo pipefail

JOB_ID="${1:-}"
PROJECT_DIR="${2:-$(pwd)}"

[[ -z "$JOB_ID" ]] && exit 1

osascript <<EOF
tell application "iTerm2"
  activate
  if (count of windows) = 0 then
    create window with default profile
  else
    tell current window
      create tab with default profile
    end tell
  end if
  tell current session of current window
    write text "cd '${PROJECT_DIR}' && claude attach '${JOB_ID}'"
  end tell
end tell
EOF
