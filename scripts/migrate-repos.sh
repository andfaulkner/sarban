#!/usr/bin/env bash
# =============================================================================
# migrate-repos.sh — Migrate existing repos into this workspace and update
#                     all path references system-wide.
#
# This script:
#   1. Optionally moves repos from external location(s) into ./repos/
#   2. Backs up ~/.claude, ~/.bashrc, ~/.bash_profile
#   3. Updates all path references in:
#      - ~/.claude/projects/ (directory names + file contents)
#      - ~/.claude/history.jsonl
#      - ~/.bashrc, ~/.bash_profile, ~/.zshrc, ~/.zprofile
#      - Per-repo .claude/settings.local.json files
#      - CLAUDE.md (workspace-level)
#      - Any custom locations the user specifies
#   4. Runs a verification sweep
#
# Usage:
#   ./sb migrate          # or: scripts/migrate-repos.sh
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="${MIGRATE_WORKSPACE:-$(dirname "$SCRIPT_DIR")}"
REPOS_DIR="$WORKSPACE/repos"
HOME_DIR="${MIGRATE_HOME:-$HOME}"
CLAUDE_DIR="${MIGRATE_CLAUDE_DIR:-$HOME_DIR/.claude}"
DATE_STAMP=$(date +%Y-%m-%d)
BACKUP_DIR="${MIGRATE_BACKUP_DIR:-$HOME_DIR/backups/$DATE_STAMP}"
DRY_RUN=false
AUTO_YES=false
SOURCE_ARG=""
MODE=""  # "migrate" or "symlink"
LAST_REPLACE_MATCHED=false

# Parse flags
while [[ $# -gt 0 ]]; do
  case "$1" in
    --source) SOURCE_ARG="$2"; shift 2 ;;
    --symlink) MODE="symlink"; shift ;;
    --migrate) MODE="migrate"; shift ;;
    --yes|-y) AUTO_YES=true; shift ;;
    --dry-run) DRY_RUN=true; shift ;;
    --help|-h) echo "Usage: migrate-repos.sh [--source <path>] [--symlink|--migrate] [--yes] [--dry-run]"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
  CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

# ─── Helpers ─────────────────────────────────────────────────────────────────

info()  { echo -e "${CYAN}ℹ${RESET} $*"; }
ok()    { echo -e "${GREEN}✓${RESET} $*"; }
warn()  { echo -e "${YELLOW}⚠${RESET} $*"; }
err()   { echo -e "${RED}✗${RESET} $*" >&2; }

confirm() {
  local prompt="$1"
  local default="${2:-n}"
  if [[ "$AUTO_YES" == true ]]; then
    return 0
  fi
  local yn
  if [[ "$default" == "y" ]]; then
    read -rp "$(echo -e "$prompt ${DIM}[Y/n]${RESET} ")" yn
    yn="${yn:-y}"
  else
    read -rp "$(echo -e "$prompt ${DIM}[y/N]${RESET} ")" yn
    yn="${yn:-n}"
  fi
  [[ "$yn" =~ ^[Yy] ]]
}

ensure_dir() {
  [[ -d "$1" ]] || mkdir -p "$1"
}

# Check if a path is a git repo (has .git dir or .git file for worktrees)
is_git_repo() {
  [[ -d "$1/.git" ]] || [[ -f "$1/.git" ]]
}

# Convert absolute path to the format used by ~/.claude/projects/
# /Users/dev/projects/foo → -Users-dev-projects-foo
path_to_claude_dir() {
  echo "$1" | sed 's|^/||; s|/|-|g' | sed 's|^|-|'
}

# ─── Backup ──────────────────────────────────────────────────────────────────

do_backup() {
  info "Creating backups in ${BOLD}$BACKUP_DIR${RESET}"
  ensure_dir "$BACKUP_DIR"

  if [[ -d "$CLAUDE_DIR" ]]; then
    info "Backing up ~/.claude/ ..."
    cp -a "$CLAUDE_DIR" "$BACKUP_DIR/dot-claude"
    ok "~/.claude/ → $BACKUP_DIR/dot-claude"
  fi

  for f in .bashrc .bash_profile .zshrc .zprofile; do
    if [[ -f "$HOME_DIR/$f" ]]; then
      cp "$HOME_DIR/$f" "$BACKUP_DIR/$f"
      ok "~/$f → $BACKUP_DIR/$f"
    fi
  done

  echo ""
}

