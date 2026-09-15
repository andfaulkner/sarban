#!/usr/bin/env bash
# =============================================================================
# setup.sh — Configure the Cloudbeds workspace for this developer
#
# Scans the workspace for git repos, cross-references against the Cloudbeds
# GitHub org, and lets you pick which repos Claude should know about.
# Also handles .env setup and statusline configuration.
#
# Usage:
#   ./cb setup              # Interactive mode
#   ./cb setup --defaults   # Accept defaults (all mfd-*)
#   ./cb setup --all        # Include all Cloudbeds repos
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DIR="$(dirname "$SCRIPT_DIR")"
WORKSPACE="$(dirname "$SCRIPTS_DIR")"
CLAUDE_DIR="$WORKSPACE/.claude"
OUTPUT_FILE="$CLAUDE_DIR/local-repos.md"
ORG_NAME="cloudbeds"
GITHUB_HOST="github.com"

# Repos excluded from all lists (discovery, selection, cloning)
EXCLUDED_REPOS=("ai-workspace")

# Colors (disabled if not a terminal)
if [[ -t 1 ]]; then
  BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
  CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

# ─── Helpers ──────────────────────────────────────────────────────────────────

info()  { echo -e "${CYAN}▸${RESET} $*"; }
warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
error() { echo -e "${RED}✖${RESET} $*" >&2; }
ok()    { echo -e "${GREEN}✔${RESET} $*"; }

# ─── Phase 0: Environment setup ──────────────────────────────────────────────

setup_env() {
  local env_file="$WORKSPACE/.env"
  local env_example="$WORKSPACE/.env.example"

  [[ ! -f "$env_example" ]] && return

  # Load existing values for defaults (safe parsing, no source)
  local cur_full_name cur_email cur_github_username cur_slack_webhook_url
  if [[ -f "$env_file" ]]; then
    cur_full_name=$(grep '^full_name=' "$env_file" 2>/dev/null | cut -d= -f2-)
    cur_email=$(grep '^email=' "$env_file" 2>/dev/null | cut -d= -f2-)
    cur_github_username=$(grep '^github_username=' "$env_file" 2>/dev/null | cut -d= -f2-)
    cur_slack_webhook_url=$(grep '^slack_webhook_url=' "$env_file" 2>/dev/null | cut -d= -f2-)

    echo ""
    echo -e "${BOLD}Environment Configuration${RESET}"
    echo -e "${DIM}.env already exists — reconfigure?${RESET}"
    echo -n "  [y/N] > "
    local answer
    read -r answer
    case "$answer" in
      [Yy]*) ;;
      *) ok "Keeping existing .env"; return ;;
    esac
  else
    echo ""
    echo -e "${BOLD}Environment Configuration${RESET}"
    echo -e "${DIM}Setting up .env from template...${RESET}"
    echo ""
  fi

  # Auto-detect GitHub username if gh is available
  local detected_gh=""
  if command -v gh &>/dev/null && gh auth status &>/dev/null 2>&1; then
    detected_gh=$(gh api user --jq '.login' 2>/dev/null || true)
  fi

  # Auto-detect git user info
  local detected_name detected_email
  detected_name=$(git config user.name 2>/dev/null || true)
  detected_email=$(git config user.email 2>/dev/null || true)

  local name_default="${cur_full_name:-${detected_name:-}}"
  local email_default="${cur_email:-${detected_email:-}}"
  local gh_default="${cur_github_username:-${detected_gh:-}}"
  local slack_default="${cur_slack_webhook_url:-}"

  local new_full_name new_email new_github_username new_slack_webhook_url

  read -rp "  Full name [${name_default}]: " new_full_name
  new_full_name="${new_full_name:-${name_default}}"

  read -rp "  Email [${email_default}]: " new_email
  new_email="${new_email:-${email_default}}"

  read -rp "  GitHub username [${gh_default}]: " new_github_username
  new_github_username="${new_github_username:-${gh_default}}"

  read -rp "  Slack webhook URL (optional) [${slack_default}]: " new_slack_webhook_url
  new_slack_webhook_url="${new_slack_webhook_url:-${slack_default}}"

  cat > "$env_file" <<EOF
full_name=${new_full_name}
email=${new_email}
github_username=${new_github_username}
slack_webhook_url=${new_slack_webhook_url}
EOF

  ok "Saved .env"
}

# ─── Squad setup ───────────────────────────────────────────────────────────

setup_squad() {
  bash "$WORKSPACE/scripts/setup/setup-squad.sh"
}

# ─── Dependency checks ──────────────────────────────────────────────────────

check_dependencies() {
  if ! command -v git &>/dev/null; then
    error "git is required but not found"; exit 1
  fi
  if ! command -v gh &>/dev/null; then
    warn "gh CLI not found — skipping GitHub org verification"
    warn "Install: https://cli.github.com"
    GH_AVAILABLE=false
  elif ! gh auth status &>/dev/null 2>&1; then
    warn "gh CLI not authenticated — skipping GitHub org verification"
    warn "Run: gh auth login"
    GH_AVAILABLE=false
  else
    GH_AVAILABLE=true
  fi
}

# Ensure `pinchtab` CLI is installed globally. Claude Code's project-local
# `.mcp.json` entries invoke `pinchtab mcp` as a stdio subprocess, so the
# binary must be on PATH for browser automation MCP tools to work.
# Strips proxy env vars during npm install because Cloudbeds VPN proxy ports
# (localhost:60753 / :60759) are frequently unreachable and cause ECONNREFUSED.
install_pinchtab() {
  if command -v pinchtab &>/dev/null; then
    local version
    version=$(pinchtab --version 2>/dev/null | awk '{print $NF}')
    if [[ -n "$version" ]]; then
      ok "pinchtab $version already installed"
      return 0
    fi
    warn "pinchtab found on PATH but version probe failed — reinstalling"
  else
    info "pinchtab not found — installing browser automation MCP CLI"
  fi

  if ! command -v npm &>/dev/null; then
    warn "npm not found — skipping pinchtab install"
    warn "Install Node.js (with npm), then run: npm install -g pinchtab"
    return 0
  fi

  if env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
         -u ALL_PROXY -u all_proxy \
         npm install -g pinchtab &>/dev/null; then
    local version
    version=$(pinchtab --version 2>/dev/null | awk '{print $NF}')
    ok "pinchtab ${version:-installed}"
  else
    warn "Failed to install pinchtab — MCP browser automation will be unavailable"
    warn "Install manually with: npm install -g pinchtab"
  fi
}

# Extract repo owner/name from a git remote URL
# Handles both SSH and HTTPS formats
parse_remote() {
  local url="$1"
  echo "$url" | sed -E 's|.*github\.com[:/]||; s|\.git$||'
}

# ─── Shared: GitHub org repo list cache ─────────────────────────────────────

REPO_CACHE_DIR="$WORKSPACE/tmp"
REPO_CACHE_FILE="$REPO_CACHE_DIR/all-cloudbeds-repos.txt"
REPO_CACHE_MAX_AGE=600  # 10 minutes in seconds
REPO_CACHE_LOADED=false
declare -A ORG_REPO_SET=()  # repo_name → true (populated from cache)

