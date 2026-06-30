#!/usr/bin/env bash
# =============================================================================
# sync-branches.sh — Scan local repos for ticket-bearing branches
#
# Discovers ticket IDs from branch names, records per-repo state
# (branch, uncommitted, unpushed), and auto-creates ticket entries.
# Pure local git — no network, runs in ~1-2s across all repos.
#
# Usage: sync-branches.sh [--quiet]
# =============================================================================

set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# DIR_PATH is bootstrapped by lib.sh from selected-repo-paths.txt

QUIET=false
for arg in "$@"; do
  [[ "$arg" == "--quiet" ]] && QUIET=true
done

log() { [[ "$QUIET" == true ]] || wt_info "$@"; }

# ─── Main ────────────────────────────────────────────────────────────────────

ensure_state
acquire_lock

state="$(read_state)"
now="$(now_iso)"
discovered=0
updated=0

while IFS= read -r repo; do
  repo_dir="${DIR_PATH[$repo]:-$WT_REPOS_DIR/$repo}"
  [[ -d "$repo_dir/.git" ]] || continue

  base_branch="$(get_base_branch "$repo")"

  # List all local branches and their current ref
  while IFS= read -r refline; do
    branch="${refline#refs/heads/}"
    ticket_id="$(extract_ticket_id "$branch")"
    [[ -n "$ticket_id" ]] || continue

    # Skip base branches themselves (dev, main, master)
    [[ "$branch" == "dev" || "$branch" == "main" || "$branch" == "master" ]] && continue

    # Check uncommitted changes (only if this branch is currently checked out)
    has_uncommitted=false
    current_branch="$(git -C "$repo_dir" symbolic-ref --short HEAD 2>/dev/null || true)"
    if [[ "$current_branch" == "$branch" ]]; then
      if [[ -n "$(git -C "$repo_dir" status --porcelain 2>/dev/null)" ]]; then
        has_uncommitted=true
      fi
    fi

    # Check unpushed commits
    has_unpushed=false
    if git -C "$repo_dir" rev-parse --verify "refs/remotes/origin/$branch" >/dev/null 2>&1; then
      local_count="$(git -C "$repo_dir" rev-list "origin/$branch..$branch" --count 2>/dev/null || echo 0)"
      if (( local_count > 0 )); then
        has_unpushed=true
      fi
    else
      # No remote tracking branch — if the branch has commits beyond base, consider it unpushed
      if git -C "$repo_dir" rev-parse --verify "$branch" >/dev/null 2>&1; then
        has_unpushed=true
      fi
    fi

    # Update state: ensure the ticket exists, then update the repo entry
    # Check if ticket already exists
    ticket_exists="$(echo "$state" | jq --arg tid "$ticket_id" '.tickets[$tid] != null')"

    if [[ "$ticket_exists" != "true" ]]; then
      # Auto-create ticket entry
      state="$(echo "$state" | jq --arg tid "$ticket_id" --arg now "$now" '
        .tickets[$tid] = {
          summary: null,
          jiraStatus: null,
          jiraUrl: null,
          trackerStatus: "in-progress",
          statusOverride: null,
          repos: {},
          testing: { stageTested: false, stageNotes: "", prodTested: false, prodNotes: "", testInstructions: "" },
          slack: { threads: [], postedToPaymentDevs: false },
          commitments: [],
          notes: "",
          parentTicket: null,
          updatedAt: $now,
          source: "auto-branch"
        }
      ')"
      discovered=$(( discovered + 1 ))
      log "Discovered ${WT_CYAN}$ticket_id${WT_RESET} from $repo/$branch"
    fi

    # Update the repo entry for this ticket
    state="$(echo "$state" | jq \
      --arg tid "$ticket_id" \
      --arg repo "$repo" \
      --arg branch "$branch" \
      --arg base "$base_branch" \
      --argjson uncommitted "$has_uncommitted" \
      --argjson unpushed "$has_unpushed" \
      --arg now "$now" '
      .tickets[$tid].repos[$repo] = (
        (.tickets[$tid].repos[$repo] // {}) * {
          branch: $branch,
          baseBranch: $base,
          hasUncommitted: $uncommitted,
          hasUnpushed: $unpushed
        }
      )
      | .tickets[$tid].updatedAt = $now
    ')"
    updated=$(( updated + 1 ))

  done < <(git -C "$repo_dir" for-each-ref --format='%(refname)' refs/heads/ 2>/dev/null)

done < <(selected_repos)

# Recompute tracker status for all tickets (unless manually overridden)
ticket_ids="$(echo "$state" | jq -r '.tickets | keys[]')"
while IFS= read -r tid; do
  [[ -n "$tid" ]] || continue
  ticket_json="$(echo "$state" | jq --arg tid "$tid" '.tickets[$tid]')"
  new_status="$(compute_tracker_status "$ticket_json")"
  state="$(echo "$state" | jq --arg tid "$tid" --arg status "$new_status" '
    .tickets[$tid].trackerStatus = $status
  ')"
done <<< "$ticket_ids"

# Ensure discovered tickets appear in priorityOrder
state="$(echo "$state" | jq '
  .priorityOrder as $order |
  (.tickets | keys) as $all |
  .priorityOrder = ($order + [$all[] | select(. as $t | $order | index($t) | not)])
')"

# Update sync timestamp
state="$(echo "$state" | jq --arg now "$now" '.lastSync.branches = $now')"

write_state "$state"
release_lock

log "Branch sync complete: ${WT_GREEN}$discovered new${WT_RESET}, $updated repo entries updated"
