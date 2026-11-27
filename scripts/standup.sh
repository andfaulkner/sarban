#!/usr/bin/env bash
# =============================================================================
# standup.sh — Gather git/GitHub activity, then hand off to Claude for summary
#
# Optimized workflow: bash does all data collection (commits, PRs, status),
# Claude only does analysis and standup generation.
#
# Usage:
#   ./scripts/standup.sh [day-name|N|YYYY-MM-DD] [blocker text...]
#   ./scripts/standup.sh friday
#   ./scripts/standup.sh 3 blocked on API access
#   ./scripts/standup.sh 2026-09-11
#
# Window boundaries are always midnight America/New_York (no 9 AM rule).
# STANDUP_NOW=<ISO8601> overrides the clock (tests, backfilling a missed day).
# =============================================================================

set -euo pipefail

if (( BASH_VERSINFO[0] < 4 )); then
  for _b in /opt/homebrew/bin/bash /usr/local/bin/bash; do
    [[ -x "$_b" ]] && exec "$_b" "$0" "$@"
  done
  echo "[standup] ERROR: bash >= 4 required (found $BASH_VERSION). Install with: brew install bash" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CLAUDE_DIR="$ROOT_DIR/.claude"
SELECTED_REPOS="$CLAUDE_DIR/selected-repos.txt"
ENV_FILE="$ROOT_DIR/.env"
REPOS_DIR="$ROOT_DIR/repos"

source "$SCRIPT_DIR/_load-repo-paths.sh" "$ROOT_DIR"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 2 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' YELLOW='' CYAN='' RED='' RESET=''
fi

info()  { echo -e "${DIM}[standup]${RESET} $*" >&2; }
warn()  { echo -e "${YELLOW}[standup]${RESET} $*" >&2; }
error() { echo -e "${RED}[standup]${RESET} $*" >&2; }

# ─── Load .env ───────────────────────────────────────────────────────────────

if [[ ! -f "$ENV_FILE" ]]; then
  error "No .env file found. Copy .env.example to .env and fill in your details."
  exit 1
fi

full_name=""
email=""
github_username=""
JIRA_EMAIL=""
JIRA_API_TOKEN=""
slack_user_id=""
SLACK_USER_TOKEN=""
GITHUB_ORG=""
JIRA_DOMAIN=""

while IFS= read -r line; do
  line="${line%%#*}"
  [[ -z "$line" || "$line" != *=* ]] && continue
  key="${line%%=*}"
  val="${line#*=}"
  val="${val#\"}" ; val="${val%\"}"
  val="${val#\'}" ; val="${val%\'}"
  case "$key" in
    full_name)         full_name="$val" ;;
    email)             email="$val" ;;
    github_username)   github_username="$val" ;;
    JIRA_EMAIL)        JIRA_EMAIL="$val" ;;
    JIRA_API_TOKEN)     JIRA_API_TOKEN="$val" ;;
    slack_user_id)     slack_user_id="$val" ;;
    SLACK_USER_TOKEN)  SLACK_USER_TOKEN="$val" ;;
    GITHUB_ORG)        GITHUB_ORG="$val" ;;
    JIRA_DOMAIN)       JIRA_DOMAIN="$val" ;;
  esac
done < "$ENV_FILE"

if [[ -z "$full_name" || -z "$email" || -z "$github_username" ]]; then
  error "Missing required .env values: full_name, email, github_username"
  exit 1
fi

# GitHub owner to search (org or user); falls back to the user's own account.
SEARCH_OWNER="${GITHUB_ORG:-$github_username}"
# Jira site host, e.g. your-org.atlassian.net (strip any scheme or trailing slash).
JIRA_DOMAIN="${JIRA_DOMAIN#https://}"; JIRA_DOMAIN="${JIRA_DOMAIN%/}"
JIRA_DOMAIN="${JIRA_DOMAIN:-your-org.atlassian.net}"

# ─── Parse flags ────────────────────────────────────────────────────────────

DATA_ONLY=false
ALLOW_PARTIAL=false
ACTIVITY_LOG=false
_args=()
for _arg in "$@"; do
  case "$_arg" in
    --data-only) DATA_ONLY=true ;;
    --allow-partial) ALLOW_PARTIAL=true ;;
    --activity-log) ACTIVITY_LOG=true; DATA_ONLY=true ;;
    *) _args+=("$_arg") ;;
  esac
done
set -- "${_args[@]}"

# ─── GitHub health check ─────────────────────────────────────────────────────

GH_LOGIN=""
GH_STATUS="ok"
GH_STATUS_REASON=""

if ! GH_LOGIN=$(gh api user -q .login 2>&1); then
  GH_STATUS="failed"
  GH_STATUS_REASON="$GH_LOGIN"
  GH_LOGIN=""
  if [[ "$ALLOW_PARTIAL" == "true" ]]; then
    warn "gh cannot reach GitHub ($GH_STATUS_REASON). Continuing with --allow-partial."
  else
    error "ERROR: gh cannot reach GitHub. If this is running inside the Claude Bash sandbox, rerun with the sandbox disabled."
    exit 2
  fi
fi

# ─── Parse arguments / compute the data window ──────────────────────────────
#
# All window math (requirement A: America/New_York, midnight boundaries, no
# 9 AM rule) lives in scripts/_standup-cutoff.py. It classifies the raw first
# token (day name, integer, YYYY-MM-DD, or absent) and reports whether it
# consumed that token, so this script knows whether to shift it off before
# assembling blocker_text from what remains.

first_token="${1:-}"
blocker_text=""

cutoff_cmd_args=()
[[ -n "$first_token" ]] && cutoff_cmd_args+=(--arg "$first_token")
[[ -n "${STANDUP_NOW:-}" ]] && cutoff_cmd_args+=(--now "$STANDUP_NOW")

cutoff_json=$(python3 "$SCRIPT_DIR/_standup-cutoff.py" "${cutoff_cmd_args[@]}" --json)

IFS=$'\x1e' read -r WINDOW_START_ISO WINDOW_END_ISO CUTOFF_EPOCH COVERS HEADER_HINT ARG_CONSUMED ARG_KIND < <(
  printf '%s' "$cutoff_json" | python3 -c '
import json, sys
d = json.load(sys.stdin)
fields = [
    d["window_start"],
    d["window_end"],
    str(d["window_start_epoch"]),
    d["covers"],
    d["header_hint"],
    str(d["arg_consumed"]),
    d["arg_kind"],
]
print("\x1e".join(fields))
'
)

if [[ -n "$first_token" && "$ARG_CONSUMED" == "True" ]]; then
  shift