# Fetch the org repo list from GitHub (or cache). Populates ORG_REPO_SET.
load_org_repo_list() {
  [[ "$REPO_CACHE_LOADED" == true ]] && return
  [[ "$GH_AVAILABLE" != true ]] && return

  mkdir -p "$REPO_CACHE_DIR"

  local use_cache=false
  local cache_age=0
  if [[ -f "$REPO_CACHE_FILE" ]]; then
    cache_age=$(( $(date +%s) - $(stat -f %m "$REPO_CACHE_FILE" 2>/dev/null || echo 0) ))
    [[ $cache_age -lt $REPO_CACHE_MAX_AGE ]] && use_cache=true
  fi

  local repo_data
  if [[ "$use_cache" == true ]]; then
    info "Using cached org repo list ($(( cache_age / 60 ))m old)"
    repo_data=$(<"$REPO_CACHE_FILE")
  else
    info "Fetching org repo list from GitHub..."
    repo_data=$(gh api --paginate "orgs/${ORG_NAME}/repos?sort=pushed&direction=desc&per_page=100" \
      --jq '.[] | "\(.name)\t\(.pushed_at)"' 2>&1) || {
      warn "Failed to fetch repo list from GitHub"
      if [[ -f "$REPO_CACHE_FILE" ]]; then
        warn "Falling back to stale cache"
        repo_data=$(<"$REPO_CACHE_FILE")
      else
        return
      fi
    }
    echo "$repo_data" > "$REPO_CACHE_FILE"
  fi

  # Populate lookup set
  while IFS=$'\t' read -r name _; do
    [[ -n "$name" ]] && ORG_REPO_SET["$name"]=true
  done <<< "$repo_data"

  REPO_CACHE_LOADED=true
}

# ─── Phase 1: Discovery ──────────────────────────────────────────────────────

# shellcheck source=_repo-utils.sh
source "$SCRIPT_DIR/_repo-utils.sh"

# Initialized empty (`=()`) so that `${#NAME[@]}` is safely 0 under
# `set -u` even before any writes — bash treats an unassigned associative
# array as an unbound variable.
declare -A DIR_REMOTE=()       # dirname → "owner/repo" or ""
declare -A DIR_REPO_NAME=()    # dirname → repo name only
declare -A DIR_IS_GITHUB=()    # dirname → true/false
declare -A DIR_IS_ORG=()       # dirname → true/false/unknown
declare -A DIR_DESCRIPTION=()  # dirname → one-line description
declare -A DIR_PATH=()         # dirname → absolute filesystem path
declare -A DIR_IS_WORKTREE=()  # dirname → true (only set for worktree entries)
declare -A REPO_PRIMARY=()     # repo_name → primary dirname
declare -a BACKUP_DIRS=()
declare -a NON_GIT_DIRS=()
declare -a NON_GITHUB_DIRS=()

# _record_repo DIRNAME ABS_PATH
#
# Shared inner loop for every discovery source. Given a basename (used as
# the workspace's repo identifier) and an absolute path on disk, populates
# the DIR_* dictionaries.
#
# Returns 0 if the entry was recorded, 1 if it was skipped (already-seen
# dirname collision, excluded, or non-git). Callers increment their own
# per-source counter on a 0 return.
_record_repo() {
  local dirname="$1"
  local abs_path="$2"

  # Skip hidden dirs and the .claude directory itself
  [[ "$dirname" == .* ]] && return 1

  # Skip globally excluded repos (e.g. ai-workspace itself)
  local ex
  for ex in "${EXCLUDED_REPOS[@]}"; do
    [[ "$dirname" == "$ex" ]] && return 1
  done

  # Collision: keep first-seen, warn about the dropped one
  if [[ -n "${DIR_PATH[$dirname]:-}" ]]; then
    warn "Duplicate basename '$dirname': keeping ${DIR_PATH[$dirname]}, ignoring $abs_path"
    return 1
  fi

  if ! is_git_repo "$abs_path"; then
    NON_GIT_DIRS+=("$dirname")
    return 1
  fi

  local remote_url
  remote_url="$(git -C "$abs_path" remote get-url origin 2>/dev/null || echo "")"

  if [[ -z "$remote_url" ]]; then
    NON_GIT_DIRS+=("$dirname")
    return 1
  fi

  DIR_PATH["$dirname"]="$abs_path"

  if [[ "$remote_url" == *"$GITHUB_HOST"* ]]; then
    local full_path
    full_path="$(parse_remote "$remote_url")"
    local owner="${full_path%%/*}"
    local repo_name="${full_path##*/}"

    DIR_REMOTE["$dirname"]="$full_path"
    DIR_REPO_NAME["$dirname"]="$repo_name"
    DIR_IS_GITHUB["$dirname"]=true

    if [[ "$owner" == "$ORG_NAME" ]]; then
      DIR_IS_ORG["$dirname"]=true
    else
      DIR_IS_ORG["$dirname"]=false
      NON_GITHUB_DIRS+=("$dirname")
    fi
  else
    # Non-GitHub remote (Bitbucket, GitLab, etc.)
    DIR_REMOTE["$dirname"]="$remote_url"
    DIR_REPO_NAME["$dirname"]="$dirname"
    DIR_IS_GITHUB["$dirname"]=false
    DIR_IS_ORG["$dirname"]=false
    NON_GITHUB_DIRS+=("$dirname")
  fi
  return 0
}

