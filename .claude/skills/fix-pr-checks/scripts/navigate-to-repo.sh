#!/usr/bin/env bash
set -euo pipefail

# navigate-to-repo.sh — Find or clone a repo locally, print its path
# Usage: navigate-to-repo.sh <owner/repo>
# Exit 0 + prints absolute path on success, exit 1 on failure.

REPO="${1:?Usage: navigate-to-repo.sh <owner/repo>}"
REPO_NAME="${REPO##*/}"

# Already in the right repo?
current_remote=$(git remote get-url origin 2>/dev/null || echo "")
if echo "$current_remote" | grep -q "$REPO_NAME"; then
  pwd
  exit 0
fi

# Sarban workspace layout: repos/<name>/
if [[ -d "repos/$REPO_NAME/.git" ]]; then
  cd "repos/$REPO_NAME" && pwd
  exit 0
fi

# Sarban workspace with a different local name (check remotes)
if [[ -d "repos" ]]; then
  for dir in repos/*/; do
    [[ -d "$dir/.git" ]] || continue
    remote=$(git -C "$dir" remote get-url origin 2>/dev/null || echo "")
    if echo "$remote" | grep -q "$REPO_NAME"; then
      cd "$dir" && pwd
      exit 0
    fi
  done
fi

# Direct subdirectory
if [[ -d "$REPO_NAME/.git" ]]; then
  cd "$REPO_NAME" && pwd
  exit 0
fi

# Clone as last resort
echo "Repo $REPO_NAME not found locally — cloning..." >&2
gh repo clone "$REPO" >&2 && cd "$REPO_NAME" && pwd
