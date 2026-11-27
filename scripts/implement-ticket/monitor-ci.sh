#!/usr/bin/env bash
# Monitor CI checks across multiple PRs until all pass or timeout.
# Usage: monitor-ci.sh <timeout-minutes> <gh-repo1>#<pr-number> [gh-repo2#pr-number] ...
# Example: monitor-ci.sh 30 my-org/shared-lib#1234 my-org/web-app#567
# Polls every 60s. Outputs final status per PR. Exit 0 if all pass, 1 if any fail.

set -euo pipefail

if [[ $# -lt 2 ]]; then
    echo "Usage: monitor-ci.sh <timeout-minutes> <repo#pr> [repo#pr] ..." >&2
    exit 1
fi

TIMEOUT_MIN="$1"
shift
DEADLINE=$((SECONDS + TIMEOUT_MIN * 60))

declare -A pr_status
for pr_ref in "$@"; do
    pr_status["$pr_ref"]="pending"
done

while [[ $SECONDS -lt $DEADLINE ]]; do
    all_done=true

    for pr_ref in "$@"; do
        # Skip already-resolved PRs
        [[ "${pr_status[$pr_ref]}" == "pass" || "${pr_status[$pr_ref]}" == "fail" ]] && continue

        all_done=false
        repo="${pr_ref%%#*}"
        pr_num="${pr_ref##*#}"

        # Get check status
        checks_output=$(gh pr checks "$pr_num" --repo "$repo" 2>&1) || true

        if echo "$checks_output" | grep -q "All checks were successful"; then
            pr_status["$pr_ref"]="pass"
            echo "PASS $pr_ref"
        elif echo "$checks_output" | grep -qE "fail|cancelled"; then
            pr_status["$pr_ref"]="fail"
            echo "FAIL $pr_ref"
            echo "$checks_output" | grep -E "fail|cancelled" | head -5
        fi
    done

    if $all_done; then
        break
    fi

    echo "... waiting ($(( (DEADLINE - SECONDS) / 60 ))m remaining)"
    sleep 60
done

echo ""
echo "=== Final Status ==="
failures=0
for pr_ref in "$@"; do
    status="${pr_status[$pr_ref]}"
    echo "  $status  $pr_ref"
    [[ "$status" != "pass" ]] && failures=$((failures + 1))
done

if [[ $failures -gt 0 ]]; then
    exit 1
fi
