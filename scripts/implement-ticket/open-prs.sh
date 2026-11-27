#!/usr/bin/env bash
# Push branches and open PRs across multiple repos.
# Usage: open-prs.sh <jira-key> <title> <repo1> [repo2] ...
# Pushes each repo's current branch and opens a PR via gh CLI.
# Outputs PR URLs as tab-separated: repo\tpr_url

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
BASE_BRANCHES="$PROJECT_DIR/.claude/base-branches.txt"

source "$SCRIPT_DIR/../_load-repo-paths.sh" "$PROJECT_DIR"

# Jira site host from .env (JIRA_DOMAIN), used for the PR body link
JIRA_DOMAIN="${JIRA_DOMAIN:-$(grep -E '^JIRA_DOMAIN=' "$PROJECT_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"'" || true)}"
JIRA_DOMAIN="${JIRA_DOMAIN#https://}"; JIRA_DOMAIN="${JIRA_DOMAIN%/}"
JIRA_DOMAIN="${JIRA_DOMAIN:-your-org.atlassian.net}"

if [[ $# -lt 3 ]]; then
    echo "Usage: open-prs.sh <jira-key> <title> <repo1> [repo2] ..." >&2
    exit 1
fi

JIRA_KEY="$1"
PR_TITLE="$2"
shift 2

pr_urls=()

for repo in "$@"; do
    repo_dir="${DIR_PATH[$repo]:-$PROJECT_DIR/repos/$repo}"
    if [[ ! -d "$repo_dir/.git" ]]; then
        echo "SKIP $repo — not found" >&2
        continue
    fi

    cd "$repo_dir"
    branch=$(git branch --show-current)
    base=$(grep -E "^${repo}\t" "$BASE_BRANCHES" | cut -f2 | tr -d '[:space:]')
    base="${base:-main}"

    # Detect GitHub org/repo from remote
    remote_url=$(git remote get-url origin 2>/dev/null || echo "")
    gh_repo=$(echo "$remote_url" | sed -E 's|.*github\.com[:/]||;s|\.git$||')

    if [[ -z "$gh_repo" ]]; then
        echo "SKIP $repo — no GitHub remote" >&2
        continue
    fi

    echo "--- $repo ($gh_repo) ---"

    # Push
    if ! git push -u origin "$branch" 2>&1; then
        echo "  FAIL push failed" >&2
        continue
    fi

    # Check for existing PR
    existing_pr=$(gh pr list --head "$branch" --base "$base" --repo "$gh_repo" --json url --jq '.[0].url' 2>/dev/null || echo "")
    if [[ -n "$existing_pr" ]]; then
        echo "  EXISTS $existing_pr"
        pr_urls+=("$repo\t$existing_pr")
        continue
    fi

    # Build PR body
    body="## Summary

Implements $JIRA_KEY across $repo.

## Links

- Jira: https://$JIRA_DOMAIN/browse/$JIRA_KEY"

    # Add cross-repo PR references
    for prev in "${pr_urls[@]}"; do
        prev_repo=$(echo -e "$prev" | cut -f1)
        prev_url=$(echo -e "$prev" | cut -f2)
        body="$body
- Depends on: $prev_url"
    done

    # Create PR
    pr_url=$(gh pr create \
        --repo "$gh_repo" \
        --base "$base" \
        --head "$branch" \
        --title "[$repo] $JIRA_KEY: $PR_TITLE" \
        --body "$body" 2>&1) || {
        echo "  FAIL PR creation failed: $pr_url" >&2
        continue
    }

    echo "  OK  $pr_url"
    pr_urls+=("$repo\t$pr_url")
done

echo ""
echo "=== PRs Created ==="
for entry in "${pr_urls[@]}"; do
    echo -e "  $entry"
done
