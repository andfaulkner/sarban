#!/usr/bin/env bash
# Rebuild all MFE Docker frontend containers from scratch.
# Restarts containers so they re-run npm install && npm start with a clean slate.
# Optionally pass container names to rebuild only specific ones.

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
COMPOSE_FILE="$DOCKER_FRONTEND_DIR/docker-compose.yml"

if [[ ! -f "$COMPOSE_FILE" ]]; then
  echo "Error: docker-compose.yml not found at $COMPOSE_FILE" >&2
  echo "Make sure mfd-docker-frontend is available." >&2
  exit 1
fi

BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' CYAN=$'\033[36m' RESET=$'\033[0m'

containers=("$@")

if [[ ${#containers[@]} -eq 0 ]]; then
  mapfile -t containers < <(docker compose -f "$COMPOSE_FILE" ps --format '{{.Name}}' 2>/dev/null)
  if [[ ${#containers[@]} -eq 0 ]]; then
    echo "No running frontend containers found." >&2
    exit 1
  fi
fi

echo ""
echo "${BOLD}Rebuilding ${#containers[@]} frontend container(s)${RESET}"
echo ""

for c in "${containers[@]}"; do
  printf "  ${CYAN}%-30s${RESET}" "$c"

  # Clear webpack/rspack cache inside the container
  docker exec "$c" sh -c 'rm -rf node_modules/.cache .rspack .webpack 2>/dev/null' 2>/dev/null || true

  printf " cache cleared →"

  # Restart triggers the container's command (npm install && npm start)
  docker restart "$c" > /dev/null 2>&1
  printf " ${GREEN}restarted${RESET}\n"
done

echo ""
echo "${DIM}Containers are rebuilding in the background. Watch logs with:${RESET}"
echo "  docker logs -f <container-name>"
echo ""
