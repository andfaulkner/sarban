#!/usr/bin/env bash
# =============================================================================
# setup.sh — Configure the Sarban workspace for this developer
#
# Scans the workspace for git repos, cross-references against your configured
# GitHub org or user (GITHUB_ORG in .env), and lets you pick which repos
# Claude should know about. Also handles .env setup and statusline config.
#
# Usage:
#   ./sb setup              # Interactive mode
#   ./sb setup --defaults   # Accept defaults (previous selections, else all found repos)
#   ./sb setup --all        # Include all discovered repos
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
WORKSPACE="$(dirname "$SCRIPTS_DIR")"
CLAUDE_DIR="$WORKSPACE/.claude"
OUTPUT_FILE="$CLAUDE_DIR/local-repos.md"
ORG_NAME=""  # GitHub org or username; resolved from GITHUB_ORG (.env) by resolve_github_org
GITHUB_HOST="github.com"

# Repos excluded from all lists (discovery, selection, cloning)
EXCLUDED_REPOS=("sarban")

# Libraries moved out of this file (functions only; no behaviour change)
source "$SCRIPT_DIR/_ui.sh"
source "$SCRIPT_DIR/_settings.sh"
source "$SCRIPT_DIR/_deps.sh"

# ─── Coworkers setup ────────────────────────────────────────────────────────

# Builds .claude/coworkers-common.md (scripts/setup/setup-squad.sh is the old
# name for the same script). Interactive runs prompt for names. Non-interactive
# runs only fill in missing fields of an existing file (--non-interactive),
# because there is nobody to type names. A failure here never stops setup.
setup_coworkers() {
  local mode="${1:-interactive}"
  if [[ "$mode" != "interactive" || ! -t 0 ]]; then
    if [[ -f "$WORKSPACE/.claude/coworkers-common.md" || -f "$WORKSPACE/.claude/squad-members.md" ]]; then
      bash "$SCRIPT_DIR/setup-coworkers.sh" --non-interactive \
        || warn "Coworkers setup did not finish — re-run scripts/setup/setup-coworkers.sh"
    else
      info "Skipping coworkers setup (non-interactive) — run scripts/setup/setup-coworkers.sh later"
    fi
    return 0
  fi
  bash "$SCRIPT_DIR/setup-coworkers.sh" || warn "Coworkers setup did not finish — re-run scripts/setup/setup-coworkers.sh"
}

# ─── Shared: GitHub org/user resolution and repo list cache ─────────────────

# shellcheck source=_env-utils.sh
source "$SCRIPT_DIR/_env-utils.sh"
# shellcheck source=_github-utils.sh
source "$SCRIPT_DIR/_github-utils.sh"

# shellcheck source=_repo-utils.sh
source "$SCRIPT_DIR/_repo-utils.sh"

source "$SCRIPT_DIR/_discovery.sh"
source "$SCRIPT_DIR/_selection.sh"
source "$SCRIPT_DIR/_context.sh"
source "$SCRIPT_DIR/_statusline.sh"

# ─── Phase 13–14: Clone repos (sourced from separate script) ────────────────

source "$SCRIPT_DIR/setup-clone-repos.sh"
source "$SCRIPT_DIR/setup-git-credentials.sh"
source "$SCRIPT_DIR/setup-plugins.sh"
source "$SCRIPTS_DIR/generate-missing-claude-md.sh"
source "$SCRIPTS_DIR/generate-repo-oneliners.sh"
source "$SCRIPTS_DIR/generate-integration-map.sh"

# ─── Phase 0: Optional repo migration ───────────────────────────────────────

maybe_migrate_repos() {
  # Delegate to migrate-repos.sh which handles the mode choice (migrate/symlink/skip)
  "$SCRIPTS_DIR/migrate-repos.sh"
  echo ""
}


# ─── Main ─────────────────────────────────────────────────────────────────────

main() {
  echo ""
  echo -e "${BOLD}═══ Sarban Workspace Setup ═══${RESET}"
  echo ""

  local mode="interactive"
  local arg
  for arg in "$@"; do
    case "$arg" in
      --defaults) mode="defaults" ;;
      --all)      mode="all" ;;
      --help|-h)
        echo "Usage: $0 [--defaults|--all]"
        echo "  (no args)   Interactive selection"
        echo "  --defaults  Auto-select previous selections (or all found repos on first run)"
        echo "  --all       Include all discovered repos"
        exit 0
        ;;
    esac
  done

  maybe_migrate_repos
  setup_env
  setup_coworkers "$mode"
  check_dependencies
  setup_trust_folder "$mode"
  resolve_github_org "$mode"
  install_pinchtab
  setup_plugins
  discover_repos
  verify_github_repos
  detect_backups
  load_previous_selections
  interactive_select "$mode"
  prompt_custom_repos "$mode"
  clone_additional_repos "$mode"
  integrate_cloned_repos
  setup_git_credentials
  generate_missing_claude_md
  generate_context_file
  generate_repo_list
  generate_base_branches
  generate_skills
  generate_repo_details
  generate_repo_oneliners
  generate_integration_map
  generate_additional_directories
  setup_statusline

  echo ""
  ok "Done! Claude Code will now see your local repo context."
}

main "$@"
