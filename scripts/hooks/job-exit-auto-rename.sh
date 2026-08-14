#!/usr/bin/env bash
#
# Stop hook: refresh the current background job's name from its prompts.
#
# Fires after every completed turn of a background-job session in this
# workspace — which covers leaving the job from ANY interface (native
# `claude agents` left-arrow, cb agents dash, desktop app), since by the
# time you exit, the last turn has already renamed it. The heavy lifting
# runs detached (haiku -p name composition in cb-agents-auto-rename.py),
# so the hook itself returns instantly and never blocks the turn.
#
# No-ops: interactive (non-job) sessions, and CB_AGENTS_AUTO_RENAME=0.
# A prompt-count guard inside the renamer means at most one model call
# per new user prompt — repeat Stops without new prompts are free.

[[ -z "${CLAUDE_JOB_DIR:-}" ]] && exit 0
[[ "${CB_AGENTS_AUTO_RENAME:-1}" == "0" ]] && exit 0

nohup python3 "$CLAUDE_PROJECT_DIR/scripts/cb-agents-auto-rename.py" \
  "$(basename "$CLAUDE_JOB_DIR")" >/dev/null 2>&1 &

exit 0
