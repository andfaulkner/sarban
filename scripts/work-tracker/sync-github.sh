#!/usr/bin/env bash
# =============================================================================
# sync-github.sh — Fetch open PRs and match them to tracked tickets
#
# Uses gh CLI to fetch all open PRs authored by the user, extracts ticket IDs
# from branch names, and enriches the state with PR metadata (review status,
# CI status, draft flag). Also fetches PRs awaiting the user's review.
#
# Usage: sync-github.sh [--quiet] [--force]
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

# ─── Preflight ───────────────────────────────────────────────────────────────

if ! command -v gh >/dev/null 2>&1; then
  wt_warn "gh CLI not installed — skipping GitHub sync"
  exit 0
fi

if ! gh auth status >/dev/null 2>&1; then
  wt_warn "gh CLI not authenticated — skipping GitHub sync"
  exit 0
fi

# ─── Cache check ─────────────────────────────────────────────────────────────

CACHE_FILE="github-prs.json"
CACHE_TTL=300  # 5 minutes

if [[ "$FORCE" != true ]] && cache_fresh "$CACHE_FILE" "$CACHE_TTL"; then
  log "GitHub cache fresh — skipping (use --force to override)"
  exit 0
fi

# ─── Fetch PRs ───────────────────────────────────────────────────────────────

log "Fetching open PRs from GitHub..."

pr_json="$(gh search prs \
  --author=@me \
  --state=open \
  --limit 100 \
  --sort updated \
  --order desc \
  --json number,title,url,repository,isDraft,createdAt,updatedAt 2>/dev/null)" || {
  wt_warn "GitHub PR search failed — skipping"
  exit 0
}

if ! echo "$pr_json" | jq '.' >/dev/null 2>&1; then
  wt_warn "GitHub returned invalid JSON — skipping"
  exit 0
fi

pr_count="$(echo "$pr_json" | jq 'length')"
log "Found $pr_count open PRs — enriching with review/CI/branch data..."

enriched_prs="[]"

for (( i=0; i<pr_count; i++ )); do
  pr="$(echo "$pr_json" | jq ".[$i]")"
  repo_full="$(echo "$pr" | jq -r '.repository.nameWithOwner')"
  pr_number="$(echo "$pr" | jq -r '.number')"

  # Fetch full PR details including branch name, review, and CI
  detail="$(gh pr view "$pr_number" \
    --repo "$repo_full" \
    --json headRefName,reviewDecision,statusCheckRollup,state,mergeable 2>/dev/null || echo '{}')"

  branch="$(echo "$detail" | jq -r '.headRefName // ""')"
  review_decision="$(echo "$detail" | jq -r '.reviewDecision // ""')"
  pr_state="$(echo "$detail" | jq -r '.state // "OPEN"')"
  mergeable="$(echo "$detail" | jq -r '.mergeable // ""')"

  ci_status="$(echo "$detail" | jq -r '
    if (.statusCheckRollup // [] | length) == 0 then "none"
    elif [(.statusCheckRollup // [])[] | .conclusion // .status] | all(. == "SUCCESS" or . == "COMPLETED") then "pass"
    elif [(.statusCheckRollup // [])[] | .conclusion // .status] | any(. == "FAILURE" or . == "ERROR") then "fail"
    else "pending"
    end
  ')"

  enriched_prs="$(echo "$enriched_prs" | jq \
    --argjson pr "$pr" \
    --arg review "$review_decision" \
    --arg ci "$ci_status" \
    --arg prstate "$pr_state" \
    --arg mergeable "$mergeable" \
    --arg branch "$branch" '
    . + [$pr + {
      reviewDecision: $review,
      ciStatus: $ci,
      state: $prstate,
      mergeable: $mergeable,
      headRefName: $branch
    }]
  ')"

  log "  ${WT_DIM}${repo_full}#${pr_number}${WT_RESET} — ${review_decision:-pending} / CI:${ci_status} / branch:${branch}"
done

# Write to cache
echo "$enriched_prs" | write_cache "$CACHE_FILE"

# ─── Update State ────────────────────────────────────────────────────────────

log "Updating state with PR data..."

acquire_lock
state="$(read_state)"
now="$(now_iso)"
matched=0
unmatched=0

for (( i=0; i<pr_count; i++ )); do
  pr="$(echo "$enriched_prs" | jq ".[$i]")"
  branch="$(echo "$pr" | jq -r '.headRefName')"
  repo_full="$(echo "$pr" | jq -r '.repository.nameWithOwner')"
  repo_name="$(echo "$repo_full" | sed 's|.*/||')"  # cloudbeds/mfd-payments -> mfd-payments

  ticket_id="$(extract_ticket_id "$branch")"
  if [[ -z "$ticket_id" ]]; then
    unmatched=$(( unmatched + 1 ))
    continue
  fi

  # Ensure ticket exists in state
  ticket_exists="$(echo "$state" | jq --arg tid "$ticket_id" '.tickets[$tid] != null')"
  if [[ "$ticket_exists" != "true" ]]; then
    state="$(echo "$state" | jq --arg tid "$ticket_id" --arg now "$now" '
      .tickets[$tid] = {
        summary: null,
        jiraStatus: null,
        jiraUrl: null,
        trackerStatus: "in-review",
        statusOverride: null,
        repos: {},
        testing: { stageTested: false, stageNotes: "", prodTested: false, prodNotes: "", testInstructions: "" },
        slack: { threads: [], postedToPaymentDevs: false },
        commitments: [],
        notes: "",
        parentTicket: null,
        updatedAt: $now,
        source: "auto-github"
      }
    ')"
  fi

  # Build PR object
  pr_number="$(echo "$pr" | jq -r '.number')"
  pr_url="$(echo "$pr" | jq -r '.url')"
  pr_state="$(echo "$pr" | jq -r '.state')"
  pr_review="$(echo "$pr" | jq -r '.reviewDecision')"
  pr_ci="$(echo "$pr" | jq -r '.ciStatus')"
  pr_draft="$(echo "$pr" | jq -r '.isDraft')"
  pr_updated="$(echo "$pr" | jq -r '.updatedAt')"

  state="$(echo "$state" | jq \
    --arg tid "$ticket_id" \
    --arg repo "$repo_name" \
    --arg branch "$branch" \
    --argjson number "$pr_number" \
    --arg url "$pr_url" \
    --arg prstate "$pr_state" \
    --arg review "$pr_review" \
    --arg ci "$pr_ci" \
    --argjson draft "$pr_draft" \
    --arg updated "$pr_updated" \
    --arg now "$now" '
    .tickets[$tid].repos[$repo] = (
      (.tickets[$tid].repos[$repo] // {}) * {
        branch: $branch,
        pr: {
          number: $number,
          url: $url,
          state: $prstate,
          reviewDecision: $review,
          isDraft: $draft,
          ciStatus: $ci,
          postedToChannel: ((.tickets[$tid].repos[$repo].pr.postedToChannel) // false),
          lastUpdated: $updated
        }
      }
    )
    | .tickets[$tid].updatedAt = $now
  ')"
  matched=$(( matched + 1 ))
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
state="$(echo "$state" | jq --arg now "$now" '.lastSync.github = $now')"

write_state "$state"
release_lock

log "GitHub sync complete: ${WT_GREEN}$matched PRs matched${WT_RESET} to tickets, $unmatched unmatched"
