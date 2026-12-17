#!/usr/bin/env bash
# =============================================================================
# setup-single.sh — set up Sarban on top of one repo (a single-repo setup)
#
# Adds Sarban's settings file, Claude Code tools (the kit) and the setup
# record to one git repo, or to a folder outside git. Never touches the code
# or the commits. Usually started by setup-project.sh (`sarban setup`), which
# picks the type; it can also be run on its own.
#
# Usage:
#   setup-single.sh [--root DIR] [--defaults] [--no-ai] [-h]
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

source "$SCRIPT_DIR/_project-common.sh"
project_parse_args "$@"
project_init single

# The libraries read WORKSPACE and the paths project_init set, at source time.
source "$SCRIPT_DIR/_ui.sh"
source "$SCRIPT_DIR/_settings.sh"
source "$SCRIPT_DIR/_deps.sh"
source "$SCRIPT_DIR/setup-plugins.sh"
source "$SCRIPTS_DIR/generate-missing-claude-md.sh"

# single_base_branch — the branch new feature branches start from: the
# recorded one on a rerun, else dev when origin/dev exists, else main, or
# master when only that exists. Confirmed with ask_line.
single_base_branch() {
  local default="$STATE_BASE_BRANCH"
  if [[ -z "$default" ]]; then
    default=main
    if git -C "$WORKSPACE" rev-parse --is-inside-work-tree &>/dev/null; then
      _has_ref() { git -C "$WORKSPACE" rev-parse --verify -q "$1" &>/dev/null; }
      if _has_ref refs/remotes/origin/dev; then
        default=dev
      elif ! _has_ref refs/remotes/origin/main && ! _has_ref refs/heads/main \
           && { _has_ref refs/remotes/origin/master || _has_ref refs/heads/master; }; then
        default=master
      fi
    fi
  fi
  echo ""
  PROJECT_BASE_BRANCH=$(ask_line "Base branch (new feature and fix branches start from it)" "$default")
  [[ -n "$PROJECT_BASE_BRANCH" ]] || PROJECT_BASE_BRANCH="$default"
  ok "Base branch: $PROJECT_BASE_BRANCH"
}

# single_claude_md — when the root has no CLAUDE.md, claude is on PATH and
# --no-ai was not given: ask, then have Claude write one.
SINGLE_CLAUDE_MD=""
single_claude_md() {
  [[ -f "$WORKSPACE/CLAUDE.md" ]] && return 0
  if [[ "$PROJECT_NO_AI" == 1 ]]; then
    info "No CLAUDE.md here; skipped (--no-ai)"
    return 0
  fi
  if ! command -v claude &>/dev/null; then
    info "No CLAUDE.md here, and claude is not on PATH to write one"
    return 0
  fi
  echo ""
  ask_yes_no "Write a CLAUDE.md for this repo with Claude (uses your Claude account)?" y || return 0
  if generate_claude_md_for "$WORKSPACE" "$(basename "$WORKSPACE")"; then
    SINGLE_CLAUDE_MD=1
  else
    warn "No CLAUDE.md was written"
  fi
}

main() {
  if [[ -n "$PROJECT_SELECT" || -n "$PROJECT_CLONE" || ${#PROJECT_CLONE_URLS[@]} -gt 0 ]]; then
    warn "--select, --clone and --clone-url are for a polyrepo workspace; ignored here"
  fi
  project_banner single
  project_settings single
  check_dependencies
  setup_trust_folder
  single_base_branch
  project_kit single
  single_claude_md
  project_git_exclude
  project_machine_tools single
  project_record single

  local -a written=()
  [[ -n "$SINGLE_CLAUDE_MD" ]] && written+=("CLAUDE.md            written by Claude for this repo")
  project_summary single "${written[@]}"
}

main
