#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _discovery.sh — repo discovery, backups, descriptions (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Phase 1: Discovery ──────────────────────────────────────────────────────

# Initialized empty (`=()`) so that `${#NAME[@]}` is safely 0 under
# `set -u` even before any writes — bash treats an unassigned associative
# array as an unbound variable.
declare -A DIR_REMOTE=()       # dirname → "owner/repo" or ""
declare -A DIR_REPO_NAME=()    # dirname → repo name only
declare -A DIR_IS_GITHUB=()    # dirname → true/false
declare -A DIR_IS_ORG=()       # dirname → true/false/unknown
declare -A DIR_DESCRIPTION=()  # dirname → one-line description
declare -A DIR_PATH=()         # dirname → absolute filesystem path
declare -A DIR_IS_WORKTREE=()  # dirname → true (only set for worktree entries)
declare -A REPO_PRIMARY=()     # repo_name → primary dirname
declare -a BACKUP_DIRS=()
declare -a NON_GIT_DIRS=()
declare -a NON_GITHUB_DIRS=()

# _sb_path_excluded PATH — true when PATH is one of the folders in
# SB_EXCLUDE_ROOTS (newline-separated) or inside one. Compares both the path
# as given and its physical path, so a symlinked spelling matches too.
_sb_path_excluded() {
  local path="${1%/}" phys root root_phys
  [[ -n "${SB_EXCLUDE_ROOTS:-}" ]] || return 1
  phys="$(cd "$path" 2>/dev/null && pwd -P || echo "$path")"
  while IFS= read -r root; do
    [[ -z "$root" ]] && continue
    root="${root%/}"
    [[ -z "$root" ]] && root="/"
    root_phys="$(cd "$root" 2>/dev/null && pwd -P || echo "$root")"
    local r
    for r in "$root" "$root_phys"; do
      [[ "$path" == "$r" || "$path" == "$r/"* || "$phys" == "$r" || "$phys" == "$r/"* ]] && return 0
    done
  done <<< "$SB_EXCLUDE_ROOTS"
  return 1
}

# _record_repo DIRNAME ABS_PATH
#
# Shared inner loop for every discovery source. Given a basename (used as
# the workspace's repo identifier) and an absolute path on disk, populates
# the DIR_* dictionaries.
#
# Returns 0 if the entry was recorded, 1 if it was skipped (already-seen
# dirname collision, excluded by name or by SB_EXCLUDE_ROOTS, or non-git). Callers increment their own
# per-source counter on a 0 return.
_record_repo() {
  local dirname="$1"
  local abs_path="$2"

  # Skip hidden dirs and the .claude directory itself
  [[ "$dirname" == .* ]] && return 1

  # Skip globally excluded repos (the workspace itself)
  local ex
  for ex in "${EXCLUDED_REPOS[@]}"; do
    [[ "$dirname" == "$ex" ]] && return 1
  done

  # Skip repos at or under a folder the caller excludes (the Sarban dir)
  _sb_path_excluded "$abs_path" && return 1

  # Collision: keep first-seen, warn about the dropped one
  if [[ -n "${DIR_PATH[$dirname]:-}" ]]; then
    warn "Duplicate basename '$dirname': keeping ${DIR_PATH[$dirname]}, ignoring $abs_path"
    return 1
  fi

  if ! is_git_repo "$abs_path"; then
    NON_GIT_DIRS+=("$dirname")
    return 1
  fi

  local remote_url
  remote_url="$(git -C "$abs_path" remote get-url origin 2>/dev/null || echo "")"

  if [[ -z "$remote_url" ]]; then
    NON_GIT_DIRS+=("$dirname")
    return 1
  fi

  DIR_PATH["$dirname"]="$abs_path"

  if [[ "$remote_url" == *"$GITHUB_HOST"* ]]; then
    local full_path
    full_path="$(parse_remote "$remote_url")"
    local owner="${full_path%%/*}"
    local repo_name="${full_path##*/}"

    DIR_REMOTE["$dirname"]="$full_path"
    DIR_REPO_NAME["$dirname"]="$repo_name"
    DIR_IS_GITHUB["$dirname"]=true

    if [[ -n "$ORG_NAME" && "${owner,,}" == "${ORG_NAME,,}" ]]; then
      DIR_IS_ORG["$dirname"]=true
    else
      DIR_IS_ORG["$dirname"]=false
      NON_GITHUB_DIRS+=("$dirname")
    fi
  else
    # Non-GitHub remote (Bitbucket, GitLab, etc.)
    DIR_REMOTE["$dirname"]="$remote_url"
    DIR_REPO_NAME["$dirname"]="$dirname"
    DIR_IS_GITHUB["$dirname"]=false
    DIR_IS_ORG["$dirname"]=false
    NON_GITHUB_DIRS+=("$dirname")
  fi
  return 0
}

