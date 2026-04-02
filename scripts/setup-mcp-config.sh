#!/usr/bin/env bash
# =============================================================================
# setup-mcp-config.sh — Create .mcp.json from template if it doesn't exist
#
# Called by setup-local-context.sh, or run standalone:
#   .claude/setup-mcp-config.sh
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"

# Colors (disabled if not a terminal)
if [[ -t 1 ]]; then
  BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
  CYAN='\033[36m' RESET='\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RESET=''
fi

ok()   { echo -e "${GREEN}✔${RESET} $*"; }
warn() { echo -e "${YELLOW}▸${RESET} $*"; }

setup_mcp_config() {
  local mcp_file="$WORKSPACE/.mcp.json"
  local mcp_example="$WORKSPACE/.mcp.json.example"

  if [[ ! -f "$mcp_example" ]]; then
    warn ".mcp.json.example not found — skipping MCP setup"
    return
  fi

  if [[ -f "$mcp_file" ]]; then
    echo ""
    echo -e "${BOLD}MCP Server Configuration${RESET}"
    echo -e "${DIM}.mcp.json already exists — overwrite from .mcp.json.example?${RESET}"
    echo -n "  [y/N] > "

    local overwrite
    read -r overwrite
    overwrite="${overwrite:-n}"

    if [[ "${overwrite,,}" != "y" ]]; then
      ok "Keeping existing .mcp.json"
      return
    fi

    # Back up existing config
    local backup_dir="$WORKSPACE/tmp/mcp/settings"
    mkdir -p "$backup_dir"
    local timestamp
    timestamp="$(date '+%Y-%m-%d_%H-%M-%S')"
    local backup_path="$backup_dir/.mcp.json-${timestamp}"
    mv "$mcp_file" "$backup_path"
    ok "Backed up existing config to ${backup_path}"
  else
    echo ""
    echo -e "${BOLD}MCP Server Configuration${RESET}"
  fi

  echo -e "${DIM}.mcp.json not found — copy from .mcp.json.example?${RESET}"
  echo -n "  [Y/n] > "

  local answer
  read -r answer
  answer="${answer:-y}"

  if [[ "${answer,,}" == "y" ]]; then
    cp "$mcp_example" "$mcp_file"
    ok "Created .mcp.json from template"
    echo -e "  ${DIM}Edit .mcp.json to add/remove MCP servers for your setup.${RESET}"
  else
    warn "Skipped — create .mcp.json manually when ready"
  fi
}

setup_mcp_config
