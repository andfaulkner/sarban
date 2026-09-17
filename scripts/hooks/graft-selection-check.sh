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

# Upkeep inside the graft package rewires a repo (settings.json hook blocks,
# the .mcp.json entry, shims at .claude/helpers/graft-*.cjs) whenever it finds
# a shim there or a stamp naming this repo. This workspace keeps its wiring
# under scripts/graft/ so the package sees nothing to rewrite. Warn if something
# re-wired it anyway (a stray init, or a stock MCP server started at the root);
# the fix is to delete what it wrote.
stray=""
for f in "$ROOT/.claude/helpers/graft-hooks.cjs" "$ROOT/.claude/helpers/graft-statusline.cjs"; do
  [[ -e "$f" ]] && stray="$stray ${f#"$ROOT"/}"
done
if grep -qE 'graft-(hooks|statusline)\.cjs' "$ROOT/.claude/settings.json" 2>/dev/null; then
  stray="$stray .claude/settings.json(stock hook blocks)"
fi
if [[ -n "$stray" ]]; then
  echo "graft: stock wiring found -$stray - delete it and graft/.cache/wiring-stamp.json (see docs/reference/graft.md)"
fi

# The same package can also wire the USER level (`init` without --no-global):
# hook blocks in ~/.claude/settings.json pointing at ~/.claude/helpers/graft-hooks.cjs,
# and an mcpServers.graft entry in ~/.claude.json. Both run stock, at this
# project's root, in every session - which is what rebuilds a root-level
# graft/ here and re-triggers the rewrite above. Warn; the fix is in the docs.
if grep -q 'graft-hooks.cjs' "$HOME/.claude/settings.json" 2>/dev/null; then
  echo "graft: user-level hook blocks in ~/.claude/settings.json run stock at this repo's root - remove them (see docs/reference/graft.md)"
fi
if command -v jq >/dev/null 2>&1 && [[ "$(jq -r '.mcpServers.graft.command // empty' "$HOME/.claude.json" 2>/dev/null)" == "graft" ]]; then
  echo "graft: user-level mcpServers.graft in ~/.claude.json starts a stock server at this repo's root - remove it (see docs/reference/graft.md)"
fi
if [[ -f "$ROOT/.mcp.json" ]] && command -v jq >/dev/null 2>&1; then
  if [[ "$(jq -r '.mcpServers.graft.command // empty' "$ROOT/.mcp.json" 2>/dev/null)" == "graft" ]]; then
    echo "graft: .mcp.json graft entry is the stock shape (serves the wrong graph) - run ./cb setup to repair it"
  fi
fi

exit 0
