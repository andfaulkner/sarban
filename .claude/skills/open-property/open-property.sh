#!/usr/bin/env bash
# =============================================================================
# open-property.sh — Look up a property by PropertyId and environment
#
# Reads tests/mock-data/example-hotels.csv and outputs property info.
#
# Usage:
#   ./scripts/open-property.sh <PropertyId> [env]   # env: stage (default) or prod
#   ./scripts/open-property.sh --list [env]          # List properties (default: stage)
#   ./scripts/open-property.sh --list all            # List all environments
#
# Output (key=value to stdout):
#   PROPERTY_NAME=...
#   PROPERTY_ID=...
#   PROPERTY_ENV=...
#   PROPERTY_URL=...
#   PROPERTY_GATEWAY=...
#   PROPERTY_COUNTRY=...
#   PROPERTY_REGION=...
#   PROPERTY_MODE=...
#   DASHBOARD_URL=...
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Script lives in .claude/skills/open-property/ — workspace root is 3 levels up
WORKSPACE="$(cd "$SCRIPT_DIR/../../.." && pwd)"
HOTELS_CSV="$WORKSPACE/tests/mock-data/example-hotels.csv"

if [[ ! -f "$HOTELS_CSV" ]]; then
  echo "Error: $HOTELS_CSV not found" >&2
  exit 1
fi

# ─── Parse args ──────────────────────────────────────────────────────────────

MODE=""
PROPERTY_ID=""
ENV_FILTER="Stage"  # default

if [[ $# -eq 0 ]]; then
  echo "Usage: open-property.sh <PropertyId> [stage|prod] | --list [stage|prod|all]" >&2
  exit 1
fi

case "$1" in
  --list|-l) MODE="list" ;;
  --help|-h)
    echo "Usage: open-property.sh <PropertyId> [stage|prod] | --list [stage|prod|all]"
    exit 0
    ;;
  *) MODE="lookup"; PROPERTY_ID="$1" ;;
esac

# Parse optional env argument
if [[ $# -ge 2 ]]; then
  case "$(echo "$2" | tr '[:upper:]' '[:lower:]')" in
    prod|production) ENV_FILTER="Prod" ;;
    stage|staging)   ENV_FILTER="Stage" ;;
    all)             ENV_FILTER="all" ;;
    *) echo "Error: Unknown environment '$2'. Use: stage, prod, or all" >&2; exit 1 ;;
  esac
fi

# ─── Helper: check if env matches filter ────────────────────────────────────

env_matches() {
  local row_env="$1"
  [[ "$ENV_FILTER" == "all" ]] && return 0
  [[ "$row_env" == "$ENV_FILTER" ]] && return 0
  return 1
}

# ─── List mode ──────────────────────────────────────────────────────────────

if [[ "$MODE" == "list" ]]; then
  printf "%-20s %-5s %-50s %-28s %-4s %-4s %-5s\n" \
    "PropertyId" "Env" "Name" "Gateway" "CC" "Rgn" "Mode" >&2
  printf "%-20s %-5s %-50s %-28s %-4s %-4s %-5s\n" \
    "--------------------" "-----" "--------------------------------------------------" \
    "----------------------------" "----" "----" "-----" >&2
  while IFS=, read -r name env region mode pid url gateway country rest; do
    env_matches "$env" || continue
    [[ -z "$url" ]] && continue
    [[ -z "$pid" ]] && continue
    [[ "$name" == *"BROKEN"* ]] && continue
    [[ "$name" == *"DO NOT TOUCH"* ]] && continue
    printf "%-20s %-5s %-50s %-28s %-4s %-4s %-5s\n" \
      "$pid" "$env" "$name" "$gateway" "$country" "$region" "$mode"
  done < "$HOTELS_CSV"
  exit 0
fi

# ─── Lookup by PropertyId ───────────────────────────────────────────────────

# First try the requested environment
found=false
while IFS=, read -r name env region mode pid url gateway country rest; do
  env_matches "$env" || continue
  [[ "$pid" != "$PROPERTY_ID" ]] && continue

  # Strip #fragment from URL
  url="${url%%#*}"

  cat <<EOF
PROPERTY_NAME=$name
PROPERTY_ID=$pid
PROPERTY_ENV=$env
PROPERTY_URL=$url
PROPERTY_GATEWAY=$gateway
PROPERTY_COUNTRY=$country
PROPERTY_REGION=$region
PROPERTY_MODE=$mode
DASHBOARD_URL=${url}#/dashboard
EOF
  found=true
  break
done < "$HOTELS_CSV"

if [[ "$found" == "true" ]]; then
  exit 0
fi

# Not found in requested env — check if it exists in another env
alt_env=""
alt_name=""
while IFS=, read -r name env region mode pid url gateway country rest; do
  [[ "$pid" != "$PROPERTY_ID" ]] && continue
  alt_env="$env"
  alt_name="$name"
  break
done < "$HOTELS_CSV"

if [[ -n "$alt_env" ]]; then
  echo "Error: Property '$PROPERTY_ID' ($alt_name) exists in $alt_env, not ${ENV_FILTER}." >&2
  echo "" >&2
  echo "Run with: open-property.sh $PROPERTY_ID $(echo "$alt_env" | tr '[:upper:]' '[:lower:]')" >&2
  exit 2
else
  echo "Error: No property found with ID '$PROPERTY_ID' in any environment." >&2
  echo "" >&2
  echo "Run with --list to see available properties." >&2
  exit 1
fi
