#!/usr/bin/env bash
# =============================================================================
# select-hotel.sh — Interactive property selector with fuzzy search
#
# Reads tests/mock-data/example-hotels.csv, filters to staging properties,
# and lets the user pick one with fuzzy search. Also generates a random
# guest name from tests/mock-data/example-names.txt.
#
# Output (to stdout as key=value for easy parsing):
#   HOTEL_NAME=...
#   HOTEL_URL=...
#   HOTEL_PROPERTY_ID=...
#   HOTEL_GATEWAY=...
#   HOTEL_COUNTRY=...
#   HOTEL_ENV=...
#   HOTEL_MODE=...
#   GUEST_FIRST=...
#   GUEST_LAST=...
#   GUEST_EMAIL=...
#   RESERVATION_URL=...
#
# Usage:
#   ./scripts/select-hotel.sh                  # Interactive
#   ./scripts/select-hotel.sh --query "taco"   # Pre-filter
#   ./scripts/select-hotel.sh --index 3        # Select by index (1-based)
#   ./scripts/select-hotel.sh --random         # Random staging property
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
HOTELS_CSV="$WORKSPACE/tests/mock-data/example-hotels.csv"
NAMES_FILE="$WORKSPACE/tests/mock-data/example-names.txt"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]] && [[ -t 2 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

# ─── Parse args ──────────────────────────────────────────────────────────────

QUERY=""
INDEX=""
RANDOM_PICK=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --query|-q) QUERY="$2"; shift 2 ;;
    --index|-i) INDEX="$2"; shift 2 ;;
    --random|-r) RANDOM_PICK=true; shift ;;
    --help|-h)
      echo "Usage: select-hotel.sh [--query <text>] [--index <n>] [--random]"
      exit 0
      ;;
    *) QUERY="$1"; shift ;;
  esac
done

# ─── Validate files ──────────────────────────────────────────────────────────

if [[ ! -f "$HOTELS_CSV" ]]; then
  echo "Error: $HOTELS_CSV not found" >&2
  exit 1
fi

if [[ ! -f "$NAMES_FILE" ]]; then
  echo "Error: $NAMES_FILE not found" >&2
  exit 1
fi

# ─── Load staging properties ─────────────────────────────────────────────────

declare -a NAMES=()
declare -a URLS=()
declare -a PIDS=()
declare -a GATEWAYS=()
declare -a COUNTRIES=()
declare -a MODES=()

while IFS=, read -r name env region mode pid url gateway country rest; do
  # Skip header and non-Stage rows
  [[ "$env" != "Stage" ]] && continue
  # Skip rows with empty URL or broken markers
  [[ -z "$url" ]] && continue
  [[ "$name" == *"BROKEN"* ]] && continue
  [[ "$name" == *"DO NOT TOUCH"* ]] && continue

  NAMES+=("$name")
  # Strip any #fragment from URL
  url="${url%%#*}"
  URLS+=("$url")
  PIDS+=("$pid")
  GATEWAYS+=("$gateway")
  COUNTRIES+=("$country")
  MODES+=("$mode")
done < "$HOTELS_CSV"

