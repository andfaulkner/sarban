#!/usr/bin/env bash
# SessionStart hook: self-heal the graft index and cross-repo bridge nodes
# instead of nudging a human to run a command. Drift or a missing index starts
# a detached background `graft build`; an in-sync index with stale bridge
# nodes starts a detached `graft nodes` refresh instead. Prints only whatever
# the background launcher itself prints (at most one line, and only when it
# actually started something) — no JSON envelope, since this is a status line
# for whoever is watching the session, not context for Claude.
# Always exits 0 — never blocks session start. Both status and nodes-stale are
# stat-and-compare checks (no npx/graft invocation), so this stays well under
# the 2s hook budget regardless of which branch fires.

set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
GRAFT_INDEX="$ROOT/scripts/graft-index.sh"

"$GRAFT_INDEX" status >/dev/null 2>&1
status_code=$?

if [[ "$status_code" -eq 1 || "$status_code" -eq 2 ]]; then
  "$GRAFT_INDEX" build --background
  exit 0
fi

"$GRAFT_INDEX" nodes-stale >/dev/null 2>&1
if [[ $? -eq 1 ]]; then
  "$GRAFT_INDEX" nodes --background
fi

# graft's own upkeep rewrites the shims (and .mcp.json's graft entry) back to
# their stock shape whenever a stock `graft` process runs at the workspace root.
# Stock shims point graft at the root, so session/savings state lands in the
# wrong place and `graft stats` reports nothing. Warn only: the shims are
# committed (restore from git) and `./cb setup` repairs .mcp.json.
if grep -q 'const BAKED' "$ROOT/.claude/helpers/graft-hooks.cjs" "$ROOT/.claude/helpers/graft-statusline.cjs" 2>/dev/null; then
  echo "graft: shims were rewritten to their stock shape - run: git checkout -- .claude/helpers/graft-hooks.cjs .claude/helpers/graft-statusline.cjs"
fi
if [[ -f "$ROOT/.mcp.json" ]] && command -v jq >/dev/null 2>&1; then
  if [[ "$(jq -r '.mcpServers.graft.command // empty' "$ROOT/.mcp.json" 2>/dev/null)" == "graft" ]]; then
    echo "graft: .mcp.json graft entry is the stock shape (serves the wrong graph) - run ./cb setup to repair it"
  fi
fi

exit 0
