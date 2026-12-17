#!/usr/bin/env bash
# =============================================================================
# setup-polyrepo.sh — set up a polyrepo workspace: a folder that holds several
#   git repos (cloned into repos/, or already in the folder) plus the
#   generated context Claude needs to work across them.
#
# Adds Sarban's settings file, Claude Code tools (the kit), the repo lists,
# the base branches, the repo details and the integration map, and the setup
# record. Never deletes a repo, a file the user edited or a setting. Nothing
# from the Sarban dir's own repos is used: its repos/, its REPO_* settings
# and its .claude/selected-repo*.txt are never read. Usually started by
# setup-project.sh (`sarban setup`), which picks the type; it can also be run
# on its own.
#
# Usage:
#   setup-polyrepo.sh [--root DIR] [--defaults] [--no-ai] [--select all|a,b]
#                     [--clone a,b] [--clone-url URL]… [-h]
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
project_init polyrepo

# Repos come from repos/ (and the folder itself, below) only. REPO_SOURCES and
# REPO_EXTERNAL_* belong to the Sarban dir; values from the caller's
# environment must not reach discover_repos either.
REPO_SOURCES=repos
unset REPO_EXTERNAL_FILE REPO_EXTERNAL_TYPES REPO_EXTERNAL_INCLUDE REPO_EXTERNAL_EXCLUDE
ORG_NAME=""
GITHUB_HOST="github.com"
EXCLUDED_REPOS=("sarban")

# The libraries read WORKSPACE and the paths project_init set, at source time.
source "$SCRIPT_DIR/_ui.sh"
source "$SCRIPT_DIR/_settings.sh"
source "$SCRIPT_DIR/_deps.sh"
source "$SCRIPT_DIR/_env-utils.sh"
source "$SCRIPT_DIR/_github-utils.sh"
source "$SCRIPT_DIR/_repo-utils.sh"
source "$SCRIPT_DIR/_discovery.sh"
source "$SCRIPT_DIR/_selection.sh"
source "$SCRIPT_DIR/_context.sh"
source "$SCRIPT_DIR/setup-clone-repos.sh"
source "$SCRIPT_DIR/setup-plugins.sh"
source "$SCRIPTS_DIR/generate-missing-claude-md.sh"
source "$SCRIPTS_DIR/generate-repo-oneliners.sh"
source "$SCRIPTS_DIR/generate-integration-map.sh"

# ─── The Sarban dir ──────────────────────────────────────────────────────────

# polyrepo_exclude_roots — set SB_EXCLUDE_ROOTS to the folders whose repos
# must never be picked up: the code root, and the folder of the base settings
# file when that folder is a Sarban checkout (the Sarban dir). A base file
# elsewhere (~/.config/sarban/.env, a file in $HOME) adds nothing, so its
# folder cannot hide the user's own repos.
polyrepo_exclude_roots() {
  local roots="$SB_CODE_ROOT" dir
  if [[ -n "${SB_BASE_ENV_FILE:-}" ]]; then
    dir=$(dirname "$SB_BASE_ENV_FILE")
    if [[ -e "$dir/sb" && -e "$dir/scripts/sb-agents" && "$dir" != "$SB_CODE_ROOT" ]]; then
      roots+=$'\n'"$dir"
    fi
  fi
  SB_EXCLUDE_ROOTS="$roots"
}

# ─── Discovery ───────────────────────────────────────────────────────────────