# ─── Parse comma-separated paths (respecting double-quoted entries) ──────────

parse_paths() {
  local input="$1"
  local -n result_arr=$2

  # Use Python for reliable CSV-style parsing
  while IFS= read -r path; do
    # Trim whitespace
    path="$(echo "$path" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    # Expand ~ to $HOME
    path="${path/#\~/$HOME_DIR}"
    [[ -n "$path" ]] && result_arr+=("$path")
  done < <(python3 -c "
import csv, sys, io
reader = csv.reader(io.StringIO('''$input'''))
for row in reader:
    for item in row:
        item = item.strip()
        if item:
            print(item)
" 2>/dev/null)
}

# ─── Move repos from source directories ─────────────────────────────────────

move_repos_from_sources() {
  local -a sources=("$@")

  ensure_dir "$REPOS_DIR"

  for source_dir in "${sources[@]}"; do
    if [[ ! -d "$source_dir" ]]; then
      warn "Source directory not found: $source_dir (skipping)"
      continue
    fi

    info "Scanning ${BOLD}$source_dir${RESET} for git repositories..."
    local count=0

    for repo_path in "$source_dir"/*/; do
      [[ ! -d "$repo_path" ]] && continue
      local repo_name
      repo_name="$(basename "$repo_path")"

      if ! is_git_repo "$repo_path"; then
        echo -e "  ${DIM}skip${RESET}  $repo_name (not a git repo)"
        continue
      fi

      local target="$REPOS_DIR/$repo_name"
      if [[ -d "$target" ]]; then
        warn "  $repo_name already exists in repos/ (skipping)"
        continue
      fi

      mv "$repo_path" "$target"
      ok "  $repo_name → repos/$repo_name"
      count=$((count + 1))

      # Track the old→new path mapping for replacement
      OLD_PATHS+=("$(cd "$target" && echo "$(dirname "$repo_path")/$repo_name")")
      NEW_PATHS+=("$target")
    done

    if [[ $count -eq 0 ]]; then
      info "  No repos found to move in $source_dir"
    else
      ok "  Moved $count repo(s) from $source_dir"
    fi
    echo ""
  done
}

# ─── Path replacement engine ────────────────────────────────────────────────

# Replace old_path with new_path in a single file (text files only)
replace_in_file() {
  local file="$1"
  local old="$2"
  local new="$3"

  # Skip actual binary files (not text classified as "data" or "executable")
  local file_type
  file_type=$(file "$file" 2>/dev/null) || true
  if echo "$file_type" | grep -qiE "binary|ELF|Mach-O|image|SQLite|gzip|tar|zip" 2>/dev/null; then
    return 0
  fi

  # Check if file contains the old path
  LAST_REPLACE_MATCHED=false
  if grep -qF "$old" "$file" 2>/dev/null; then
    LAST_REPLACE_MATCHED=true
    if [[ "$DRY_RUN" == true ]]; then
      echo "  [dry-run] would update: $file"
    else
      perl -pi -e "s|\Q$old\E|$new|g" "$file"
    fi
  fi
  return 0
}

# Replace paths across all files in a directory (recursive)
replace_in_dir() {
  local dir="$1"
  local old="$2"
  local new="$3"
  local updated=0

  while IFS= read -r -d '' file; do
    if replace_in_file "$file" "$old" "$new"; then
      updated=$((updated + 1))
    fi
  done < <(find "$dir" -type f -print0 2>/dev/null)

  return $updated
}

# ─── Claude projects directory renaming ──────────────────────────────────────

rename_claude_project_dirs() {
  local old_path="$1"
  local new_path="$2"

  local old_dir_name
  old_dir_name="$(path_to_claude_dir "$old_path")"
  local new_dir_name
  new_dir_name="$(path_to_claude_dir "$new_path")"

  local projects_dir="$CLAUDE_DIR/projects"
  [[ ! -d "$projects_dir" ]] && return

  # Find directories that match the old path pattern
  # This handles both exact matches and subdirectory matches
  # e.g., -Users-dev-projects-my-repo and -Users-dev-projects-my-repo-.claude
  for dir in "$projects_dir"/${old_dir_name}*; do
    [[ ! -d "$dir" ]] && continue
    local dir_basename
    dir_basename="$(basename "$dir")"
    local new_basename="${dir_basename/$old_dir_name/$new_dir_name}"

    if [[ "$dir_basename" != "$new_basename" ]]; then
      if [[ "$DRY_RUN" == true ]]; then
        echo "  [dry-run] would rename: $dir_basename → $new_basename"
      else
        mv -- "$projects_dir/$dir_basename" "$projects_dir/$new_basename"
        ok "  Renamed: ${DIM}$dir_basename${RESET} → ${BOLD}$new_basename${RESET}"
      fi
    fi
  done
}

# ─── Update all path references for one old→new mapping ─────────────────────

update_paths_for_mapping() {
  local old_path="$1"
  local new_path="$2"

  # Derive the tilde-relative forms
  local old_tilde="${old_path/#$HOME_DIR/\~}"
  local new_tilde="${new_path/#$HOME_DIR/\~}"

  # Derive the $HOME-relative forms
  local old_home="${old_path/#$HOME_DIR/\$HOME}"
  local new_home="${new_path/#$HOME_DIR/\$HOME}"

  info "Updating paths: ${DIM}$old_tilde${RESET} → ${CYAN}$new_tilde${RESET}"

  # 1. ~/.claude/projects/ directory names
  if [[ -d "$CLAUDE_DIR/projects" ]]; then
    rename_claude_project_dirs "$old_path" "$new_path"
  fi

  # 2. ~/.claude/projects/ file contents (absolute paths)
  if [[ -d "$CLAUDE_DIR/projects" ]]; then
    local proj_updated=0
    while IFS= read -r -d '' file; do
      replace_in_file "$file" "$old_path" "$new_path"
      [[ "$LAST_REPLACE_MATCHED" == true ]] && proj_updated=$((proj_updated + 1))
    done < <(find "$CLAUDE_DIR/projects" -type f \( -name "*.jsonl" -o -name "*.json" \) -print0 2>/dev/null)
    [[ $proj_updated -gt 0 ]] && ok "  Updated $proj_updated file(s) in ~/.claude/projects/"
  fi

  # 3. ~/.claude/history.jsonl
  if [[ -f "$CLAUDE_DIR/history.jsonl" ]]; then
    replace_in_file "$CLAUDE_DIR/history.jsonl" "$old_path" "$new_path"
    [[ "$LAST_REPLACE_MATCHED" == true ]] && ok "  Updated ~/.claude/history.jsonl (absolute)"
    replace_in_file "$CLAUDE_DIR/history.jsonl" "$old_tilde" "$new_tilde"
    [[ "$LAST_REPLACE_MATCHED" == true ]] && ok "  Updated ~/.claude/history.jsonl (tilde)"
  fi

  # 4. Shell configs
  for f in .bashrc .bash_profile .zshrc .zprofile; do
    local filepath="$HOME_DIR/$f"
    [[ ! -f "$filepath" ]] && continue
    local did_update=false
    replace_in_file "$filepath" "$old_path" "$new_path"
    [[ "$LAST_REPLACE_MATCHED" == true ]] && did_update=true
    replace_in_file "$filepath" "$old_tilde" "$new_tilde"
    [[ "$LAST_REPLACE_MATCHED" == true ]] && did_update=true
    replace_in_file "$filepath" "$old_home" "$new_home"
    [[ "$LAST_REPLACE_MATCHED" == true ]] && did_update=true
    [[ "$did_update" == true ]] && ok "  Updated ~/$f"
  done

  # 5. Per-repo .claude/settings.local.json
  local repo_settings="$new_path/.claude/settings.local.json"
  if [[ -f "$repo_settings" ]]; then
    replace_in_file "$repo_settings" "$old_path" "$new_path"
    [[ "$LAST_REPLACE_MATCHED" == true ]] && ok "  Updated $(basename "$new_path")/.claude/settings.local.json"
  fi

  # 6. Workspace-level .claude/settings.local.json
  local ws_settings="$WORKSPACE/.claude/settings.local.json"
  if [[ -f "$ws_settings" ]]; then
    replace_in_file "$ws_settings" "$old_path" "$new_path"
    replace_in_file "$ws_settings" "$old_tilde" "$new_tilde"
  fi

  # 7. Workspace CLAUDE.md
  local ws_claude="$WORKSPACE/CLAUDE.md"
  if [[ -f "$ws_claude" ]]; then
    local did_update=false
    replace_in_file "$ws_claude" "$old_path" "$new_path" && did_update=true
    replace_in_file "$ws_claude" "$old_tilde" "$new_tilde" && did_update=true
    [[ "$did_update" == true ]] && ok "  Updated CLAUDE.md"
  fi

  # 8. ~/.gitconfig
  if [[ -f "$HOME_DIR/.gitconfig" ]]; then
    replace_in_file "$HOME_DIR/.gitconfig" "$old_path" "$new_path"
    replace_in_file "$HOME_DIR/.gitconfig" "$old_tilde" "$new_tilde"
  fi

  echo ""
}

# ─── Scan additional locations ───────────────────────────────────────────────

scan_additional_locations() {
  local old_path="$1"
  local new_path="$2"

  local old_tilde="${old_path/#$HOME_DIR/\~}"

  echo -e "${BOLD}Scanning additional locations for stale references...${RESET}"
  local found=false

  # VS Code workspace files
  local vscode_hits
  vscode_hits=$(find "$HOME_DIR" -maxdepth 5 -name "*.code-workspace" -exec grep -l "$old_path" {} \; 2>/dev/null | head -5) || true
  if [[ -n "$vscode_hits" ]]; then
    warn "VS Code workspace files:"
    echo "$vscode_hits" | sed 's/^/    /'
    found=true
  fi

  # Docker Compose files in repos
  local docker_hits
  docker_hits=$(grep -rl "$old_path" "$REPOS_DIR"/*/docker-compose*.yml 2>/dev/null | head -5) || true
  if [[ -n "$docker_hits" ]]; then
    warn "Docker Compose files:"
    echo "$docker_hits" | sed 's/^/    /'
    found=true
  fi

  # Git worktree .git files
  local worktree_hits
  worktree_hits=$(find "$REPOS_DIR" -name ".git" -type f -exec grep -l "$old_path" {} \; 2>/dev/null | head -5) || true
  if [[ -n "$worktree_hits" ]]; then
    warn "Git worktree .git files:"
    echo "$worktree_hits" | sed 's/^/    /'
    found=true
  fi

  # Crontab
  local cron_hits
  cron_hits=$(crontab -l 2>/dev/null | grep "$old_path" | head -5) || true
  if [[ -n "$cron_hits" ]]; then
    warn "Crontab entries:"
    echo "$cron_hits" | sed 's/^/    /'
    found=true
  fi

  # ~/scripts/ or similar
  for scripts_dir in "$HOME_DIR/scripts" "$HOME_DIR/bin" "$HOME_DIR/.local/bin"; do
    if [[ -d "$scripts_dir" ]]; then
      local script_hits
      script_hits=$(grep -rl "$old_path" "$scripts_dir" 2>/dev/null | head -5) || true
      if [[ -n "$script_hits" ]]; then
        warn "Scripts in $scripts_dir:"
        echo "$script_hits" | sed 's/^/    /'
        found=true
      fi
    fi
  done

  if [[ "$found" == false ]]; then
    ok "No additional stale references found."
  else
    echo ""
    if confirm "Fix these additional locations?"; then
      # Re-run replacement on found files
      [[ -n "$vscode_hits" ]] && echo "$vscode_hits" | while read -r f; do replace_in_file "$f" "$old_path" "$new_path"; done
      [[ -n "$docker_hits" ]] && echo "$docker_hits" | while read -r f; do replace_in_file "$f" "$old_path" "$new_path"; done
      [[ -n "$worktree_hits" ]] && echo "$worktree_hits" | while read -r f; do replace_in_file "$f" "$old_path" "$new_path"; done
      for scripts_dir in "$HOME_DIR/scripts" "$HOME_DIR/bin" "$HOME_DIR/.local/bin"; do
        if [[ -d "$scripts_dir" ]]; then
          grep -rl "$old_path" "$scripts_dir" 2>/dev/null | while read -r f; do
            replace_in_file "$f" "$old_path" "$new_path"
            replace_in_file "$f" "$old_tilde" "${new_path/#$HOME_DIR/\~}"
          done
        fi
      done
      ok "Additional locations updated."
    fi
  fi
  echo ""
}

