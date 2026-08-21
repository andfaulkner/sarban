#!/usr/bin/env bash
# Click handler for the terminal-notifier notification sent by
# notification-redirect.sh: opens a new iTerm2 tab (or window if none) and
# attaches to the background agent job.
#
# Usage: notification-open-job.sh <job-id> [project-dir]

set -uo pipefail

job_id="${1:-}"
project_dir="${2:-$HOME/projects/cloudbeds}"

[[ -z "$job_id" ]] && exit 1

/usr/bin/osascript <<EOF
tell application id "com.googlecode.iterm2"
  activate
  if (count of windows) = 0 then
    set target to (create window with default profile)
  else
    tell current window
      set target to (create tab with default profile)
    end tell
  end if
  tell current session of target
    write text "cd '$project_dir' && claude attach '$job_id'"
  end tell
end tell
EOF
