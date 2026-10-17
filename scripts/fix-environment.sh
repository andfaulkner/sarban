#!/usr/bin/env bash
# =============================================================================
# fix-environment — Deterministic triage for the MFD local dev environment
#
# Phase 1: Cheap scripted checks for deterministic failure modes:
#            Issue 0 — Docker daemon down / compose plugin missing / VM too small
#            Issue 1 — Docker env not started
#            Issue 2 — Specific container stopped
#            Issue 3 — Traefik not running / containers off the traefik network
#            Issue 8 — Stale rspack cache (Module not found after merge/branch switch)
# Phase 2: If Phase 1 passes but the user still reports breakage, hand off to
#          Claude via `claude -p "/debug-environment ..."`.
#
# Canonical diagnostic logic lives in .claude/skills/debug-environment/SKILL.md.
# This script only automates the checks that are 100% deterministic.
#
# Usage:
#   ./cb fix-environment [--url <failing-url>] [--yes] [--no-claude]
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(dirname "$SCRIPT_DIR")"

# ─── Path indirection (repos may live outside repos/) ───────────────────────

source "$SCRIPT_DIR/_load-repo-paths.sh" "$WORKSPACE_DIR"

DOCKER_FRONTEND_DIR="${DIR_PATH[mfd-docker-frontend]:-$WORKSPACE_DIR/repos/mfd-docker-frontend}"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

# ─── Flags ───────────────────────────────────────────────────────────────────

FAILING_URL=""
ASSUME_YES=false
SKIP_CLAUDE=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --url)        FAILING_URL="$2"; shift 2 ;;
    --url=*)      FAILING_URL="${1#*=}"; shift ;;
    --yes|-y)     ASSUME_YES=true; shift ;;
    --no-claude)  SKIP_CLAUDE=true; shift ;;
    -h|--help)
      sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      echo -e "${RED}Unknown argument: $1${RESET}" >&2
      exit 1 ;;
  esac
done

# ─── Check-tracking ──────────────────────────────────────────────────────────
# Phase 1 report is appended to as we go, then passed to Claude in Phase 2.

REPORT=()
OVERALL_STATUS="ok"

record_pass() { REPORT+=("PASS: $1"); printf "  ${GREEN}✓${RESET} %s\n" "$1"; }
record_fail() { REPORT+=("FAIL: $1"); printf "  ${RED}✗${RESET} %s\n" "$1"; OVERALL_STATUS="failed"; }
record_fix()  { REPORT+=("FIXED: $1"); printf "  ${GREEN}↻${RESET} %s\n" "$1"; OVERALL_STATUS="fixed"; }
record_skip() { REPORT+=("SKIP: $1"); printf "  ${YELLOW}⊘${RESET} %s\n" "$1"; }

confirm() {
  $ASSUME_YES && return 0
  local prompt="$1"
  read -rp "  $(echo -e "${CYAN}?${RESET} ${prompt} ${DIM}[Y/n]${RESET} ")" yn
  [[ -z "$yn" || "$yn" =~ ^[Yy] ]]
}

# ─── Check 0: Docker daemon ──────────────────────────────────────────────────

docker_runtime() {
  local ctx
  ctx=$(docker context show 2>/dev/null || true)
  if [[ "$ctx" == colima ]] || command -v colima >/dev/null 2>&1; then echo colima
  elif [[ -d /Applications/Docker.app ]]; then echo docker-desktop
  else echo unknown; fi
}

check_docker_daemon() {
  echo -e "${BOLD}▸ Docker daemon${RESET}"
  if ! docker info >/dev/null 2>&1; then
    record_fail "Docker daemon is not running"
    echo ""
    case "$(docker_runtime)" in
      colima) echo -e "  ${DIM}Run: colima start   (then re-run this command)${RESET}" ;;
      *)      echo -e "  ${DIM}Start Docker Desktop and re-run this command.${RESET}" ;;
    esac
    echo ""
    exit 1
  fi
  record_pass "Docker daemon is running"
}

# ─── Check 0b: Docker toolchain ──────────────────────────────────────────────
# `mfe start` is `docker compose up`; the Homebrew `docker` formula ships the
# CLI without the compose plugin, so the stack silently never gets created.

