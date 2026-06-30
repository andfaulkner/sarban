#!/usr/bin/env bash
# =============================================================================
# regenerate-api-route-map.sh
#
# Regenerates docs/reference/api-route-map.md by invoking Claude Code to scan
# every repository in repos/ and map all API routes, frontend callers,
# backend-to-backend calls, and gRPC routes.
#
# Prerequisites: claude CLI, git, gh CLI
# Expected runtime: 20-40 minutes (Claude Code does the heavy lifting)
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
REPOS_DIR="$WORKSPACE_DIR/repos"
OUTPUT_FILE="$WORKSPACE_DIR/docs/reference/api-route-map.md"
LAST_RUN_FILE="$SCRIPT_DIR/last-run.txt"
CLONE_SCRIPT="$SCRIPT_DIR/clone-all-repos-for-api.sh"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

# ─── Pre-flight checks ──────────────────────────────────────────────────────

if ! command -v claude &>/dev/null; then
  echo "${RED}Error: 'claude' CLI not found. Install Claude Code first.${RESET}" >&2
  exit 1
fi

# ─── Show last-run info and confirm ─────────────────────────────────────────

echo ""
echo "${BOLD}Regenerate API Route Map${RESET}"
echo "${DIM}────────────────────────${RESET}"
echo ""

if [[ -f "$LAST_RUN_FILE" ]]; then
  last_run_date=$(cat "$LAST_RUN_FILE")
  last_run_epoch=$(date -j -f "%Y-%m-%d" "$last_run_date" "+%s" 2>/dev/null || date -d "$last_run_date" "+%s" 2>/dev/null || echo 0)
  now_epoch=$(date "+%s")
  days_ago=$(( (now_epoch - last_run_epoch) / 86400 ))

  echo "  Last updated: ${CYAN}${last_run_date}${RESET} (${days_ago} days ago)"

  if [[ $days_ago -lt 7 ]]; then
    echo ""
    echo "  ${YELLOW}The API route map was updated only ${days_ago} day(s) ago.${RESET}"
    echo "  ${DIM}Regenerating is likely unnecessary unless repos have changed significantly.${RESET}"
  fi
elif [[ -f "$OUTPUT_FILE" ]]; then
  file_date=$(head -5 "$OUTPUT_FILE" | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}' | head -1)
  file_date="${file_date:-unknown}"
  echo "  Last generated: ${CYAN}${file_date}${RESET} (from file header)"
else
  echo "  ${DIM}No existing API route map found. This will be a fresh generation.${RESET}"
fi

echo ""
echo "  ${YELLOW}WARNING: This process takes approximately 20-40 minutes.${RESET}"
echo "  ${DIM}Claude Code will scan all repos, extract routes, map callers, and assemble the document.${RESET}"
echo ""

read -rp "  Are you sure you want to proceed? [y/N] " confirm
if [[ ! "$confirm" =~ ^[Yy] ]]; then
  echo ""
  echo "  ${DIM}Cancelled.${RESET}"
  echo ""
  exit 0
fi

echo ""

# ─── Clone/pull repos ───────────────────────────────────────────────────────

echo "${BOLD}Step 1/3: Ensuring all required repos are cloned${RESET}"
echo ""

if [[ ! -d "$REPOS_DIR" ]]; then
  mkdir -p "$REPOS_DIR"
fi

pushd "$REPOS_DIR" > /dev/null
bash "$CLONE_SCRIPT"
popd > /dev/null

echo ""
echo "${GREEN}Repos ready.${RESET}"
echo ""

# ─── Run Claude Code to regenerate ──────────────────────────────────────────

echo "${BOLD}Step 2/3: Running Claude Code to map all API routes${RESET}"
echo "${DIM}This is the long step — Claude will scan every repo and build the map.${RESET}"
echo ""

