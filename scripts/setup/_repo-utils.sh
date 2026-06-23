#!/usr/bin/env bash
# =============================================================================
# _repo-utils.sh — Shared helpers for repo discovery, used by setup.sh and
#                  migrate-repos.sh. Source-able only; not directly executable.
# =============================================================================

# Guard against double-sourcing.
[[ -n "${_REPO_UTILS_SOURCED:-}" ]] && return 0
_REPO_UTILS_SOURCED=1

# is_git_repo PATH
#
# Returns 0 if PATH is a git repo (has .git directory or .git file for
# worktrees). Used by every discovery source.
is_git_repo() {
  [[ -d "$1/.git" ]] || [[ -f "$1/.git" ]]
}

# display_path ABS_PATH
#
# Renders a path for human-readable output:
# - Inside the workspace's repos/ directory: "repos/<name>"
# - Anywhere else: "~/<rel>" (with $HOME collapsed to ~)
#
# Used by skill/details/oneliners generators so the same code emits
# meaningful text whether the repo lives in repos/ or somewhere else
# entirely.
display_path() {
  local p="$1"
  local repos_root="${WORKSPACE:-}/repos"
  if [[ -n "${WORKSPACE:-}" && "$p" == "$repos_root/"* ]]; then
    echo "repos/${p#$repos_root/}"
  else
    echo "${p/#$HOME/\~}"
  fi
}

# parse_external_row LINE
#
# Parses one row of an external repo-index file (the input behind
# REPO_SOURCES=external). The file format accepts either:
#
#   1. Typed rows:  "<type><TAB><path>" — type is `repo` / `wt` / etc.
#      Leading whitespace on the type is trimmed (the goto-repo cache
#      pads its single-letter types with spaces, e.g. "  wt", for
#      vertical alignment in the fzf picker).
#   2. Bare paths:  "<path>" starting with `/` or `~`. Treated as type
#      `repo` and re-emitted as "repo<TAB>$path" so callers always see
#      the same shape.
#
# Skipped (return 1, no output):
#   - empty lines
#   - leading-`#` comment lines
#   - stats headers / garbage that is neither a typed row nor an
#     absolute path (e.g. "1041 repos · 27 worktrees")
#
# On a well-formed row, prints "type<TAB>path" to stdout and returns 0.
parse_external_row() {
  local row="$1"
  [[ -z "$row" ]] && return 1
  # Trim leading whitespace from the entire row to detect comments
  # without rejecting indented typed rows ("  wt\t/path" — the type
  # itself is space-padded).
  local lead_trimmed="${row#"${row%%[![:space:]]*}"}"
  [[ -z "$lead_trimmed" || "${lead_trimmed:0:1}" == "#" ]] && return 1

  if [[ "$row" == *$'\t'* ]]; then
    # Typed row
    local type="${row%%$'\t'*}"
    local path="${row#*$'\t'}"
    type="${type#"${type%%[![:space:]]*}"}"
    type="${type%"${type##*[![:space:]]}"}"
    [[ -z "$type" || -z "$path" ]] && return 1
    printf '%s\t%s\n' "$type" "$path"
    return 0
  fi

  # No tab — accept only if the row is an absolute or ~-rooted path.
  case "$lead_trimmed" in
    /*|'~/'*|'~') printf 'repo\t%s\n' "$lead_trimmed"; return 0 ;;
    *) return 1 ;;
  esac
}

# derive_worktree_id ABS_PATH
#
# For a worktree path with a `<parent>.worktrees/` ancestor, prints
# `<parent>-wt-<branch>` so two worktrees of different repos with the same
# branch name don't collide. The branch portion is everything below the
# `.worktrees` segment, with `/` flattened to `-` so slash-bearing branch
# names (git stores `desktop/electron` as nested dirs) keep their parent
# prefix. For paths with no `.worktrees` ancestor, falls back to bare
# basename and writes a warning to stderr.
#
# Examples:
#   /a/b/mfd-common.worktrees/feat-x          -> mfd-common-wt-feat-x
#   /a/b/mfd-common.worktrees/main            -> mfd-common-wt-main
#   /a/b/automation-hub.worktrees/desktop/x   -> automation-hub-wt-desktop-x
#   /a/b/orphan-checkout                       -> orphan-checkout (with warning)
derive_worktree_id() {
  local abs="$1"
  local -a parts
  IFS='/' read -ra parts <<< "$abs"

  local idx found=-1
  for idx in "${!parts[@]}"; do
    [[ "${parts[$idx]}" == *.worktrees ]] && { found=$idx; break; }
  done

  if [[ $found -ge 0 ]]; then
    local parent_repo="${parts[$found]%.worktrees}"
    local -a branch_parts=("${parts[@]:$((found + 1))}")
    local branch
    branch="$(IFS='-'; echo "${branch_parts[*]}")"
    if [[ -n "$parent_repo" && -n "$branch" ]]; then
      echo "${parent_repo}-wt-${branch}"
      return 0
    fi
  fi

  local branch
  branch="$(basename "$abs")"
  echo "Warning: worktree at $abs has no *.worktrees ancestor; using bare basename '$branch' as identifier" >&2
  echo "$branch"
}
