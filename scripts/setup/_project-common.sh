#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _project-common.sh — the parts setup-project.sh, setup-single.sh and
#   setup-polyrepo.sh share: argument parsing, the root and its state, the
#   banner, the settings, the kit, the machine-wide tools, the git exclude,
#   the record and the closing summary.
#
#   Source-able only. It sources no other library, because the libraries fill
#   WORKSPACE and the paths under it when they are sourced: a type script
#   sources this file, calls project_parse_args and project_init (which set
#   WORKSPACE and the rest for the root), and only then sources the libraries
#   at top level. The functions below call info / warn / ask_yes_no and the
#   rest from those libraries, so they run after that.
#
#   See docs/todos/todo-sarban-project-setup.md, Part 4.
# =============================================================================

# The helper that holds the setup data layer (sb-agents-setup.py).
: "${SB_HELPER:=$SB_CODE_ROOT/scripts/sb-agents-helper.py}"

sb_helper() { python3 "$SB_HELPER" "$@"; }

# Messages that work before _ui.sh is sourced.
_project_die() { printf '✖ %s\n' "$*" >&2; exit 1; }

project_usage() {
  cat <<'USAGE'
Usage: sarban setup [options]
       scripts/setup/setup-project.sh [options]

Set up Sarban in this folder: as a single repo (Sarban's settings and Claude
Code tools on top of one codebase) or as a polyrepo workspace (a folder that
holds several repos and a generated map of how they connect).

Options:
  --type single|polyrepo   the type (asked when not given; a rerun keeps it)
  --root DIR               the folder to set up (default: see below)
  --rerun                  run again without asking first
  --confirmed-codebase     make a polyrepo workspace in a folder that looks
                           like one codebase without asking
  --defaults               ask nothing: every question takes its default
  --no-ai                  skip every step that runs claude -p
  --select all|a,b         polyrepo: the repos to select, no selector
  --clone a,b              polyrepo: repos of the GitHub org to clone
  --clone-url URL          polyrepo: a git URL to clone into repos/ (repeatable)
  -h, --help               this text

The root: the folder an earlier setup recorded; else, for a single repo, the
top of the git repo you are in (the current folder outside git), and for a
polyrepo workspace the current folder.
USAGE
}

# project_parse_args ARG… — set PROJECT_TYPE, PROJECT_ROOT, PROJECT_RERUN_FLAG,
# PROJECT_CONFIRMED, PROJECT_MODE (interactive|defaults), PROJECT_NO_AI,
# PROJECT_SELECT, PROJECT_CLONE and PROJECT_CLONE_URLS. --defaults also
# exports SB_SETUP_DEFAULTS=1, so ask_yes_no and ask_line take their default.
project_parse_args() {
  PROJECT_TYPE="" PROJECT_ROOT="" PROJECT_RERUN_FLAG=0 PROJECT_CONFIRMED=0
  PROJECT_MODE=interactive PROJECT_NO_AI=0 PROJECT_SELECT="" PROJECT_CLONE=""
  PROJECT_CLONE_URLS=()
  while (( $# )); do
    case "$1" in
      --type)       [[ $# -ge 2 ]] || _project_die "--type needs single or polyrepo"
                    PROJECT_TYPE="$2"; shift ;;
      --type=*)     PROJECT_TYPE="${1#*=}" ;;
      --root)       [[ $# -ge 2 ]] || _project_die "--root needs a folder"
                    PROJECT_ROOT="$2"; shift ;;
      --root=*)     PROJECT_ROOT="${1#*=}" ;;
      --rerun)      PROJECT_RERUN_FLAG=1 ;;
      --confirmed-codebase) PROJECT_CONFIRMED=1 ;;
      --defaults)   PROJECT_MODE=defaults ;;
      --no-ai)      PROJECT_NO_AI=1 ;;
      --select)     [[ $# -ge 2 ]] || _project_die "--select needs all or a list"
                    PROJECT_SELECT="$2"; shift ;;
      --select=*)   PROJECT_SELECT="${1#*=}" ;;
      --clone)      [[ $# -ge 2 ]] || _project_die "--clone needs a list of repo names"
                    PROJECT_CLONE="$2"; shift ;;
      --clone=*)    PROJECT_CLONE="${1#*=}" ;;
      --clone-url)  [[ $# -ge 2 ]] || _project_die "--clone-url needs a URL"
                    PROJECT_CLONE_URLS+=("$2"); shift ;;
      --clone-url=*) PROJECT_CLONE_URLS+=("${1#*=}") ;;
      -h|--help)    project_usage; exit 0 ;;
      *)            printf '✖ unknown option: %s\n\n' "$1" >&2; project_usage >&2; exit 2 ;;
    esac
    shift
  done
  case "$PROJECT_TYPE" in
    ""|single|polyrepo) ;;
    *) _project_die "--type must be single or polyrepo, not '$PROJECT_TYPE'" ;;
  esac
  if [[ "$PROJECT_MODE" == defaults ]]; then
    export SB_SETUP_DEFAULTS=1
  fi
  return 0
}

