#!/usr/bin/env bash
# =============================================================================
# generate-repo-oneliners.sh — Generate .claude/repo-oneliners.txt
#
# Uses Claude to read each repo's README.md (and CLAUDE.md if present) and
# synthesize a concise one-line description. Falls back to mechanical
# extraction if Claude is unavailable.
#
# Can be sourced by setup.sh (inherits its variables) or run standalone.
#
# Usage:
#   ./scripts/generate-repo-oneliners.sh
# =============================================================================

# ─── Bootstrap when run directly ─────────────────────────────────────────────

if [[ -z "${WORKSPACE:-}" ]]; then
  set -euo pipefail

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  WORKSPACE="$(dirname "$SCRIPT_DIR")"

  # setup.sh populates DIR_PATH in-process; a standalone run rebuilds it
  # from the same basename→path map cb-git reads, so external/worktree
  # repos resolve to their real location. Declared either way so the
  # `${DIR_PATH[$repo]:-…}` lookups below are safe under `set -u`.
  declare -A DIR_PATH=()
  paths_file="$WORKSPACE/.claude/selected-repo-paths.txt"
  if [[ -f "$paths_file" ]]; then
    while IFS=$'\t' read -r repo_name repo_abs_path; do
      [[ -z "$repo_name" || -z "$repo_abs_path" ]] && continue
      DIR_PATH["$repo_name"]="$repo_abs_path"
    done < "$paths_file"
  fi
  unset paths_file repo_name repo_abs_path

  # Colors (disabled if not a terminal)
  if [[ -t 1 ]]; then
    BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
    CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
  else
    BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
  fi

  info()  { echo -e "${CYAN}▸${RESET} $*"; }
  ok()    { echo -e "${GREEN}✔${RESET} $*"; }
  warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
fi

# ─── Fallback: mechanical extraction ────────────────────────────────────────

extract_oneliner() {
  local dir="$1"
  local desc=""

  if [[ -f "$dir/CLAUDE.md" ]]; then
    desc=$(awk '
      /^## /{if(found)exit;found=1;next}
      found&&/^[A-Za-z]/{print;exit}
    ' "$dir/CLAUDE.md" 2>/dev/null | head -c 120)
  fi

  if [[ -z "$desc" && -f "$dir/package.json" ]]; then
    desc=$(grep -o '"description"[[:space:]]*:[[:space:]]*"[^"]*"' "$dir/package.json" 2>/dev/null \
      | head -1 | sed 's/"description"[[:space:]]*:[[:space:]]*"//;s/"$//' | head -c 120 || true)
  fi

  if [[ -z "$desc" && -f "$dir/README.md" ]]; then
    desc=$(awk '/^[A-Za-z]/{print;exit}' "$dir/README.md" 2>/dev/null | head -c 120)
  fi

  echo "${desc:-No description available}"
}

# ─── Generate ───────────────────────────────────────────────────────────────

generate_repo_oneliners() {
  local claude_dir="$WORKSPACE/.claude"
  local repos_file="$claude_dir/selected-repos.txt"
  local output_file="$claude_dir/repo-oneliners.txt"

  if [[ ! -f "$repos_file" ]]; then
    warn "No selected-repos.txt found — run ./cb setup first"
    return 1
  fi

  # Skip regeneration if repo list hasn't changed and file exists
  if [[ "${REPOS_LIST_CHANGED:-true}" == false && -f "$output_file" ]]; then
    ok "Repo list unchanged — skipping repo-oneliners.txt regeneration"
    return
  fi

  # Try Claude-powered generation
  if command -v claude &>/dev/null; then
    info "Generating repo one-liners via Claude..."

    local tmp_out="$WORKSPACE/.repo-oneliners-tmp.txt"
    rm -f "$tmp_out"

    # Build a "name<TAB>abs-path" list so Claude can read files outside repos/
    local repo_list=""
    while IFS= read -r repo; do
      [[ -z "$repo" ]] && continue
      local p="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
      repo_list+="${repo}	${p}"$'\n'
    done < "$repos_file"

    local prompt
    prompt="$(cat <<PROMPT_EOF
You are generating a repo-oneliners file. For each repository listed below, read its README.md (in <abs-path>/README.md) and CLAUDE.md (in <abs-path>/CLAUDE.md) if it exists.

Synthesize a single concise description (max 100 characters) that captures what the repo actually does. Focus on its role in the system, not implementation details.

Repositories (name TAB absolute-path):
${repo_list}

Write a file to .repo-oneliners-tmp.txt with one line per repo in this exact format (tab-separated):
<repo-name>[TAB]<one-line description>

Rules:
- One line per repo, tab-separated, no blank lines
- Max 100 chars for the description
- No quotes around the description
- Focus on WHAT it does and its ROLE, not HOW it's built
- Be specific: "Payment processing drawers and modals" not "A microfrontend"
- Every repo in the list must appear in the output
PROMPT_EOF
)"

    if claude -p "$prompt" --model haiku --dangerously-skip-permissions 2>/dev/null; then
      if [[ -f "$tmp_out" ]]; then
        # Validate: check that it has roughly the right number of lines
        local expected actual
        expected=$(wc -l < "$repos_file" | tr -d ' ')
        actual=$(grep -c $'\t' "$tmp_out" 2>/dev/null || echo 0)
        if [[ $actual -ge $((expected / 2)) ]]; then
          mv "$tmp_out" "$output_file"
          ok "Generated repo-oneliners.txt (${actual} repos)"
          return
        else
          warn "Claude output incomplete (${actual}/${expected} repos) — falling back to extraction"
          rm -f "$tmp_out"
        fi
      else
        warn "Claude ran but output file was not created — falling back to extraction"
      fi
    else
      rm -f "$tmp_out"
      warn "Claude invocation failed — falling back to extraction"
    fi
  fi

  # Fallback: mechanical extraction
  info "Extracting repo descriptions from source files..."
  {
    while IFS= read -r repo; do
      [[ -z "$repo" ]] && continue
      local desc
      desc=$(extract_oneliner "${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}")
      printf '%s\t%s\n' "$repo" "$desc"
    done < "$repos_file"
  } > "$output_file"

  ok "Generated repo-oneliners.txt"
}

# ─── Run if standalone ──────────────────────────────────────────────────────

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  generate_repo_oneliners
fi