check_docker_toolchain() {
  echo ""
  echo -e "${BOLD}▸ Docker toolchain${RESET}"

  if ! docker compose version >/dev/null 2>&1; then
    record_fail "'docker compose' plugin is not installed (mfe start cannot create containers)"
    echo ""
    echo -e "  ${DIM}Run: brew install docker-compose${RESET}"
    echo -e "  ${DIM}then add to ~/.docker/config.json:  \"cliPluginsExtraDirs\": [\"$(brew --prefix 2>/dev/null || echo /opt/homebrew)/lib/docker/cli-plugins\"]${RESET}"
    echo ""
    exit 1
  fi
  record_pass "'docker compose' plugin available ($(docker compose version --short 2>/dev/null))"

  local mem_bytes mem_gb
  mem_bytes=$(docker info --format '{{.MemTotal}}' 2>/dev/null || echo 0)
  mem_gb=$(( mem_bytes / 1073741824 ))
  if (( mem_gb < 8 )); then
    record_fail "Docker VM has ${mem_gb}GB RAM (mfe doctor requires 8GB, recommends 12GB)"
    case "$(docker_runtime)" in
      colima) echo -e "  ${DIM}Run: colima stop && colima start --cpu 4 --memory 12${RESET}" ;;
      *)      echo -e "  ${DIM}Raise memory in Docker Desktop > Settings > Resources to 12GB${RESET}" ;;
    esac
  else
    record_pass "Docker VM has ${mem_gb}GB RAM"
  fi
}

# ─── Check 1: Any mfd containers running? (Issue 1) ──────────────────────────

check_frontend_env_started() {
  echo ""
  echo -e "${BOLD}▸ Frontend Docker environment${RESET}"
  local running_count
  running_count=$(docker ps --format '{{.Names}}' | grep -c '^mfd-' || true)

  if [[ "$running_count" -eq 0 ]]; then
    record_fail "No mfd-* containers are running"
    if confirm "Run './cb launch-frontend' to start them?"; then
      "$SCRIPT_DIR/launch-frontend.sh"
      record_fix "Launched frontend environment"
    else
      record_skip "User declined to launch frontend"
    fi
    return
  fi
  record_pass "$running_count mfd-* containers running"
}

# ─── Check 2: Target container up (Issue 2) ──────────────────────────────────
# Only runs if --url was provided.

url_to_container() {
  local url="$1"
  echo "$url" | sed -E 's|^https?://||; s|\.cloudbeds-local\.com.*||; s|/.*||'
}

check_target_container() {
  [[ -z "$FAILING_URL" ]] && return 0
  echo ""
  echo -e "${BOLD}▸ Target container for $FAILING_URL${RESET}"
  local container
  container=$(url_to_container "$FAILING_URL")

  if [[ -z "$container" || "$container" != mfd-* ]]; then
    record_skip "URL does not map to an mfd-* container; skipping"
    return
  fi

  if docker ps --format '{{.Names}}' | grep -qx "$container"; then
    record_pass "Container '$container' is running"
    return
  fi

  record_fail "Container '$container' is not running"

  if ! docker ps -a --format '{{.Names}}' | grep -qx "$container"; then
    echo -e "  ${DIM}Container '$container' does not exist. It may not be enabled${RESET}"
    echo -e "  ${DIM}in docker-compose.yml. Run: cd repos/mfd-docker-frontend && ./mfe setup${RESET}"
    return
  fi

  if confirm "Start '$container'?"; then
    ( cd "$DOCKER_FRONTEND_DIR" && docker compose up -d "$container" )
    record_fix "Started '$container'"
  else
    record_skip "User declined to start '$container'"
  fi
}

# ─── Check 3: Traefik health (Issue 3) ───────────────────────────────────────