# discover_from_repos_dir
#
# Original behavior: glob $WORKSPACE/repos/*/ for immediate-child git repos.
discover_from_repos_dir() {
  info "Scanning ${WORKSPACE}/repos for git repositories..."

  local count=0
  for dir in "$WORKSPACE"/repos/*/; do
    [[ ! -d "$dir" ]] && continue
    local dirname abs_path
    dirname="$(basename "$dir")"
    abs_path="${dir%/}"
    _record_repo "$dirname" "$abs_path" && count=$((count + 1))
  done

  info "Found ${count} git repositories under repos/"
}

# discover_from_external
#
# Reads $REPO_EXTERNAL_FILE (no default — must be set; hard-fails when
# external is the only source, warns and skips in a hybrid source list),
# filters by REPO_EXTERNAL_TYPES (default "repo,wt"), REPO_EXTERNAL_INCLUDE
# regex, and REPO_EXTERNAL_EXCLUDE regex, and registers each matching
# path as a discoverable repo.
#
# File format (handled by parse_external_row):
#   - Bare absolute or `~`-rooted paths are treated as `repo` rows.
#   - Typed rows "<type><TAB><path>" (with optional leading whitespace
#     padding on the type) carry a category. Default-allowed types:
#     `repo` and `wt`.
#   - Blank lines, comments (#...), and unparseable lines (stats headers
#     like "1041 repos · 27 worktrees") are silently skipped.
#
# Worktree (`wt`) rows get parent-prefixed identifiers
# (mfd-common.worktrees/feat-x → mfd-common-wt-feat-x) so branch-name
# collisions across repos can't clobber each other.
#
# Compatible producers: anything that writes the format above. The
# `goto-repo` shell helper's cache at ~/.cache/g-repos.cache is one
# example — point REPO_EXTERNAL_FILE at it directly.
discover_from_external() {
  local file_path="${REPO_EXTERNAL_FILE:-}"
  local types="${REPO_EXTERNAL_TYPES:-repo,wt}"
  local include_re="${REPO_EXTERNAL_INCLUDE:-}"
  local exclude_re="${REPO_EXTERNAL_EXCLUDE:-}"
  local sources_trimmed="${REPO_SOURCES:-}"
  sources_trimmed="${sources_trimmed#"${sources_trimmed%%[![:space:]]*}"}"
  sources_trimmed="${sources_trimmed%"${sources_trimmed##*[![:space:]]}"}"

  # REPO_EXTERNAL_FILE has no default — there's no canonical place to put
  # an external index inside the workspace. Users either point at their
  # own tool's output (~/.cache/g-repos.cache, etc.) or curate a file
  # somewhere they own.
  if [[ -z "$file_path" ]]; then
    if [[ ",$sources_trimmed," == ",external," ]]; then
      error "REPO_SOURCES=external requires REPO_EXTERNAL_FILE to be set."
      error "  Set it in .env to an absolute path (or ~/...) of an index file"
      error "  containing absolute paths (one per line) or <type><TAB><path> rows."
      error "  Example: REPO_EXTERNAL_FILE=~/.cache/g-repos.cache"
      return 1
    fi
    warn "REPO_EXTERNAL_FILE not set (skipping external source)"
    return 0
  fi

  # Expand leading ~ in the resolved path
  file_path="${file_path/#\~/$HOME}"

  if [[ ! -f "$file_path" ]]; then
    # Hard-fail only if external is the only source; otherwise just skip
    if [[ ",$sources_trimmed," == ",external," ]]; then
      error "External repo index not found at $file_path."
      error "  Check REPO_EXTERNAL_FILE points at a real file, or create it"
      error "  (one absolute path per line, or <type><TAB><path> rows)."
      return 1
    fi
    warn "External repo index not found at $file_path (skipping external source)"
    return 0
  fi

  info "Reading external index: $file_path (types=$types)"

  # Type filter as set lookup
  declare -A type_set=()
  local t
  IFS=',' read -ra _types_arr <<< "$types"
  for t in "${_types_arr[@]}"; do
    t="${t#"${t%%[![:space:]]*}"}"; t="${t%"${t##*[![:space:]]}"}"
    [[ -n "$t" ]] && type_set["$t"]=1
  done

  local count=0 skipped=0 line
  while IFS= read -r line; do
    local parsed
    parsed="$(parse_external_row "$line")" || continue
    local row_type="${parsed%%$'\t'*}"
    local abs_path="${parsed#*$'\t'}"

    # Expand ~ in the path itself (parse_external_row preserves it verbatim)
    abs_path="${abs_path/#\~/$HOME}"

    # Type filter
    [[ -n "${type_set[$row_type]:-}" ]] || { skipped=$((skipped + 1)); continue; }

    # Hardcoded skip: paths under workspace itself or under ~/.claude.
    # The trailing slash matters — without it, "$WORKSPACE"* would also
    # match siblings of the workspace dir (e.g. /home/u/work-other when
    # WORKSPACE is /home/u/work).
    [[ "$abs_path" == "$WORKSPACE/"* ]] && { skipped=$((skipped + 1)); continue; }
    [[ "$abs_path" == "$HOME/.claude/"* ]] && { skipped=$((skipped + 1)); continue; }

    # User-configured regex filters
    if [[ -n "$include_re" ]] && ! [[ "$abs_path" =~ $include_re ]]; then
      skipped=$((skipped + 1)); continue
    fi
    if [[ -n "$exclude_re" ]] && [[ "$abs_path" =~ $exclude_re ]]; then
      skipped=$((skipped + 1)); continue
    fi

    # Verify the path exists (paths-file mode used to warn loudly here;
    # for external mode, missing paths in a typed cache are common — the
    # cache may list paths that have since been deleted — so we just
    # count them as skipped).
    if [[ ! -d "$abs_path" ]]; then
      skipped=$((skipped + 1)); continue
    fi

    # Derive identifier (worktrees get parent-wt-branch)
    local dirname
    if [[ "$row_type" == "wt" ]]; then
      dirname="$(derive_worktree_id "$abs_path")"
    else
      dirname="$(basename "$abs_path")"
    fi

    if _record_repo "$dirname" "$abs_path"; then
      count=$((count + 1))
      [[ "$row_type" == "wt" ]] && DIR_IS_WORKTREE["$dirname"]=true
    fi
  done < "$file_path"

  info "Found ${count} git repositories from external index (${skipped} filtered/skipped)"
}

# discover_repos
#
# Source-aware dispatcher. Reads REPO_SOURCES (CSV; default "repos") and
# invokes the matching discover_from_* function for each entry, in order.
# When the same basename appears in multiple sources, the first source
# wins (collision warned by _record_repo).
discover_repos() {
  : "${REPO_SOURCES:=repos}"

  local IFS=','
  local -a sources=()
  read -ra sources <<< "$REPO_SOURCES"
  IFS=$' \t\n'

  local s
  for s in "${sources[@]}"; do
    # Trim whitespace
    s="${s#"${s%%[![:space:]]*}"}"; s="${s%"${s##*[![:space:]]}"}"
    [[ -z "$s" ]] && continue
    case "$s" in
      repos)    discover_from_repos_dir ;;
      external) discover_from_external ;;
      *)        warn "Unknown REPO_SOURCES entry: '$s' (skipping)" ;;
    esac
  done

  info "Total: ${#DIR_PATH[@]} git repositories across sources [$REPO_SOURCES]"
}

# ─── Phase 2: Verify org membership via gh API ───────────────────────────────

verify_github_repos() {
  [[ "$GH_AVAILABLE" != true ]] && return

  # Load the org repo list (uses cache if fresh)
  load_org_repo_list
  [[ "$REPO_CACHE_LOADED" != true ]] && return

  info "Verifying repositories against ${ORG_NAME} GitHub org..."
  local verified=0 total=0

  for dirname in "${!DIR_IS_GITHUB[@]}"; do
    [[ "${DIR_IS_GITHUB[$dirname]}" != true ]] && continue
    [[ "${DIR_IS_ORG[$dirname]}" != true ]] && continue
    total=$((total + 1))

    local repo_name="${DIR_REPO_NAME[$dirname]}"
    if [[ "${ORG_REPO_SET[$repo_name]:-}" == true ]]; then
      DIR_IS_ORG["$dirname"]=true
      verified=$((verified + 1))
    else
      DIR_IS_ORG["$dirname"]=false
    fi
  done

  ok "Verified ${verified}/${total} repos exist in ${ORG_NAME} org"
}

# ─── Phase 3: Detect backups/duplicates ───────────────────────────────────────

detect_backups() {
  # Group directories by their resolved repo name
  declare -A repo_dirs  # repo_name → space-separated dirnames

  for dirname in "${!DIR_REPO_NAME[@]}"; do
    local repo_name="${DIR_REPO_NAME[$dirname]}"
    if [[ -n "${repo_dirs[$repo_name]:-}" ]]; then
      repo_dirs["$repo_name"]+=" $dirname"
    else
      repo_dirs["$repo_name"]="$dirname"
    fi
  done

  # For each repo with multiple directories, pick primary
  for repo_name in "${!repo_dirs[@]}"; do
    local dirs=(${repo_dirs[$repo_name]})
    if [[ ${#dirs[@]} -eq 1 ]]; then
      REPO_PRIMARY["$repo_name"]="${dirs[0]}"
      continue
    fi

    # Primary = directory whose basename matches repo name exactly
    local found_primary=false
    for d in "${dirs[@]}"; do
      if [[ "$d" == "$repo_name" ]]; then
        REPO_PRIMARY["$repo_name"]="$d"
        found_primary=true
      else
        BACKUP_DIRS+=("$d")
      fi
    done

    # If no exact match, pick the shortest name as primary
    if [[ "$found_primary" == false ]]; then
      local shortest="${dirs[0]}"
      for d in "${dirs[@]}"; do
        if [[ ${#d} -lt ${#shortest} ]]; then
          shortest="$d"
        fi
      done
      REPO_PRIMARY["$repo_name"]="$shortest"
      for d in "${dirs[@]}"; do
        [[ "$d" != "$shortest" ]] && BACKUP_DIRS+=("$d")
      done
    fi
  done

  # Also flag directories with backup-like suffixes
  for dirname in "${!DIR_REPO_NAME[@]}"; do
    if [[ "$dirname" =~ (-bk|-backup|-old|-copy|-20[0-9]{2}-)[^/]*$ ]] && \
       ! printf '%s\n' "${BACKUP_DIRS[@]}" | grep -qx "$dirname" 2>/dev/null; then
      BACKUP_DIRS+=("$dirname")
    fi
  done

  if [[ ${#BACKUP_DIRS[@]} -gt 0 ]]; then
    info "Detected ${#BACKUP_DIRS[@]} backup/duplicate directories"
  fi
}

# ─── Phase 4: Extract descriptions ───────────────────────────────────────────

extract_description() {
  local dir="${DIR_PATH[$1]:-$WORKSPACE/repos/$1}"
  local desc=""

  # Try CLAUDE.md first — get first meaningful paragraph
  if [[ -f "$dir/CLAUDE.md" ]]; then
    desc=$(awk '
      /^## /{
        if (found) exit
        found=1
        next
      }
      found && /^[A-Za-z]/ { print; exit }
    ' "$dir/CLAUDE.md" 2>/dev/null | head -c 150)
  fi

  # Fall back to package.json description
  if [[ -z "$desc" && -f "$dir/package.json" ]]; then
    desc=$(grep -o '"description"[[:space:]]*:[[:space:]]*"[^"]*"' "$dir/package.json" 2>/dev/null \
      | head -1 | sed 's/"description"[[:space:]]*:[[:space:]]*"//; s/"$//' | head -c 150 || true)
  fi

  # Fall back to README.md first paragraph
  if [[ -z "$desc" && -f "$dir/README.md" ]]; then
    desc=$(awk '/^[A-Za-z]/{print; exit}' "$dir/README.md" 2>/dev/null | head -c 150)
  fi

  echo "${desc:-No description available}"
}

# ─── Phase 5: Interactive selection ───────────────────────────────────────────

declare -a SELECTED_REPOS=()
declare -A PREVIOUS_SELECTED=()  # repos from existing local-repos.md

# Read previously selected repos from existing local-repos.md
load_previous_selections() {
  [[ ! -f "$OUTPUT_FILE" ]] && return

  # Parse the markdown table: lines starting with "| `dirname/`"
  while IFS= read -r line; do
    local dirname
    dirname=$(echo "$line" | sed -n 's/^| `\([^/]*\)\/`.*/\1/p')
    [[ -n "$dirname" ]] && PREVIOUS_SELECTED["$dirname"]=true
  done < "$OUTPUT_FILE"

  if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
    info "Found ${#PREVIOUS_SELECTED[@]} previously selected repos in local-repos.md"
  fi
}

