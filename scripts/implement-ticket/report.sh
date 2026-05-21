#!/usr/bin/env bash
# Generate a implement-ticket report summarizing repos, branches, PRs, and CI status.
# Usage: report.sh <jira-key> <repo1:branch:pr_url:status> [repo2:branch:pr_url:status] ...
# Also writes JSON to tmp/implement-ticket/<jira-key>-<timestamp>.json for audit.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

if [[ $# -lt 2 ]]; then
    echo "Usage: report.sh <jira-key> <repo:branch:pr_url:status> ..." >&2
    exit 1
fi

JIRA_KEY="$1"
shift
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
REPORT_DIR="$PROJECT_DIR/tmp/implement-ticket"
mkdir -p "$REPORT_DIR"

# Print table
echo ""
echo "Ticket: $JIRA_KEY"
echo ""
printf "%-20s %-45s %-8s %-6s\n" "Repo" "Branch" "PR" "CI"
printf "%-20s %-45s %-8s %-6s\n" "----" "------" "--" "--"

json_entries=()
all_pass=true

for entry in "$@"; do
    IFS=':' read -r repo branch pr_url status <<< "$entry"

    # Extract PR number from URL for display
    pr_short=$(echo "$pr_url" | grep -oE '#[0-9]+$' || echo "$pr_url" | grep -oE '[0-9]+$' || echo "$pr_url")

    status_icon="pending"
    case "$status" in
        pass) status_icon="✅" ;;
        fail) status_icon="❌"; all_pass=false ;;
        skip) status_icon="⏭️" ;;
        *) status_icon="⏳"; all_pass=false ;;
    esac

    printf "%-20s %-45s %-8s %s\n" "$repo" "$branch" "#$pr_short" "$status_icon"
    json_entries+=("{\"repo\":\"$repo\",\"branch\":\"$branch\",\"pr_url\":\"$pr_url\",\"status\":\"$status\"}")
done

echo ""
if $all_pass; then
    echo "Status: All PRs green"
else
    echo "Status: Some PRs need attention"
fi

# Write JSON report
json_array=$(printf ",%s" "${json_entries[@]}")
json_array="[${json_array:1}]"

cat > "$REPORT_DIR/${JIRA_KEY}-${TIMESTAMP}.json" << JSONEOF
{
  "ticket": "$JIRA_KEY",
  "timestamp": "$TIMESTAMP",
  "repos": $json_array
}
JSONEOF

echo ""
echo "Report written to tmp/implement-ticket/${JIRA_KEY}-${TIMESTAMP}.json"
