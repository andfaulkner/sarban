#!/usr/bin/env bash
# _github-utils.sh — GitHub org/user resolution and repo-list cache.
# Sourced by setup.sh and setup-clone-repos.sh. Expects these from the caller:
#   WORKSPACE (SB_ENV_FILE and SB_TMP_DIR default from it, see _defaults.sh),
#   GH_AVAILABLE, info/warn/ok helpers, env_get/env_set (_env-utils.sh)
# Defines: resolve_github_org, github_repos_endpoint, load_org_repo_list
# and the shared cache variables (REPO_CACHE_*, ORG_REPO_SET).

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

GITHUB_ORG_KEY="GITHUB_ORG"

# ─── Org / user resolution ───────────────────────────────────────────────────

# resolve_github_org [MODE]
#
# Sets ORG_NAME to the GitHub org or username whose repos setup should offer.
# Order: $GITHUB_ORG in the environment, then GITHUB_ORG in .env, then an
# interactive prompt (default = detected gh login). A prompted value is saved
# to .env. In non-interactive runs (MODE != interactive, or no TTY) nothing is
# prompted; ORG_NAME stays empty and GitHub features are skipped.
resolve_github_org() {
  local mode="${1:-interactive}"
  local env_file="$SB_ENV_FILE"
  local current="${GITHUB_ORG:-}"
  [[ -z "$current" ]] && current="$(env_get "$GITHUB_ORG_KEY" "$env_file")"

  if [[ "$mode" != "interactive" || ! -t 0 ]]; then
    ORG_NAME="$current"
    if [[ -z "$ORG_NAME" ]]; then
      warn "GITHUB_ORG is not set — skipping GitHub repo discovery (set it in .env)"
    fi
    return 0
  fi

  local detected=""
  if [[ -z "$current" ]] && command -v gh &>/dev/null && gh auth status &>/dev/null 2>&1; then
    detected="$(gh api user --jq '.login' 2>/dev/null || true)"
  fi
  local default="${current:-$detected}"

  echo ""
  echo -e "${BOLD}GitHub Organization${RESET}"
  echo -e "${DIM}The org or username whose repos you want to work with (e.g. 'my-org' or 'octocat').${RESET}"
  local answer
  if [[ -n "$default" ]]; then
    printf '  GitHub org or username [%s]: ' "$default"
  else
    printf '  GitHub org or username (Enter to skip): '
  fi
  read -r answer
  ORG_NAME="${answer:-$default}"

  if [[ -z "$ORG_NAME" ]]; then
    warn "No GitHub org set — skipping GitHub repo discovery"
    return 0
  fi

  if [[ "$ORG_NAME" != "$current" ]]; then
    env_set "$GITHUB_ORG_KEY" "$ORG_NAME" "$env_file"
    ok "Saved GITHUB_ORG=$ORG_NAME to .env"
  fi
}

# github_repos_endpoint — API path listing ORG_NAME's repos. Orgs and users
# use different endpoints; the authenticated user's own login uses user/repos
# so private repos are included.
github_repos_endpoint() {
  local qs="sort=pushed&direction=desc&per_page=100"
  local kind login
  kind="$(gh api "users/${ORG_NAME}" --jq '.type' 2>/dev/null || true)"
  if [[ "$kind" == "Organization" ]]; then
    echo "orgs/${ORG_NAME}/repos?${qs}"
    return
  fi
  login="$(gh api user --jq '.login' 2>/dev/null || true)"
  if [[ -n "$login" && "${login,,}" == "${ORG_NAME,,}" ]]; then
    echo "user/repos?affiliation=owner&${qs}"
  else
    echo "users/${ORG_NAME}/repos?${qs}"
  fi
}

# ─── Repo list cache ─────────────────────────────────────────────────────────

REPO_CACHE_DIR="$SB_TMP_DIR"
REPO_CACHE_MAX_AGE=600  # 10 minutes in seconds
REPO_CACHE_LOADED=false
REPO_CACHE_FILE=""      # set by load_org_repo_list (per-org filename)
declare -A ORG_REPO_SET=()  # repo_name → true (populated from cache)

# Fetch ORG_NAME's repo list from GitHub (or cache). Populates ORG_REPO_SET.
load_org_repo_list() {
  [[ "$REPO_CACHE_LOADED" == true ]] && return
  [[ "$GH_AVAILABLE" != true ]] && return
  [[ -z "${ORG_NAME:-}" ]] && return

  mkdir -p "$REPO_CACHE_DIR"
  REPO_CACHE_FILE="$REPO_CACHE_DIR/github-repos-${ORG_NAME}.txt"

  local use_cache=false
  local cache_age=0
  if [[ -f "$REPO_CACHE_FILE" ]]; then
    cache_age=$(( $(date +%s) - $(stat -c %Y "$REPO_CACHE_FILE" 2>/dev/null || stat -f %m "$REPO_CACHE_FILE" 2>/dev/null || echo 0) ))
    [[ $cache_age -lt $REPO_CACHE_MAX_AGE ]] && use_cache=true
  fi

  local repo_data
  if [[ "$use_cache" == true ]]; then
    info "Using cached repo list for ${ORG_NAME} ($(( cache_age / 60 ))m old)"
    repo_data=$(<"$REPO_CACHE_FILE")
  else
    info "Fetching repo list for ${ORG_NAME} from GitHub..."
    repo_data=$(gh api --paginate "$(github_repos_endpoint)" \
      --jq '.[] | "\(.name)\t\(.pushed_at)"' 2>&1) || {
      warn "Failed to fetch repo list for ${ORG_NAME} from GitHub"
      if [[ -f "$REPO_CACHE_FILE" ]]; then
        warn "Falling back to stale cache"
        repo_data=$(<"$REPO_CACHE_FILE")
      else
        return
      fi
    }
    echo "$repo_data" > "$REPO_CACHE_FILE"
  fi

  while IFS=$'\t' read -r name _; do
    [[ -n "$name" ]] && ORG_REPO_SET["$name"]=true
  done <<< "$repo_data"

  REPO_CACHE_LOADED=true
}