interactive_select() {
  local mode="${1:-interactive}"

  # Build candidate list: org repos that aren't backups
  declare -a candidates=()
  declare -A is_backup
  for b in "${BACKUP_DIRS[@]}"; do is_backup["$b"]=true; done

  for dirname in $(echo "${!DIR_REPO_NAME[@]}" | tr ' ' '\n' | sort); do
    [[ "${is_backup[$dirname]:-}" == true ]] && continue
    candidates+=("$dirname")
  done

  # Determine defaults: use previous selections if available, otherwise all mfd-*
  declare -A default_selected
  if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
    for c in "${candidates[@]}"; do
      [[ "${PREVIOUS_SELECTED[$c]:-}" == true ]] && default_selected["$c"]=true
    done
  else
    for c in "${candidates[@]}"; do
      if [[ "$c" == mfd || "$c" == mfd-* ]]; then
        default_selected["$c"]=true
      fi
    done
  fi

  if [[ "$mode" == "defaults" ]]; then
    for c in "${candidates[@]}"; do
      [[ "${default_selected[$c]:-}" == true ]] && SELECTED_REPOS+=("$c")
    done
    ok "Using defaults: ${#SELECTED_REPOS[@]} repos selected"
    return
  fi

  if [[ "$mode" == "all" ]]; then
    SELECTED_REPOS=("${candidates[@]}")
    ok "Including all ${#SELECTED_REPOS[@]} repos"
    return
  fi

  # Extract descriptions for all candidates up front
  for c in "${candidates[@]}"; do
    DIR_DESCRIPTION["$c"]="$(extract_description "$c")"
  done

  # Use gum if available (native checkbox support), otherwise bash loop selector
  if command -v gum &>/dev/null; then
    select_with_gum candidates default_selected
  else
    select_with_bash candidates default_selected
  fi
}

select_with_gum() {
  local -n _candidates=$1
  local -n _defaults=$2

  echo ""
  echo -e "${BOLD}Select repositories to include in local context:${RESET}"
  if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
    echo -e "${DIM}(restored from previous run — space to toggle, enter to confirm)${RESET}"
  else
    echo -e "${DIM}(mfd-* repos pre-selected — space to toggle, enter to confirm)${RESET}"
  fi
  echo ""

  local args=()
  local selected_args=()
  for c in "${_candidates[@]}"; do
    local label
    label=$(printf "%-35s %s" "$c" "${DIR_DESCRIPTION[$c]:0:80}")
    args+=("$label")
    [[ "${_defaults[$c]:-}" == true ]] && selected_args+=(--selected "$label")
  done

  local result
  result=$(printf '%s\n' "${args[@]}" | gum choose --no-limit "${selected_args[@]}") || true

  if [[ -z "$result" ]]; then
    warn "No repos selected, using defaults"
    for c in "${_candidates[@]}"; do
      [[ "${_defaults[$c]:-}" == true ]] && SELECTED_REPOS+=("$c")
    done
    return
  fi

  while IFS= read -r line; do
    SELECTED_REPOS+=("$(echo "$line" | awk '{print $1}')")
  done <<< "$result"
  ok "Selected ${#SELECTED_REPOS[@]} repos"
}

