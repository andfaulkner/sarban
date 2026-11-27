#!/usr/bin/env bash
# Fetch current user's unresolved Jira tickets, sorted by status, formatted as markdown.
# Requires: JIRA_EMAIL and JIRA_API_TOKEN environment variables (or in .env)
set -euo pipefail

INCLUDE_DONE=false
for arg in "$@"; do
  case "$arg" in
    --include-done) INCLUDE_DONE=true ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Navigate from .claude/skills/my-jira-tickets/ up to the workspace root
ROOT_DIR="$(cd "$SCRIPT_DIR/../../.." && pwd)"

# Jira site host: JIRA_DOMAIN from the environment or .env (e.g. your-org.atlassian.net)
if [[ -z "${JIRA_DOMAIN:-}" && -f "$ROOT_DIR/.env" ]]; then
  JIRA_DOMAIN="$(grep -E '^JIRA_DOMAIN=' "$ROOT_DIR/.env" | tail -1 | cut -d= -f2- | tr -d "\"'" || true)"
fi
JIRA_DOMAIN="${JIRA_DOMAIN:-}"; JIRA_DOMAIN="${JIRA_DOMAIN#https://}"; JIRA_DOMAIN="${JIRA_DOMAIN%/}"
JIRA_DOMAIN="${JIRA_DOMAIN:-your-org.atlassian.net}"

# Terminal hyperlink support (OSC 8)
if [[ -t 1 ]]; then
  link() { printf '\e]8;;%s\e\\\e[4;36m%s\e[0m\e]8;;\e\\' "$1" "$2"; }
else
  link() { printf '[%s](%s)' "$2" "$1"; }
fi
JIRA_EMAIL=""
JIRA_API_TOKEN=""

# Load .env if it exists (safely, without sourcing shell syntax)
if [[ -f "$ROOT_DIR/.env" ]]; then
  while IFS= read -r line; do
    # Skip empty lines and comments
    [[ -z "$line" || "$line" =~ ^# ]] && continue
    if [[ "$line" =~ ^JIRA_EMAIL= ]]; then
      JIRA_EMAIL="${line#JIRA_EMAIL=}"
    elif [[ "$line" =~ ^JIRA_API_TOKEN= ]]; then
      JIRA_API_TOKEN="${line#JIRA_API_TOKEN=}"
    fi
  done < "$ROOT_DIR/.env"
fi

# Check for environment variables as fallback
JIRA_EMAIL="${JIRA_EMAIL:-${JIRA_EMAIL_ENV:-}}"
JIRA_API_TOKEN="${JIRA_API_TOKEN:-${JIRA_API_TOKEN_ENV:-}}"

if [[ -z "$JIRA_EMAIL" || -z "$JIRA_API_TOKEN" ]]; then
  echo "Error: JIRA_EMAIL and JIRA_API_TOKEN must be set (in environment or .env)." >&2
  echo "" >&2
  echo "To create an API token: https://id.atlassian.com/manage-profile/security/api-tokens" >&2
  echo "Then add to your .env:" >&2
  echo "  JIRA_EMAIL=your.email@example.com" >&2
  echo "  JIRA_API_TOKEN=your-token-here" >&2
  exit 1
fi

JQL="assignee = currentUser() AND resolution = Unresolved ORDER BY status ASC, priority DESC, updated DESC"
FIELDS="key,summary,status,priority,issuetype"
MAX_RESULTS=50

# URL-encode the JQL
ENCODED_JQL=$(python3 -c "import urllib.parse; print(urllib.parse.quote('''$JQL'''))")

RESPONSE=$(curl -s -w "\n%{http_code}" \
  -u "${JIRA_EMAIL}:${JIRA_API_TOKEN}" \
  -H "Accept: application/json" \
  "https://${JIRA_DOMAIN}/rest/api/3/search/jql?jql=${ENCODED_JQL}&fields=${FIELDS}&maxResults=${MAX_RESULTS}")

HTTP_CODE=$(echo "$RESPONSE" | tail -1)
BODY=$(echo "$RESPONSE" | sed '$d')

if [[ "$HTTP_CODE" != "200" ]]; then
  echo "Error: Jira API returned HTTP $HTTP_CODE" >&2
  echo "$BODY" | jq -r '.errorMessages[]? // .message // "Unknown error"' 2>/dev/null >&2
  exit 1
fi

TOTAL=$(echo "$BODY" | jq '.issues | length')
echo "**${TOTAL} tickets assigned to you**"
echo ""

# Define status display order (lower = earlier in output)
status_order() {
  case "$1" in
    "To Do"|"Open"|"Backlog"|"Selected for Development") echo "01" ;;
    # Example order for one Jira workflow. Status names are per site: edit
    # these to match yours. Statuses not listed here sort last.
    "Approved") echo "02" ;;
    "In Refinement") echo "03" ;;
    "Product Definition") echo "04" ;;
    "Ready for Development") echo "05" ;;
    "Pending") echo "06" ;;
    "Deploying") echo "07" ;;
    "Deployed") echo "08" ;;
    "Staged") echo "09" ;;
    "In Review"|"Code Review") echo "10" ;;
    "In Progress"|"In Development") echo "11" ;;
    "Testing"|"QA"|"Ready for QA") echo "12" ;;
    "Done"|"Closed"|"Resolved") echo "13" ;;
    *) echo "99" ;;
  esac
}

# Define priority sort order (lower = higher priority)
priority_order() {
  case "$1" in
    "Blocker") echo "1" ;;
    "Critical") echo "2" ;;
    "Highest") echo "3" ;;
    "Major") echo "4" ;;
    "High") echo "5" ;;
    "Standard"|"Medium") echo "6" ;;
    "Low") echo "7" ;;
    "Minor") echo "8" ;;
    "Lowest") echo "9" ;;
    *) echo "10" ;;
  esac
}

# Extract issues into a tab-separated sortable format, then group and print
echo "$BODY" | jq -r '.issues[] | [
  .key,
  .fields.summary,
  .fields.status.name,
  .fields.priority.name,
  .fields.issuetype.name
] | @tsv' | while IFS=$'\t' read -r key summary status priority issuetype; do
  s_order=$(status_order "$status")
  p_order=$(priority_order "$priority")
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$s_order" "$p_order" "$status" "$key" "$issuetype" "$priority" "$summary"
done | sort -t$'\t' -k1,1 -k2,2n | {
  current_status=""
  count=0
  declare -a rows=()

  flush_group() {
    if [[ -n "$current_status" && $count -gt 0 ]]; then
      echo ""
      echo "### ${current_status} (${count})"
      echo ""
      for row in "${rows[@]}"; do
        echo "$row"
      done
    fi
  }

  while IFS=$'\t' read -r s_order p_order status key issuetype priority summary; do
    # Skip Done/Closed/Resolved unless --include-done
    if [[ "$INCLUDE_DONE" == "false" && ("$status" == "Done" || "$status" == "Closed" || "$status" == "Resolved") ]]; then
      continue
    fi

    if [[ "$status" != "$current_status" ]]; then
      flush_group
      current_status="$status"
      count=0
      rows=()
    fi

    linked_key=$(link "https://${JIRA_DOMAIN}/browse/${key}" "${key}")
    rows+=("- ${linked_key} — ${issuetype} — ${summary}")
    count=$((count + 1))
  done

  flush_group
}
