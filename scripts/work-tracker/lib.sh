#!/usr/bin/env bash
# =============================================================================
# lib.sh — Shared infrastructure for the Work Tracker
#
# Source this from other work-tracker scripts:
#   source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# =============================================================================

# Resolve paths relative to the workspace root
WT_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WT_ROOT="$(cd "$WT_LIB_DIR/../.." && pwd)"
WT_SCRIPTS_DIR="$WT_LIB_DIR"
WT_CLAUDE_DIR="$WT_ROOT/.claude"
WT_DATA_DIR="$WT_CLAUDE_DIR/work-tracker"
WT_STATE_FILE="$WT_DATA_DIR/state.json"
WT_BACKUP_FILE="$WT_DATA_DIR/state.bak.json"
WT_LOCK_FILE="$WT_DATA_DIR/.lock"
WT_CACHE_DIR="$WT_DATA_DIR/sync-cache"
WT_REPOS_DIR="$WT_ROOT/repos"
WT_SELECTED_REPOS="$WT_CLAUDE_DIR/selected-repos.txt"
WT_REPO_PATHS_FILE="$WT_CLAUDE_DIR/selected-repo-paths.txt"

# ─── Path indirection (repos may live outside repos/) ───────────────────────

declare -A DIR_PATH=()
if [[ -f "$WT_REPO_PATHS_FILE" ]]; then
  while IFS=$'\t' read -r _rname _rpath; do
    [[ -z "$_rname" || -z "$_rpath" ]] && continue
    DIR_PATH["$_rname"]="$_rpath"
  done < "$WT_REPO_PATHS_FILE"
fi
unset _rname _rpath

wt_repo_path() {
  echo "${DIR_PATH[$1]:-$WT_REPOS_DIR/$1}"
}

WT_BASE_BRANCHES="$WT_CLAUDE_DIR/base-branches.txt"
WT_ENV_FILE="$WT_ROOT/.env"

# Ticket ID regex (POSIX ERE)
WT_TICKET_REGEX='[A-Z][A-Z0-9]+-[0-9]+'

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 2 ]]; then
  WT_BOLD=$'\033[1m'  WT_DIM=$'\033[2m'
  WT_RED=$'\033[31m'  WT_GREEN=$'\033[32m'  WT_YELLOW=$'\033[33m'
  WT_BLUE=$'\033[34m' WT_CYAN=$'\033[36m'   WT_RESET=$'\033[0m'
else
  WT_BOLD='' WT_DIM='' WT_RED='' WT_GREEN='' WT_YELLOW='' WT_BLUE='' WT_CYAN='' WT_RESET=''
fi

wt_info()  { echo -e "${WT_DIM}[wt]${WT_RESET} $*" >&2; }
wt_warn()  { echo -e "${WT_YELLOW}[wt]${WT_RESET} $*" >&2; }
wt_error() { echo -e "${WT_RED}[wt]${WT_RESET} $*" >&2; }
wt_ok()    { echo -e "${WT_GREEN}[wt]${WT_RESET} $*" >&2; }

# ─── .env Loading ────────────────────────────────────────────────────────────

wt_full_name=""
wt_email=""
wt_github_username=""
wt_jira_email=""
wt_jira_api_token=""
wt_slack_bot_token=""

load_env() {
  [[ -f "$WT_ENV_FILE" ]] || return 0
  while IFS= read -r line; do
    line="${line%%#*}"
    [[ -z "$line" || "$line" != *=* ]] && continue
    local key="${line%%=*}"
    local val="${line#*=}"
    val="${val#\"}" ; val="${val%\"}"
    val="${val#\'}" ; val="${val%\'}"
    case "$key" in
      full_name)        wt_full_name="$val" ;;
      email)            wt_email="$val" ;;
      github_username)  wt_github_username="$val" ;;
      JIRA_EMAIL)       wt_jira_email="$val" ;;
      JIRA_API_TOKEN)   wt_jira_api_token="$val" ;;
      SLACK_BOT_TOKEN)  wt_slack_bot_token="$val" ;;
    esac
  done < "$WT_ENV_FILE"
}

# ─── Directory Setup ─────────────────────────────────────────────────────────

ensure_dirs() {
  mkdir -p "$WT_DATA_DIR" "$WT_CACHE_DIR"
}