select_with_bash() {
  local -n _candidates=$1
  local -n _defaults=$2

  # Initialize toggle state from defaults
  declare -A toggled
  for c in "${_candidates[@]}"; do
    [[ "${_defaults[$c]:-}" == true ]] && toggled["$c"]=true
  done

  local cursor=0
  local num_items=${#_candidates[@]}
  local rendered=false

  # Header + blank + items + blank + footer = total lines to redraw
  # header: 2 lines, blank: 1, items: num_items, blank: 1, footer: 2
  local total_lines=$((num_items + 6))

  # Save terminal settings and switch to raw mode for single-keypress reading
  local saved_stty
  saved_stty=$(stty -g </dev/tty 2>/dev/null)

  tui_cleanup() {
    stty "$saved_stty" </dev/tty 2>/dev/null
    tput cnorm 2>/dev/null  # restore cursor
  }
  trap tui_cleanup EXIT INT TERM

  tput civis 2>/dev/null  # hide cursor

  render() {
    local selected_count=0
    for c in "${_candidates[@]}"; do
      [[ "${toggled[$c]:-}" == true ]] && selected_count=$((selected_count + 1))
    done

    # On re-render, move cursor up to overwrite previous output
    if [[ "$rendered" == true ]]; then
      printf '\033[%dA\r' "$total_lines"
    fi

    # Header (2 lines)
    printf '\033[K\033[1m%s\033[0m\n' "Select repositories to include in local context:"
    if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
      printf '\033[K\033[2m%s\033[0m\n' "(restored from previous run)"
    else
      printf '\033[K\033[2m%s\033[0m\n' "(mfd-* repos pre-selected)"
    fi
    printf '\033[K\n'

    # List items
    local i=0
    for c in "${_candidates[@]}"; do
      printf '\033[K'
      local check=" "
      [[ "${toggled[$c]:-}" == true ]] && check="x"
      local desc="${DIR_DESCRIPTION[$c]:0:55}"

      if [[ $i -eq $cursor ]]; then
        # Highlighted row: reverse video
        printf ' \033[7m [%s] %-35s %s \033[0m\n' "$check" "$c" "$desc"
      else
        printf '  [%s] %-35s \033[2m%s\033[0m\n' "$check" "$c" "$desc"
      fi
      i=$((i + 1))
    done

    # Footer
    printf '\033[K\n'
    printf '\033[K  \033[2m%d/%d selected\033[0m\n' "$selected_count" "$num_items"
    printf '\033[K  \033[2m↑↓ navigate · Space toggle · a all · n none · m mfd-* · Enter confirm\033[0m\n'

    rendered=true
  }

  render

  # Main input loop — read raw keypresses from /dev/tty
  while true; do
    local key
    IFS= read -rsn1 key </dev/tty

    case "$key" in
      $'\x1b')  # Escape sequence (arrow keys send ESC [ A/B)
        local seq
        IFS= read -rsn2 -t 0.1 seq </dev/tty || true
        case "$seq" in
          '[A')  cursor=$(( (cursor - 1 + num_items) % num_items )) ;;  # Up
          '[B')  cursor=$(( (cursor + 1) % num_items )) ;;              # Down
        esac
        ;;
      ' ')  # Space — toggle highlighted item
        local target="${_candidates[$cursor]}"
        if [[ "${toggled[$target]:-}" == true ]]; then
          unset "toggled[$target]"
        else
          toggled["$target"]=true
        fi
        ;;
      a)  for c in "${_candidates[@]}"; do toggled["$c"]=true; done ;;
      n)  toggled=() ;;
      m)
        toggled=()
        for c in "${_candidates[@]}"; do
          [[ "$c" == mfd || "$c" == mfd-* ]] && toggled["$c"]=true
        done
        ;;
      '')  # Enter — confirm
        break
        ;;
    esac

    render
  done

  # Restore terminal
  tui_cleanup
  trap - EXIT INT TERM
  echo ""

  # Collect final selections
  for c in "${_candidates[@]}"; do
    [[ "${toggled[$c]:-}" == true ]] && SELECTED_REPOS+=("$c")
  done
  ok "Selected ${#SELECTED_REPOS[@]} repos"
}

# ─── Phase 6: Prompt for custom repos ────────────────────────────────────────

prompt_custom_repos() {
  local mode="${1:-interactive}"
  [[ "$mode" != "interactive" ]] && return

  echo ""
  echo -e "${BOLD}Add custom directories?${RESET}"
  echo -e "${DIM}Enter directory names (relative to workspace) separated by spaces, or Enter to skip:${RESET}"
  echo -n "> "

  local input
  read -r input
  [[ -z "$input" ]] && return

  for dirname in $input; do
    if [[ -n "${DIR_PATH[$dirname]:-}" ]]; then
      SELECTED_REPOS+=("$dirname")
      ok "Added $dirname"
    else
      warn "Repo not found in any source: $dirname (skipping)"
    fi
  done
}

# ─── Phase 7: Generate output ────────────────────────────────────────────────

