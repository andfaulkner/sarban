#!/usr/bin/env bash
set -euo pipefail

# push-and-wait.sh — Push commits and wait for PR checks to complete
# Usage: push-and-wait.sh <pr-number> <owner/repo>
# Outputs JSON: { "status": "pass|fail|push_failed", "checks": {...}, "failing": [...] }

PR_NUMBER="${1:?Usage: push-and-wait.sh <pr-number> <owner/repo>}"
REPO="${2:?Usage: push-and-wait.sh <pr-number> <owner/repo>}"

# Push
if ! git push 2>&1; then
  jq -n '{status: "push_failed", error: "git push failed"}'
  exit 1
fi

echo "Waiting for PR #$PR_NUMBER checks to complete..." >&2

# Wait for checks (--watch blocks until all complete or one fails)
if gh pr checks "$PR_NUMBER" --repo "$REPO" --watch --fail-fast 2>/dev/null; then
  checks_json=$(gh pr checks "$PR_NUMBER" --repo "$REPO" --json name,bucket 2>/dev/null || echo "[]")
  total=$(echo "$checks_json" | jq 'length')
  jq -n --argjson total "$total" \
    '{status: "pass", checks: {total: $total, failing: 0}, failing: []}'
else
  checks_json=$(gh pr checks "$PR_NUMBER" --repo "$REPO" --json name,bucket,detailsUrl 2>/dev/null || echo "[]")
  total=$(echo "$checks_json" | jq 'length')
  failing=$(echo "$checks_json" | jq '[.[] | select(.bucket == "fail")]')
  failing_count=$(echo "$failing" | jq 'length')
  jq -n \
    --argjson total "$total" \
    --argjson failing_count "$failing_count" \
    --argjson failing "$failing" \
    '{status: "fail", checks: {total: $total, failing: $failing_count}, failing: $failing}'
fi
