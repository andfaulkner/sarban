#!/usr/bin/env bash
# Create feature branches across multiple repos.
# Usage: setup-branches.sh <branch-name> <repo1> [repo2] [repo3] ...
# Reads base branches from .claude/base-branches.txt, pulls latest, creates branch.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
BASE_BRANCHES="$PROJECT_DIR/.claude/base-branches.txt"

source "$SCRIPT_DIR/../_load-repo-paths.sh" "$PROJECT_DIR"

if [[ $# -lt 2 ]]; then
    echo "Usage: setup-branches.sh <branch-name> <repo1> [repo2] ..." >&2
    exit 1
fi

BRANCH_NAME="$1"
shift

if [[ ! -f "$BASE_BRANCHES" ]]; then
    echo "Error: $BASE_BRANCHES not found. Run ./sb setup first." >&2
    exit 1
fi

errors=0

for repo in "$@"; do
    repo_dir="${DIR_PATH[$repo]:-$PROJECT_DIR/repos/$repo}"
    if [[ ! -d "$repo_dir/.git" ]]; then
        echo "SKIP  $repo — not found" >&2
        continue
    fi

    # Look up base branch (default to main)
    base=$(grep -E "^${repo}\t" "$BASE_BRANCHES" | cut -f2 | tr -d '[:space:]')
    base="${base:-main}"

    echo "--- $repo (base: $base) ---"

    cd "$repo_dir"

    # Stash uncommitted changes
    stash_needed=false
    if ! git diff --quiet HEAD 2>/dev/null; then
        git stash --include-untracked -q
        stash_needed=true
    fi

    # Update base and create branch
    if git checkout "$base" -q 2>/dev/null && git pull -q 2>/dev/null; then
        if git checkout -b "$BRANCH_NAME" 2>/dev/null; then
            echo "  OK  Created $BRANCH_NAME from $base"
        else
            echo "  WARN Branch $BRANCH_NAME already exists, switching to it" >&2
            git checkout "$BRANCH_NAME" -q 2>/dev/null || true
        fi
    else
        echo "  FAIL Could not checkout/pull $base" >&2
        errors=$((errors + 1))
    fi

    # Restore stash
    if $stash_needed; then
        git stash pop -q 2>/dev/null || true
    fi
done

if [[ $errors -gt 0 ]]; then
    echo "" >&2
    echo "$errors repo(s) had errors." >&2
    exit 1
fi
