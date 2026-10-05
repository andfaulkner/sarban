#!/usr/bin/env bash
set -euo pipefail

# check-merge-conflicts.sh - Report whether a PR conflicts with its base branch
# and which files conflict, without touching the working tree.
#
# Usage: check-merge-conflicts.sh <owner/repo> <pr-number> [--head <ref>]
#
#   --head <ref>  Ref to test instead of HEAD (default: HEAD). Useful when the
#                 PR branch is not checked out.
#
# Assumes CWD is inside the repo clone. Fetches the base branch from origin.
#
# Outputs JSON:
# {
#   base_ref, head_ref, mergeable, merge_state_status,
#   behind_by (commits on base not in head),
#   has_conflicts, conflicting_files: [...]
# }
#
# Exit code: 0 when clean, 1 when conflicts exist, 2 on usage/tool errors.

REPO="${1:?Usage: check-merge-conflicts.sh <owner/repo> <pr-number> [--head <ref>]}"
PR_NUMBER="${2:?Usage: check-merge-conflicts.sh <owner/repo> <pr-number> [--head <ref>]}"
shift 2

HEAD_REF="HEAD"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --head) HEAD_REF="${2:-}"; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

for tool in gh jq git; do
  command -v "$tool" >/dev/null 2>&1 || { echo "$tool is required" >&2; exit 2; }
done
git rev-parse --is-inside-work-tree >/dev/null 2>&1 || { echo "Not inside a git repo" >&2; exit 2; }

# GitHub's mergeable flag is computed lazily; poll briefly while it is UNKNOWN.
meta=""
for _ in 1 2 3 4 5; do
  meta=$(gh pr view "$PR_NUMBER" --repo "$REPO" --json baseRefName,headRefName,mergeable,mergeStateStatus 2>&1) || {
    echo "Failed to read PR #$PR_NUMBER: $meta" >&2; exit 2
  }
  [[ $(echo "$meta" | jq -r '.mergeable') != "UNKNOWN" ]] && break
  sleep 2
done

base_ref=$(echo "$meta" | jq -r '.baseRefName')
head_name=$(echo "$meta" | jq -r '.headRefName')
mergeable=$(echo "$meta" | jq -r '.mergeable')
merge_state=$(echo "$meta" | jq -r '.mergeStateStatus')

git fetch --quiet origin "$base_ref" || { echo "git fetch origin $base_ref failed" >&2; exit 2; }

behind_by=$(git rev-list --count "$HEAD_REF..origin/$base_ref")

# git merge-tree --write-tree performs the merge in memory only. With
# --name-only it prints the result tree id, then one conflicting path per
# line, then a blank line and informational messages. Exit 1 means conflicts.
conflicting="[]"
has_conflicts=false
set +e
mt_out=$(git merge-tree --write-tree --name-only "origin/$base_ref" "$HEAD_REF" 2>&1)
mt_rc=$?
set -e
if [[ $mt_rc -eq 1 ]]; then
  has_conflicts=true
  conflicting=$(echo "$mt_out" | awk 'NR>1 && /^$/ {exit} NR>1 {print}' | sort -u | jq -R . | jq -s .)
elif [[ $mt_rc -ne 0 ]]; then
  echo "git merge-tree failed ($mt_rc): $mt_out" >&2
  exit 2
fi

jq -n \
  --arg base_ref "$base_ref" \
  --arg head_ref "$head_name" \
  --arg mergeable "$mergeable" \
  --arg merge_state "$merge_state" \
  --argjson behind_by "$behind_by" \
  --argjson has_conflicts "$has_conflicts" \
  --argjson conflicting "$conflicting" \
  '{
    base_ref: $base_ref,
    head_ref: $head_ref,
    mergeable: $mergeable,
    merge_state_status: $merge_state,
    behind_by: $behind_by,
    has_conflicts: $has_conflicts,
    conflicting_files: $conflicting
  }'

$has_conflicts && exit 1
exit 0
