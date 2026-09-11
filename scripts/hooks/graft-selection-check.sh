#!/usr/bin/env bash
# SessionStart hook: nudge when the graft index was built for a different repo
# selection, or hasn't been built at all. Runs `graft-index.sh status`, which
# only stats a fingerprint file and does a string compare against the current
# selection — no npx/graft invocation, so this stays well under budget.
# Always exits 0 — never blocks session start.

set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"

"$ROOT/scripts/graft-index.sh" status >/dev/null 2>&1
code=$?

ctx=""
case "$code" in
  1) ctx="graft: index built for a different repo selection - run ./cb graft build" ;;
  2) ctx="graft: no index yet - run ./cb graft build" ;;
esac

if [[ -n "$ctx" ]]; then
  jq -n --arg ctx "$ctx" \
      '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: $ctx}}'
fi

exit 0
