#!/usr/bin/env bash
# =============================================================================
# refresh-context.sh — Regenerate stale .claude/ context files
#
# Regenerates repo-details.md, integration-map/, and the graft code graph
# without running full setup. Uses Claude Code (sonnet) to analyze the
# current repo set.
#
# Usage:
#   ./scripts/refresh-context.sh [--all | --repo-details | --integration-map | --graft]
#
#   --all               Regenerate repo-details.md, integration-map/, and the graft index (default)
#   --repo-details      Only regenerate repo-details.md
#   --integration-map   Only regenerate integration-map/
#   --graft             Only rebuild the graft code graph
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
CLAUDE_DIR="$WORKSPACE/.claude"
SELECTED_REPOS_FILE="$CLAUDE_DIR/selected-repos.txt"

# ─── Path indirection (repos may live outside repos/) ───────────────────────

source "$SCRIPT_DIR/_load-repo-paths.sh" "$WORKSPACE"

if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

info()  { echo -e "${CYAN}▸${RESET} $*"; }
ok()    { echo -e "${GREEN}✔${RESET} $*"; }
warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
die()   { echo -e "${RED}✘${RESET} $*" >&2; exit 1; }

# ─── Preflight ──────────────────────────────────────────────────────────────

[[ -f "$SELECTED_REPOS_FILE" ]] || die "No selected-repos.txt — run ${CYAN}./cb setup${RESET} first."
command -v claude &>/dev/null || die "claude CLI not found. Install Claude Code to regenerate context."

# ─── Parse args ─────────────────────────────────────────────────────────────

do_repo_details=false
do_integration_map=false
do_graft=false

case "${1:-}" in
  --repo-details)     do_repo_details=true ;;
  --integration-map)  do_integration_map=true ;;
  --graft)            do_graft=true ;;
  --all|"")           do_repo_details=true; do_integration_map=true; do_graft=true ;;
  -h|--help)
    echo "Usage: $0 [--all | --repo-details | --integration-map | --graft]"
    echo ""
    echo "Regenerate .claude/ context files without running full setup."
    echo ""
    echo "Options:"
    echo "  --all               Regenerate repo-details.md, integration-map/, and the graft index (default)"
    echo "  --repo-details      Only regenerate repo-details.md"
    echo "  --integration-map   Only regenerate integration-map/"
    echo "  --graft             Only rebuild the graft code graph"
    exit 0
    ;;
  *)
    die "Unknown option: $1 (use --help for usage)"
    ;;
esac

# ─── Show staleness ────────────────────────────────────────────────────────

show_age() {
  local path="$1" label="$2"
  if [[ -f "$path" ]]; then
    local now mtime age_days
    now=$(date +%s)
    mtime=$(stat -f %m "$path" 2>/dev/null || stat -c %Y "$path" 2>/dev/null || echo 0)
    age_days=$(( (now - mtime) / 86400 ))
    echo -e "  ${label}: ${DIM}${age_days} days old${RESET}"
  else
    echo -e "  ${label}: ${DIM}not yet generated${RESET}"
  fi
}

echo ""
echo -e "${BOLD}Context Refresh${RESET}"
echo ""
if $do_repo_details; then
  show_age "$CLAUDE_DIR/repo-details.md" "repo-details.md"
fi
if $do_integration_map; then
  show_age "$CLAUDE_DIR/integration-map/README.md" "integration-map"
fi
if $do_graft; then
  show_age "$WORKSPACE/graft/children/_workspace/workspace.json" "graft index"
fi
echo ""

# ─── Regenerate repo-details.md ─────────────────────────────────────────────

regenerate_repo_details() {
  info "Regenerating repo-details.md via Claude Code..."

  # Build a repo path listing for the prompt so Claude reads from actual paths
  local repo_path_list=""
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue
    local dir="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
    repo_path_list+="  ${repo} → ${dir}"$'\n'
  done < <(grep -v '^[[:space:]]*$' "$SELECTED_REPOS_FILE")

  local prompt
  prompt="$(cat <<PROMPT_EOF
You are generating a .claude/repo-details.md file. This file gives future Claude Code instances quick reference info about each repository in this workspace.

Read the file .claude/selected-repos.txt for the list of repository directory names.

The repos live at these paths (not necessarily under repos/):
${repo_path_list}
For EACH repository listed:
1. Read its CLAUDE.md if it exists (at the path shown above)
2. If no CLAUDE.md, read its README.md and/or package.json
3. Extract the key information listed below

Write a SINGLE file to .repo-details-tmp.md using this structure:

```
# Repository Details

> Auto-generated — re-run ./cb regenerate-context to update

## <repo-name>

**What it does**: 2-3 sentences describing the repo's purpose.

**Key commands**:
- `command` — description

**Architecture**: Notable frameworks, patterns, or conventions (2-5 bullet points).

**Important rules**: Critical gotchas, things to never do, or must-follow conventions.
```

Rules:
- Keep each repo section to 10-25 lines max — this is a quick reference, not full docs
- Only include information you actually found in the docs — do not fabricate
- Skip sections that have no relevant info (e.g., if a repo has no notable commands, omit "Key commands")
- Do NOT include generic advice like "write tests" or "follow best practices"
- Prefix the file with the header shown above
PROMPT_EOF
)"

  local tmp_out="$WORKSPACE/.repo-details-tmp.md"
  rm -f "$tmp_out"

  if claude -p "$prompt" --model sonnet --dangerously-skip-permissions 2>/dev/null; then
    if [[ -f "$tmp_out" ]]; then
      mv "$tmp_out" "$CLAUDE_DIR/repo-details.md"
      ok "Generated repo-details.md"
    else
      warn "Claude ran but output file was not created"
    fi
  else
    rm -f "$tmp_out"
    warn "Claude invocation failed — repo-details.md not regenerated"
  fi
}

# ─── Regenerate integration-map ─────────────────────────────────────────────

regenerate_integration_map() {
  # Reuse the existing script with --force
  REPOS_LIST_CHANGED=true \
    source "$SCRIPT_DIR/generate-integration-map.sh"
  generate_integration_map --force
}

# ─── Regenerate the graft code graph ────────────────────────────────────────

regenerate_graft_index() {
  info "Rebuilding the graft code graph..."
  "$SCRIPT_DIR/graft-index.sh" build
}

# ─── Run ────────────────────────────────────────────────────────────────────

if $do_repo_details; then
  regenerate_repo_details
fi

if $do_integration_map; then
  regenerate_integration_map
fi

if $do_graft; then
  regenerate_graft_index
fi

echo ""
ok "Context refresh complete."
