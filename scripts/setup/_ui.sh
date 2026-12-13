#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _ui.sh — colours, info/warn/error/ok and prompt_env_value (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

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

# prompt_env_value LABEL CURRENT DETECTED — ask with the current .env value
# (else the detected one) as the default; Enter keeps the default.
prompt_env_value() {
  local label="$1" default="${2:-$3}" answer
  printf '  %s [%s]: ' "$label" "$default" >&2
  read -r answer
  echo "${answer:-$default}"
}
