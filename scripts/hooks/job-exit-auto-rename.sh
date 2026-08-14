#!/usr/bin/env bash
#
# Stop hook: regenerate the thread's title from ALL its user prompts once
# the user leaves it — /rename quality, but from the whole thread.
#
# Claude Code has no "returned to the agents dashboard" event, so this
# approximates exit by debounce: every completed turn schedules a detached
# renamer that sleeps CB_AUTO_RENAME_IDLE_S (default 60s) and stands down
# if a newer prompt arrived meanwhile. The rename therefore lands shortly
# AFTER the last interaction — when the user has left the thread — and
# never mid-conversation. Manual renames during the wait are respected.
#
# No-ops: interactive (non-job) sessions, and CB_AGENTS_AUTO_RENAME=0.
# A prompt-count guard inside the renamer means at most one model call
# per new user prompt — repeat Stops without new prompts are free.

[[ -z "${CLAUDE_JOB_DIR:-}" ]] && exit 0
[[ "${CB_AGENTS_AUTO_RENAME:-1}" == "0" ]] && exit 0

nohup python3 "$CLAUDE_PROJECT_DIR/scripts/cb-agents-auto-rename.py" \
  "$(basename "$CLAUDE_JOB_DIR")" \
  --idle-wait "${CB_AUTO_RENAME_IDLE_S:-60}" >/dev/null 2>&1 &

exit 0