generate_context_file() {
  info "Generating ${OUTPUT_FILE}..."

  local date_str
  date_str="$(date '+%Y-%m-%d %H:%M')"

  {
    cat <<EOF
# Local Repository Context

> Auto-generated by \`./cb setup\` on ${date_str}
> Re-run \`./cb setup\` to update after cloning new repos.

## Active Repositories

These are the repositories this developer works with locally. For detailed guidance
on any repo, read its individual CLAUDE.md file (e.g., \`mfd-common/CLAUDE.md\`).

| Directory | Org Repo | Description | CLAUDE.md |
|-----------|----------|-------------|-----------|
EOF

    # Sort selected repos
    local sorted
    sorted=$(printf '%s\n' "${SELECTED_REPOS[@]}" | sort)

    while IFS= read -r dirname; do
      [[ -z "$dirname" ]] && continue
      local desc="${DIR_DESCRIPTION[$dirname]:-$(extract_description "$dirname")}"
      local remote="${DIR_REMOTE[$dirname]:-local only}"
      local has_claude="No"
      [[ -f "${DIR_PATH[$dirname]:-}/CLAUDE.md" ]] && has_claude="Yes"

      # Format org repo column
      local org_col
      if [[ "${DIR_IS_ORG[$dirname]:-}" == true ]]; then
        org_col="${ORG_NAME}/${DIR_REPO_NAME[$dirname]}"
      elif [[ "${DIR_IS_GITHUB[$dirname]:-}" == true ]]; then
        org_col="${DIR_REMOTE[$dirname]}"
      else
        org_col="—"
      fi

      printf "| \`%s/\` | %s | %s | %s |\n" "$dirname" "$org_col" "${desc:0:100}" "$has_claude"
    done <<< "$sorted"

    # Backup directories
    if [[ ${#BACKUP_DIRS[@]} -gt 0 ]]; then
      echo ""
      echo "## Backup/Duplicate Directories (excluded)"
      echo ""
      echo "These directories point to the same remote as a primary directory above:"
      echo ""
      for b in "${BACKUP_DIRS[@]}"; do
        local repo_name="${DIR_REPO_NAME[$b]:-unknown}"
        echo "- \`${b}/\` — duplicate of ${repo_name}"
      done
    fi

    # Non-git directories
    if [[ ${#NON_GIT_DIRS[@]} -gt 0 ]]; then
      echo ""
      echo "## Non-Git Directories (informational)"
      echo ""
      for d in "${NON_GIT_DIRS[@]}"; do
        echo "- \`${d}/\`"
      done
    fi

  } > "$OUTPUT_FILE"

  ok "Generated ${OUTPUT_FILE}"
  echo ""
  echo -e "  ${DIM}${#SELECTED_REPOS[@]} repos documented${RESET}"
  echo -e "  ${DIM}Re-run this script any time to update.${RESET}"
}

# ─── Phase 8: Generate plain repo list ────────────────────────────────────────

generate_repo_list() {
  local list_file="$CLAUDE_DIR/selected-repos.txt"
  local paths_file="$CLAUDE_DIR/selected-repo-paths.txt"
  local new_list
  new_list=$(printf '%s\n' "${SELECTED_REPOS[@]}" | sort)

  # Track whether the repo list changed (used to skip expensive regeneration)
  REPOS_LIST_CHANGED=true
  if [[ -f "$list_file" ]]; then
    local old_list
    old_list=$(<"$list_file")
    [[ "$new_list" == "$old_list" ]] && REPOS_LIST_CHANGED=false
  fi

  echo "$new_list" > "$list_file"
  ok "Generated repo list: selected-repos.txt"

  # Companion file: basename<TAB>absolute_path so cb-git, generators, and
  # external tooling can resolve repos that live outside repos/.
  : > "$paths_file"
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue
    local p="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
    printf '%s\t%s\n' "$repo" "$p" >> "$paths_file"
  done <<< "$new_list"
  ok "Generated repo paths: selected-repo-paths.txt"
}

# ─── Phase 8a: Build the graft code graph when the selection changes ───────

generate_graft_index() {
  if [[ "${GRAFT_SKIP_BUILD:-}" == "1" ]]; then
    ok "GRAFT_SKIP_BUILD=1 — skipping graft index build"
    return
  fi

  if [[ "${SKIP_GRAFT:-false}" == true ]]; then
    ok "--no-graft passed — skipping graft index build"
    return
  fi

  if [[ "${REPOS_LIST_CHANGED:-true}" == false && -f "$WORKSPACE/graft/children/_workspace/workspace.json" ]]; then
    ok "Repo list unchanged — skipping graft rebuild"
    return
  fi

  info "Building graft index over the selected repos..."
  if "$SCRIPTS_DIR/graft-index.sh" build; then
    ok "Graft index built"
  else
    warn "graft-index.sh build failed — leaving the existing index in place"
    warn "Run ./cb graft build manually to retry"
  fi
}

# ─── Phase 8b: Generate base branch list ────────────────────────────────────

generate_base_branches() {
  local branches_file="$CLAUDE_DIR/base-branches.txt"

  info "Detecting base branches for selected repos..."

  : > "$branches_file"
  for repo in "${SELECTED_REPOS[@]}"; do
    local repo_dir="${DIR_PATH[$repo]:-}"
    [[ -z "$repo_dir" ]] && continue
    [[ ! -d "$repo_dir/.git" && ! -f "$repo_dir/.git" ]] && continue

    local base_branch="main"
    if git -C "$repo_dir" branch -r 2>/dev/null | grep -qE 'origin/dev$'; then
      base_branch="dev"
    fi
    printf '%s\t%s\n' "$repo" "$base_branch" >> "$branches_file"
  done

  ok "Generated base branches: base-branches.txt"
}

# ─── Phase 9: Generate expert skills ─────────────────────────────────────────

generate_skills() {
  local skills_dir="$CLAUDE_DIR/skills"
  local removed=0

  # Remove all per-repo skills (replaced by single /repo-expert skill)
  for skill_dir in "$skills_dir"/repo-expert-*/; do
    [[ ! -d "$skill_dir" ]] && continue
    rm -rf "$skill_dir"
    removed=$((removed + 1))
  done

  # Ensure the consolidated repo-expert skill exists
  local repo_expert_dir="$skills_dir/repo-expert"
  if [[ ! -f "$repo_expert_dir/SKILL.md" ]]; then
    mkdir -p "$repo_expert_dir"
    cat > "$repo_expert_dir/SKILL.md" <<'SKILL_EOF'
---
name: repo-expert
description: "Load context for any selected repo. Usage: /repo-expert <repo-name>. Reads the repo's CLAUDE.md and shows key info on demand instead of loading all repo skills at startup."
---

# Repo Expert

Load repo-specific context on demand.

## Usage

Invoke as `/repo-expert <repo-name>` where `<repo-name>` matches a directory under `repos/`.

## Instructions

1. Parse the repo name from `$ARGUMENTS` (trim whitespace, lowercase)
2. If no argument given, read `.claude/repo-oneliners.txt` and list all available repos with their one-line descriptions, then stop
3. Validate the repo exists in `.claude/selected-repos.txt`
4. Read the repo's context in this order:
   a. `repos/<repo>/CLAUDE.md` — primary source (coding standards, commands, architecture)
   b. If no CLAUDE.md exists, read `repos/<repo>/README.md` instead
5. Also read the repo's entry from `.claude/repo-details.md` (search for the `## <repo>` heading)
6. Present a summary with:
   - **Directory**: `repos/<repo>/`
   - **Key commands** (extracted from CLAUDE.md or package.json scripts)
   - **Architecture overview** (first paragraph of architecture section)
   - **Essential rules** (coding standards, lint config)
7. For deeper context, point the user to:
   - `.claude/integration-map/` for cross-repo dependencies
   - `repos/<repo>/.github/` for CI workflows
SKILL_EOF
  fi

  if [[ $removed -gt 0 ]]; then
    ok "Removed ${removed} per-repo skills (consolidated into /repo-expert)"
  else
    ok "Repo expert skill is up to date"
  fi
}

# ─── Phase 10: Generate repo-details.md via Claude ───────────────────────────

generate_repo_details() {
  if ! command -v claude &>/dev/null; then
    warn "claude CLI not found — skipping repo-details.md generation"
    warn "Install Claude Code, then re-run this script to generate repo details."
    return
  fi

  if [[ "${REPOS_LIST_CHANGED:-true}" == false && -f "$CLAUDE_DIR/repo-details.md" ]]; then
    ok "Repo list unchanged — skipping repo-details.md regeneration"
    return
  fi

  info "Generating repo-details.md via Claude Code (this may take a few minutes)..."

  local repo_list
  repo_list=$(printf '%s\n' "${SELECTED_REPOS[@]}" | sort)

  local prompt
  prompt="$(cat <<'PROMPT_EOF'
You are generating a .claude/repo-details.md file. This file gives future Claude Code instances quick reference info about each repository in this workspace.

Read the file .claude/selected-repos.txt for the list of repository directory names.

For EACH repository listed:
1. Read its CLAUDE.md if it exists (at <repo-name>/CLAUDE.md)
2. If no CLAUDE.md, read its README.md and/or package.json
3. Extract the key information listed below

Write a SINGLE file to .claude/repo-details.md using this structure:

```
# Repository Details

> Auto-generated — re-run ./cb setup to update

## <repo-name>

**What it does**: 2-3 sentences describing the repo's purpose.

**Key commands**:
- `command` — description

**Architecture**: Notable frameworks, patterns, or conventions (2-5 bullet points).

**Important rules**: Critical gotchas, things to never do, or must-follow conventions.
```

Rules:
- Keep each repo section to 10-25 lines max — this is a quick reference, not full docs
- Only include information you actually found in the docs — do not fabricate
- Skip sections that have no relevant info (e.g., if a repo has no notable commands, omit "Key commands")
- Do NOT include generic advice like "write tests" or "follow best practices"
- Prefix the file with the header shown above
PROMPT_EOF
)"

  # Claude Code blocks writes to .claude/ as a sensitive directory.
  # Write to a temp file in the workspace, then move it into .claude/.
  local tmp_out="$WORKSPACE/.repo-details-tmp.md"
  rm -f "$tmp_out"

  # Rewrite the prompt to target the temp file
  prompt="${prompt//.claude\/repo-details.md/.repo-details-tmp.md}"

  if claude -p "$prompt" --model sonnet --dangerously-skip-permissions 2>/dev/null; then
    if [[ -f "$tmp_out" ]]; then
      mv "$tmp_out" "$CLAUDE_DIR/repo-details.md"
      ok "Generated repo-details.md"
    else
      warn "Claude ran but output file was not created — you can re-run the script"
    fi
  else
    rm -f "$tmp_out"
    warn "Claude invocation failed — repo-details.md not generated"
    warn "You can generate it manually later by re-running this script"
  fi
}