# _project_real DIR — DIR with every symlink resolved (it must exist).
_project_real() { (cd "$1" 2>/dev/null && pwd -P); }

# project_refused DIR — print why DIR cannot be a root ($HOME, /) and return
# 0; return 1 when it can be one. Same rule as root_refused in
# sb-agents-setup.py.
project_refused() {
  local dir home
  dir=$(_project_real "$1") || return 1
  if [[ "$dir" == / ]]; then
    echo "it is the top folder of the disk (/)"
    return 0
  fi
  home=$(_project_real "$HOME" 2>/dev/null || true)
  if [[ -n "$home" && "$dir" == "$home" ]]; then
    echo "it is your home folder"
    return 0
  fi
  return 1
}

# project_read_state DIR — set the STATE_* variables from `setup state --json`
# for DIR: STATE_KIND, STATE_STATUS, STATE_TYPE, STATE_ROOT, STATE_RUNS,
# STATE_BASE_BRANCH, STATE_HAS_SETTINGS (1 when the record lists the
# settings), STATE_KNOWN_KEYS (newline-separated keys asked about before),
# STATE_HAS_KIT and STATE_KIT_GROUPS (comma list).
project_read_state() {
  local dir="$1" json assignments
  json=$(sb_helper setup state --json --dir "$dir") \
    || _project_die "could not read the setup state of $dir"
  assignments=$(python3 -c '
import json, shlex, sys
d = json.loads(sys.argv[1])
r = d.get("record") or {}
s = r.get("settings")
kit = r.get("kit") if isinstance(r.get("kit"), dict) else None
known = []
if isinstance(s, dict):
    for part in ("reused", "declined", "own"):
        known += [k for k in (s.get(part) or []) if isinstance(k, str)]
out = {
    "STATE_KIND": d.get("kind") or "",
    "STATE_STATUS": d.get("status") or "",
    "STATE_TYPE": d.get("type") or "",
    "STATE_ROOT": d.get("root") or "",
    "STATE_RUNS": str(r.get("runs") or 0),
    "STATE_BASE_BRANCH": r.get("base_branch") or "",
    "STATE_HAS_SETTINGS": "1" if isinstance(s, dict) else "",
    "STATE_KNOWN_KEYS": "\n".join(known),
    "STATE_HAS_KIT": "1" if kit is not None and "groups" in kit else "",
    "STATE_KIT_GROUPS": ",".join(g for g in ((kit or {}).get("groups") or []) if isinstance(g, str)),
}
for key, value in out.items():
    print(f"{key}={shlex.quote(value)}")
' "$json") || _project_die "could not parse the setup state of $dir"
  eval "$assignments"
}

# project_init TYPE — for the type scripts: find the root, check it, set the
# variables every library reads, set the clean-up trap and cd to the root.
# Sets WORKSPACE, CLAUDE_DIR, OUTPUT_FILE, SB_ENV_FILE, SB_TMP_DIR,
# SB_SETUP_CMD, PROJECT_RERUN (1 when the folder was set up before) and the
# STATE_* variables of the root.
project_init() {
  local type="$1" root reason
  if [[ -n "$PROJECT_TYPE" && "$PROJECT_TYPE" != "$type" ]]; then
    _project_die "this script sets up a $type folder, not $PROJECT_TYPE (use setup-project.sh)"
  fi
  if [[ -n "$PROJECT_ROOT" ]]; then
    [[ -d "$PROJECT_ROOT" ]] || _project_die "no such folder: $PROJECT_ROOT"
    root=$(_project_real "$PROJECT_ROOT")
  else
    project_read_state "$PWD"
    if [[ "$STATE_KIND" == checkout ]]; then
      _project_die "$STATE_ROOT is a Sarban checkout: run ./sb setup there"
    fi
    if [[ "$STATE_STATUS" == done || "$type" == single ]]; then
      root="$STATE_ROOT"
    else
      root=$(_project_real "$PWD")
    fi
  fi
  if reason=$(project_refused "$root"); then
    _project_die "$root cannot be set up: $reason"
  fi
  project_read_state "$root"
  if [[ "$STATE_KIND" == checkout ]]; then
    _project_die "$root is in a Sarban checkout: run ./sb setup there"
  fi
  PROJECT_RERUN=0
  if [[ "$STATE_STATUS" == done ]]; then
    PROJECT_RERUN=1
    if [[ -n "$STATE_TYPE" && "$STATE_TYPE" != "$type" ]]; then
      _project_die "this folder was set up as $STATE_TYPE; a rerun keeps the type"
    fi
    # The state may name a root above the one given (the record's root).
    root="$STATE_ROOT"
  fi

  WORKSPACE="$root"
  CLAUDE_DIR="$WORKSPACE/.claude"
  OUTPUT_FILE="$CLAUDE_DIR/local-repos.md"
  SB_ENV_FILE="$WORKSPACE/.sarban/.env"
  SB_TMP_DIR="$WORKSPACE/.sarban/tmp"
  SB_SETUP_CMD="sarban setup"
  export SB_ENV_FILE SB_TMP_DIR SB_SETUP_CMD

  project_set_traps
  cd "$WORKSPACE"
}

# project_set_traps — the clean-up on EXIT, and INT / TERM exiting with 130 /
# 143 so the EXIT trap runs for them too. The repo selector and the clone
# browser clear every trap when they close, so a type script calls this
# again after them.
project_set_traps() {
  trap _project_cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
}

# What this run made, in the order it made it (folders and the settings
# files), and whether this run wrote its record. A run that ends without a
# record takes these back out, if they are still empty (see _project_undo).
PROJECT_MADE=()
PROJECT_RECORD_WRITTEN=0

# _project_made PATH — call before making PATH (a folder, .sarban/.env or
# .sarban/.gitignore): notes it as made by this run when it does not exist.
_project_made() {
  [[ -e "$1" || -L "$1" ]] && return 0
  PROJECT_MADE+=("$1")
}

# _project_unused_file PATH — true when PATH holds nothing a user put there:
# .sarban/.gitignore holding only "*", or a settings file holding only
# comment and blank lines. Builtins only: it runs in the EXIT trap after a
# Ctrl-C, where bash 5.2 (Linux) fails a command substitution.
_project_unused_file() {
  local path="$1" line pattern='^[[:space:]]*(#.*)?$'
  [[ -f "$path" && ! -L "$path" ]] || return 1
  [[ "${path##*/}" == .gitignore ]] && pattern='^[[:space:]]*(\*[[:space:]]*)?$'
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" =~ $pattern ]] || return 1
  done <"$path"
  return 0
}

# _project_undo — when this run wrote no record: take out what it made, last
# made first. A folder only with rmdir (so only when empty), a file only when
# _project_unused_file says so. Never rm -r, never a glob. A rerun (an
# earlier run left a record) removes nothing.
_project_undo() {
  [[ "$PROJECT_RECORD_WRITTEN" == 1 || "${PROJECT_RERUN:-0}" == 1 ]] && return 0
  local i path
  for (( i = ${#PROJECT_MADE[@]} - 1; i >= 0; i-- )); do
    path="${PROJECT_MADE[i]}"
    if [[ -d "$path" && ! -L "$path" ]]; then
      rmdir -- "$path" 2>/dev/null || true
    elif _project_unused_file "$path"; then
      rm -f -- "$path"
    fi
  done
}

# The temp files the generators write in the root (and in each repo, for
# CLAUDE.md) and move into place. Ctrl-C or a failed step would leave them.
# Then, when the run wrote no record, what it made (_project_undo).
_project_cleanup() {
  local status=$?
  [[ -n "${WORKSPACE:-}" ]] || return "$status"
  rm -f "$WORKSPACE/.repo-details-tmp.md" "$WORKSPACE/.repo-oneliners-tmp.txt" \
        "$WORKSPACE/.CLAUDE.md.tmp" 2>/dev/null || true
  local f
  for f in "$WORKSPACE"/repos/*/.CLAUDE.md.tmp; do
    [[ -e "$f" ]] && rm -f "$f"
  done
  _project_undo
  return "$status"
}

# ─── Banner ──────────────────────────────────────────────────────────────────

project_banner() {
  local type="$1" what
  case "$type" in
    single)   what="single repo" ;;
    polyrepo) what="polyrepo workspace" ;;
  esac
  echo ""
  echo -e "${BOLD}═══ Sarban setup: ${what} ═══${RESET}"
  echo ""
  echo "  Folder: $WORKSPACE"
  if [[ "$PROJECT_RERUN" == 1 ]]; then
    echo "  Set up before (${STATE_RUNS} run(s)); this run goes through the steps again."
  fi
  echo ""
  echo "  Setup will:"
  echo "    - ask which of Sarban's settings to use here (nothing is copied)"
  echo "    - add Sarban's tools for Claude Code under .claude/"
  if [[ "$type" == polyrepo ]]; then
    echo "    - find, select and clone repos, and write the context files"
  fi
  echo "    - record the setup in .sarban/ (local only, never committed)"
  echo -e "  ${DIM}It does not change your code or commits.${RESET}"
}

# ─── Settings ────────────────────────────────────────────────────────────────

# _project_folder_file — make <root>/.sarban (with a .gitignore holding *)
# and the folder file (0600, with a comment saying what it is) if missing.
_project_folder_file() {
  local dir="$WORKSPACE/.sarban"
  _project_made "$dir"
  mkdir -p "$dir"
  _project_made "$dir/.gitignore"
  [[ -e "$dir/.gitignore" ]] || printf '*\n' > "$dir/.gitignore"
  _project_made "$SB_ENV_FILE"
  if [[ ! -f "$SB_ENV_FILE" ]]; then
    (
      umask 077
      {
        echo "# Sarban settings for this folder only. Each line is a value typed for this"
        echo "# folder, or KEY= for a setting not used here. Every other setting is read"
        echo "# from Sarban's own settings file. Local only, never committed."
      } > "$SB_ENV_FILE"
    )
  fi
}

# project_base_env — set SB_BASE_ENV_FILE: $SB_SETUP_BASE_ENV (none: no base
# file), else what `setup base-env` prints.
project_base_env() {
  local base="${SB_SETUP_BASE_ENV:-}"
  if [[ -z "$base" ]]; then
    base=$(sb_helper setup base-env 2>/dev/null || echo none)
  fi
  [[ "$base" == none ]] && base=""
  SB_BASE_ENV_FILE="$base"
}

# project_settings TYPE — the folder file, reuse of the base settings, then
# the four identity keys when neither file has a value for them. Sets
# SB_SETTINGS_REUSED / _DECLINED / _OWN for the record.
project_settings() {
  local type="$1"
  _project_folder_file
  project_base_env

  echo ""
  echo -e "${BOLD}Settings${RESET}"
  local base="$SB_BASE_ENV_FILE"
  if [[ -z "$base" ]]; then
    info "No base settings file — nothing to reuse"
  elif [[ ! -f "$base" ]]; then
    info "No base settings file yet ($base) — nothing to reuse"
  else
    local known=""
    if [[ "$PROJECT_RERUN" == 1 && -n "$STATE_HAS_SETTINGS" ]]; then
      if ! ask_yes_no "Go through the settings again?" n; then
        # A leading newline keeps the list non-empty when no key was known.
        known=$'\n'"$STATE_KNOWN_KEYS"
      fi
    fi
    reuse_settings "$base" "$SB_ENV_FILE" "$type" "$known"
  fi

  _project_identity
  settings_lists "$base" "$SB_ENV_FILE" "$type"
  ok "Settings for this folder: $SB_ENV_FILE"
}

# _project_has_value KEY — true when the folder file or the base file has a
# value for KEY. A key declined here (KEY= in the folder file) with a base
# value counts as having one: the user answered for it already.
_project_has_value() {
  [[ -n "$(env_get "$1" "$SB_ENV_FILE")" ]] && return 0
  [[ -n "$SB_BASE_ENV_FILE" && -n "$(env_get "$1" "$SB_BASE_ENV_FILE")" ]]
}

# _project_identity — full_name, email, username and github_username, when
# neither file has a value for one (_project_has_value): ask (defaults from git config and gh, as
# setup_env does) and save to the base file when it lacks the key, else to
# the folder file.
_project_identity() {
  local detected_gh="" detected_name detected_email
  local need=0 key
  for key in full_name email username github_username; do
    _project_has_value "$key" || need=1
  done
  (( need )) || return 0
  if command -v gh &>/dev/null && gh auth status &>/dev/null; then
    detected_gh=$(gh api user --jq '.login' 2>/dev/null || true)
  fi
  detected_name=$(git config user.name 2>/dev/null || true)
  detected_email=$(git config user.email 2>/dev/null || true)

  local value default label
  for key in full_name email username github_username; do
    _project_has_value "$key" && continue
    case "$key" in
      full_name)       label="Full name";       default="$detected_name" ;;
      email)           label="Email";           default="$detected_email" ;;
      username)        label="Username (shared GitHub / Slack handle)"
                       default="${detected_gh:-$(settings_get github_username)}" ;;
      github_username) label="GitHub username"; default="${detected_gh:-$(settings_get username)}" ;;
    esac
    value=$(ask_line "$label" "$default")
    [[ -n "$value" ]] || continue
    if [[ -n "$SB_BASE_ENV_FILE" ]] && ! _env_has "$key" "$SB_BASE_ENV_FILE"; then
      mkdir -p "$(dirname "$SB_BASE_ENV_FILE")"
      env_set "$key" "$value" "$SB_BASE_ENV_FILE"
      info "$key saved to $SB_BASE_ENV_FILE as your default"
    else
      env_set "$key" "$value" "$SB_ENV_FILE"
    fi
  done
}

# ─── The kit ─────────────────────────────────────────────────────────────────

# project_kit TYPE — ask about each optional group (on a rerun the default is
# what the last run did), then install the chosen groups and print each
# file's state. Uses PROJECT_BASE_BRANCH when set. Sets PROJECT_KIT_GROUPS,
# PROJECT_KIT_INSTALLED (count) and PROJECT_KIT_KEPT (newline list).
project_kit() {
  local type="$1" listing id mark title default
  echo ""
  echo -e "${BOLD}Claude Code tools${RESET}"
  listing=$(sb_helper setup kit-groups --type "$type") \
    || { error "Could not read the kit"; return 1; }
  local -a chosen=()
  # A user-level create-chain (often the live link from ./sb chain-install)
  # already serves every repo: a copy here would hide it.
  local user_chains="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/create-chain"
  # The listing is on fd 3: ask_yes_no in the loop reads the answers on stdin.
  while IFS=$'\t' read -r -u 3 id mark title; do
    [[ -n "$id" ]] || continue
    if [[ "$id" == chains && "$mark" != required && ( -e "$user_chains" || -L "$user_chains" ) ]]; then
      info "Chains skipped: $user_chains already gives every repo /create-chain"
      continue
    fi
    if [[ "$mark" == required ]]; then
      chosen+=("$id")
      continue
    fi
    default=n
    [[ "$mark" == yes ]] && default=y
    if [[ "$PROJECT_RERUN" == 1 && -n "$STATE_HAS_KIT" ]]; then
      default=n
      [[ ",$STATE_KIT_GROUPS," == *",$id,"* ]] && default=y
    fi
    if ask_yes_no "Add $title?" "$default"; then
      chosen+=("$id")
    fi
  done 3<<<"$listing"

  local -a args=(setup kit-install --root "$WORKSPACE" --type "$type"
                 --groups "$(IFS=,; echo "${chosen[*]}")")
  [[ -n "${PROJECT_BASE_BRANCH:-}" ]] && args+=(--set "BASE_BRANCH=$PROJECT_BASE_BRANCH")
  local out state dest
  out=$(sb_helper "${args[@]}") || { error "Installing the kit failed"; return 1; }
  PROJECT_KIT_GROUPS=$(IFS=,; echo "${chosen[*]}")
  PROJECT_KIT_INSTALLED=0
  PROJECT_KIT_KEPT=""
  while IFS=$'\t' read -r state dest; do
    [[ -n "$state" ]] || continue
    case "$state" in
      installed|updated) PROJECT_KIT_INSTALLED=$((PROJECT_KIT_INSTALLED + 1))
                         printf '  %-9s %s\n' "$state" "$dest" ;;
      current)           printf '  %-9s %s\n' "$state" "$dest" ;;
      kept)              PROJECT_KIT_KEPT+="$dest"$'\n'
                         printf '  %-9s %s %s\n' "$state" "$dest" \
                           "(yours, or edited since: left as it is)" ;;
      *)                 printf '  %-9s %s\n' "$state" "$dest" ;;
    esac
  done <<<"$out"
  ok "Claude Code tools in place (groups: $PROJECT_KIT_GROUPS)"
}

# ─── Machine-wide tools ──────────────────────────────────────────────────────

# project_machine_tools TYPE — the turn hook, PinchTab and the Claude Code
# plugins. Each asks first; a failure only warns.
project_machine_tools() {
  local type="$1"
  echo ""
  echo -e "${BOLD}Tools for this machine${RESET}"

  if sb_helper turn-hooks status >/dev/null 2>&1; then
    ok "Turn hook installed"
  elif ask_yes_no "Install the turn hook so the dashboard shows exact working / idle states?" y; then
    sb_helper turn-hooks install || warn "Turn hook not installed (run: sarban cli turn-hooks install)"
  fi

  if command -v pinchtab &>/dev/null; then
    ok "PinchTab installed"
  elif ask_yes_no "Install PinchTab (browser automation for Claude, npm install -g)?" n; then
    install_pinchtab
  fi

  if ! command -v claude &>/dev/null; then
    info "claude not found — skipping Claude Code plugins"
    return 0
  fi
  local default=n
  [[ "$type" == polyrepo ]] && default=y
  ask_yes_no "Install the Claude Code plugins Sarban uses?" "$default" || return 0
  local scope=project
  if [[ "$type" == single ]]; then
    local help
    help=$(claude plugin install --help 2>&1 || true)
    if grep -qw local <<<"$help"; then
      scope=local
    else
      info "This claude has no local plugin scope — skipping plugins (they would go into the repo's settings)"
      return 0
    fi
  fi
  SB_PLUGIN_SETTINGS="$SB_CODE_ROOT/.claude/settings.json" SB_PLUGIN_SCOPE="$scope" \
    setup_plugins || warn "Plugin setup did not finish"
}

# ─── git exclude ─────────────────────────────────────────────────────────────

# project_git_exclude — in a git repo only: offer to list Sarban's files in
# the repo's info/exclude. Sets PROJECT_GIT_EXCLUDE (1, 0, or empty when the
# root is not in a git repo).
project_git_exclude() {
  PROJECT_GIT_EXCLUDE=""
  git -C "$WORKSPACE" rev-parse --is-inside-work-tree &>/dev/null || return 0
  PROJECT_GIT_EXCLUDE=0
  echo ""
  if ask_yes_no "Keep Sarban's files out of this repo's git status (info/exclude, local only)?" y; then
    local path
    if path=$(sb_helper setup exclude --root "$WORKSPACE"); then
      ok "Listed Sarban's files in $path"
      PROJECT_GIT_EXCLUDE=1
    else
      warn "Could not write the git exclude block"
    fi
  fi
}

# ─── Record ──────────────────────────────────────────────────────────────────

# project_record TYPE [EXTRA ARG…] — write the record: one more run, the
# settings lists, the base branch and the git exclude answer. EXTRA ARGs go
# to `setup record` as they are (--repos for polyrepo).
project_record() {
  local type="$1"; shift
  local -a args=(setup record --root "$WORKSPACE" --type "$type"
                 --reused "${SB_SETTINGS_REUSED:-}" --declined "${SB_SETTINGS_DECLINED:-}"
                 --own "${SB_SETTINGS_OWN:-}")
  [[ -n "${PROJECT_BASE_BRANCH:-}" ]] && args+=(--base-branch "$PROJECT_BASE_BRANCH")
  [[ -n "${PROJECT_GIT_EXCLUDE:-}" ]] && args+=(--git-exclude "$PROJECT_GIT_EXCLUDE")
  args+=("$@")
  local out
  out=$(sb_helper "${args[@]}") || { error "Could not write the setup record"; return 1; }
  PROJECT_RECORD_WRITTEN=1
  ok "$out"
}

# ─── Summary ─────────────────────────────────────────────────────────────────

# project_summary TYPE LINE… — the closing lines: what was written (one LINE
# each), then how to open the dashboard and rerun.
project_summary() {
  local type="$1"; shift
  local what="single repo"
  [[ "$type" == polyrepo ]] && what="polyrepo workspace"
  echo ""
  echo -e "${BOLD}═══ Done: $WORKSPACE is set up as a $what ═══${RESET}"
  echo ""
  echo "  Written:"
  echo "    .sarban/setup.json   the record of this setup"
  echo "    .sarban/.env         this folder's own settings"
  echo "    .claude/             ${PROJECT_KIT_INSTALLED:-0} tool file(s) added or updated"
  local line
  for line in "$@"; do
    echo "    $line"
  done
  if [[ -n "${PROJECT_KIT_KEPT:-}" ]]; then
    echo ""
    echo "  Left as they are (yours, or edited since Sarban wrote them):"
    while IFS= read -r line; do
      [[ -n "$line" ]] && echo "    $line"
    done <<<"$PROJECT_KIT_KEPT"
  fi
  echo ""
  echo "  Run 'sarban' here to open the dashboard, 'sarban setup' to run setup again."
}
