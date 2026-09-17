#!/usr/bin/env bash
# Runs graft's Claude Code entry points (hooks and statusline) with the
# federation-mode environment this workspace needs, then execs the real code
# from the installed @nanonets/graft package via graft-entry.cjs.
#
# Lives under scripts/graft/ on purpose. graft's own upkeep only recognises,
# and rewrites, shims at .claude/helpers/graft-*.cjs and settings entries that
# name them. With nothing there, graft treats this workspace as unwired and
# leaves settings.json, .mcp.json and these files alone.
#
# Usage: claude-hook.sh <event>      event: session-start | prompt | stop | tool-savings | post-edit
#        claude-hook.sh statusline   stdin: Claude Code's statusline JSON
set -uo pipefail

WS="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

export CLAUDE_PROJECT_DIR="$WS/repos"
export GRAFT_DIR="$WS/graft/children/_workspace"
export GRAFT_CONTEXT_MAP="$WS/repos=$WS/graft/children"
export GRAFT_NO_GITIGNORE=1
export GRAFT_NO_IGNORE=1
export GRAFT_TEST_SYNC_RUN="$WS/.claude/helpers/graft-sync-run.mjs"

exec node "$WS/scripts/graft/graft-entry.cjs" "$@"