# ─── Phase 10b: additionalDirectories for Claude Code ────────────────────────

# Merge any repo paths that live outside $WORKSPACE/repos/ into the workspace's
# .claude/settings.local.json permissions.additionalDirectories array, so
# Claude Code's permission system grants reads/writes to those paths.
#
# No-ops when every selected repo lives under repos/ (default-flow workspaces
# never see this file modified).
generate_additional_directories() {
  local settings_file="$CLAUDE_DIR/settings.local.json"
  local -a external_paths=()

  for repo in "${SELECTED_REPOS[@]}"; do
    local p="${DIR_PATH[$repo]:-}"
    [[ -z "$p" ]] && continue
    [[ "$p" == "$WORKSPACE/repos/"* ]] && continue
    external_paths+=("$p")
  done

  if [[ ${#external_paths[@]} -eq 0 ]]; then
    return 0
  fi

  if ! command -v jq &>/dev/null; then
    warn "jq not found — skipping settings.local.json merge (manually add ${#external_paths[@]} dirs to permissions.additionalDirectories)"
    return 0
  fi

  info "Merging ${#external_paths[@]} external repo paths into settings.local.json..."

  # Read existing settings or start fresh
  local current="{}"
  [[ -f "$settings_file" ]] && current="$(cat "$settings_file")"

  local paths_json
  paths_json=$(printf '%s\n' "${external_paths[@]}" | jq -R . | jq -s .)

  local merged
  merged=$(jq --argjson new "$paths_json" '
    .permissions = (.permissions // {}) |
    .permissions.additionalDirectories =
      (((.permissions.additionalDirectories // []) + $new) | unique)
  ' <<< "$current") || {
    warn "Failed to merge settings.local.json (leaving file unchanged)"
    return 0
  }

  echo "$merged" > "$settings_file"
  ok "Updated $(display_path "$settings_file")"
}

# ─── Phase 10c: keep .mcp.json's graft entry pointed at this workspace ──────

# .mcp.json's graft entry can't use a relative path or an env-var reference for
# GRAFT_CONTEXT_MAP: Claude Code's expansion of ${VAR} inside an MCP server's
# `env` block isn't provable from a plain shell test (CLAUDE_PROJECT_DIR is
# unset there — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md,
# step 14), so the committed .mcp.json.example carries a __WORKSPACE__
# placeholder instead, and each developer's local .mcp.json needs the real
# absolute path filled in. graft's own self-upkeep also periodically rewrites
# this entry back to its stock ("command": "graft", no npx wrapper, no repos
# arg, no env) shape — a documented risk since step 1 of the plan — so this
# repairs it from the example every run rather than only on first install.
# Touches nothing else in the file.
ensure_mcp_graft_entry() {
  local mcp_file="$WORKSPACE/.mcp.json"
  local example_file="$WORKSPACE/.mcp.json.example"

  [[ -f "$example_file" ]] || return 0
  if ! command -v jq &>/dev/null; then
    warn "jq not found — skipping .mcp.json graft entry check"
    return 0
  fi

  local graft_entry
  graft_entry=$(jq '.mcpServers.graft' "$example_file") || return 0
  [[ "$graft_entry" == "null" ]] && return 0
  graft_entry="${graft_entry//__WORKSPACE__/$WORKSPACE}"

  if [[ ! -f "$mcp_file" ]]; then
    jq -n --argjson graft "$graft_entry" '{mcpServers: {graft: $graft}}' > "$mcp_file"
    ok "Created $(display_path "$mcp_file") with a graft entry"
    return 0
  fi

  local current
  current=$(jq --argjson graft "$graft_entry" '.mcpServers.graft' "$mcp_file" 2>/dev/null)
  if [[ "$current" == "$graft_entry" ]]; then
    ok "graft MCP entry already correct in .mcp.json"
    return 0
  fi

  local merged
  merged=$(jq --argjson graft "$graft_entry" '.mcpServers.graft = $graft' "$mcp_file") || {
    warn "Failed to update .mcp.json's graft entry (leaving file unchanged)"
    return 0
  }
  echo "$merged" > "$mcp_file"
  ok "Fixed graft MCP entry in $(display_path "$mcp_file")"
}

# ─── Phase 10d: print the shell env block for hand-typed graft commands ────

# ./cb graft <args> already sets GRAFT_CONTEXT_MAP for every script- and
# hook-driven graft invocation (decision 16). A developer typing `npx graft
# ask ...` or `graft ask ...` directly in a terminal — not through ./cb — has
# no such wrapper, so a bare invocation would trip the bash-guardrails.sh
# guard (or, without it, index a child graph straight into a repo clone).
# There's no safe way for this script to source another dotfile on the
# developer's behalf (scope: only ~/scripts, ~/projects, ~/Desktop,
# ~/Downloads, ~/Documents may be written), so this prints the block and
# tells them where to put it instead.
print_shell_graft_env() {
  echo ""
  echo -e "${BOLD}Shell environment for hand-typed graft commands${RESET}"
  echo ""
  echo "  Prefer ./cb graft <args> — it sets this automatically. If you ever run"
  echo "  npx graft/graft directly from a terminal (not through ./cb), add this"
  echo "  block to a file under ~/scripts/bash/ (e.g. ~/scripts/bash/graft-env.sh,"
  echo "  sourced automatically if ~/scripts/index.sh sources every *.sh there):"
  echo ""
  echo "  # ai-workspace graft: keep child graphs out of repos/. See"
  echo "  # $WORKSPACE/docs/investigations/graft-workspace-integration-plan-2026-09-10.md"
  echo "  export GRAFT_CONTEXT_MAP=\"$WORKSPACE/repos=$WORKSPACE/graft/children\""
  echo "  export GRAFT_NO_GITIGNORE=1"
  echo "  export GRAFT_NO_IGNORE=1"
  echo ""
}

# ─── Phase 11: Setup statusline ──────────────────────────────────────────────

setup_statusline() {
  local statusline_src="$CLAUDE_DIR/statusline.sh"
  local statusline_dest="$HOME/.claude/statusline.sh"
  local settings_file="$HOME/.claude/settings.json"
  local backup_dir="$HOME/tmp"
  local backup_path="$backup_dir/statusline.sh"
  local did_backup=false

  [[ ! -f "$statusline_src" ]] && return

  echo ""
  echo -e "${BOLD}Statusline Configuration${RESET}"
  echo ""
  echo "  This workspace includes an advanced Claude Code status line that shows"
  echo "  context about your current repos, branch, and environment."
  echo ""
  echo -n "  Install advanced status line? [Y/n] > "
  local want_statusline
  read -r want_statusline
  want_statusline="${want_statusline:-y}"

  case "$want_statusline" in
    [Yy]*) ;;
    *)
      warn "Skipped statusline setup"
      return
      ;;
  esac

  # --- Symlink ---
  if [[ -L "$statusline_dest" ]]; then
    local current_target
    current_target=$(readlink "$statusline_dest" 2>/dev/null || true)
    if [[ "$current_target" == "$statusline_src" ]]; then
      ok "Statusline symlink already configured"
    else
      warn "~/.claude/statusline.sh is already symlinked to: $current_target"
      echo -n "  Back up original and replace? [y/N] > "
      local answer
      read -r answer
      case "$answer" in
        [Yy]*)
          mkdir -p "$backup_dir"
          cp -P "$statusline_dest" "$backup_path"
          did_backup=true
          ln -sf "$statusline_src" "$statusline_dest"
          ok "Replaced symlink (original backed up)"
          ;;
        *) warn "Keeping existing symlink" ;;
      esac
    fi
  elif [[ -f "$statusline_dest" ]]; then
    warn "~/.claude/statusline.sh already exists as a regular file"
    echo -n "  Back up original and replace with symlink? [y/N] > "
    local answer
    read -r answer
    case "$answer" in
      [Yy]*)
        mkdir -p "$backup_dir"
        cp "$statusline_dest" "$backup_path"
        did_backup=true
        ln -sf "$statusline_src" "$statusline_dest"
        ok "Replaced with symlink (original backed up)"
        ;;
      *) warn "Keeping existing file" ;;
    esac
  else
    mkdir -p "$HOME/.claude"
    ln -sf "$statusline_src" "$statusline_dest"
    ok "Created statusline symlink: ~/.claude/statusline.sh → workspace copy"
  fi

  if [[ "$did_backup" == true ]]; then
    info "Original statusline.sh backed up to: $backup_path"
  fi

  # --- settings.json statusLine entry ---
  if [[ -f "$settings_file" ]] && command -v jq &>/dev/null; then
    local has_statusline
    has_statusline=$(jq -r '.statusLine // empty' "$settings_file" 2>/dev/null)
    if [[ -n "$has_statusline" ]]; then
      ok "statusLine already configured in ~/.claude/settings.json"
    else
      echo -e "${DIM}Add statusLine configuration to ~/.claude/settings.json?${RESET}"
      echo -n "  [Y/n] > "
      local answer
      read -r answer
      answer="${answer:-y}"
      case "$answer" in
        [Yy]*)
          local tmp_settings
          tmp_settings=$(mktemp)
          jq '. + {"statusLine": {"type": "command", "command": "~/.claude/statusline.sh", "padding": 2}}' \
            "$settings_file" > "$tmp_settings" && mv "$tmp_settings" "$settings_file"
          ok "Added statusLine to settings.json"
          ;;
        *) warn "Skipped — add manually when ready" ;;
      esac
    fi
  elif [[ ! -f "$settings_file" ]]; then
    warn "~/.claude/settings.json not found — skipping statusLine configuration"
  fi
}

