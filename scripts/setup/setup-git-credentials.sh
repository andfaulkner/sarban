#!/usr/bin/env bash
# =============================================================================
# setup-git-credentials.sh — Configure git for HTTPS+token auth in sandboxed envs
#
# Claude Code's sandbox blocks SSH (port 22) and ~/.config/gh/, so git operations
# fail with SSH remotes. This script configures all workspace repos to:
#   1. Rewrite git@github.com: URLs to https://github.com/
#   2. Use a credential helper that reads a cached gh token from tmp/
#
# Can be sourced by setup.sh (inherits variables) or run standalone.
# =============================================================================

# ─── Bootstrap when run directly ─────────────────────────────────────────────

if [[ -z "${WORKSPACE:-}" ]]; then
  set -euo pipefail

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  WORKSPACE="$(dirname "$(dirname "$SCRIPT_DIR")")"

  if [[ -t 1 ]]; then
    BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
    CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
  else
    BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
  fi

  info()  { echo -e "${CYAN}▸${RESET} $*"; }
  warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
  error() { echo -e "${RED}✖${RESET} $*" >&2; }
  ok()    { echo -e "${GREEN}✔${RESET} $*"; }

  # Bootstrap DIR_PATH from the paths file when running standalone
  if [[ -z "${DIR_PATH[*]+_}" ]]; then
    declare -A DIR_PATH=()
    _paths_file="$WORKSPACE/.claude/selected-repo-paths.txt"
    if [[ -f "$_paths_file" ]]; then
      while IFS=$'\t' read -r _rname _rpath; do
        [[ -z "$_rname" || -z "$_rpath" ]] && continue
        DIR_PATH["$_rname"]="$_rpath"
      done < "$_paths_file"
    fi
    unset _paths_file _rname _rpath
  fi
fi

# ─── Main ────────────────────────────────────────────────────────────────────

setup_git_credentials() {
  local credential_script="$WORKSPACE/scripts/git-credential-gh-token.sh"
  local configured=0
  local skipped=0

  echo ""
  echo -e "${BOLD}Git Credential Setup${RESET}"
  echo -e "${DIM}Configuring repos for HTTPS auth (Claude Code sandbox compatibility)...${RESET}"

  if [[ ! -x "$credential_script" ]]; then
    chmod +x "$credential_script" 2>/dev/null || true
  fi

  # Also make the seed script executable
  local seed_script="$WORKSPACE/scripts/seed-gh-token-cache.sh"
  if [[ -f "$seed_script" && ! -x "$seed_script" ]]; then
    chmod +x "$seed_script" 2>/dev/null || true
  fi

  # Configure each repo (including the workspace itself).
  # Use DIR_PATH to find repos that may live outside repos/.
  local configs=()
  [[ -f "$WORKSPACE/.git/config" ]] && configs+=("$WORKSPACE/.git/config")
  if [[ ${#DIR_PATH[@]} -gt 0 ]]; then
    for repo_dir in "${DIR_PATH[@]}"; do
      [[ -f "$repo_dir/.git/config" ]] && configs+=("$repo_dir/.git/config")
    done
  else
    for config in "$WORKSPACE/repos"/*/.git/config; do
      [[ -f "$config" ]] && configs+=("$config")
    done
  fi

  for config in "${configs[@]}"; do
    local repo_path
    repo_path="$(dirname "$(dirname "$config")")"
    local repo_name
    repo_name="$(basename "$repo_path")"

    local needs_change=false

    # Check for URL rewrite
    if ! grep -q 'insteadOf' "$config" 2>/dev/null; then
      needs_change=true
    fi

    # Check for credential helper
    if ! grep -q 'git-credential-gh-token' "$config" 2>/dev/null; then
      needs_change=true
    fi

    if $needs_change; then
      # Add URL rewrite if missing
      if ! grep -q 'insteadOf' "$config" 2>/dev/null; then
        printf '\n[url "https://github.com/"]\n\tinsteadOf = git@github.com:\n' >> "$config"
      fi

      # Add credential helper if missing
      if ! grep -q 'git-credential-gh-token' "$config" 2>/dev/null; then
        # Quote the path for shell safety (spaces in paths)
        local escaped_script
        escaped_script=$(printf '%q' "$credential_script")
        printf '[credential]\n\thelper =\n\thelper = !%s\n' "$escaped_script" >> "$config"
      fi

      configured=$((configured + 1))
    else
      skipped=$((skipped + 1))
    fi
  done

  # Seed the token cache now if gh is available
  if command -v gh &>/dev/null && gh auth status &>/dev/null 2>&1; then
    local cache_file="$WORKSPACE/tmp/.gh-token-cache"
    mkdir -p "$WORKSPACE/tmp"
    local token
    token=$(gh auth token 2>/dev/null)
    if [[ -n "$token" ]]; then
      echo "$token" > "$cache_file"
      chmod 600 "$cache_file"
    fi
  fi

  if [[ $configured -gt 0 ]]; then
    ok "Configured $configured repo(s) for HTTPS auth"
  fi
  if [[ $skipped -gt 0 ]]; then
    ok "$skipped repo(s) already configured"
  fi
}

# Run directly if not sourced
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  setup_git_credentials
fi
