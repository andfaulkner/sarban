#!/bin/bash
# Git credential helper for GitHub HTTPS auth in sandboxed environments.
#
# Problem: Claude Code's sandbox blocks SSH (port 22) and access to ~/.config/gh/,
# so both git@github.com SSH URLs and `gh auth token` fail inside the sandbox.
#
# Solution: This script tries `gh auth token` directly (works outside sandbox),
# then falls back to a cached token in the workspace's tmp/ directory (readable
# inside the sandbox since the project root is in the sandbox allowlist).
#
# The cache is seeded by scripts/seed-gh-token-cache.sh via a Claude Code hook.
#
# Setup: Configured automatically by `./sb setup` which adds to each repo's
# .git/config:
#   [url "https://github.com/"]
#       insteadOf = git@github.com:
#   [credential]
#       helper =
#       helper = !/absolute/path/to/scripts/git-credential-gh-token.sh

# Only respond to "get" requests (not "store" or "erase")
case "${1:-}" in
  get) ;;
  *) exit 0 ;;
esac

# Only respond for github.com — read the request from stdin to check.
# Git sends key=value lines; we need host=github.com to match.
requested_host=""
while IFS='=' read -r key value; do
  [ -z "$key" ] && break
  [ "$key" = "host" ] && requested_host="$value"
done

if [ "$requested_host" != "github.com" ]; then
  exit 0
fi

# Derive workspace root from this script's location
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
CACHE_FILE="$WORKSPACE/tmp/.gh-token-cache"

# Try direct gh auth first (works outside sandbox)
TOKEN=$(gh auth token 2>/dev/null)

# Fall back to cached token (works inside sandbox)
if [ -z "$TOKEN" ] && [ -f "$CACHE_FILE" ]; then
  TOKEN=$(cat "$CACHE_FILE")
fi

if [ -n "$TOKEN" ]; then
  echo "protocol=https"
  echo "host=github.com"
  echo "username=git"
  echo "password=$TOKEN"
fi
