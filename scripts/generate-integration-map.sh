#!/usr/bin/env bash
# =============================================================================
# generate-integration-map.sh — Generate .claude/integration-map/ via Claude agent
#
# Runs the integration-finder agent to scan repos and produce a cross-repo
# integration map. Can be sourced by setup.sh or run standalone.
#
# Usage:
#   ./scripts/generate-integration-map.sh [--force]
# =============================================================================

# ─── Bootstrap when run directly ─────────────────────────────────────────────

if [[ -z "${WORKSPACE:-}" ]]; then
  set -euo pipefail

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  WORKSPACE="$(dirname "$SCRIPT_DIR")"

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

# shellcheck source=setup/_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/setup/_defaults.sh"

# ─── Generate ───────────────────────────────────────────────────────────────

generate_integration_map() {
  local agent_file="$WORKSPACE/.claude/agents/integration-finder.md"
  local output_dir="$WORKSPACE/.claude/integration-map"
  local force="${1:-}"

  if ! command -v claude &>/dev/null; then
    warn "claude CLI not found — skipping integration map generation"
    return
  fi

  if [[ ! -f "$agent_file" ]]; then
    warn "Integration finder agent not found at $agent_file — skipping"
    return
  fi

  # Skip if output already exists and repo list hasn't changed (unless --force)
  if [[ "$force" != "--force" && "${REPOS_LIST_CHANGED:-true}" == false && -d "$output_dir" ]]; then
    ok "Repo list unchanged — skipping integration map regeneration"
    return
  fi

  info "Generating integration map via Claude Code (this may take a long time — 10-15 minutes or more)..."

  # Read agent file and strip YAML frontmatter (--- ... ---)
  local agent_prompt
  agent_prompt=$(awk '
    BEGIN { in_front=0 }
    /^---$/ && NR==1 { in_front=1; next }
    /^---$/ && in_front { in_front=0; next }
    !in_front { print }
  ' "$agent_file")

  local args=""
  [[ "$force" == "--force" ]] && args="--force"

  local prompt="$(cat <<PROMPT_EOF
${agent_prompt}

Arguments from user: ${args}
Workspace root: ${WORKSPACE}
PROMPT_EOF
)"

  # Stream JSON output — show text + tool calls with context
  # Path shortening: workspace root → ".", home dir → "~"
  local claude_exit
  set +e
  claude -p "$prompt" --model sonnet --dangerously-skip-permissions --output-format stream-json \
    | jq --unbuffered -r --arg workspace "$WORKSPACE" --arg home "$HOME" '
        def shorten_path:
          gsub($workspace; ".") | gsub($home; "~");
        select(.type == "assistant") |
        .message.content[]? |
        if .type == "text" then .text | shorten_path
        elif .type == "tool_use" then
          "  \u25b8 " + (
            if .name == "Agent" then
              "Spawning agent: " + (.input.description // "...")
            elif .name == "Write" then
              "Write: " + (.input.file_path // "" | shorten_path)
            elif .name == "Read" then
              "Read: " + (.input.file_path // "" | shorten_path)
            elif .name == "Bash" then
              "Bash: " + (.input.command // "" | split("\n") | first | shorten_path | if length > 80 then .[:80] + "..." else . end)
            elif .name == "Grep" then
              "Grep: " + (.input.pattern // "") + " in " + (.input.path // "" | shorten_path)
            elif .name == "Glob" then
              "Glob: " + (.input.pattern // "") + " in " + (.input.path // "" | shorten_path)
            else
              .name + ": " + (.input.description // "")
            end
          )
        else empty end
      ' 2>/dev/null
  claude_exit=${PIPESTATUS[0]}
  set -e

  if [[ $claude_exit -eq 130 || $claude_exit -eq 143 ]]; then
    echo ""
    warn "Integration map generation cancelled"
  elif [[ $claude_exit -eq 0 ]]; then
    if [[ -d "$output_dir" ]]; then
      ok "Generated integration map at .claude/integration-map/"
    else
      warn "Claude ran but integration-map/ was not created"
    fi
  else
    warn "Claude invocation failed — integration map not generated"
    warn "You can generate it manually with: /integration-finder"
  fi
}

# ─── Run if standalone ──────────────────────────────────────────────────────

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  generate_integration_map "$@"
fi
