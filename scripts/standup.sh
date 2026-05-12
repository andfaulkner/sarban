#!/usr/bin/env bash
# =============================================================================
# standup.sh — Gather git/GitHub activity, then hand off to Claude for summary
#
# Optimized workflow: bash does all data collection (commits, PRs, status),
# Claude only does analysis and standup generation.
#
# Usage:
#   ./scripts/standup.sh [day-name|N] [blocker text...]
#   ./scripts/standup.sh friday
#   ./scripts/standup.sh 3 blocked on API access
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CLAUDE_DIR="$ROOT_DIR/.claude"
SELECTED_REPOS="$CLAUDE_DIR/selected-repos.txt"
ENV_FILE="$ROOT_DIR/.env"
REPOS_DIR="$ROOT_DIR/repos"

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

while IFS= read -r line; do
  line="${line%%#*}"
  [[ -z "$line" || "$line" != *=* ]] && continue
  key="${line%%=*}"
  val="${line#*=}"
  val="${val#\"}" ; val="${val%\"}"
  val="${val#\'}" ; val="${val%\'}"
  case "$key" in
    full_name)        full_name="$val" ;;
    email)            email="$val" ;;
    github_username)  github_username="$val" ;;
  esac
done < "$ENV_FILE"

if [[ -z "$full_name" || -z "$email" || -z "$github_username" ]]; then
  error "Missing required .env values: full_name, email, github_username"
  exit 1
fi

# ─── Parse arguments ─────────────────────────────────────────────────────────

first_token="${1:-}"
blocker_text=""

resolve_day() {
  local name="$1"
  case "$name" in
    monday|mon)       echo "monday" ;;
    tuesday|tue|tues) echo "tuesday" ;;
    wednesday|wed)    echo "wednesday" ;;
    thursday|thu|thur|thurs) echo "thursday" ;;
    friday|fri)       echo "friday" ;;
    saturday|sat)     echo "saturday" ;;
    sunday|sun)       echo "sunday" ;;
    *)                return 1 ;;
  esac
}

token_lower="$(echo "$first_token" | tr '[:upper:]' '[:lower:]')"
target_day=""
days_back=""

if [[ -n "$token_lower" ]] && target_day=$(resolve_day "$token_lower" 2>/dev/null); then
  shift
  blocker_text="$*"
elif [[ "$token_lower" =~ ^[0-9]+$ && -n "$token_lower" ]]; then
  days_back="$token_lower"
  shift
  blocker_text="$*"
else
  blocker_text="${*:-}"
fi

