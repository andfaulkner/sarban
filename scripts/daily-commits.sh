#!/usr/bin/env bash
# Show today's commits for a GitHub user across an org.
# Usage: daily-commits.sh [date]   (date defaults to today, format: YYYY-MM-DD)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# GitHub username and org/user come from .env (github_username, GITHUB_ORG)
env_value() {
  local key="$1"
  [[ -f "$ROOT_DIR/.env" ]] || return 0
  grep -E "^${key}=" "$ROOT_DIR/.env" | tail -1 | cut -d= -f2- | tr -d "\"'" || true
}
GITHUB_USER="${GITHUB_USER:-$(env_value github_username)}"
GITHUB_ORG="${GITHUB_ORG:-$(env_value GITHUB_ORG)}"
if [[ -z "$GITHUB_USER" ]]; then
  echo "ERROR: set github_username in $ROOT_DIR/.env" >&2
  exit 1
fi
GITHUB_ORG="${GITHUB_ORG:-$GITHUB_USER}"
DATE="${1:-$(date +%Y-%m-%d)}"

results=$(gh api "search/commits?q=author:${GITHUB_USER}+user:${GITHUB_ORG}+author-date:${DATE}&sort=author-date&order=desc&per_page=100" \
  --jq '.items[] | "\(.repository.name): \(.commit.message | split("\n")[0])"')

echo "${GITHUB_USER} commits on ${DATE}:"

if [ -z "$results" ]; then
  echo "No commits found"
  exit 0
fi

echo "$results"
count=$(echo "$results" | wc -l | xargs)
echo "${count} commits today"