# discover_from_repos_dir
#
# Original behavior: glob $WORKSPACE/repos/*/ for immediate-child git repos.
discover_from_repos_dir() {
  info "Scanning ${WORKSPACE}/repos for git repositories..."

  local count=0
  for dir in "$WORKSPACE"/repos/*/; do
    [[ ! -d "$dir" ]] && continue
    local dirname abs_path
    dirname="$(basename "$dir")"
    abs_path="${dir%/}"
    _record_repo "$dirname" "$abs_path" && count=$((count + 1))
  done

  info "Found ${count} git repositories under repos/"
}

# discover_from_external
#
# Reads $REPO_EXTERNAL_FILE (no default — must be set; hard-fails when
# external is the only source, warns and skips in a hybrid source list),
# filters by REPO_EXTERNAL_TYPES (default "repo,wt"), REPO_EXTERNAL_INCLUDE
# regex, and REPO_EXTERNAL_EXCLUDE regex, and registers each matching
# path as a discoverable repo.
#
# File format (handled by parse_external_row):
#   - Bare absolute or `~`-rooted paths are treated as `repo` rows.
#   - Typed rows "<type><TAB><path>" (with optional leading whitespace
#     padding on the type) carry a category. Default-allowed types:
#     `repo` and `wt`.
#   - Blank lines, comments (#...), and unparseable lines (stats headers
#     like "1041 repos · 27 worktrees") are silently skipped.
#
# Worktree (`wt`) rows get parent-prefixed identifiers
# (my-repo.worktrees/feat-x → my-repo-wt-feat-x) so branch-name
# collisions across repos can't clobber each other.
#
# Compatible producers: anything that writes the format above — a shell
# helper that lists your repos, a hand-edited file, etc. Point
# REPO_EXTERNAL_FILE at it directly.
discover_from_external() {
  local file_path="${REPO_EXTERNAL_FILE:-}"
  local types="${REPO_EXTERNAL_TYPES:-repo,wt}"
  local include_re="${REPO_EXTERNAL_INCLUDE:-}"
  local exclude_re="${REPO_EXTERNAL_EXCLUDE:-}"
  local sources_trimmed="${REPO_SOURCES:-}"
  sources_trimmed="${sources_trimmed#"${sources_trimmed%%[![:space:]]*}"}"
  sources_trimmed="${sources_trimmed%"${sources_trimmed##*[![:space:]]}"}"

  # REPO_EXTERNAL_FILE has no default — there's no canonical place to put
  # an external index inside the workspace. Users either point at their
  # own tool's output or curate a file somewhere they own.
  if [[ -z "$file_path" ]]; then
    if [[ ",$sources_trimmed," == ",external," ]]; then
      error "REPO_SOURCES=external requires REPO_EXTERNAL_FILE to be set."
      error "  Set it in .env to an absolute path (or ~/...) of an index file"
      error "  containing absolute paths (one per line) or <type><TAB><path> rows."
      error "  Example: REPO_EXTERNAL_FILE=~/my-repos.txt"
      return 1
    fi
    warn "REPO_EXTERNAL_FILE not set (skipping external source)"
    return 0
  fi

  # Expand leading ~ in the resolved path
  file_path="${file_path/#\~/$HOME}"

  if [[ ! -f "$file_path" ]]; then
    # Hard-fail only if external is the only source; otherwise just skip
    if [[ ",$sources_trimmed," == ",external," ]]; then
      error "External repo index not found at $file_path."
      error "  Check REPO_EXTERNAL_FILE points at a real file, or create it"
      error "  (one absolute path per line, or <type><TAB><path> rows)."
      return 1
    fi
    warn "External repo index not found at $file_path (skipping external source)"
    return 0
  fi

  info "Reading external index: $file_path (types=$types)"

  # Type filter as set lookup
  declare -A type_set=()
  local t
  IFS=',' read -ra _types_arr <<< "$types"
  for t in "${_types_arr[@]}"; do
    t="${t#"${t%%[![:space:]]*}"}"; t="${t%"${t##*[![:space:]]}"}"
    [[ -n "$t" ]] && type_set["$t"]=1
  done

  local count=0 skipped=0 line
  while IFS= read -r line; do
    local parsed
    parsed="$(parse_external_row "$line")" || continue
    local row_type="${parsed%%$'\t'*}"
    local abs_path="${parsed#*$'\t'}"

    # Expand ~ in the path itself (parse_external_row preserves it verbatim)
    abs_path="${abs_path/#\~/$HOME}"

    # Type filter
    [[ -n "${type_set[$row_type]:-}" ]] || { skipped=$((skipped + 1)); continue; }

    # Hardcoded skip: paths under workspace itself or under ~/.claude.
    # The trailing slash matters — without it, "$WORKSPACE"* would also
    # match siblings of the workspace dir (e.g. /home/u/work-other when
    # WORKSPACE is /home/u/work).
    [[ "$abs_path" == "$WORKSPACE/"* ]] && { skipped=$((skipped + 1)); continue; }
    [[ "$abs_path" == "$HOME/.claude/"* ]] && { skipped=$((skipped + 1)); continue; }

    # User-configured regex filters
    if [[ -n "$include_re" ]] && ! [[ "$abs_path" =~ $include_re ]]; then
      skipped=$((skipped + 1)); continue
    fi
    if [[ -n "$exclude_re" ]] && [[ "$abs_path" =~ $exclude_re ]]; then
      skipped=$((skipped + 1)); continue
    fi

    # Verify the path exists (paths-file mode used to warn loudly here;
    # for external mode, missing paths in a typed cache are common — the
    # cache may list paths that have since been deleted — so we just
    # count them as skipped).
    if [[ ! -d "$abs_path" ]]; then
      skipped=$((skipped + 1)); continue
    fi

    # Derive identifier (worktrees get parent-wt-branch)
    local dirname
    if [[ "$row_type" == "wt" ]]; then
      dirname="$(derive_worktree_id "$abs_path")"
    else
      dirname="$(basename "$abs_path")"
    fi

    if _record_repo "$dirname" "$abs_path"; then
      count=$((count + 1))
      [[ "$row_type" == "wt" ]] && DIR_IS_WORKTREE["$dirname"]=true
    fi
  done < "$file_path"

  info "Found ${count} git repositories from external index (${skipped} filtered/skipped)"
}

# discover_repos
#
# Source-aware dispatcher. Reads REPO_SOURCES (CSV; default "repos") and
# invokes the matching discover_from_* function for each entry, in order.
# When the same basename appears in multiple sources, the first source
# wins (collision warned by _record_repo).
discover_repos() {
  : "${REPO_SOURCES:=repos}"

  local IFS=','
  local -a sources=()
  read -ra sources <<< "$REPO_SOURCES"
  IFS=$' \t\n'

  local s
  for s in "${sources[@]}"; do
    # Trim whitespace
    s="${s#"${s%%[![:space:]]*}"}"; s="${s%"${s##*[![:space:]]}"}"
    [[ -z "$s" ]] && continue
    case "$s" in
      repos)    discover_from_repos_dir ;;
      external) discover_from_external ;;
      *)        warn "Unknown REPO_SOURCES entry: '$s' (skipping)" ;;
    esac
  done

  info "Total: ${#DIR_PATH[@]} git repositories across sources [$REPO_SOURCES]"
}

# ─── Phase 2: Verify org membership via gh API ───────────────────────────────

verify_github_repos() {
  [[ "$GH_AVAILABLE" != true ]] && return
  [[ -z "$ORG_NAME" ]] && return

  # Load the org repo list (uses cache if fresh)
  load_org_repo_list
  [[ "$REPO_CACHE_LOADED" != true ]] && return

  info "Verifying repositories against GitHub account ${ORG_NAME}..."
  local verified=0 total=0

  for dirname in "${!DIR_IS_GITHUB[@]}"; do
    [[ "${DIR_IS_GITHUB[$dirname]}" != true ]] && continue
    [[ "${DIR_IS_ORG[$dirname]}" != true ]] && continue
    total=$((total + 1))

    local repo_name="${DIR_REPO_NAME[$dirname]}"
    if [[ "${ORG_REPO_SET[$repo_name]:-}" == true ]]; then
      DIR_IS_ORG["$dirname"]=true
      verified=$((verified + 1))
    else
      DIR_IS_ORG["$dirname"]=false
    fi
  done

  ok "Verified ${verified}/${total} repos exist under ${ORG_NAME}"
}

# ─── Phase 3: Detect backups/duplicates ───────────────────────────────────────

detect_backups() {
  # Group directories by their resolved repo name
  declare -A repo_dirs  # repo_name → space-separated dirnames

  for dirname in "${!DIR_REPO_NAME[@]}"; do
    local repo_name="${DIR_REPO_NAME[$dirname]}"
    if [[ -n "${repo_dirs[$repo_name]:-}" ]]; then
      repo_dirs["$repo_name"]+=" $dirname"
    else
      repo_dirs["$repo_name"]="$dirname"
    fi
  done

  # For each repo with multiple directories, pick primary
  for repo_name in "${!repo_dirs[@]}"; do
    local dirs=(${repo_dirs[$repo_name]})
    if [[ ${#dirs[@]} -eq 1 ]]; then
      REPO_PRIMARY["$repo_name"]="${dirs[0]}"
      continue
    fi

    # Primary = directory whose basename matches repo name exactly
    local found_primary=false
    for d in "${dirs[@]}"; do
      if [[ "$d" == "$repo_name" ]]; then
        REPO_PRIMARY["$repo_name"]="$d"
        found_primary=true
      else
        BACKUP_DIRS+=("$d")
      fi
    done

    # If no exact match, pick the shortest name as primary
    if [[ "$found_primary" == false ]]; then
      local shortest="${dirs[0]}"
      for d in "${dirs[@]}"; do
        if [[ ${#d} -lt ${#shortest} ]]; then
          shortest="$d"
        fi
      done
      REPO_PRIMARY["$repo_name"]="$shortest"
      for d in "${dirs[@]}"; do
        [[ "$d" != "$shortest" ]] && BACKUP_DIRS+=("$d")
      done
    fi
  done

  # Also flag directories with backup-like suffixes
  for dirname in "${!DIR_REPO_NAME[@]}"; do
    if [[ "$dirname" =~ (-bk|-backup|-old|-copy|-20[0-9]{2}-)[^/]*$ ]] && \
       ! printf '%s\n' "${BACKUP_DIRS[@]}" | grep -qx "$dirname" 2>/dev/null; then
      BACKUP_DIRS+=("$dirname")
    fi
  done

  if [[ ${#BACKUP_DIRS[@]} -gt 0 ]]; then
    info "Detected ${#BACKUP_DIRS[@]} backup/duplicate directories"
  fi
}

# ─── Phase 4: Extract descriptions ───────────────────────────────────────────

extract_description() {
  local dir="${DIR_PATH[$1]:-$WORKSPACE/repos/$1}"
  local desc=""

  # Try CLAUDE.md first — get first meaningful paragraph
  if [[ -f "$dir/CLAUDE.md" ]]; then
    desc=$(awk '
      /^## /{
        if (found) exit
        found=1
        next
      }
      found && /^[A-Za-z]/ { print; exit }
    ' "$dir/CLAUDE.md" 2>/dev/null | head -c 150)
  fi

  # Fall back to package.json description
  if [[ -z "$desc" && -f "$dir/package.json" ]]; then
    desc=$(grep -o '"description"[[:space:]]*:[[:space:]]*"[^"]*"' "$dir/package.json" 2>/dev/null \
      | head -1 | sed 's/"description"[[:space:]]*:[[:space:]]*"//; s/"$//' | head -c 150 || true)
  fi

  # Fall back to README.md first paragraph
  if [[ -z "$desc" && -f "$dir/README.md" ]]; then
    desc=$(awk '/^[A-Za-z]/{print; exit}' "$dir/README.md" 2>/dev/null | head -c 150)
  fi

  echo "${desc:-No description available}"
}
