#!/bin/bash
# Seeds the GitHub token cache for sandboxed git operations.
#
# Called by a Claude Code PreToolUse hook (runOnce) at session start.
# The hook runs outside the sandbox, so `gh auth token` can read ~/.config/gh/.
# The cached token is stored inside the workspace's gitignored tmp/ directory,
# where it's accessible from within the sandbox.
#
# Fails silently and exits 0 if gh is not installed or not authenticated.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
CACHE_FILE="$WORKSPACE/tmp/.gh-token-cache"

TOKEN=$(gh auth token 2>/dev/null)
if [ -n "$TOKEN" ]; then
  mkdir -p "$WORKSPACE/tmp"
  echo "$TOKEN" > "$CACHE_FILE"
  chmod 600 "$CACHE_FILE"
fi

exit 0