# ─── Phase 13–14: Clone repos (sourced from separate script) ────────────────

source "$SCRIPT_DIR/setup-clone-repos.sh"
source "$SCRIPT_DIR/setup-git-credentials.sh"
source "$SCRIPT_DIR/setup-plugins.sh"
source "$SCRIPTS_DIR/generate-missing-claude-md.sh"
source "$SCRIPTS_DIR/generate-repo-oneliners.sh"
source "$SCRIPTS_DIR/generate-integration-map.sh"

# ─── Integrate newly cloned repos into selections ───────────────────────────

integrate_cloned_repos() {
  [[ ${#NEWLY_CLONED_REPOS[@]} -eq 0 ]] && return

  info "Adding ${#NEWLY_CLONED_REPOS[@]} newly cloned repos to selections..."

  for repo in "${NEWLY_CLONED_REPOS[@]}"; do
    # Skip if already selected
    if printf '%s\n' "${SELECTED_REPOS[@]}" | grep -qx "$repo" 2>/dev/null; then
      continue
    fi

    # Discover metadata for the new repo (cloned into $WORKSPACE/repos/)
    local dir="$WORKSPACE/repos/$repo"
    DIR_PATH["$repo"]="$dir"
    local remote_url
    remote_url="$(git -C "$dir" remote get-url origin 2>/dev/null || echo "")"

    if [[ -n "$remote_url" && "$remote_url" == *"$GITHUB_HOST"* ]]; then
      local full_path
      full_path="$(parse_remote "$remote_url")"
      local owner="${full_path%%/*}"

      DIR_REMOTE["$repo"]="$full_path"
      DIR_REPO_NAME["$repo"]="${full_path##*/}"
      DIR_IS_GITHUB["$repo"]=true
      DIR_IS_ORG["$repo"]=$([[ "$owner" == "$ORG_NAME" ]] && echo true || echo false)
    else
      DIR_REMOTE["$repo"]="${remote_url:-local only}"
      DIR_REPO_NAME["$repo"]="$repo"
      DIR_IS_GITHUB["$repo"]=false
      DIR_IS_ORG["$repo"]=false
    fi

    DIR_DESCRIPTION["$repo"]="$(extract_description "$repo")"
    SELECTED_REPOS+=("$repo")
  done

  ok "Selections now include ${#SELECTED_REPOS[@]} repos"
}

# ─── Phase 0: Optional repo migration ───────────────────────────────────────

maybe_migrate_repos() {
  # Delegate to migrate-repos.sh which handles the mode choice (migrate/symlink/skip)
  "$SCRIPTS_DIR/migrate-repos.sh"
  echo ""
}


# ─── Main ─────────────────────────────────────────────────────────────────────

main() {
  echo ""
  echo -e "${BOLD}═══ Cloudbeds Workspace Setup ═══${RESET}"
  echo ""

  local mode="interactive"
  SKIP_GRAFT=false
  local arg
  for arg in "$@"; do
    case "$arg" in
      --defaults) mode="defaults" ;;
      --all)      mode="all" ;;
      --no-graft) SKIP_GRAFT=true ;;
      --help|-h)
        echo "Usage: $0 [--defaults|--all] [--no-graft]"
        echo "  (no args)   Interactive selection"
        echo "  --defaults  Auto-select all mfd-* repos"
        echo "  --all       Include all detected Cloudbeds repos"
        echo "  --no-graft  Skip building the graft code graph after selection"
        exit 0
        ;;
    esac
  done

  maybe_migrate_repos
  setup_env
  setup_squad
  check_dependencies
  install_pinchtab
  setup_plugins
  clone_default_repos
  discover_repos
  verify_github_repos
  detect_backups
  load_previous_selections
  interactive_select "$mode"
  prompt_custom_repos "$mode"
  clone_additional_repos "$mode"
  integrate_cloned_repos
  setup_git_credentials
  generate_missing_claude_md
  generate_context_file
  generate_repo_list
  generate_graft_index
  generate_base_branches
  generate_skills
  generate_repo_details
  generate_repo_oneliners
  generate_integration_map
  generate_additional_directories
  ensure_mcp_graft_entry
  print_shell_graft_env
  setup_statusline

  echo ""
  ok "Done! Claude Code will now see your local repo context."
}

main "$@"
