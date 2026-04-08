#!/usr/bin/env bash
# Show today's commits for a GitHub user across an org.
# Usage: daily-commits.sh [date]   (date defaults to today, format: YYYY-MM-DD)

set -euo pipefail

GITHUB_USER="andrew-s-faulkner"
GITHUB_ORG="cloudbeds"
DATE="${1:-$(date +%Y-%m-%d)}"

results=$(gh api "search/commits?q=author:${GITHUB_USER}+org:${GITHUB_ORG}+author-date:${DATE}&sort=author-date&order=desc&per_page=100" \
  --jq '.items[] | "\(.repository.name): \(.commit.message | split("\n")[0])"')

echo "${GITHUB_USER} commits on ${DATE}:"

if [ -z "$results" ]; then
  echo "No commits found"
  exit 0
fi

echo "$results"
count=$(echo "$results" | wc -l | xargs)
echo "${count} commits today"
