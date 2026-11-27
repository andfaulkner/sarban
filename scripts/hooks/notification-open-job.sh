#!/usr/bin/env bash
# Open a background-agent job in a NEW TAB of the user's current iTerm2
# window and run `sb agents --open <job-id>` there: the workspace dashboard
# attaches to the job straight away, and leaving the job with ← lands on
# the `./sb agents` table (not Claude's built-in `claude agents` view).
#
# Two callers:
#   1. The terminal-notifier click action installed by notification-redirect.sh
#      (runs outside iTerm2: the frontmost iTerm2 window is the target).
#   2. The ~/.local/bin/claude wrapper, when a native Claude Code notification
#      click has already opened a throwaway iTerm2 WINDOW and run
#      `claude --resume <uuid>` in it. Claude Code's deep-link handler always
#      does `create window with default profile` when iTerm2 is running, so
#      that window exists before we run. In that case (ITERM_SESSION_ID set)
#      we find our own window by session id, open the tab in the frontmost
#      OTHER window, bring it forward, and close the throwaway window.
#
# Two iTerm2 AppleScript gotchas, both learned the hard way, both load-bearing:
#   * Use `tell application "iTerm"` with the LITERAL app name. `tell
#     application id "com.googlecode.iterm2"` (or a name in a variable)
#     resolves at runtime without loading iTerm's terminology, so `tabs of
#     <w>` then fails with -1700 "can't make tabs ... into type specifier".
#   * Materialise the window-id list: `set wids to id of windows` then
#     iterate `wids`, referencing each window as `window id (wid as integer)`.
#     Iterating `windows` (or `id of windows`) inline yields references that
#     will not coerce (-1700 again).
#
# Usage: notification-open-job.sh <job-id> [project-dir] [pr-url]
#   pr-url (https://github.com/...) is also opened in the browser.
#
# Environment:
#   SB_BIN            the workspace `sb` CLI (default: ../../sb next to this
#                     script)
#   SB_OPEN_JOB_CMD   full shell command to run in the tab instead of the
#                     default `cd <dir> && <sb> agents --open <id>` (tests)
#   SB_OSASCRIPT      osascript executable (tests substitute a fake)
#   SB_CLOSE_DELAY    seconds before closing our throwaway window (default 0.6)
#
# Exit codes:
#   0  tab opened in an existing window (id printed on stdout), or a new
#      window created ("new-window" printed)
#   3  no other window exists and we are inside the only one: the caller
#      should run the command in place
#   1  usage / AppleScript failure

set -uo pipefail

job_id="${1:-}"
project_dir="${2:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
pr_url="${3:-}"
[[ -z "$job_id" ]] && { echo "usage: $0 <job-id> [project-dir] [pr-url]" >&2; exit 1; }
if [[ "$pr_url" =~ ^https://github\.com/ ]]; then
  open "$pr_url" >/dev/null 2>&1 || true
fi

OSA="${SB_OSASCRIPT:-/usr/bin/osascript}"
sb_bin="${SB_BIN:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/sb}"
cmd="${SB_OPEN_JOB_CMD:-cd '$project_dir' && '$sb_bin' agents --open '$job_id'}"

# ── Our own window (only when running inside iTerm2) ─────────────────────
own_window=""
if [[ -n "${ITERM_SESSION_ID:-}" ]]; then
  session_uuid="${ITERM_SESSION_ID#*:}"
  own_window="$("$OSA" - "$session_uuid" <<'SCPT' 2>/dev/null
-- sb:find-own-window   argv: <session-uuid>
on run argv
  set wanted to item 1 of argv
  tell application "iTerm"
    set wids to id of windows
    repeat with wid in wids
      set w to window id (wid as integer)
      repeat with t in tabs of w
        repeat with s in sessions of t
          if (id of s as text) is wanted then return (wid as text)
        end repeat
      end repeat
    end repeat
  end tell
  return ""
end run
SCPT
)"
fi

# ── Target: frontmost window that is not ours and has tabs ───────────────
target="$("$OSA" - "$own_window" <<'SCPT' 2>/dev/null
-- sb:pick-target-window   argv: <excluded-window-id>
on run argv
  set excluded to item 1 of argv
  tell application "iTerm"
    set wids to id of windows
    repeat with wid in wids
      set w to window id (wid as integer)
      if (wid as text) is not excluded and (count of tabs of w) > 0 then
        return (wid as text)
      end if
    end repeat
  end tell
  return ""
end run
SCPT
)"

if [[ -z "$target" ]]; then
  if [[ -n "$own_window" ]]; then
    # We are inside the only iTerm2 window: let the caller run in place.
    exit 3
  fi
  # No iTerm2 windows at all: create one and run there.
  "$OSA" - "$cmd" <<'SCPT' >/dev/null 2>&1
-- sb:create-window   argv: <command>
on run argv
  set theCmd to item 1 of argv
  tell application "iTerm"
    activate
    set w to (create window with default profile)
    tell current session of w to write text theCmd
  end tell
end run
SCPT
  echo "new-window"
  exit $?
fi

# ── Open the tab in the target window and bring it forward ───────────────
"$OSA" - "$target" "$cmd" <<'SCPT' >/dev/null 2>&1 || exit 1
-- sb:open-tab   argv: <target-window-id> <command>
on run argv
  set targetId to item 1 of argv
  set theCmd to item 2 of argv
  tell application "iTerm"
    set w to window id (targetId as integer)
    tell w
      set newTab to (create tab with default profile)
      tell current session of newTab to write text theCmd
      select
    end tell
    activate
  end tell
end run
SCPT

# ── Close the throwaway window Claude Code opened for the click ──────────
# Detached and delayed so the caller (running in that window) can exit
# first. If the profile already closed the window on session end, the id
# is gone and the try/close is a no-op.
if [[ -n "$own_window" ]]; then
  (
    sleep "${SB_CLOSE_DELAY:-0.6}"
    "$OSA" - "$own_window" <<'SCPT' >/dev/null 2>&1
-- sb:close-window   argv: <window-id>
-- End the sessions first, then close the window. Closing the window alone
-- leaves it visible when its shell has already exited (profiles that keep a
-- window on session end); ending the sessions first hides it in both cases.
on run argv
  set wantedId to item 1 of argv
  tell application "iTerm"
    try
      set w to window id (wantedId as integer)
      repeat with t in tabs of w
        repeat with s in sessions of t
          try
            close s
          end try
        end repeat
      end repeat
    end try
    try
      close (window id (wantedId as integer))
    end try
  end tell
end run
SCPT
  ) >/dev/null 2>&1 &
  disown 2>/dev/null || true
fi

echo "$target"
exit 0