# ─── Custom locations ────────────────────────────────────────────────────────

handle_custom_locations() {
  local old_path="$1"
  local new_path="$2"

  if [[ "$AUTO_YES" == true ]]; then
    return
  fi

  echo ""
  echo -e "${BOLD}Custom locations${RESET}"
  echo -e "If you have other files or directories that reference the old repo paths,"
  echo -e "enter them now as a comma-separated list. Wrap paths containing commas in"
  echo -e "double quotes. Press Enter to skip."
  echo ""
  echo -e "  ${DIM}Example: ~/my-scripts,~/notes/dev.md,\"/path/with,comma/file\"${RESET}"
  echo ""
  read -rp "Custom locations: " custom_input

  [[ -z "$custom_input" ]] && return

  local -a custom_paths=()
  parse_paths "$custom_input" custom_paths

  local old_tilde="${old_path/#$HOME_DIR/\~}"
  local new_tilde="${new_path/#$HOME_DIR/\~}"

  for loc in "${custom_paths[@]}"; do
    if [[ -f "$loc" ]]; then
      replace_in_file "$loc" "$old_path" "$new_path"
      replace_in_file "$loc" "$old_tilde" "$new_tilde"
      ok "Updated: $loc"
    elif [[ -d "$loc" ]]; then
      local count=0
      while IFS= read -r -d '' file; do
        if replace_in_file "$file" "$old_path" "$new_path"; then
          count=$((count + 1))
        fi
        replace_in_file "$file" "$old_tilde" "$new_tilde"
      done < <(find "$loc" -type f -not -path "*/.git/*" -not -path "*/node_modules/*" -print0 2>/dev/null)
      ok "Updated $count file(s) in $loc"
    else
      warn "Not found: $loc (skipping)"
    fi
  done
}