fi
blocker_text="${*:-}"

CUTOFF_GIT=$(date -r "$CUTOFF_EPOCH" '+%Y-%m-%dT%H:%M:%S%z')
CUTOFF_ISO=$(date -u -r "$CUTOFF_EPOCH" '+%Y-%m-%dT%H:%M:%SZ')
CUTOFF_DATE=$(date -u -r "$CUTOFF_EPOCH" '+%Y-%m-%d')
TODAY_DATE=$(date -u '+%Y-%m-%d')

info "Window: ${BOLD}$WINDOW_START_ISO${RESET} → $WINDOW_END_ISO"
info "Covers: $COVERS"
info "Author: $full_name <$email> / @$github_username"

# ─── Determine repos to scan ─────────────────────────────────────────────────

if [[ ! -f "$SELECTED_REPOS" ]]; then
  error "No selected-repos.txt found. Run ./sb setup first."
  exit 1
fi

QUALIFYING_REPOS=()
while IFS= read -r repo; do
  [[ -z "$repo" || "$repo" == "#"* ]] && continue
  repo_dir="${DIR_PATH[$repo]:-$REPOS_DIR/$repo}"
  [[ -d "$repo_dir/.git" ]] || continue
  QUALIFYING_REPOS+=("$repo")
done < "$SELECTED_REPOS"

info "Scanning ${#QUALIFYING_REPOS[@]} repos..."

# ─── Scratch dir (created early so the repo-scan loop can write to it) ──────

TMPDIR_STANDUP=$(mktemp -d "${TMPDIR:-/tmp}/standup.XXXXXX")
trap 'rm -rf "$TMPDIR_STANDUP"' EXIT
if [[ "$ACTIVITY_LOG" == "true" ]]; then
  : > "$TMPDIR_STANDUP/activity_local_commits.tsv"
  : > "$TMPDIR_STANDUP/activity_uncommitted_unpushed.txt"
  : > "$TMPDIR_STANDUP/activity_unselected_commits.tsv"
fi

# ─── Lockfile-only filter ────────────────────────────────────────────────────

LOCKFILES_RE="package-lock\.json|yarn\.lock|pnpm-lock\.yaml|composer\.lock"

is_lockfile_only() {
  local status_output="$1"
  [[ -z "$status_output" ]] && return 1
  local non_lock
  non_lock=$(echo "$status_output" | grep -vE "($LOCKFILES_RE)\$" || true)
  [[ -z "$non_lock" ]]
}

# ─── Gather per-repo data ────────────────────────────────────────────────────

OUTPUT=""