PROMPT=$(cat <<'CLAUDE_PROMPT'
You are regenerating the API route map for the Cloudbeds MFD ecosystem.

IMPORTANT: Write your output to docs/reference/api-route-map.md. This is the ONLY file you should create or modify.

Search every repository in the ./repos directory (not just the selected ones in .claude/selected-repos.txt — ALL repos in ./repos/). Also check .claude/selected-repo-paths.txt for repos that may live outside repos/ — read from their actual paths.

Also consult Unblocked for institutional context about the API routes (use the mcp__unblocked__context_research tool with high effort).

## What to map

1. **All API route definitions** — every route across every repo, mapped to its source file:
   - MFD PHP monolith: CodeIgniter routes (routes.php, routes_api_v1_*.php, routes_guest_profiles.php), Symfony routes (symfony-api-routes/*.php), and connect/ controllers (implicit routing)
   - MFD Symfony OpenAPI spec: extract @OA annotations from controllers listed in system/OpenApi.php's generatePaymentsDoc()
   - payments-configuration-service: Spring Boot @*Mapping annotations
   - accounting-service: Spring Boot controllers + OpenAPI spec
   - payment-element-api-service: Laravel routes + #[Route] attributes
   - payment-methods-service-php: Laravel routes + #[Route] attributes
   - reporting-service: Flask-Smorest blueprint routes
   - Any other service repos found in ./repos with route definitions

2. **Frontend → API route calls** — which MFE files call which routes:
   - Central definitions in mfd-common/src/libs/api/reactQuery/keys/ (queries and mutations)
   - Service classes in mfd-core/src/services/ (especially PaymentsService)
   - Direct API URL references in each MFE repo

3. **Backend → backend REST calls** — which backend services call which other services:
   - MFD → external services (Guzzle, cURL, HttpClient)
   - External services → MFD
   - Service-to-service calls

4. **gRPC route map** — reference docs/reference/payments-processing-service-grpc-route-map.md and cross-reference with:
   - Proto files
   - gRPC client usage in accounting-service
   - MFD gRPC client registry (grpc_clients.php)

5. **Kafka event topics** — CDC, domain events, DLQ topics

## Output format

Write a single comprehensive markdown document to docs/reference/api-route-map.md with:
- Table of contents
- Section 1: API Route Definitions (organized by service, with tables of route → file)
- Section 2: Frontend → API Route Calls
- Section 3: Backend → Backend REST Calls
- Section 4: gRPC Route Map
- Section 5: Kafka Event Topics

Use markdown tables throughout. Include every route — do not summarize or abbreviate.
Set the "Generated:" date in the header to today's date.

This document must be exhaustive. Use parallel subagents to speed up the work:
- Agent A: Extract MFD monolith routes (CodeIgniter + Symfony + connect controllers)
- Agent B: Extract external service routes
- Agent C: Map frontend callers
- Agent D: Map backend-to-backend + gRPC callers

Assemble the final document from all agents' output.
CLAUDE_PROMPT
)

claude --print \
  --allowedTools "Bash(grep:*),Bash(find:*),Bash(ls:*),Bash(wc:*),Bash(head:*),Bash(cat:*),Read,Write,Edit,Glob,Grep,Agent,mcp__unblocked__context_research" \
  --max-turns 100 \
  --verbose \
  "$PROMPT"

# ─── Verify and record ──────────────────────────────────────────────────────

echo ""

if [[ -f "$OUTPUT_FILE" ]]; then
  line_count=$(wc -l < "$OUTPUT_FILE")
  echo "${GREEN}${BOLD}Step 3/3: API route map regenerated successfully${RESET}"
  echo "  ${DIM}Output: ${OUTPUT_FILE}${RESET}"
  echo "  ${DIM}Lines:  ${line_count}${RESET}"

  # Record the run date
  date "+%Y-%m-%d" > "$LAST_RUN_FILE"
  echo "  ${DIM}Last-run recorded: $(cat "$LAST_RUN_FILE")${RESET}"
else
  echo "${RED}Error: Output file was not created. Claude Code may have failed.${RESET}" >&2
  exit 1
fi

echo ""
echo "${DIM}Done. The API route map is at: docs/reference/api-route-map.md${RESET}"
echo ""