# ─── State File I/O ──────────────────────────────────────────────────────────

EMPTY_STATE='{
  "version": 1,
  "lastSync": { "branches": null, "github": null, "jira": null },
  "activeTicket": null,
  "priorityOrder": [],
  "tickets": {},
  "commitments": []
}'

ensure_state() {
  ensure_dirs
  if [[ ! -f "$WT_STATE_FILE" ]]; then
    echo "$EMPTY_STATE" | jq '.' > "$WT_STATE_FILE"
    wt_info "Created new state file"
  fi
}

read_state() {
  ensure_state
  cat "$WT_STATE_FILE"
}

write_state() {
  local new_state="$1"
  # Validate JSON before writing
  if ! echo "$new_state" | jq '.' >/dev/null 2>&1; then
    wt_error "Refusing to write invalid JSON to state file"
    return 1
  fi
  # Backup current state
  if [[ -f "$WT_STATE_FILE" ]]; then
    cp "$WT_STATE_FILE" "$WT_BACKUP_FILE"
  fi
  # Atomic write via temp file + mv
  local tmp
  tmp="$(mktemp "$WT_DATA_DIR/state.tmp.XXXXXX")"
  echo "$new_state" | jq '.' > "$tmp"
  mv "$tmp" "$WT_STATE_FILE"
}

# ─── Locking ─────────────────────────────────────────────────────────────────

_wt_locked=false

acquire_lock() {
  ensure_dirs
  local attempts=0
  while [[ -f "$WT_LOCK_FILE" ]]; do
    local lock_pid
    lock_pid="$(cat "$WT_LOCK_FILE" 2>/dev/null || true)"
    # Stale lock detection: if the PID is gone, remove it
    if [[ -n "$lock_pid" ]] && ! kill -0 "$lock_pid" 2>/dev/null; then
      rm -f "$WT_LOCK_FILE"
      break
    fi
    ((attempts++))
    if (( attempts > 50 )); then
      wt_error "Could not acquire lock after 5s (held by PID $lock_pid)"
      return 1
    fi
    sleep 0.1
  done
  echo $$ > "$WT_LOCK_FILE"
  _wt_locked=true
}

release_lock() {
  if [[ "$_wt_locked" == true ]]; then
    rm -f "$WT_LOCK_FILE"
    _wt_locked=false
  fi
}

# Auto-release on exit
trap 'release_lock' EXIT

# Convenience: read state, apply a jq transformation, write it back
# Usage: mutate_state '.tickets["PAYM-123"].notes = "hello"'
mutate_state() {
  local jq_expr="$1"
  acquire_lock
  local state
  state="$(read_state)"
  local new_state
  new_state="$(echo "$state" | jq "$jq_expr")"
  write_state "$new_state"
  release_lock
}

# ─── Ticket ID Extraction ────────────────────────────────────────────────────

# Extract a Jira ticket ID from a branch name
# e.g. "feat/PAYM-16545-vcc-import-ux" → "PAYM-16545"
extract_ticket_id() {
  local branch="$1"
  echo "$branch" | grep -oE "$WT_TICKET_REGEX" | head -1 || true
}

# ─── Base Branch Lookup ──────────────────────────────────────────────────────

# Get the base branch for a repo (defaults to "dev")
get_base_branch() {
  local repo="$1"
  if [[ -f "$WT_BASE_BRANCHES" ]]; then
    local base
    base="$(grep -E "^${repo}\t" "$WT_BASE_BRANCHES" 2>/dev/null | cut -f2 | tr -d '[:space:]')"
    echo "${base:-dev}"
  else
    echo "dev"
  fi
}

# ─── Cache Helpers ────────────────────────────────────────────────────────────

# Check if a cache file is fresh (within TTL seconds)
# Usage: cache_fresh "github-prs.json" 300
cache_fresh() {
  local cache_file="$WT_CACHE_DIR/$1"
  local ttl_seconds="${2:-300}"
  [[ -f "$cache_file" ]] || return 1
  local now file_age age_seconds
  now="$(date +%s)"
  if [[ "$(uname)" == "Darwin" ]]; then
    file_age="$(stat -f %m "$cache_file")"
  else
    file_age="$(stat -c %Y "$cache_file")"
  fi
  age_seconds=$(( now - file_age ))
  (( age_seconds < ttl_seconds ))
}

