#!/usr/bin/env bash
# =============================================================================
# launch-frontend — Start the MFE Docker development environment
#
# Checks for mfd-docker-frontend, clones it if missing, and either runs
# setup.sh (first time) or start.sh (subsequent runs).
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(dirname "$SCRIPT_DIR")"

# ─── Path indirection (repos may live outside repos/) ───────────────────────

declare -A DIR_PATH=()
_paths_file="$WORKSPACE_DIR/.claude/selected-repo-paths.txt"
if [[ -f "$_paths_file" ]]; then
  while IFS=$'\t' read -r _rname _rpath; do
    [[ -z "$_rname" || -z "$_rpath" ]] && continue
    DIR_PATH["$_rname"]="$_rpath"
  done < "$_paths_file"
fi
unset _paths_file _rname _rpath

DOCKER_FRONTEND_DIR="${DIR_PATH[mfd-docker-frontend]:-$WORKSPACE_DIR/repos/mfd-docker-frontend}"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

# ─── Check for mfd-docker-frontend ──────────────────────────────────────────

freshly_cloned=false

if [[ ! -d "$DOCKER_FRONTEND_DIR" ]]; then
  echo ""
  echo -e "${YELLOW}mfd-docker-frontend not found at ${DOCKER_FRONTEND_DIR}.${RESET}"
  echo -e "Cloning from ${CYAN}cloudbeds/mfd-docker-frontend${RESET}..."
  echo ""

  if ! command -v gh &>/dev/null; then
    echo -e "${RED}Error: gh CLI is required to clone repos. Install it with: brew install gh${RESET}" >&2
    exit 1
  fi

  gh repo clone cloudbeds/mfd-docker-frontend "$DOCKER_FRONTEND_DIR"
  freshly_cloned=true

  echo ""
  echo -e "${GREEN}Cloned mfd-docker-frontend successfully.${RESET}"
fi

# ─── Launch ──────────────────────────────────────────────────────────────────

cd "$DOCKER_FRONTEND_DIR"

if [[ "$freshly_cloned" == true ]] || [[ ! -f "./docker-compose.yml" ]]; then
  echo ""
  echo -e "${BOLD}Running first-time setup...${RESET}"
  echo -e "${DIM}You'll be prompted to select which frontends to run.${RESET}"
  echo ""
  exec ./setup.sh
else
  echo ""
  echo -e "${BOLD}Starting frontend Docker containers...${RESET}"
  echo ""
  exec ./start.sh
fi