check_traefik() {
  echo ""
  echo -e "${BOLD}▸ Traefik reverse proxy${RESET}"

  # Traefik network exists?
  if ! docker network inspect traefik >/dev/null 2>&1; then
    record_fail "Docker network 'traefik' does not exist"
    if confirm "Create the traefik network?"; then
      docker network create traefik >/dev/null
      record_fix "Created traefik network"
    else
      record_skip "User declined to create traefik network"
      return
    fi
  else
    record_pass "Docker network 'traefik' exists"
  fi

  # Traefik container running?
  if ! docker ps --format '{{.Names}}' | grep -q 'traefik'; then
    record_fail "No traefik container is running"
    echo -e "  ${DIM}Start the mfd backend stack (which owns Traefik):${RESET}"
    echo -e "  ${DIM}  cd repos/mfd && bin/mfd start${RESET}"
    return
  fi
  local traefik_name
  traefik_name=$(docker ps --format '{{.Names}}' | grep traefik | head -1)
  record_pass "Traefik container '$traefik_name' is running"

  # Traefik attached to the network?
  local attached
  attached=$(docker network inspect traefik \
    --format '{{range .Containers}}{{.Name}} {{end}}' 2>/dev/null)
  if ! grep -qw "$traefik_name" <<<"$attached"; then
    record_fail "Traefik is not attached to the 'traefik' network"
    if confirm "Attach '$traefik_name' to the traefik network?"; then
      docker network connect traefik "$traefik_name" || true
      record_fix "Attached '$traefik_name' to traefik network"
    fi
  else
    record_pass "Traefik is attached to the 'traefik' network"
  fi

  # Running mfd containers on the traefik network?
  local disconnected=()
  for c in $(docker ps --format '{{.Names}}' | grep '^mfd-' || true); do
    [[ "$c" == *traefik* ]] && continue
    if ! grep -qw "$c" <<<"$attached"; then
      disconnected+=("$c")
    fi
  done
  if [[ ${#disconnected[@]} -gt 0 ]]; then
    record_fail "${#disconnected[@]} mfd container(s) off the traefik network: ${disconnected[*]}"
    if confirm "Reconnect them?"; then
      for c in "${disconnected[@]}"; do
        docker network connect traefik "$c" 2>/dev/null || true
      done
      record_fix "Reconnected ${#disconnected[@]} container(s)"
    fi
  else
    record_pass "All running mfd-* containers are on the traefik network"
  fi
}

# ─── Check 4: Rspack build health (Issue 8) ─────────────────────────────────
# Detects stale rspack/webpack cache causing "Module not found" errors.
# Common after branch switches or merges that rename/remove exposed modules.

check_rspack_build_health() {
  echo ""
  echo -e "${BOLD}▸ Rspack/webpack build health${RESET}"

  local containers_with_errors=()
  local infrastructure_only=(traefik portainer agent-monitor)

  for container in $(docker ps --format '{{.Names}}' | grep '^mfd-' || true); do
    local skip=false
    for infra in "${infrastructure_only[@]}"; do
      [[ "$container" == *"$infra"* ]] && skip=true && break
    done
    $skip && continue

    local recent_logs
    recent_logs=$(docker logs "$container" --tail 30 2>&1 || true)

    if echo "$recent_logs" | grep -q "Module not found"; then
      containers_with_errors+=("$container")
    fi
  done

  if [[ ${#containers_with_errors[@]} -eq 0 ]]; then
    record_pass "No rspack build errors detected in running containers"
    return
  fi

  record_fail "${#containers_with_errors[@]} container(s) have rspack build errors: ${containers_with_errors[*]}"

  if confirm "Clear rspack cache and restart affected container(s)?"; then
    for container in "${containers_with_errors[@]}"; do
      printf "  ${DIM}Clearing cache: %s ...${RESET}\n" "$container"
      docker exec "$container" sh -c 'rm -rf /app/node_modules/.cache' 2>/dev/null || true
      docker restart "$container" >/dev/null
    done

    printf "  ${DIM}Waiting for recompilation ...${RESET}\n"
    local all_fixed=true
    for container in "${containers_with_errors[@]}"; do
      local retries=0
      local compiled=false
      while [[ $retries -lt 30 ]]; do
        sleep 2
        local fresh_logs
        fresh_logs=$(docker logs "$container" --tail 10 2>&1 || true)
        if echo "$fresh_logs" | grep -q "compiled successfully"; then
          compiled=true
          break
        fi
        if echo "$fresh_logs" | grep -q "Module not found"; then
          break
        fi
        retries=$((retries + 1))
      done

      if $compiled; then
        printf "  ${GREEN}✓${RESET} %s compiled successfully\n" "$container"
      else
        printf "  ${RED}✗${RESET} %s still has errors after cache clear\n" "$container"
        all_fixed=false
      fi
    done

    if $all_fixed; then
      record_fix "Cleared rspack cache — all affected containers recompiled successfully"
    else
      record_fail "Some containers still have build errors after cache clear"
    fi
  else
    record_skip "User declined to clear rspack cache"
  fi
}

# ─── Phase 1 probe: does the failing URL respond now? ────────────────────────

probe_url() {
  [[ -z "$FAILING_URL" ]] && return 0
  echo ""
  echo -e "${BOLD}▸ Probing $FAILING_URL${RESET}"
  local code
  code=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 "$FAILING_URL" || echo "000")
  case "$code" in
    2*|3*) record_pass "URL responds with HTTP $code — environment is healthy" ;;
    000)   record_fail "URL is unreachable (connection refused or timeout)" ;;
    *)     record_fail "URL responded with HTTP $code" ;;
  esac
}

# ─── Phase 2: Hand off to Claude ─────────────────────────────────────────────

hand_off_to_claude() {
  $SKIP_CLAUDE && {
    echo ""
    echo -e "  ${DIM}--no-claude set; stopping here.${RESET}"
    return
  }
  if ! command -v claude >/dev/null 2>&1; then
    echo ""
    echo -e "  ${YELLOW}claude CLI not found; skipping Phase 2.${RESET}"
    echo -e "  ${DIM}Install Claude Code or run: /debug-environment ${FAILING_URL:-<failing URL>}${RESET}"
    return
  fi

  # Seed an investigation log with the Phase 1 report so we always have a
  # record even if Claude can't finish. Claude appends to this file.
  local timestamp
  timestamp=$(date +%Y%m%d-%H%M%S)
  local investigation_dir="$WORKSPACE_DIR/docs/investigations"
  local investigation_file="$investigation_dir/debug-environment-$timestamp.md"
  mkdir -p "$investigation_dir"

  local report_text
  report_text=$(printf '%s\n' "${REPORT[@]}")

  local invoke_cmd="./cb fix-environment${FAILING_URL:+ --url $FAILING_URL}"

  cat > "$investigation_file" <<EOF
# Debug-environment investigation — $timestamp

**Invoked:** \`$invoke_cmd\`
**Failing URL:** ${FAILING_URL:-<not specified>}
**Timestamp:** $(date -u +"%Y-%m-%dT%H:%M:%SZ")

## Phase 1 report (deterministic checks)

\`\`\`
$report_text
\`\`\`

## Phase 2 findings

_Populated by Claude below._

EOF

  echo ""
  echo -e "${BOLD}▸ Handing off to Claude (/debug-environment)${RESET}"
  echo -e "  ${DIM}Investigation log: ${investigation_file#$WORKSPACE_DIR/}${RESET}"
  echo ""

  local skill_path=".claude/skills/debug-environment/SKILL.md"
  local prompt
  prompt="$(cat <<EOF
Invoke the /debug-environment skill.

Context:
- The user ran: $invoke_cmd
- Phase 1 deterministic checks have already run — do NOT repeat them.
- Pick up from where scripted checks can't resolve the issue (cookies, DNS,
  HTTP-vs-HTTPS, proxy, rspack cache, front_url, container logs, etc.).

Failing URL: ${FAILING_URL:-<not specified by user>}

Phase 1 report:
$report_text

Investigation log: $investigation_file
  - Append findings to this file as you work. Include: each hypothesis you
    tested, commands you ran with their key output, the root cause you
    identified, and the fix you applied or recommended. This file is a
    permanent record for future mining.

After you resolve the issue, update the skill at $skill_path as follows:

1. If the root cause is already covered by an existing \`### N. <title>\`
   numbered issue in "Known Issues and Fixes", do NOT add a duplicate. Just
   note in the investigation log which existing issue it maps to.

2. If the root cause is NEW, append it to a \`## Candidate Issues (unverified,
   pending review)\` section at the END of the skill. Create that section if
   it doesn't exist. Format each candidate as:

   \`\`\`
   ### <short title>
   **First seen:** $timestamp
   **Investigation:** docs/investigations/debug-environment-$timestamp.md
   **Symptoms:** ...
   **Root cause:** ...
   **Fix:** ...
   **Verification:** <how you confirmed it worked>
   \`\`\`

   Only write a candidate entry if you VERIFIED the fix worked — i.e. you
   reproduced the original failure, applied the fix, and confirmed the
   symptom went away. Speculative fixes stay in the investigation log only.

3. Do NOT renumber or modify the canonical \`### 1..9\` issues. Those are
   promoted manually by a human reviewer after reading the candidate entries.

Proceed with Chrome MCP inspection and container log diagnosis as the skill
directs.
EOF
)"

  claude -p "$prompt"
}

# ─── Main ────────────────────────────────────────────────────────────────────

echo ""
echo -e "${BOLD}cb fix-environment${RESET} — triage the MFD local dev environment"
if [[ -n "$FAILING_URL" ]]; then
  echo -e "  ${DIM}Failing URL: $FAILING_URL${RESET}"
fi
echo ""

check_docker_daemon
check_docker_toolchain
check_frontend_env_started
check_target_container
check_traefik
check_rspack_build_health
probe_url

echo ""
case "$OVERALL_STATUS" in
  ok)
    echo -e "${GREEN}All deterministic checks passed.${RESET}"
    if [[ -n "$FAILING_URL" ]]; then
      echo -e "${DIM}If the browser still fails, the issue is likely a cookie, DNS,${RESET}"
      echo -e "${DIM}protocol, or browser-layer problem — handing off to Claude.${RESET}"
      hand_off_to_claude
    else
      echo -e "${DIM}Re-run with --url <failing-url> for deeper diagnosis.${RESET}"
    fi
    ;;
  fixed)
    echo -e "${GREEN}Applied fixes.${RESET} Reload the page in your browser."
    echo -e "${DIM}If it still fails, re-run with --url <failing-url>.${RESET}"
    ;;
  failed)
    echo -e "${YELLOW}Unresolved issues remain.${RESET}"
    hand_off_to_claude
    ;;
esac
echo ""
