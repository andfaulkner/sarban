#!/usr/bin/env bash
# =============================================================================
# setup-project.sh — the one entry point of Sarban setup for a folder
#
# `sarban setup` and the dashboard's Setup button run this. It reads the
# folder's setup state and:
#   - in a Sarban checkout, runs that checkout's own scripts/setup/setup.sh;
#   - in a folder set up before, describes a rerun and runs it with the
#     recorded type (a different --type is an error);
#   - else asks the type (single repo or polyrepo workspace), warns when a
#     polyrepo workspace would go into a folder that looks like one codebase,
#     and hands over to setup-single.sh or setup-polyrepo.sh.
#
# Usage: setup-project.sh [--type single|polyrepo] [--root DIR] [--rerun]
#          [--confirmed-codebase] [--defaults] [--no-ai] [--select all|a,b]
#          [--clone a,b] [--clone-url URL]… [-h]
#
# See docs/todos/todo-sarban-project-setup.md, Part 4.
# =============================================================================

set -euo pipefail

# Associative arrays (declare -A) need bash 4+; macOS ships 3.2 as /bin/bash
if (( BASH_VERSINFO[0] < 4 )); then
  for _b in /opt/homebrew/bin/bash /usr/local/bin/bash; do
    [[ -x "$_b" ]] && exec "$_b" "$0" "$@"
  done
  echo "[setup] ERROR: bash >= 4 required (found $BASH_VERSION). Install with: brew install bash" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DIR="$(dirname "$SCRIPT_DIR")"
SB_CODE_ROOT="$(dirname "$SCRIPTS_DIR")"

ORIG_ARGS=("$@")
source "$SCRIPT_DIR/_project-common.sh"
project_parse_args "$@"

# Only the prompts and messages are needed here; the type scripts source the
# rest for the root.
source "$SCRIPT_DIR/_ui.sh"

# ask_type — 1) single 2) polyrepo, default 1. Prints the type.
ask_type() {
  local answer
  while true; do
    answer=$(ask_line "Set up this folder as: 1) Single repo  2) Polyrepo workspace" 1)
    case "${answer,,}" in
      1|single|s)   echo single; return ;;
      2|polyrepo|p) echo polyrepo; return ;;
      *) printf '  Please answer 1 or 2.\n' >&2 ;;
    esac
  done
}

main() {
  local look="$PWD"
  if [[ -n "$PROJECT_ROOT" ]]; then
    [[ -d "$PROJECT_ROOT" ]] || { error "No such folder: $PROJECT_ROOT"; exit 1; }
    look="$PROJECT_ROOT"
  fi
  project_read_state "$look"

  # 2. A Sarban checkout has its own setup.
  if [[ "$STATE_KIND" == checkout ]]; then
    info "$STATE_ROOT is a Sarban checkout: running its own ./sb setup"
    local -a pass=()
    [[ "$PROJECT_MODE" == defaults ]] && pass+=(--defaults)
    exec "$BASH" "$STATE_ROOT/scripts/setup/setup.sh" "${pass[@]}"
  fi

  local type root
  if [[ "$STATE_STATUS" == done && -n "$STATE_TYPE" ]]; then
    # 3. Set up before: the type is the recorded one.
    type="$STATE_TYPE"
    root="$STATE_ROOT"
    if [[ -n "$PROJECT_TYPE" && "$PROJECT_TYPE" != "$type" ]]; then
      error "this folder was set up as $type; a rerun keeps the type"
      exit 1
    fi
    local type_name="$type"
    case "$type" in single) type_name="single-repo" ;; polyrepo) type_name="polyrepo workspace" ;; esac
    echo ""
    echo -e "${BOLD}Rerun the $type_name setup?${RESET}"
    sb_helper setup rerun-text --dir "$root" | sed 's/^/  /'
    echo ""
    if [[ "$PROJECT_RERUN_FLAG" != 1 ]]; then
      if [[ "${SB_SETUP_DEFAULTS:-}" == 1 ]]; then
        printf '  Run setup again? [y/N] y (--defaults)\n' >&2
      elif ! ask_yes_no "Run setup again?" n; then
        echo "Nothing changed."
        exit 0
      fi
    fi
  else
    # 4. Not set up yet: the type, the root and its checks.
    type="$PROJECT_TYPE"
    [[ -n "$type" ]] || type=$(ask_type)
    if [[ -n "$PROJECT_ROOT" ]]; then
      root=$(_project_real "$PROJECT_ROOT")
    elif [[ "$type" == single ]]; then
      root="$STATE_ROOT"
    else
      root=$(_project_real "$PWD")
    fi
    local reason
    if reason=$(project_refused "$root"); then
      error "$root cannot be set up: $reason"
      exit 1
    fi
    if [[ "$type" == polyrepo && "$PROJECT_CONFIRMED" != 1 ]]; then
      local signs
      signs=$(sb_helper setup signs --dir "$root")
      if [[ -n "$signs" ]]; then
        echo ""
        warn "This folder looks like one codebase:"
        sed 's/^/    /' <<<"$signs"
        echo "  A polyrepo workspace clones other repos into repos/ here and writes"
        echo "  CLAUDE.md and .claude/ files beside your code."
        if ! ask_yes_no "Make it a polyrepo workspace anyway?" n; then
          echo "Nothing changed."
          exit 1
        fi
      fi
    fi
  fi

  # 5. Hand over to the type's script.
  local script="$SCRIPT_DIR/setup-$type.sh"
  if [[ ! -f "$script" ]]; then
    error "The $type setup is not available yet: $script does not exist"
    exit 1
  fi
  exec "$BASH" "$script" "${ORIG_ARGS[@]}" --type "$type" --root "$root"
}

main