# ─── Verification ────────────────────────────────────────────────────────────

verify_migration() {
  local old_path="$1"
  local old_tilde="${old_path/#$HOME_DIR/\~}"

  echo -e "${BOLD}Verification sweep${RESET}"

  local stale=false

  # Check ~/.claude/
  local claude_hits
  claude_hits=$(grep -rl "$old_path" "$CLAUDE_DIR" 2>/dev/null | grep -v "history.jsonl.bak" | head -10) || true
  if [[ -n "$claude_hits" ]]; then
    warn "Stale refs in ~/.claude/:"
    echo "$claude_hits" | sed 's/^/    /'
    stale=true
  fi

  # Check shell configs
  for f in .bashrc .bash_profile .zshrc .zprofile; do
    if [[ -f "$HOME_DIR/$f" ]] && grep -q "$old_path" "$HOME_DIR/$f" 2>/dev/null; then
      warn "Stale ref in ~/$f"
      stale=true
    fi
  done

  # Check workspace
  local ws_hits
  ws_hits=$(grep -rn "$old_path" "$WORKSPACE" --include="*.md" --include="*.sh" --include="*.json" --include="*.txt" 2>/dev/null | grep -v "repos/" | grep -v ".git/" | grep -v "node_modules" | head -10) || true
  if [[ -n "$ws_hits" ]]; then
    warn "Stale refs in workspace:"
    echo "$ws_hits" | sed 's/^/    /'
    stale=true
  fi

  if [[ "$stale" == false ]]; then
    ok "No stale references found. Migration verified."
  else
    warn "Some stale references remain. Review the paths above."
  fi
  echo ""
}

