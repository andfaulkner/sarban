#!/usr/bin/env bash
# Find repos likely affected by a Jira ticket based on keyword matching.
# Usage: find-repos.sh <keywords...>
# Searches repo-oneliners.txt for keyword matches and outputs matching repo names.
# This is a first-pass heuristic — Claude refines the list using judgment.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
ONELINERS="$PROJECT_DIR/.claude/repo-oneliners.txt"
SELECTED="$PROJECT_DIR/.claude/selected-repos.txt"

if [[ $# -eq 0 ]]; then
    echo "Usage: find-repos.sh <keywords...>" >&2
    echo "Searches repo descriptions for keyword matches." >&2
    exit 1
fi

if [[ ! -f "$ONELINERS" ]]; then
    echo "Error: $ONELINERS not found. Run ./cb setup first." >&2
    exit 1
fi

# Build a case-insensitive grep pattern from all keywords
pattern=$(printf "%s\|" "$@" | sed 's/\\|$//')

# Search oneliners for matches, only within selected repos
while IFS=$'\t' read -r repo description; do
    if [[ -f "$SELECTED" ]] && ! grep -qx "$repo" "$SELECTED" 2>/dev/null; then
        continue
    fi
    if echo "$repo $description" | grep -qi "$pattern"; then
        echo "$repo"
    fi
done < "$ONELINERS"