TOTAL=${#NAMES[@]}

if [[ $TOTAL -eq 0 ]]; then
  echo "Error: No staging properties found in CSV" >&2
  exit 1
fi

# ─── Filter by query ─────────────────────────────────────────────────────────

declare -a FILTERED_IDX=()

if [[ -n "$QUERY" ]]; then
  query_lower=$(echo "$QUERY" | tr '[:upper:]' '[:lower:]')
  for i in $(seq 0 $((TOTAL - 1))); do
    haystack=$(echo "${NAMES[$i]} ${GATEWAYS[$i]} ${COUNTRIES[$i]} ${MODES[$i]}" | tr '[:upper:]' '[:lower:]')
    if [[ "$haystack" == *"$query_lower"* ]]; then
      FILTERED_IDX+=("$i")
    fi
  done
else
  for i in $(seq 0 $((TOTAL - 1))); do
    FILTERED_IDX+=("$i")
  done
fi

if [[ ${#FILTERED_IDX[@]} -eq 0 ]]; then
  echo "No properties match '$QUERY'" >&2
  exit 1
fi

# ─── Select property ────────────────────────────────────────────────────────

selected_idx=""

if [[ -n "$INDEX" ]]; then
  # Direct index selection (1-based into filtered list)
  if [[ "$INDEX" -ge 1 ]] && [[ "$INDEX" -le ${#FILTERED_IDX[@]} ]]; then
    selected_idx="${FILTERED_IDX[$((INDEX - 1))]}"
  else
    echo "Index out of range (1-${#FILTERED_IDX[@]})" >&2
    exit 1
  fi

elif [[ "$RANDOM_PICK" == true ]]; then
  # Random selection
  rand=$((RANDOM % ${#FILTERED_IDX[@]}))
  selected_idx="${FILTERED_IDX[$rand]}"

elif [[ ${#FILTERED_IDX[@]} -eq 1 ]]; then
  # Single match — auto-select
  selected_idx="${FILTERED_IDX[0]}"
  echo "${BOLD}Auto-selected:${RESET} ${NAMES[$selected_idx]}" >&2

else
  # Interactive: show list and ask
  echo "" >&2
  echo "${BOLD}Staging Properties${RESET} (${#FILTERED_IDX[@]} results)" >&2
  echo "" >&2

  for j in $(seq 0 $((${#FILTERED_IDX[@]} - 1))); do
    i="${FILTERED_IDX[$j]}"
    num=$((j + 1))
    printf "  ${CYAN}%2d)${RESET} %-45s ${DIM}%-8s %-25s %s${RESET}\n" \
      "$num" "${NAMES[$i]}" "${MODES[$i]}" "${GATEWAYS[$i]}" "${COUNTRIES[$i]}" >&2
  done

  echo "" >&2
  read -rp "  Select [1-${#FILTERED_IDX[@]}] or search: " choice <&2

  if [[ "$choice" =~ ^[0-9]+$ ]]; then
    if [[ "$choice" -ge 1 ]] && [[ "$choice" -le ${#FILTERED_IDX[@]} ]]; then
      selected_idx="${FILTERED_IDX[$((choice - 1))]}"
    else
      echo "Invalid selection" >&2
      exit 1
    fi
  else
    # Treat as search and recurse
    exec "$0" --query "$choice"
  fi
fi

# ─── Generate guest name ────────────────────────────────────────────────────

# shuf isn't available on macOS by default — use awk+RANDOM instead
total_names=$(wc -l < "$NAMES_FILE" | tr -d ' ')
rand_line=$(( (RANDOM % total_names) + 1 ))
guest_line=$(awk "NR==$rand_line" "$NAMES_FILE")
guest_first=$(echo "$guest_line" | awk '{print $1}')
guest_last=$(echo "$guest_line" | awk '{print $2}')
guest_email=$(echo "${guest_first}.${guest_last}" | tr '[:upper:]' '[:lower:]' | tr -d "'")
guest_email="${guest_email}@test-cloudbeds.com"

# ─── Build reservation URL ──────────────────────────────────────────────────

base_url="${URLS[$selected_idx]}"
reservation_url="${base_url}#/reservations/create"

# ─── Output ──────────────────────────────────────────────────────────────────

cat <<EOF
HOTEL_NAME=${NAMES[$selected_idx]}
HOTEL_URL=${URLS[$selected_idx]}
HOTEL_PROPERTY_ID=${PIDS[$selected_idx]}
HOTEL_GATEWAY=${GATEWAYS[$selected_idx]}
HOTEL_COUNTRY=${COUNTRIES[$selected_idx]}
HOTEL_ENV=Stage
HOTEL_MODE=${MODES[$selected_idx]}
GUEST_FIRST=${guest_first}
GUEST_LAST=${guest_last}
GUEST_EMAIL=${guest_email}
RESERVATION_URL=${reservation_url}
EOF

# Also print a summary to stderr for the user
echo "" >&2
echo "${GREEN}Selected:${RESET} ${NAMES[$selected_idx]} (${GATEWAYS[$selected_idx]}, ${COUNTRIES[$selected_idx]})" >&2
echo "${GREEN}Guest:${RESET}    ${guest_first} ${guest_last} <${guest_email}>" >&2
echo "${GREEN}URL:${RESET}      ${reservation_url}" >&2
echo "" >&2