# ─── Symlink repos directory ────────────────────────────────────────────────

symlink_repos() {
  local target="$1"

  # Expand ~ to $HOME
  target="${target/#\~/$HOME_DIR}"

  # Resolve to absolute path
  if [[ ! "$target" = /* ]]; then
    target="$(cd "$target" 2>/dev/null && pwd)" || {
      err "Cannot resolve path: $target"
      return 1
    }
  fi

  if [[ ! -d "$target" ]]; then
    err "Directory not found: $target"
    return 1
  fi

  # Count git repos in the target
  local repo_count=0
  for d in "$target"/*/; do
    [[ -d "$d" ]] && is_git_repo "$d" && repo_count=$((repo_count + 1))
  done

  if [[ $repo_count -eq 0 ]]; then
    warn "No git repositories found in $target"
    echo -n "  Continue anyway? [y/N] > "
    local yn
    read -r yn
    [[ ! "$yn" =~ ^[Yy] ]] && return 1
  else
    info "Found $repo_count git repo(s) in $target"
  fi

  # Handle existing repos/ (directory, symlink, or absent)
  if [[ -L "$REPOS_DIR" ]]; then
    local current_target
    current_target=$(readlink "$REPOS_DIR" 2>/dev/null || true)
    if [[ "$current_target" == "$target" ]]; then
      ok "repos/ already symlinked to $target"
      return 0
    fi
    warn "repos/ is currently symlinked to: $current_target"
    echo -n "  Replace with symlink to $target? [Y/n] > "
    local yn
    read -r yn
    case "$yn" in
      [Nn]*) info "Keeping existing symlink"; return 0 ;;
    esac
    rm "$REPOS_DIR"
  elif [[ -d "$REPOS_DIR" ]]; then
    # Check if the directory has any contents
    local existing_count
    existing_count=$(find "$REPOS_DIR" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
    if [[ $existing_count -gt 0 ]]; then
      warn "repos/ directory exists with $existing_count subdirectories"
      echo "  Creating a symlink will replace the repos/ directory."
      echo "  Existing contents will be moved to repos.bak/"
      echo -n "  Continue? [y/N] > "
      local yn
      read -r yn
      [[ ! "$yn" =~ ^[Yy] ]] && return 1
      mv "$REPOS_DIR" "$WORKSPACE/repos.bak"
      ok "Backed up repos/ → repos.bak/"
    else
      rmdir "$REPOS_DIR"
    fi
  fi

  if [[ "$DRY_RUN" == true ]]; then
    echo "  [dry-run] would symlink: repos/ → $target"
    return 0
  fi

  ln -s "$target" "$REPOS_DIR"
  ok "Symlinked repos/ → $target"
}

# ─── Main ────────────────────────────────────────────────────────────────────

main() {
  echo ""
  echo -e "${BOLD}Sarban Workspace — Repo Migration Tool${RESET}"
  echo ""

  # ── Choose mode ────────────────────────────────────────────────────────

  local mode="$MODE"

  if [[ -z "$mode" && -n "$SOURCE_ARG" ]]; then
    # --source without --symlink/--migrate defaults to migrate
    mode="migrate"
  fi

  if [[ -z "$mode" ]]; then
    # Determine if repos/ already has content (directory with children, or a symlink)
    local has_repos=false
    if [[ -L "$REPOS_DIR" ]]; then
      has_repos=true
    elif [[ -d "$REPOS_DIR" ]] && find "$REPOS_DIR" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | grep -q .; then
      has_repos=true
    fi

    echo "  How would you like to set up your repos?"
    echo ""
    if [[ "$has_repos" == true ]]; then
      echo -e "    ${CYAN}1${RESET}) ${BOLD}Migrate${RESET}  — Move repos from another location into ./repos/"
      echo -e "    ${CYAN}2${RESET}) ${BOLD}Symlink${RESET}  — Point ./repos/ to an existing folder (no files moved)"
      echo -e "    ${CYAN}3${RESET}) ${BOLD}Skip${RESET}     — Keep current setup ${DIM}(default)${RESET}"
      echo ""
      local choice
      read -rp "  Choose [1/2/3]: " choice
      choice="${choice:-3}"
    else
      echo -e "    ${CYAN}1${RESET}) ${BOLD}Migrate${RESET}  — Move repos from another location into ./repos/"
      echo -e "    ${CYAN}2${RESET}) ${BOLD}Symlink${RESET}  — Point ./repos/ to an existing folder (no files moved) ${DIM}(default)${RESET}"
      echo -e "    ${CYAN}3${RESET}) ${BOLD}Skip${RESET}     — Keep current setup"
      echo ""
      local choice
      read -rp "  Choose [1/2/3]: " choice
      choice="${choice:-2}"
    fi

    case "$choice" in
      1) mode="migrate" ;;
      2) mode="symlink" ;;
      *) info "Skipping — keeping current setup."; echo ""; return 0 ;;
    esac
    echo ""
  fi

  # ── Symlink mode ───────────────────────────────────────────────────────

  if [[ "$mode" == "symlink" ]]; then
    local target=""
    if [[ -n "$SOURCE_ARG" ]]; then
      target="$SOURCE_ARG"
      info "Target from --source flag: $target"
    else
      echo -e "  Enter the folder that contains your repos."
      echo -e "  ${DIM}Example: ~/projects/my-repos${RESET}"
      echo ""
      read -rp "  Repos folder: " target
    fi

    if [[ -z "$target" ]]; then
      warn "No path provided. Skipping."
      echo ""
      return 0
    fi

    symlink_repos "$target"
    echo ""
    return 0
  fi

  # ── Migrate mode ───────────────────────────────────────────────────────

  ensure_dir "$REPOS_DIR"

  local source_input=""
  if [[ -n "$SOURCE_ARG" ]]; then
    source_input="$SOURCE_ARG"
    info "Source from --source flag: $source_input"
  else
    echo "  Enter the folder(s) containing repos to move into this workspace."
    echo "  This performs an actual move (not copy). A backup is created first."
    echo "  Comma-separated; wrap paths containing commas in double quotes."
    echo ""
    echo -e "  ${DIM}Example: ~/projects/my-repos,~/work/other-repos${RESET}"
    echo ""
    read -rp "  Source folder(s) (Enter to skip): " source_input
  fi

  # Track old→new path mappings
  declare -a OLD_PATHS=()
  declare -a NEW_PATHS=()

  if [[ -n "$source_input" ]]; then
    local -a source_dirs=()
    parse_paths "$source_input" source_dirs

    if [[ ${#source_dirs[@]} -eq 0 ]]; then
      warn "No valid paths parsed. Skipping migration."
    else
      echo ""

      echo -e "${BOLD}Creating backups${RESET}"
      echo ""
      do_backup

      echo -e "${BOLD}Moving repositories${RESET}"
      echo ""
      move_repos_from_sources "${source_dirs[@]}"

      if [[ ${#OLD_PATHS[@]} -eq 0 ]]; then
        info "No repos were moved. Nothing to update."
        echo ""
        return 0
      fi

      echo -e "${BOLD}Updating path references${RESET}"
      echo ""

      for i in "${!OLD_PATHS[@]}"; do
        update_paths_for_mapping "${OLD_PATHS[$i]}" "${NEW_PATHS[$i]}"
      done

      ok "Updated .claude/settings.local.json (workspace)" 2>/dev/null

      echo -e "${BOLD}Scanning for additional stale references${RESET}"
      echo ""

      for i in "${!OLD_PATHS[@]}"; do
        scan_additional_locations "${OLD_PATHS[$i]}" "${NEW_PATHS[$i]}"
      done

      echo -e "${BOLD}Custom locations${RESET}"

      for i in "${!OLD_PATHS[@]}"; do
        handle_custom_locations "${OLD_PATHS[$i]}" "${NEW_PATHS[$i]}"
      done

      echo -e "${BOLD}Verification${RESET}"
      echo ""

      for i in "${!OLD_PATHS[@]}"; do
        verify_migration "${OLD_PATHS[$i]}"
      done
    fi
  else
    info "Skipping migration — working with repos already in ./repos/."
    echo ""
  fi

  # ── Finish ──────────────────────────────────────────────────────────────

  local repo_count
  repo_count=$(find "$REPOS_DIR" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
  echo -e "${GREEN}${BOLD}Done.${RESET} ${repo_count} repo(s) in ./repos/"

  if [[ ${#OLD_PATHS[@]} -gt 0 ]]; then
    echo ""
    echo -e "${DIM}Backups saved to: $BACKUP_DIR${RESET}"
    echo -e "${DIM}Run 'source ~/.bash_profile' (or open a new terminal) to pick up changes.${RESET}"
  fi
  echo ""
}

main "$@"