# polyrepo_in_place — the git repos that are direct children of the root
# (repos/ and dot folders aside). Asks once whether to use them where they
# are; a repo with no origin remote is listed as skipped, with the reason.
polyrepo_in_place() {
  local dir name
  local -a found=() no_origin=()
  for dir in "$WORKSPACE"/*/; do
    [[ -d "$dir" ]] || continue
    dir="${dir%/}"
    name=$(basename "$dir")
    [[ "$name" == repos || "$name" == .* ]] && continue
    [[ -e "$dir/.git" ]] || continue
    if _sb_path_excluded "$dir"; then
      info "Skipped $name/: it is Sarban's own folder"
      continue
    fi
    if [[ -z "$(git -C "$dir" remote get-url origin 2>/dev/null || true)" ]]; then
      no_origin+=("$name")
    else
      found+=("$name")
    fi
  done
  local n
  for n in "${no_origin[@]}"; do
    warn "Skipped $n/: it has no origin remote (setup lists only repos with one)"
  done
  (( ${#found[@]} )) || return 0
  echo ""
  info "Git repos already in this folder: ${found[*]}"
  local count=0
  if ask_yes_no "Use the ${#found[@]} git repos already in this folder, where they are?" y; then
    for n in "${found[@]}"; do
      _record_repo "$n" "$WORKSPACE/$n" && count=$((count + 1))
    done
    info "Using ${count} repos in place"
  fi
}

# polyrepo_select_mode — the mode for the repo selector and the clone browser:
# the run's mode, except that an interactive run with no terminal on stdin
# takes the defaults (both read keys from /dev/tty).
polyrepo_select_mode() {
  if [[ "$PROJECT_MODE" == interactive && ! -t 0 ]]; then
    echo defaults
  else
    echo "$PROJECT_MODE"
  fi
}

polyrepo_discover() {
  echo ""
  echo -e "${BOLD}Repos${RESET}"
  polyrepo_exclude_roots
  discover_repos
  polyrepo_in_place
  verify_github_repos
  detect_backups
  load_previous_selections

  local mode
  mode=$(polyrepo_select_mode)
  if [[ "$mode" != "$PROJECT_MODE" && -z "$PROJECT_SELECT" ]]; then
    info "No terminal for the repo selector: the earlier selection (or every repo found) is kept; --select chooses"
  fi
  [[ -n "$PROJECT_SELECT" ]] && export SB_SETUP_SELECT="$PROJECT_SELECT"
  interactive_select "$mode"
  project_set_traps
}

# ─── Cloning ─────────────────────────────────────────────────────────────────

# polyrepo_clone_protocol — when repos of the org will be cloned and no URL
# template was chosen: ask ssh or https once (default: gh's git_protocol,
# else ssh) and set SB_CLONE_URL_TEMPLATE.
polyrepo_clone_protocol() {
  [[ -z "${SB_CLONE_URL_TEMPLATE:-}" ]] || return 0
  local default=ssh proto
  if command -v gh &>/dev/null; then
    proto=$(gh config get git_protocol 2>/dev/null || true)
    [[ "$proto" == https ]] && default=https
  fi
  proto=$(ask_line "Clone repos of ${ORG_NAME} over ssh or https?" "$default")
  case "$proto" in
    https) SB_CLONE_URL_TEMPLATE='https://{host}/{org}/{repo}.git' ;;
    *)     SB_CLONE_URL_TEMPLATE="$SB_CLONE_URL_TEMPLATE_DEFAULT" ;;
  esac
}

polyrepo_clone() {
  echo ""
  local answer
  local -a urls=()
  answer=$(ask_line "Git URLs to clone into repos/ (space separated, Enter for none)" "")
  if [[ -n "$answer" ]]; then
    read -ra urls <<<"$answer"
  fi
  urls+=("${PROJECT_CLONE_URLS[@]}")
  if (( ${#urls[@]} )); then
    clone_repo_urls "${urls[@]}"
  fi

  local mode
  mode=$(polyrepo_select_mode)
  if [[ -n "$PROJECT_CLONE" ]]; then
    export SB_SETUP_CLONE="$PROJECT_CLONE"
    [[ -n "$ORG_NAME" ]] && polyrepo_clone_protocol
    clone_additional_repos "$mode"
  elif [[ -n "$ORG_NAME" && "$GH_AVAILABLE" == true && "$mode" == interactive ]]; then
    polyrepo_clone_protocol
    clone_additional_repos "$mode"
    project_set_traps
  fi
  integrate_cloned_repos
}

# ─── Generation ──────────────────────────────────────────────────────────────

# polyrepo_ai_ok — true when a claude -p step may run: not --no-ai, claude on
# PATH and at least one repo selected.
polyrepo_ai_ok() {
  [[ "$PROJECT_NO_AI" != 1 ]] && command -v claude &>/dev/null && (( ${#SELECTED_REPOS[@]} ))
}

# polyrepo_oneliners_plain — .claude/repo-oneliners.txt from each repo's own
# files, without Claude (the generator's fallback).
polyrepo_oneliners_plain() {
  local repo
  {
    for repo in $(printf '%s\n' "${SELECTED_REPOS[@]}" | sort); do
      printf '%s\t%s\n' "$repo" "$(extract_oneliner "${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}")"
    done
  } > "$CLAUDE_DIR/repo-oneliners.txt"
  ok "Generated repo-oneliners.txt"
}

POLYREPO_WRITTEN=()

polyrepo_generate() {
  echo ""
  echo -e "${BOLD}Context files${RESET}"
  local n=${#SELECTED_REPOS[@]}

  # The repo list first: generate_missing_claude_md reads it.
  generate_repo_list

  if polyrepo_ai_ok; then
    local repo missing=0
    for repo in "${SELECTED_REPOS[@]}"; do
      [[ -f "${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}/CLAUDE.md" ]] || missing=$((missing + 1))
    done
    if (( missing )) \
       && ask_yes_no "Write a CLAUDE.md with Claude for the ${missing} selected repo(s) that have none (uses your Claude account)?" y; then
      generate_missing_claude_md
    fi
  fi

  generate_context_file
  generate_base_branches

  local details="$CLAUDE_DIR/repo-details.md" map="$CLAUDE_DIR/integration-map"
  if polyrepo_ai_ok; then
    if [[ "$REPOS_LIST_CHANGED" == true || ! -f "$details" ]]; then
      if ask_yes_no "Write .claude/repo-details.md with Claude (a few minutes)?" y; then
        generate_repo_details
      fi
    else
      ok "Repo list unchanged — keeping repo-details.md"
    fi
    if [[ "$REPOS_LIST_CHANGED" == true || ! -f "$CLAUDE_DIR/repo-oneliners.txt" ]] \
       && ask_yes_no "Write one-line repo descriptions with Claude?" y; then
      generate_repo_oneliners
    elif [[ ! -f "$CLAUDE_DIR/repo-oneliners.txt" || "$REPOS_LIST_CHANGED" == true ]]; then
      polyrepo_oneliners_plain
    else
      ok "Repo list unchanged — keeping repo-oneliners.txt"
    fi
    if [[ "$REPOS_LIST_CHANGED" == true || ! -d "$map" ]]; then
      if ask_yes_no "Build the integration map with Claude (it can take 10 minutes or more)?" y; then
        generate_integration_map
      fi
    else
      ok "Repo list unchanged — keeping the integration map"
    fi
  else
    if (( n == 0 )); then
      info "No repos selected — skipping the Claude steps"
    elif [[ "$PROJECT_NO_AI" == 1 ]]; then
      info "Skipping repo details and the integration map (--no-ai)"
    else
      info "claude not found — skipping repo details and the integration map"
    fi
    polyrepo_oneliners_plain
  fi

  generate_additional_directories

  POLYREPO_WRITTEN+=(".claude/selected-repos.txt and selected-repo-paths.txt: ${n} repo(s)")
  POLYREPO_WRITTEN+=(".claude/local-repos.md, base-branches.txt, repo-oneliners.txt")
  [[ -f "$details" ]] && POLYREPO_WRITTEN+=(".claude/repo-details.md")
  [[ -d "$map" ]] && POLYREPO_WRITTEN+=(".claude/integration-map/")
  return 0
}

main() {
  project_banner polyrepo
  local made
  for made in "$WORKSPACE/repos" "$CLAUDE_DIR" "$WORKSPACE/.sarban"; do
    _project_made "$made"
  done
  mkdir -p "$WORKSPACE/repos" "$CLAUDE_DIR" "$WORKSPACE/.sarban"
  project_settings polyrepo
  check_dependencies
  setup_trust_folder

  # GITHUB_ORG as this folder sees it (its own value, else the base file's).
  local org
  org=$(settings_get GITHUB_ORG)
  if [[ -n "$org" ]]; then
    export GITHUB_ORG="$org"
  else
    unset GITHUB_ORG
  fi
  resolve_github_org "$(polyrepo_select_mode)"

  project_kit polyrepo
  polyrepo_discover
  polyrepo_clone
  polyrepo_generate
  project_git_exclude
  project_machine_tools polyrepo

  local repos
  repos=$(printf '%s\n' "${SELECTED_REPOS[@]}" | sort | paste -sd, -)
  project_record polyrepo --repos "$repos"

  project_summary polyrepo "${POLYREPO_WRITTEN[@]}"
  if (( ${#SELECTED_REPOS[@]} == 0 )); then
    echo ""
    echo "  No repos are selected yet. Put git repos in repos/ (or in this folder),"
    echo "  then run 'sarban setup' again, or clone one: sarban setup --clone-url <url>"
  else
    echo "  Use 'sarban git <cmd>' for git across the repos, 'sarban regenerate-context'"
    echo "  to rebuild the context files."
  fi
}

main
