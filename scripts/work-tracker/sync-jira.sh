#!/usr/bin/env bash
# =============================================================================
# sync-jira.sh — Fetch assigned Jira tickets and update state
#
# Queries Jira for unresolved tickets assigned to the user. Updates ticket
# summary, Jira status, URL, type, and priority. Never overwrites manual
# annotations (notes, testing, slack, trackerStatus overrides).
#
# Usage: sync-jira.sh [--quiet] [--force]
# =============================================================================

set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

QUIET=false
FORCE=false
for arg in "$@"; do
  case "$arg" in
    --quiet) QUIET=true ;;
    --force) FORCE=true ;;
  esac
done

log() { [[ "$QUIET" == true ]] || wt_info "$@"; }

# Jira site host from .env (JIRA_DOMAIN); strip any scheme or trailing slash.
JIRA_DOMAIN="${wt_jira_domain#https://}"; JIRA_DOMAIN="${JIRA_DOMAIN%/}"
JIRA_DOMAIN="${JIRA_DOMAIN:-your-org.atlassian.net}"

# ─── Preflight ───────────────────────────────────────────────────────────────

if [[ -z "$wt_jira_email" || -z "$wt_jira_api_token" ]]; then
  wt_warn "JIRA_EMAIL or JIRA_API_TOKEN not set — skipping Jira sync"
  exit 0
fi

# ─── Cache check ─────────────────────────────────────────────────────────────

CACHE_FILE="jira-tickets.json"
CACHE_TTL=600  # 10 minutes

if [[ "$FORCE" != true ]] && cache_fresh "$CACHE_FILE" "$CACHE_TTL"; then
  log "Jira cache fresh — skipping (use --force to override)"
  exit 0
fi

# ─── Fetch Tickets ───────────────────────────────────────────────────────────

log "Fetching Jira tickets..."

JQL="assignee = currentUser() AND resolution = Unresolved ORDER BY status ASC, priority DESC, updated DESC"
FIELDS="key,summary,status,priority,issuetype,parent"
MAX_RESULTS=50

ENCODED_JQL="$(python3 -c "import urllib.parse; print(urllib.parse.quote('''$JQL'''))")"

RESPONSE="$(curl -s -w "\n%{http_code}" \
  -u "${wt_jira_email}:${wt_jira_api_token}" \
  -H "Accept: application/json" \
  "https://${JIRA_DOMAIN}/rest/api/3/search/jql?jql=${ENCODED_JQL}&fields=${FIELDS}&maxResults=${MAX_RESULTS}")"

HTTP_CODE="$(echo "$RESPONSE" | tail -1)"
BODY="$(echo "$RESPONSE" | sed '$d')"

if [[ "$HTTP_CODE" != "200" ]]; then
  wt_warn "Jira API returned HTTP $HTTP_CODE — skipping"
  exit 0
fi

# Validate JSON
if ! echo "$BODY" | jq '.issues' >/dev/null 2>&1; then
  wt_warn "Jira returned invalid JSON — skipping"
  exit 0
fi

# Cache the raw response
echo "$BODY" | write_cache "$CACHE_FILE"

ticket_count="$(echo "$BODY" | jq '.issues | length')"
log "Found $ticket_count Jira tickets"

# ─── Update State ────────────────────────────────────────────────────────────

acquire_lock
state="$(read_state)"
now="$(now_iso)"
updated=0
created=0

for (( i=0; i<ticket_count; i++ )); do
  issue="$(echo "$BODY" | jq ".issues[$i]")"
  ticket_id="$(echo "$issue" | jq -r '.key')"
  summary="$(echo "$issue" | jq -r '.fields.summary')"
  jira_status="$(echo "$issue" | jq -r '.fields.status.name')"
  jira_type="$(echo "$issue" | jq -r '.fields.issuetype.name')"
  jira_priority="$(echo "$issue" | jq -r '.fields.priority.name // "None"')"
  jira_url="https://${JIRA_DOMAIN}/browse/${ticket_id}"

  # Parent ticket (for subtasks / children of epics)
  parent_key="$(echo "$issue" | jq -r '.fields.parent.key // empty')"

  ticket_exists="$(echo "$state" | jq --arg tid "$ticket_id" '.tickets[$tid] != null')"

  if [[ "$ticket_exists" != "true" ]]; then
    # Create new ticket entry — Jira-discovered (no branches yet)
    state="$(echo "$state" | jq --arg tid "$ticket_id" --arg now "$now" \
      --arg summary "$summary" --arg jstatus "$jira_status" --arg url "$jira_url" \
      --arg parent "$parent_key" '
      .tickets[$tid] = {
        summary: $summary,
        jiraStatus: $jstatus,
        jiraUrl: $url,
        trackerStatus: "backlog",
        statusOverride: null,
        repos: {},
        testing: { stageTested: false, stageNotes: "", prodTested: false, prodNotes: "", testInstructions: "" },
        slack: { threads: [], postedToReviewChannel: false },
        commitments: [],
        notes: "",
        parentTicket: (if $parent == "" then null else $parent end),
        updatedAt: $now,
        source: "auto-jira"
      }
    ')"
    created=$(( created + 1 ))
    log "  ${WT_CYAN}$ticket_id${WT_RESET} — new from Jira: $summary"
  else
    # Update only Jira-sourced fields — never overwrite manual annotations
    state="$(echo "$state" | jq --arg tid "$ticket_id" --arg now "$now" \
      --arg summary "$summary" --arg jstatus "$jira_status" --arg url "$jira_url" \
      --arg parent "$parent_key" '
      .tickets[$tid].summary = $summary
      | .tickets[$tid].jiraStatus = $jstatus
      | .tickets[$tid].jiraUrl = $url
      | .tickets[$tid].parentTicket = (if $parent == "" then .tickets[$tid].parentTicket else $parent end)
      | .tickets[$tid].updatedAt = $now
    ')"
    updated=$(( updated + 1 ))
  fi
done

# Recompute tracker statuses
ticket_ids="$(echo "$state" | jq -r '.tickets | keys[]')"
while IFS= read -r tid; do
  [[ -n "$tid" ]] || continue
  ticket_json="$(echo "$state" | jq --arg tid "$tid" '.tickets[$tid]')"
  new_status="$(compute_tracker_status "$ticket_json")"
  state="$(echo "$state" | jq --arg tid "$tid" --arg status "$new_status" '
    .tickets[$tid].trackerStatus = $status
  ')"
done <<< "$ticket_ids"

# Ensure new tickets in priorityOrder
state="$(echo "$state" | jq '
  .priorityOrder as $order |
  (.tickets | keys) as $all |
  .priorityOrder = ($order + [$all[] | select(. as $t | $order | index($t) | not)])
')"

# Update sync timestamp
state="$(echo "$state" | jq --arg now "$now" '.lastSync.jira = $now')"

write_state "$state"
release_lock

log "Jira sync complete: ${WT_GREEN}$created new${WT_RESET}, $updated updated"
