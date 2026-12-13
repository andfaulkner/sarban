#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _ui.sh — colours, info/warn/error/ok and prompt_env_value (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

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

# ask_yes_no PROMPT DEFAULT — ask a yes / no question on stdin. DEFAULT is y or
# n and picks the hint ([Y/n] or [y/N]); Enter, end of input or
# SB_SETUP_DEFAULTS=1 take it. Returns 0 for yes, 1 for no. The prompt goes to
# stderr, so the caller's stdout stays clean.
ask_yes_no() {
  local prompt="$1" default="${2:-n}" hint answer
  case "$default" in [Yy]*) default=y; hint='[Y/n]' ;; *) default=n; hint='[y/N]' ;; esac
  if [[ "${SB_SETUP_DEFAULTS:-}" == 1 ]]; then
    printf '  %s %s %s (default)\n' "$prompt" "$hint" "$default" >&2
    [[ "$default" == y ]]
    return
  fi
  while true; do
    printf '  %s %s ' "$prompt" "$hint" >&2
    if ! IFS= read -r answer; then
      printf '\n' >&2
      answer=""
    fi
    case "${answer,,}" in
      "")      [[ "$default" == y ]]; return ;;
      y|yes)   return 0 ;;
      n|no)    return 1 ;;
      *)       printf '  Please answer y or n.\n' >&2 ;;
    esac
  done
}

# ask_line PROMPT DEFAULT — ask for one line on stdin and print the answer on
# stdout. Enter, end of input or SB_SETUP_DEFAULTS=1 give DEFAULT. The prompt
# goes to stderr.
ask_line() {
  local prompt="$1" default="${2:-}" answer=""
  local hint=""
  [[ -n "$default" ]] && hint=" [$default]"
  if [[ "${SB_SETUP_DEFAULTS:-}" == 1 ]]; then
    printf '  %s%s: %s (default)\n' "$prompt" "$hint" "$default" >&2
    printf '%s\n' "$default"
    return 0
  fi
  printf '  %s%s: ' "$prompt" "$hint" >&2
  IFS= read -r answer || { answer=""; printf '\n' >&2; }
  printf '%s\n' "${answer:-$default}"
}