# Compute cutoff epoch via python3 (handles all cases reliably)
read -r CUTOFF_EPOCH cutoff_day_name < <(TZ=America/New_York python3 -c "
import datetime
now = datetime.datetime.now()

target_day = '${target_day}'
days_back = '${days_back}'

weekday_map = {'monday':0,'tuesday':1,'wednesday':2,'thursday':3,'friday':4,'saturday':5,'sunday':6}
day_names = ['monday','tuesday','wednesday','thursday','friday','saturday','sunday']

if target_day:
    target = weekday_map[target_day]
    delta = (now.weekday() - target) % 7
    if delta == 0 and now.hour >= 9:
        delta = 0
    elif delta == 0:
        delta = 7
    d = now - datetime.timedelta(days=delta)
    cutoff = d.replace(hour=9, minute=0, second=0, microsecond=0)
elif days_back:
    d = now - datetime.timedelta(days=int(days_back))
    cutoff = d.replace(hour=9, minute=0, second=0, microsecond=0)
else:
    today_9am = now.replace(hour=9, minute=0, second=0, microsecond=0)
    cutoff = today_9am if now >= today_9am else today_9am - datetime.timedelta(days=1)

print(int(cutoff.timestamp()), day_names[cutoff.weekday()])
")

CUTOFF_GIT=$(date -r "$CUTOFF_EPOCH" '+%Y-%m-%dT%H:%M:%S%z')
CUTOFF_ISO=$(date -u -r "$CUTOFF_EPOCH" '+%Y-%m-%dT%H:%M:%SZ')
CUTOFF_HUMAN=$(TZ=America/New_York date -r "$CUTOFF_EPOCH" '+%A %B %d, %Y at %I:%M %p %Z')

info "Cutoff: ${BOLD}$CUTOFF_HUMAN${RESET}"
info "Author: $full_name <$email> / @$github_username"

# ─── Determine repos to scan ─────────────────────────────────────────────────

if [[ ! -f "$SELECTED_REPOS" ]]; then
  error "No selected-repos.txt found. Run ./cb setup first."
  exit 1
fi

QUALIFYING_REPOS=()
while IFS= read -r repo; do
  [[ -z "$repo" || "$repo" == "#"* ]] && continue
  repo_dir="$REPOS_DIR/$repo"
  [[ -d "$repo_dir/.git" ]] || continue
  QUALIFYING_REPOS+=("$repo")
done < "$SELECTED_REPOS"

info "Scanning ${#QUALIFYING_REPOS[@]} repos..."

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
  repo_dir="$REPOS_DIR/$repo"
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
    while IFS='|' read -r hash subject reltime refs; do
      [[ -z "$hash" ]] && continue
      [[ -n "${seen_hashes[$hash]+x}" ]] && continue
      seen_hashes["$hash"]=1
      has_activity=true
      commits_section+="    $hash - $subject ($reltime)"
      [[ -n "$refs" ]] && commits_section+=" [$refs]"
      commits_section+=$'\n'
    done < <(git -C "$repo_dir" log "$branch" \
      --since="$CUTOFF_GIT" \
      --author="$full_name" --author="$email" \
      --pretty=format:"%h|%s|%cr|%D" \
      --no-merges 2>/dev/null || true)
  done
  unset seen_hashes

  # Unpushed commits (ahead of upstream)
  unpushed=$(git -C "$repo_dir" log '@{u}..HEAD' \
    --pretty=format:"    %h - %s (%cr)" \
    --no-merges 2>/dev/null || true)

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

  if [[ "$has_activity" == "true" ]]; then
    repo_output="[$repo] (branch: $current_branch)"$'\n'
    if [[ ${#recent_branches[@]} -gt 0 ]]; then
      repo_output+="  Active branches: ${recent_branches[*]}"$'\n'
    fi
    if [[ -n "$commits_section" ]]; then
      repo_output+="  Commits:"$'\n'
      repo_output+="$commits_section"
    fi
    if [[ -n "$unpushed" ]]; then
      repo_output+="  Unpushed (ahead of upstream):"$'\n'
      repo_output+="$unpushed"$'\n'
    fi
    if [[ -n "$uncommitted_section" ]]; then
      repo_output+="$uncommitted_section"
    fi
    OUTPUT+="$repo_output"$'\n'
  fi
done

# ─── GitHub activity + PRs (parallelized) ────────────────────────────────────

info "Fetching GitHub activity and PRs..."

TMPDIR_STANDUP=$(mktemp -d "${TMPDIR:-/tmp}/standup.XXXXXX")
trap 'rm -rf "$TMPDIR_STANDUP"' EXIT

# Background: GitHub events
(
  gh api "/users/$github_username/events" --paginate \
    --jq ".[] | select(.created_at > \"$CUTOFF_ISO\") | \"\(.type) \(.repo.name) \(.created_at) \(.payload.action // \"\")\"" \
    2>/dev/null | head -100 > "$TMPDIR_STANDUP/gh_events" || true
) &
GH_EVENTS_PID=$!

# Background: PRs reviewed
(
  gh api graphql -f query="
{
  search(query: \"is:pr reviewed-by:$github_username updated:>$(date -u -r "$CUTOFF_EPOCH" '+%Y-%m-%d') org:cloudbeds\", type: ISSUE, first: 20) {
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
}" --jq '.data.search.nodes[] | "  #\(.number) [\(.state)] \(.title) (\(.repository.name)) — \(.url)"' \
    > "$TMPDIR_STANDUP/review_prs" 2>/dev/null || true
) &
REVIEW_PRS_PID=$!

# Background: authored PRs per repo (batched — 5 concurrent)
pr_pids=()
for repo in "${QUALIFYING_REPOS[@]}"; do
  (
    pr_data=$(gh pr list \
      --author "$github_username" \
      --state all \
      --limit 10 \
      --json number,title,createdAt,updatedAt,state,url \
      --repo "cloudbeds/$repo" 2>/dev/null || true)

    if [[ -n "$pr_data" && "$pr_data" != "[]" ]]; then
      echo "$pr_data" | python3 -c "
import json, sys
from datetime import datetime, timezone
cutoff = datetime.fromtimestamp($CUTOFF_EPOCH, tz=timezone.utc)
prs = json.load(sys.stdin)
results = []
for pr in prs:
    updated = datetime.fromisoformat(pr['updatedAt'].replace('Z', '+00:00'))
    if updated >= cutoff:
        results.append(f\"  #{pr['number']} [{pr['state']}] {pr['title']} — {pr['url']}\")
if results:
    print('PRs in $repo:')
    print('\n'.join(results))
" 2>/dev/null || true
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
for pid in "${pr_pids[@]}"; do
  wait "$pid" 2>/dev/null || true
done

# Collect results
gh_events_section=""
if [[ -s "$TMPDIR_STANDUP/gh_events" ]]; then
  gh_events_section="GitHub Events:"$'\n'
  gh_events_section+="$(sed 's/^/  /' < "$TMPDIR_STANDUP/gh_events")"$'\n'
fi

prs_section=""
for repo in "${QUALIFYING_REPOS[@]}"; do
  if [[ -s "$TMPDIR_STANDUP/prs_${repo}" ]]; then
    prs_section+="$(cat "$TMPDIR_STANDUP/prs_${repo}")"$'\n'
  fi
done

if [[ -s "$TMPDIR_STANDUP/review_prs" ]]; then
  prs_section+="PRs reviewed:"$'\n'
  prs_section+="$(cat "$TMPDIR_STANDUP/review_prs")"$'\n'
fi

# ─── Assemble the data payload ───────────────────────────────────────────────

DATA_PAYLOAD="=== Standup Data Collection ==="$'\n'
DATA_PAYLOAD+="Time window: since $CUTOFF_HUMAN"$'\n'
DATA_PAYLOAD+="Cutoff day: $cutoff_day_name"$'\n'
DATA_PAYLOAD+="Author: $full_name <$email>"$'\n'
DATA_PAYLOAD+=""$'\n'

if [[ -n "$OUTPUT" ]]; then
  DATA_PAYLOAD+="=== Commits & Work Per Repo ==="$'\n'
  DATA_PAYLOAD+="$OUTPUT"
else
  DATA_PAYLOAD+="=== No commit activity found in any repo ==="$'\n'
fi

if [[ -n "$prs_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== Pull Requests ==="$'\n'
  DATA_PAYLOAD+="$prs_section"
fi

if [[ -n "$gh_events_section" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="$gh_events_section"
fi

if [[ -n "$blocker_text" ]]; then
  DATA_PAYLOAD+=""$'\n'
  DATA_PAYLOAD+="=== User-Reported Blockers ==="$'\n'
  DATA_PAYLOAD+="$blocker_text"$'\n'
fi

# ─── Check if there's anything to summarize ──────────────────────────────────

if [[ -z "$OUTPUT" && -z "$prs_section" && -z "$gh_events_section" ]]; then
  echo ""
  warn "No activity found since $CUTOFF_HUMAN"
  echo ""
  exit 0
fi

# ─── Print raw data for reference ────────────────────────────────────────────

echo "$DATA_PAYLOAD"
echo ""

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
all Jira tickets referenced (extract IDs like PAYM-12345 from commit messages and branch names),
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