for repo in "${QUALIFYING_REPOS[@]}"; do
  repo_dir="${DIR_PATH[$repo]:-$REPOS_DIR/$repo}"
  repo_output=""
  has_activity=false

  current_branch=$(git -C "$repo_dir" branch --show-current 2>/dev/null || echo "detached")

  # Find branches with recent commits using unix timestamps for reliable comparison
  recent_branches=()
  while IFS=$'\t' read -r bname bepoch; do
    [[ -z "$bname" ]] && continue
    if (( bepoch >= CUTOFF_EPOCH )); then
      recent_branches+=("$bname")
    fi
  done < <(git -C "$repo_dir" for-each-ref \
    --sort=-committerdate \
    --format='%(refname:short)	%(committerdate:unix)' \
    refs/heads/ 2>/dev/null)

  # Commits (deduplicated across branches)
  declare -A seen_hashes=()
  commits_section=""
  for branch in "${recent_branches[@]}"; do
    while IFS=$'\x1e' read -r hash subject reltime refs atepoch; do
      [[ -z "$hash" ]] && continue
      [[ -n "${seen_hashes[$hash]+x}" ]] && continue
      seen_hashes["$hash"]=1
      has_activity=true
      commits_section+="    $hash - $subject ($reltime)"
      [[ -n "$refs" ]] && commits_section+=" [$refs]"
      commits_section+=$'\n'
      if [[ "$ACTIVITY_LOG" == "true" ]]; then
        commit_day=$(TZ=America/Toronto date -r "$atepoch" '+%Y-%m-%d')
        printf '%s\t%s\t%s\t%s\n' "$commit_day" "$repo" "$hash" "$subject" \
          >> "$TMPDIR_STANDUP/activity_local_commits.tsv"
      fi
    done < <(git -C "$repo_dir" log "$branch" \
      --since="$CUTOFF_GIT" \
      --author="$full_name" --author="$email" \
      --pretty=format:"%h%x1e%s%x1e%cr%x1e%D%x1e%at" \
      --abbrev=8 \
      --no-merges 2>/dev/null || true)
  done
  unset seen_hashes

  # Unpushed commits (ahead of upstream). Prefer the matching-name remote
  # branch over the configured @{u}, which can be stale (e.g. still tracking
  # the base branch from before the first push) and would otherwise list the
  # whole branch as unpushed even when HEAD matches origin/<branch>.
  upstream_ref=""
  unpushed_no_upstream=false
  if git -C "$repo_dir" show-ref --verify --quiet "refs/remotes/origin/${current_branch}"; then
    upstream_ref="refs/remotes/origin/${current_branch}"
  elif upstream_ref=$(git -C "$repo_dir" rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null); then
    :
  else
    upstream_ref=""
    unpushed_no_upstream=true
  fi

  unpushed=""
  if [[ -n "$upstream_ref" ]]; then
    unpushed=$(git -C "$repo_dir" log "${upstream_ref}..HEAD" \
      --pretty=format:"    %h - %s (%cr)" \
      --no-merges 2>/dev/null || true)
  fi

  # Uncommitted work
  status_output=$(git -C "$repo_dir" status --porcelain=v1 2>/dev/null || true)
  uncommitted_section=""
  if [[ -n "$status_output" ]]; then
    if ! is_lockfile_only "$status_output"; then
      has_activity=true
      diff_stat=$(git -C "$repo_dir" diff --stat 2>/dev/null || true)
      staged_stat=$(git -C "$repo_dir" diff --stat --staged 2>/dev/null || true)
      uncommitted_section="  Uncommitted changes:"$'\n'
      uncommitted_section+="$(echo "$status_output" | sed 's/^/    /')"$'\n'
      if [[ -n "$staged_stat" ]]; then
        uncommitted_section+="  Staged diff:"$'\n'
        uncommitted_section+="$(echo "$staged_stat" | sed 's/^/    /')"$'\n'
      fi
      if [[ -n "$diff_stat" ]]; then
        uncommitted_section+="  Unstaged diff:"$'\n'
        uncommitted_section+="$(echo "$diff_stat" | sed 's/^/    /')"$'\n'
      fi
    fi
  fi

  unpushed_block=""
  if [[ "$unpushed_no_upstream" == "true" ]]; then
    unpushed_block="  Unpushed (ahead of upstream): no upstream"$'\n'
  elif [[ -n "$unpushed" ]]; then
    unpushed_block="  Unpushed (ahead of upstream):"$'\n'"$unpushed"$'\n'
  fi

  if [[ "$has_activity" == "true" ]]; then
    repo_output="[$repo] (branch: $current_branch)"$'\n'
    if [[ ${#recent_branches[@]} -gt 0 ]]; then
      repo_output+="  Active branches: ${recent_branches[*]}"$'\n'
    fi
    if [[ -n "$commits_section" ]]; then
      repo_output+="  Commits:"$'\n'
      repo_output+="$commits_section"
    fi
    if [[ -n "$unpushed_block" ]]; then
      repo_output+="$unpushed_block"
    fi
    if [[ -n "$uncommitted_section" ]]; then
      repo_output+="$uncommitted_section"
    fi
    OUTPUT+="$repo_output"$'\n'

    if [[ "$ACTIVITY_LOG" == "true" && ( -n "$unpushed_block" || -n "$uncommitted_section" ) ]]; then
      {
        echo "[$repo] (branch: $current_branch)"
        [[ -n "$unpushed_block" ]] && printf '%s' "$unpushed_block"
        [[ -n "$uncommitted_section" ]] && printf '%s' "$uncommitted_section"
      } >> "$TMPDIR_STANDUP/activity_uncommitted_unpushed.txt"
    fi
  fi
done

# ─── Unselected repos + worktrees (G4, G6, D9) ──────────────────────────────
# Bounded: only repos/*/ (including *-wt-* worktrees) NOT in selected-repos.txt
# with in-window commits by this user are surfaced. Selection itself is
# untouched — ./sb setup still owns it.

declare -A SELECTED_SET=()
for repo in "${QUALIFYING_REPOS[@]}"; do
  SELECTED_SET["$repo"]=1
done

unselected_commits_section=""
UNSELECTED_REPOS_WITH_ACTIVITY=()

if [[ -d "$REPOS_DIR" ]]; then
  while IFS= read -r -d '' repo_git_entry; do
    u_repo_dir="$(dirname "$repo_git_entry")"
    u_repo_name="$(basename "$u_repo_dir")"
    [[ -n "${SELECTED_SET[$u_repo_name]:-}" ]] && continue

    u_recent_branches=()
    while IFS=$'\t' read -r bname bepoch; do
      [[ -z "$bname" ]] && continue
      if (( bepoch >= CUTOFF_EPOCH )); then
        u_recent_branches+=("$bname")
      fi
    done < <(git -C "$u_repo_dir" for-each-ref \
      --sort=-committerdate \
      --format='%(refname:short)	%(committerdate:unix)' \
      refs/heads/ 2>/dev/null)

    [[ ${#u_recent_branches[@]} -eq 0 ]] && continue

    declare -A u_seen_hashes=()
    u_commit_lines=""
    for branch in "${u_recent_branches[@]}"; do
      while IFS=$'\x1e' read -r hash subject reltime refs atepoch; do
        [[ -z "$hash" ]] && continue
        # G15: refs/heads/ shouldn't surface stash commits, but filter
        # defensively since this scan reaches repos the main loop never did.
        [[ "$subject" =~ ^(index|untracked\ files)\ on\  ]] && continue
        [[ -n "${u_seen_hashes[$hash]+x}" ]] && continue
        u_seen_hashes["$hash"]=1
        u_commit_lines+="    $hash - $subject ($reltime)"
        [[ -n "$refs" ]] && u_commit_lines+=" [$refs]"
        u_commit_lines+=$'\n'
        if [[ "$ACTIVITY_LOG" == "true" ]]; then
          commit_day=$(TZ=America/New_York date -r "$atepoch" '+%Y-%m-%d')
          printf '%s\t%s\t%s\t%s\n' "$commit_day" "$u_repo_name" "$hash" "$subject" \
            >> "$TMPDIR_STANDUP/activity_unselected_commits.tsv"
        fi
      done < <(git -C "$u_repo_dir" log "$branch" \
        --since="$CUTOFF_GIT" \
        --author="$full_name" --author="$email" \
        --pretty=format:"%h%x1e%s%x1e%cr%x1e%D%x1e%at" \
        --abbrev=8 \
        --no-merges 2>/dev/null || true)
    done
    unset u_seen_hashes

    if [[ -n "$u_commit_lines" ]]; then
      unselected_commits_section+="[$u_repo_name] (not in selected-repos.txt)"$'\n'"$u_commit_lines"
      UNSELECTED_REPOS_WITH_ACTIVITY+=("$u_repo_name")
    fi
  done < <(find "$REPOS_DIR" -mindepth 2 -maxdepth 2 -name .git -print0 2>/dev/null)
fi

if [[ ${#UNSELECTED_REPOS_WITH_ACTIVITY[@]} -gt 0 ]]; then
  info "Found in-window commits in ${#UNSELECTED_REPOS_WITH_ACTIVITY[@]} unselected repo(s): ${UNSELECTED_REPOS_WITH_ACTIVITY[*]}"
fi

# Feeds the PR-fetching section below so unselected repos with real activity
# also get authored-PR listings and === PR Detail === records.
PR_SCAN_REPOS=("${QUALIFYING_REPOS[@]}" "${UNSELECTED_REPOS_WITH_ACTIVITY[@]}")

# ─── GitHub activity + PRs (parallelized) ────────────────────────────────────

info "Fetching GitHub activity and PRs..."

# Companion files that collect (repo,number) pairs feeding === PR Detail ===.
# Always created up front so the combine step never hits a missing-file glob.
: > "$TMPDIR_STANDUP/pr_from_created"
: > "$TMPDIR_STANDUP/pr_from_reviewed"
: > "$TMPDIR_STANDUP/pr_from_merges"

# Background: GitHub events
(
  if gh api "/users/$github_username/events" --paginate \
      --jq ".[] | select(.created_at > \"$CUTOFF_ISO\") | \"\(.type) \(.repo.name) \(.created_at) \(.payload.action // \"\")\"" \
      2>/dev/null > "$TMPDIR_STANDUP/gh_events"; then
    :
  else
    touch "$TMPDIR_STANDUP/gh_fail_events"
  fi
) &
GH_EVENTS_PID=$!

# Background: PRs reviewed (formal reviews only — reviewed-by:)
(
  if review_json=$(gh api graphql -f query="
{
  search(query: \"is:pr reviewed-by:$github_username updated:>=${CUTOFF_ISO} user:$SEARCH_OWNER\", type: ISSUE, first: 50) {
    nodes {
      ... on PullRequest {
        number
        title
        state
        url
        repository { name }
      }
    }
  }
}" 2>/dev/null); then
    echo "$review_json" | jq -c '.data.search.nodes // []' \
      > "$TMPDIR_STANDUP/review_prs_raw.json" 2>/dev/null \
      || echo '[]' > "$TMPDIR_STANDUP/review_prs_raw.json"
  else
    touch "$TMPDIR_STANDUP/gh_fail_review_prs"
    echo '[]' > "$TMPDIR_STANDUP/review_prs_raw.json"
  fi
) &
REVIEW_PRS_PID=$!

# Background: PRs commented on without a formal review (G8) — reviewed-by:
# only matches submitted reviews, so a PR you commented on but never
# approved/requested-changes on is otherwise invisible.
(
  if commenter_json=$(gh search issues --commenter="$github_username" \
      --updated=">=${CUTOFF_DATE}" \
      --json number,title,url,repository,state \
      --limit 50 -- user:$SEARCH_OWNER is:pr 2>/dev/null); then
    echo "$commenter_json" > "$TMPDIR_STANDUP/commenter_prs_raw.json"
  else
    touch "$TMPDIR_STANDUP/gh_fail_commenter_prs"
    echo '[]' > "$TMPDIR_STANDUP/commenter_prs_raw.json"
  fi
) &
COMMENTER_PRS_PID=$!

# Background: PRs awaiting user's review
(
  if awaiting_json=$(gh search prs --review-requested="$github_username" --state=open \
      --json number,title,url,repository,updatedAt,isDraft,author --limit 30 \
      --sort updated --order desc 2>/dev/null); then
    if [[ "$ACTIVITY_LOG" == "true" ]]; then
      echo "$awaiting_json" > "$TMPDIR_STANDUP/review_awaiting.json"
    fi
    echo "$awaiting_json" | python3 -c '
import json, sys
prs = json.load(sys.stdin)
if prs:
    print("PRs awaiting your review:")
    for pr in prs:
        repo_info = pr.get("repository", {})
        repo_name = repo_info.get("name", "unknown") if isinstance(repo_info, dict) else "unknown"
        draft = " (draft)" if pr.get("isDraft", False) else ""
        num = pr["number"]
        title = pr["title"]
        url = pr["url"]
        print(f"  #{num} [{repo_name}] {title}{draft}")
        print(f"    URL: {url}")
' 2>/dev/null || true
  else
    touch "$TMPDIR_STANDUP/gh_fail_review_awaiting"
  fi
) > "$TMPDIR_STANDUP/review_awaiting" &
REVIEW_AWAITING_PID=$!

# Background: PRs created in the window
(
  if created_json=$(gh search prs --author="$github_username" \
      --created="${CUTOFF_DATE}..${TODAY_DATE}" \
      --json number,title,url,state,createdAt,repository,isDraft \
      --limit 50 -- user:$SEARCH_OWNER 2>/dev/null); then
    echo "$created_json" | python3 "$SCRIPT_DIR/_standup-prs.py" created \
      > "$TMPDIR_STANDUP/prs_created" 2>/dev/null || true
    echo "$created_json" | python3 "$SCRIPT_DIR/_standup-prs.py" created-ids \
      > "$TMPDIR_STANDUP/pr_from_created" 2>/dev/null || true
  else
    touch "$TMPDIR_STANDUP/gh_fail_prs_created"
  fi
) &
PRS_CREATED_PID=$!

# Background: commits in the window
(
  if commits_json=$(gh search commits --author="$github_username" \
      --committer-date="${CUTOFF_DATE}..${TODAY_DATE}" \
      --json sha,commit,repository --limit 100 -- user:$SEARCH_OWNER 2>/dev/null); then
    if [[ "$ACTIVITY_LOG" == "true" ]]; then
      echo "$commits_json" > "$TMPDIR_STANDUP/commits_window.json"
    fi
    echo "$commits_json" | python3 -c '
import json, re, sys
commits = json.load(sys.stdin)
merge_pat = re.compile(r"Merge pull request #(\d+)")
merges = []
for c in commits:
    repo = (c.get("repository") or {}).get("name", "unknown")
    sha = (c.get("sha") or "")[:8]
    commit = c.get("commit") or {}
    author = commit.get("author") or {}
    date = author.get("date", "")
    msg = commit.get("message") or ""
    subject = msg.split("\n")[0]
    print(f"{repo} {sha} {date} {subject}")
    m = merge_pat.search(msg)
    if m:
        merges.append(f"{repo},{m.group(1)}")
with open(sys.argv[1], "w") as f:
    f.write("\n".join(merges))
    if merges:
        f.write("\n")
' "$TMPDIR_STANDUP/pr_from_merges" > "$TMPDIR_STANDUP/commits_window" 2>/dev/null || true
  else
    touch "$TMPDIR_STANDUP/gh_fail_commits_window"
  fi
) &
COMMITS_WINDOW_PID=$!

# Background: authored PRs per repo (batched — 5 concurrent)
# Includes unselected repos with in-window commit activity (G4/G6/D9) so
# their PRs surface too, not just their bare commit hashes.
pr_pids=()
for repo in "${PR_SCAN_REPOS[@]}"; do
  (
    : > "$TMPDIR_STANDUP/pr_ids_${repo}"
    if ! pr_data=$(gh pr list \
      --author "$github_username" \
      --state all \
      --limit 15 \
      --json number,title,createdAt,updatedAt,state,url,headRefName,mergedAt,reviewDecision,isDraft,reviewRequests \
      --repo "$SEARCH_OWNER/$repo" 2>/dev/null); then
      touch "$TMPDIR_STANDUP/gh_fail_authored_${repo}"
      pr_data=""
    fi

    if [[ "$ACTIVITY_LOG" == "true" && -n "$pr_data" ]]; then
      echo "$pr_data" > "$TMPDIR_STANDUP/pr_data_${repo}.json"
    fi

    if [[ -n "$pr_data" && "$pr_data" != "[]" ]]; then
      echo "$pr_data" | python3 -c '
import json, sys
from datetime import datetime, timezone
cutoff = datetime.fromtimestamp(int(sys.argv[1]), tz=timezone.utc)
repo = sys.argv[2]
ids_path = sys.argv[3]
prs = json.load(sys.stdin)
found = False
ids = []
for pr in prs:
    updated = datetime.fromisoformat(pr["updatedAt"].replace("Z", "+00:00"))
    if updated < cutoff:
        continue
    ids.append(str(pr["number"]))
    if not found:
        found = True
        print(f"PRs in {repo}:")
    state = pr["state"]
    rd = pr.get("reviewDecision", "") or "NONE"
    draft = pr.get("isDraft", False)
    branch = pr.get("headRefName", "")
    merged_at = pr.get("mergedAt", "") or ""
    if state == "MERGED":
        status = "MERGED"
    elif draft:
        status = "DRAFT"
    elif rd == "APPROVED":
        status = "APPROVED"
    elif rd == "CHANGES_REQUESTED":
        status = "CHANGES_REQUESTED"
    else:
        status = "OPENED"
    rr = pr.get("reviewRequests", []) or []
    reviewers = [r.get("login", "") or r.get("name", "") for r in rr if r.get("login") or r.get("name")]
    num = pr["number"]
    title = pr["title"]
    url = pr["url"]
    print(f"  #{num} | {status} | {title}")
    print(f"    URL: {url}")
    print(f"    BRANCH: {branch}")
    print(f"    REVIEW: {rd}")
    if reviewers:
        rev_str = ", ".join(reviewers)
        print(f"    REVIEWERS: {rev_str}")
    if merged_at:
        print(f"    MERGED_AT: {merged_at}")
with open(ids_path, "w") as f:
    f.write("\n".join(f"{repo},{i}" for i in ids))
    if ids:
        f.write("\n")
' "$CUTOFF_EPOCH" "$repo" "$TMPDIR_STANDUP/pr_ids_${repo}" 2>/dev/null || true
    fi
  ) > "$TMPDIR_STANDUP/prs_${repo}" &
  pr_pids+=($!)

  # Throttle: max 5 concurrent gh requests
  if (( ${#pr_pids[@]} >= 5 )); then
    wait "${pr_pids[0]}" 2>/dev/null || true
    pr_pids=("${pr_pids[@]:1}")
  fi
done

# Wait for all background jobs
wait "$GH_EVENTS_PID" 2>/dev/null || true
wait "$REVIEW_PRS_PID" 2>/dev/null || true
wait "$COMMENTER_PRS_PID" 2>/dev/null || true
wait "$REVIEW_AWAITING_PID" 2>/dev/null || true
wait "$PRS_CREATED_PID" 2>/dev/null || true
wait "$COMMITS_WINDOW_PID" 2>/dev/null || true
for pid in "${pr_pids[@]}"; do
  wait "$pid" 2>/dev/null || true
done

# Merge formal reviews + comment-only PRs (G8) now, before pr_targets below
# is assembled — pr_from_reviewed must exist by then.
review_merged=$(python3 "$SCRIPT_DIR/_standup-prs.py" reviewed \
  --reviewed "$TMPDIR_STANDUP/review_prs_raw.json" \
  --commenter "$TMPDIR_STANDUP/commenter_prs_raw.json" \
  --ids-out "$TMPDIR_STANDUP/pr_from_reviewed" 2>/dev/null || true)

# Collect results
gh_events_section=""
if [[ -s "$TMPDIR_STANDUP/gh_events" ]]; then
  gh_events_section="$(sed 's/^/  /' < "$TMPDIR_STANDUP/gh_events")"$'\n'
fi

authored_prs_section=""
for repo in "${PR_SCAN_REPOS[@]}"; do
  if [[ -s "$TMPDIR_STANDUP/prs_${repo}" ]]; then
    authored_prs_section+="$(cat "$TMPDIR_STANDUP/prs_${repo}")"$'\n'
  fi
done
prs_section="$authored_prs_section"

prs_created_section=""
if [[ -s "$TMPDIR_STANDUP/prs_created" ]]; then
  prs_created_section="$(cat "$TMPDIR_STANDUP/prs_created")"$'\n'
fi

commits_window_section=""
if [[ -s "$TMPDIR_STANDUP/commits_window" ]]; then
  commits_window_section="$(cat "$TMPDIR_STANDUP/commits_window")"$'\n'
fi

# ─── Per-PR detail (batched — 8 concurrent) ─────────────────────────────────

pr_targets_raw=""
for repo in "${PR_SCAN_REPOS[@]}"; do
  [[ -s "$TMPDIR_STANDUP/pr_ids_${repo}" ]] && pr_targets_raw+="$(cat "$TMPDIR_STANDUP/pr_ids_${repo}")"$'\n'
done
pr_targets_raw+="$(cat "$TMPDIR_STANDUP/pr_from_created")"$'\n'
pr_targets_raw+="$(cat "$TMPDIR_STANDUP/pr_from_reviewed")"$'\n'
pr_targets_raw+="$(cat "$TMPDIR_STANDUP/pr_from_merges")"$'\n'
pr_targets=$(echo "$pr_targets_raw" | grep -v '^$' | sort -u || true)

pr_detail_pids=()
while IFS=',' read -r d_repo d_num; do
  [[ -z "$d_repo" || -z "$d_num" ]] && continue
  (
    if pr_json=$(gh pr view "$d_num" -R "$SEARCH_OWNER/$d_repo" \
        --json author,createdAt,mergedAt,mergedBy,reviews,reviewRequests,statusCheckRollup,url,title,state,isDraft \
        2>/dev/null); then
      echo "$pr_json" > "$TMPDIR_STANDUP/prdetail_${d_repo}_${d_num}"
    else
      touch "$TMPDIR_STANDUP/gh_fail_prdetail_${d_repo}_${d_num}"
    fi
  ) &
  pr_detail_pids+=($!)

  # Throttle: max 8 concurrent gh requests
  if (( ${#pr_detail_pids[@]} >= 8 )); then
    wait "${pr_detail_pids[0]}" 2>/dev/null || true
    pr_detail_pids=("${pr_detail_pids[@]:1}")
  fi
done <<< "$pr_targets"

for pid in "${pr_detail_pids[@]}"; do
  wait "$pid" 2>/dev/null || true
done

pr_detail_section=""
while IFS=',' read -r d_repo d_num; do
  [[ -z "$d_repo" || -z "$d_num" ]] && continue
  detail_file="$TMPDIR_STANDUP/prdetail_${d_repo}_${d_num}"
  [[ -s "$detail_file" ]] || continue
  block=$(python3 "$SCRIPT_DIR/_standup-prs.py" detail "$d_repo" "$d_num" "$github_username" \
    --coworkers "$CLAUDE_DIR/coworkers-common.md" < "$detail_file" 2>/dev/null || true)
  [[ -n "$block" ]] && pr_detail_section+="$block"$'\n'
done <<< "$pr_targets"

# ─── Aggregate GitHub source status ─────────────────────────────────────────

gh_call_failures=()
for f in "$TMPDIR_STANDUP"/gh_fail_*; do
  [[ -e "$f" ]] || continue
  gh_call_failures+=("$(basename "$f" | sed 's/^gh_fail_//')")
done

if [[ "$GH_STATUS" == "failed" ]]; then
  gh_status_line="GitHub: failed (${GH_STATUS_REASON:-unreachable})"
elif [[ ${#gh_call_failures[@]} -gt 0 ]]; then
  gh_failed_list=$(IFS=,; echo "${gh_call_failures[*]}")
  gh_status_line="GitHub: ok ($GH_LOGIN) — degraded: $gh_failed_list failed"
else
  gh_status_line="GitHub: ok ($GH_LOGIN)"
fi

if [[ -n "$review_merged" ]]; then
  prs_section+="$review_merged"$'\n'
fi

if [[ -s "$TMPDIR_STANDUP/review_awaiting" ]]; then
  prs_section+=""$'\n'
  prs_section+="$(cat "$TMPDIR_STANDUP/review_awaiting")"$'\n'
fi

# ─── Extract referenced Jira ticket IDs ─────────────────────────────────────

all_text="$OUTPUT$commits_window_section$prs_created_section$pr_detail_section$unselected_commits_section"
jira_ids=$(echo "$all_text" | grep -oE '[A-Z][A-Z0-9]+-[0-9]+' | sort -u 2>/dev/null || true)

# ─── Jira: assigned + updated in window (background, runs alongside enrichment below) ─

JIRA_ASSIGNED_PID=""
if [[ -n "$JIRA_EMAIL" && -n "$JIRA_API_TOKEN" ]]; then
  info "Querying Jira for assigned tickets updated in window..."
  jira_cutoff_local=$(TZ=America/Toronto date -r "$CUTOFF_EPOCH" '+%Y-%m-%d %H:%M')
  (
    myself_resp=$(curl -sf -w '\n%{http_code}' -u "${JIRA_EMAIL}:${JIRA_API_TOKEN}" \
      "https://$JIRA_DOMAIN/rest/api/3/myself" 2>&1)
    myself_status="${myself_resp##*$'\n'}"
    myself_body="${myself_resp%$'\n'*}"
    if [[ "$myself_status" != "200" ]]; then
      echo "myself HTTP $myself_status" > "$TMPDIR_STANDUP/jira_assigned_fail"
      exit 0
    fi
    account_id=$(echo "$myself_body" | jq -r '.accountId // empty' 2>/dev/null || true)
    if [[ -z "$account_id" ]]; then
      echo "myself response had no accountId" > "$TMPDIR_STANDUP/jira_assigned_fail"
      exit 0
    fi
    echo "$account_id" > "$TMPDIR_STANDUP/jira_account_id"

    jql="assignee = currentUser() AND updated >= \"${jira_cutoff_local}\" ORDER BY updated DESC"
    payload=$(python3 -c '
import json, sys
print(json.dumps({
    "jql": sys.argv[1],
    "fields": ["summary", "status", "issuetype", "updated", "created", "comment"],
    "maxResults": 50,
}))
' "$jql")
    search_resp=$(curl -sf -w '\n%{http_code}' -u "${JIRA_EMAIL}:${JIRA_API_TOKEN}" \
      -X POST -H "Content-Type: application/json" \
      "https://$JIRA_DOMAIN/rest/api/3/search/jql" \
      -d "$payload" 2>&1)
    search_status="${search_resp##*$'\n'}"
    search_body="${search_resp%$'\n'*}"
    if [[ "$search_status" != "200" ]]; then
      echo "search HTTP $search_status" > "$TMPDIR_STANDUP/jira_assigned_fail"
      exit 0
    fi
    echo "$search_body" > "$TMPDIR_STANDUP/jira_assigned_raw"
  ) &
  JIRA_ASSIGNED_PID=$!
fi

# ─── Jira ticket name enrichment (referenced tickets, runs in parallel with the above) ─

jira_enriched=""
if [[ -n "$jira_ids" && -n "$JIRA_EMAIL" && -n "$JIRA_API_TOKEN" ]]; then
  info "Looking up Jira ticket names..."
  mkdir -p "$TMPDIR_STANDUP/jira"

  while IFS= read -r ticket_id; do
    [[ -z "$ticket_id" ]] && continue
    (
      summary=$(curl -sf -u "${JIRA_EMAIL}:${JIRA_API_TOKEN}" \
        "https://$JIRA_DOMAIN/rest/api/3/issue/${ticket_id}?fields=summary" \
        2>/dev/null | jq -r '.fields.summary // empty' 2>/dev/null || true)
      if [[ -n "$summary" ]]; then
        echo "${ticket_id}: ${summary}" > "$TMPDIR_STANDUP/jira/${ticket_id}"
      fi
    ) &
  done <<< "$jira_ids"
  wait

  for f in "$TMPDIR_STANDUP/jira"/*; do
    [[ -f "$f" ]] && jira_enriched+="$(cat "$f")"$'\n'
  done
fi

if [[ -n "$JIRA_ASSIGNED_PID" ]]; then
  wait "$JIRA_ASSIGNED_PID" 2>/dev/null || true
fi

# ─── Jira source status + assigned-in-window formatting ─────────────────────

jira_assigned_section=""
if [[ -z "$JIRA_EMAIL" || -z "$JIRA_API_TOKEN" ]]; then
  jira_status_line="Jira: not configured"
elif [[ -f "$TMPDIR_STANDUP/jira_assigned_fail" ]]; then
  jira_status_line="Jira: failed ($(cat "$TMPDIR_STANDUP/jira_assigned_fail"))"
elif [[ -f "$TMPDIR_STANDUP/jira_assigned_raw" ]]; then
  jira_status_line="Jira: ok"
  jira_assigned_section=$(python3 -c '
import json, sys
from datetime import datetime

def flatten(node):
    if isinstance(node, dict):
        if node.get("type") == "text":
            return node.get("text", "")
        parts = [flatten(c) for c in node.get("content", [])]
        text = " ".join(p for p in parts if p)
        return text + " " if node.get("type") == "paragraph" else text
    if isinstance(node, list):
        return " ".join(flatten(n) for n in node)
    return ""

account_id = open(sys.argv[1]).read().strip()
cutoff = datetime.fromisoformat(sys.argv[2].replace("Z", "+00:00"))
data = json.load(open(sys.argv[3]))

lines = []
for issue in data.get("issues", []):
    key = issue["key"]
    f = issue.get("fields", {})
    status = (f.get("status") or {}).get("name", "")
    issuetype = (f.get("issuetype") or {}).get("name", "")
    updated = f.get("updated", "")
    summary = f.get("summary", "")
    url = f"https://{sys.argv[4]}/browse/{key}"
    lines.append(f"{key} | {status} | {issuetype} | updated={updated} | {summary} | {url}")

    comments = ((f.get("comment") or {}).get("comments")) or []
    user_comments = []
    for c in comments:
        author_id = (c.get("author") or {}).get("accountId", "")
        if author_id != account_id:
            continue
        created = c.get("created", "")
        try:
            cdt = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            continue
        if cdt < cutoff:
            continue
        body_text = " ".join(flatten(c.get("body") or {}).split())[:300]
        user_comments.append(f"  comment {created}: {body_text}")

    if user_comments:
        lines.extend(user_comments)
    else:
        lines.append("  (no user activity in window: assignee only)")

print("\n".join(lines))
' "$TMPDIR_STANDUP/jira_account_id" "$CUTOFF_ISO" "$TMPDIR_STANDUP/jira_assigned_raw" "$JIRA_DOMAIN" 2>/dev/null || true)
else
  jira_status_line="Jira: failed (no response)"
fi

# ─── Slack: messages + blocker signals in window (via user token, optional) ──

slack_messages_section=""
slack_blocker_section=""
slack_mcp_queries_section=""

slack_window_days() {
  local epoch="$CUTOFF_EPOCH" today_epoch
  today_epoch=$(date -u '+%s')
  while (( epoch <= today_epoch )); do
    date -u -r "$epoch" '+%Y-%m-%d'
    epoch=$((epoch + 86400))
  done
}

slack_blocker_query() {
  echo "from:<@$1> after:$(date -u -r "$((CUTOFF_EPOCH - 86400))" '+%Y-%m-%d') blocked"
}

if [[ -n "$slack_user_id" && -n "$SLACK_USER_TOKEN" ]]; then
  info "Searching Slack for messages in window..."
  mkdir -p "$TMPDIR_STANDUP/slack"

  slack_day_pids=()
  day_count=0
  while IFS= read -r day_str; do
    (
      query="from:<@${slack_user_id}> on:${day_str}"
      encoded_query=$(python3 -c "import urllib.parse, sys; print(urllib.parse.quote(sys.argv[1]))" "$query")
      resp=$(curl -sf -H "Authorization: Bearer $SLACK_USER_TOKEN" \
        "https://slack.com/api/search.messages?query=${encoded_query}&sort=timestamp&count=50" \
        2>/dev/null || true)
      if [[ -n "$resp" ]] && echo "$resp" | jq -e '.ok == true' &>/dev/null; then
        echo "$resp" > "$TMPDIR_STANDUP/slack/day_${day_str}"
      else
        touch "$TMPDIR_STANDUP/slack_fail_${day_str}"
      fi
    ) &
    slack_day_pids+=($!)
    day_count=$((day_count + 1))
  done < <(slack_window_days)
  for pid in "${slack_day_pids[@]}"; do
    wait "$pid" 2>/dev/null || true
  done

  for f in "$TMPDIR_STANDUP/slack"/day_*; do
    [[ -f "$f" ]] || continue
    formatted=$(python3 -c '
import json, sys
data = json.load(open(sys.argv[1]))
for m in data.get("messages", {}).get("matches", []):
    ts = float(m.get("ts", 0))
    from datetime import datetime, timezone
    dt = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    channel = (m.get("channel") or {}).get("name", "unknown")
    text = " ".join((m.get("text") or "")[:200].split())
    permalink = m.get("permalink", "")
    print(f"{dt} #{channel}: {text}")
    if permalink:
        print(f"    {permalink}")
' "$f" 2>/dev/null || true)
    [[ -n "$formatted" ]] && slack_messages_section+="$formatted"$'\n'
  done

  if [[ "$day_count" -gt 0 ]]; then
    blocker_query=$(slack_blocker_query "$slack_user_id")
    blocker_encoded=$(python3 -c "import urllib.parse, sys; print(urllib.parse.quote(sys.argv[1]))" "$blocker_query")
    blocker_resp=$(curl -sf -H "Authorization: Bearer $SLACK_USER_TOKEN" \
      "https://slack.com/api/search.messages?query=${blocker_encoded}&sort=timestamp&count=50" \
      2>/dev/null || true)
    if [[ -n "$blocker_resp" ]] && echo "$blocker_resp" | jq -e '.ok == true' &>/dev/null; then
      slack_blocker_section=$(echo "$blocker_resp" | python3 -c '
import json, sys
from datetime import datetime, timezone
data = json.load(sys.stdin)
for m in data.get("messages", {}).get("matches", []):
    ts = float(m.get("ts", 0))
    dt = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    channel = (m.get("channel") or {}).get("name", "unknown")
    text = " ".join((m.get("text") or "")[:200].split())
    permalink = m.get("permalink", "")
    print(f"{dt} #{channel}: {text}")
    if permalink:
        print(f"    {permalink}")
' 2>/dev/null || true)
    fi
  fi

  slack_fail_count=0
  for f in "$TMPDIR_STANDUP"/slack_fail_*; do
    [[ -e "$f" ]] && slack_fail_count=$((slack_fail_count + 1))
  done
  if (( slack_fail_count > 0 )); then
    slack_status_line="Slack: degraded ($slack_fail_count day searches failed)"
  else
    slack_status_line="Slack: ok"
  fi
elif [[ -n "$slack_user_id" ]]; then
  while IFS= read -r day_str; do
    slack_mcp_queries_section+="from:<@${slack_user_id}> on:${day_str}"$'\n'
  done < <(slack_window_days)
  slack_mcp_queries_section+="$(slack_blocker_query "$slack_user_id")"$'\n'
  slack_status_line="Slack: not configured (no SLACK_USER_TOKEN in .env — Slack MCP queries emitted for the skill)"
else
  slack_status_line="Slack: not configured (slack_user_id and SLACK_USER_TOKEN both missing in .env)"
fi

# ─── Assemble the data payload ───────────────────────────────────────────────

DATA_PAYLOAD="=== Standup Data Collection ==="$'\n'
DATA_PAYLOAD+="Window start: $WINDOW_START_ISO"$'\n'
DATA_PAYLOAD+="Window end:   $WINDOW_END_ISO"$'\n'
DATA_PAYLOAD+="Covers:       $COVERS"$'\n'
DATA_PAYLOAD+="Header hint:  $HEADER_HINT"$'\n'
DATA_PAYLOAD+="Cutoff ISO:   $CUTOFF_ISO"$'\n'
DATA_PAYLOAD+="Cutoff epoch: $CUTOFF_EPOCH"$'\n'
DATA_PAYLOAD+="Author: $full_name <$email>"$'\n'
DATA_PAYLOAD+=""$'\n'

DATA_PAYLOAD+="=== Source Status ==="$'\n'
DATA_PAYLOAD+="$gh_status_line"$'\n'
DATA_PAYLOAD+="$jira_status_line"$'\n'
DATA_PAYLOAD+="$slack_status_line"$'\n'

if [[ -n "$OUTPUT" ]]; then
  DATA_PAYLOAD+="=== Commits & Work Per Repo ==="$'\n'
  DATA_PAYLOAD+="$OUTPUT"
else
  DATA_PAYLOAD+="=== No commit activity found in any repo ==="$'\n'
fi

if [[ -n "$unselected_commits_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Commits In Unselected Repos ==="$'\n'
  DATA_PAYLOAD+="$unselected_commits_section"
fi

if [[ -n "$prs_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Pull Requests ==="$'\n'
  DATA_PAYLOAD+="$prs_section"
fi

if [[ -n "$prs_created_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== PRs Created In Window ==="$'\n'
  DATA_PAYLOAD+="$prs_created_section"
fi

if [[ -n "$commits_window_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== GitHub Commits In Window ==="$'\n'
  DATA_PAYLOAD+="$commits_window_section"
fi

if [[ -n "$pr_detail_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== PR Detail ==="$'\n'
  DATA_PAYLOAD+="$pr_detail_section"
fi

if [[ -n "$blocker_text" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== User-Reported Blockers ==="$'\n'
  DATA_PAYLOAD+="$blocker_text"$'\n'
fi

if [[ -n "$jira_assigned_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Jira Assigned Updated In Window ==="$'\n'
  DATA_PAYLOAD+="$jira_assigned_section"$'\n'
fi

if [[ -n "$jira_enriched" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Referenced Jira Tickets ==="$'\n'
  DATA_PAYLOAD+="$jira_enriched"
elif [[ -n "$jira_ids" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Referenced Jira Tickets (IDs only — no Jira credentials in .env) ==="$'\n'
  DATA_PAYLOAD+="$jira_ids"$'\n'
fi

if [[ -n "$slack_messages_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Slack Messages In Window ==="$'\n'
  DATA_PAYLOAD+="$slack_messages_section"
fi

if [[ -n "$slack_blocker_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Slack Blocker Signals ==="$'\n'
  DATA_PAYLOAD+="$slack_blocker_section"$'\n'
fi

if [[ -n "$slack_mcp_queries_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Slack MCP Queries To Run ==="$'\n'
  DATA_PAYLOAD+="$slack_mcp_queries_section"
fi

if [[ -n "$gh_events_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== GitHub Events (raw, low signal) ==="$'\n'
  DATA_PAYLOAD+="$gh_events_section"
fi

# ─── Check if there's anything to summarize ──────────────────────────────────

if [[ -z "$OUTPUT" && -z "$unselected_commits_section" && -z "$prs_section" && -z "$gh_events_section" \
      && -z "$prs_created_section" && -z "$commits_window_section" && -z "$pr_detail_section" \
      && -z "$jira_assigned_section" && -z "$slack_messages_section" && -z "$slack_blocker_section" ]]; then
  echo ""
  warn "No activity found since $WINDOW_START_ISO"
  echo ""
  exit 0
fi

# ─── Print raw data for reference ────────────────────────────────────────────

echo "$DATA_PAYLOAD"
echo ""

# ─── Comprehensive Activity Log (--activity-log only) ──────────────────────

if [[ "$ACTIVITY_LOG" == "true" ]]; then
  python3 "$SCRIPT_DIR/_standup-activity-log.py" \
    --tmpdir "$TMPDIR_STANDUP" \
    --window-start "$WINDOW_START_ISO" \
    --window-end "$WINDOW_END_ISO" \
    --github-username "$github_username"
  echo ""

  # slack_blocker_section is a plain-text render of Slack search matches (no
  # secrets) — persisted so _standup-slack-draft.py can read it without a
  # second Slack call. Never echoes SLACK_USER_TOKEN.
  printf '%s' "$slack_blocker_section" > "$TMPDIR_STANDUP/activity_slack_blockers.txt"

  python3 "$SCRIPT_DIR/_standup-slack-draft.py" \
    --tmpdir "$TMPDIR_STANDUP" \
    --window-start "$WINDOW_START_ISO" \
    --window-end "$WINDOW_END_ISO" \
    --github-username "$github_username" \
    --header-hint "$HEADER_HINT" \
    --jira-domain "$JIRA_DOMAIN" \
    --coworkers "$CLAUDE_DIR/coworkers-common.md"
  echo ""
fi

# ─── Data-only mode: skip Claude handoff ────────────────────────────────────

if [[ "$DATA_ONLY" == "true" ]]; then
  exit 0
fi

# ─── Hand off to Claude for analysis ─────────────────────────────────────────

info "Handing off to Claude for standup generation..."

if ! command -v claude &>/dev/null; then
  error "Claude Code CLI not found. Install: npm install -g @anthropic-ai/claude-code"
  echo ""
  echo "Raw data is printed above — you can write the standup manually."
  exit 1
fi

echo "$DATA_PAYLOAD" | claude -p --no-session-persistence --tools "" "$(cat <<'PROMPT_EOF'
You are generating a daily standup update from pre-collected git and GitHub data.
All data has already been gathered — do NOT use any tools. Just analyze the data piped to stdin.

Produce TWO sections:

1. === Comprehensive Activity Log ===
Dense, exhaustive list of everything done. Include every commit (hash, subject, branch, time),
every PR (repo, number, title, state, URL), all uncommitted work, all GitHub events,
all Jira tickets referenced (extract IDs like PROJ-12345 from commit messages and branch names),
and cross-repo patterns. Include ticket IDs — this is for the user's own reference.

2. === Standup Summary ===
Brief, conversational standup update (30-50 seconds spoken). Rules:
- MUST NOT reference tickets by ID (use descriptions instead)
- Top-level bullets for major work themes, sub-bullets for details
- "Today:" section at the end
- No "Blockers:" section unless actual blockers exist
- Tone: natural, first-person, like speaking at standup
- Group related work narratively, not by repo
- Keep it concise — hit highlights that matter to the team

Here is the collected activity data:
PROMPT_EOF
)"