read_cache() {
  local cache_file="$WT_CACHE_DIR/$1"
  [[ -f "$cache_file" ]] && cat "$cache_file"
}

write_cache() {
  local cache_file="$WT_CACHE_DIR/$1"
  cat > "$cache_file"
}

# ─── Timestamp Helpers ────────────────────────────────────────────────────────

now_iso() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

# ─── Tracker Status Computation ──────────────────────────────────────────────

# Compute the tracker status for a ticket based on its repo/PR data and testing state.
# Input: the ticket JSON object on stdin
# Output: a status string
compute_tracker_status() {
  local ticket_json="$1"

  # Check for manual override first
  local manual_override
  manual_override="$(echo "$ticket_json" | jq -r '.statusOverride // empty')"
  if [[ -n "$manual_override" ]]; then
    echo "$manual_override"
    return
  fi

  local has_repos has_any_pr all_prs_merged any_pr_open any_changes_requested all_approved
  local stage_tested prod_tested stage_deployed prod_deployed
  local any_uncommitted any_no_pr_with_branch

  has_repos="$(echo "$ticket_json" | jq '.repos | length > 0')"
  if [[ "$has_repos" != "true" ]]; then
    echo "backlog"
    return
  fi

  has_any_pr="$(echo "$ticket_json" | jq '[.repos[].pr // null] | map(select(. != null)) | length > 0')"
  any_uncommitted="$(echo "$ticket_json" | jq '[.repos[].hasUncommitted] | any')"
  any_no_pr_with_branch="$(echo "$ticket_json" | jq '[.repos | to_entries[] | select(.value.branch != null and (.value.pr == null or .value.pr == {}))] | length > 0')"

  # If there's active coding (uncommitted or branches without PRs), it's in-progress
  if [[ "$any_uncommitted" == "true" || "$any_no_pr_with_branch" == "true" ]]; then
    echo "in-progress"
    return
  fi

  if [[ "$has_any_pr" != "true" ]]; then
    echo "backlog"
    return
  fi

  any_changes_requested="$(echo "$ticket_json" | jq '[.repos[].pr // {} | .reviewDecision // ""] | map(select(. == "CHANGES_REQUESTED")) | length > 0')"
  if [[ "$any_changes_requested" == "true" ]]; then
    echo "changes-requested"
    return
  fi

  all_prs_merged="$(echo "$ticket_json" | jq '
    [.repos | to_entries[] | select(.value.pr != null) | .value.pr.state]
    | all(. == "MERGED")
  ')"

  if [[ "$all_prs_merged" == "true" ]]; then
    stage_tested="$(echo "$ticket_json" | jq -r '.testing.stageTested // false')"
    prod_tested="$(echo "$ticket_json" | jq -r '.testing.prodTested // false')"
    if [[ "$prod_tested" == "true" ]]; then
      echo "done"
    elif [[ "$stage_tested" == "true" ]]; then
      echo "needs-prod-test"
    else
      echo "needs-stage-test"
    fi
    return
  fi

  all_approved="$(echo "$ticket_json" | jq '
    [.repos | to_entries[] | select(.value.pr != null and .value.pr.state == "OPEN") | .value.pr.reviewDecision // ""]
    | all(. == "APPROVED")
  ')"

  if [[ "$all_approved" == "true" ]]; then
    echo "approved"
    return
  fi

  any_pr_open="$(echo "$ticket_json" | jq '[.repos[].pr // {} | .state // ""] | map(select(. == "OPEN")) | length > 0')"
  if [[ "$any_pr_open" == "true" ]]; then
    echo "in-review"
    return
  fi

  echo "in-progress"
}

# ─── Selected Repos ──────────────────────────────────────────────────────────

# Read the list of selected repos (one per line, skip blanks)
selected_repos() {
  if [[ ! -f "$WT_SELECTED_REPOS" ]]; then
    wt_error "No selected-repos.txt found. Run ./cb setup first."
    return 1
  fi
  grep -v '^[[:space:]]*$' "$WT_SELECTED_REPOS"
}

# Auto-load .env on source
load_env
