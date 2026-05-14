#!/usr/bin/env bash
# =============================================================================
# setup-plugins.sh — Add the Cloudbeds marketplace and install default plugins
#
# Ensures the cloudbeds-ai-agents marketplace is registered and up to date,
# then installs any default plugins that aren't already present.
#
# Can be sourced by setup.sh (inherits variables) or run standalone.
# =============================================================================

# ─── Bootstrap when run directly ─────────────────────────────────────────────

if [[ -z "${WORKSPACE:-}" ]]; then
  set -euo pipefail

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  WORKSPACE="$(dirname "$(dirname "$SCRIPT_DIR")")"

  if [[ -t 1 ]]; then
    BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
    CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
  else
    BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
  fi

  info()  { echo -e "${CYAN}▸${RESET} $*"; }
  warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
  error() { echo -e "${RED}✖${RESET} $*" >&2; }
  ok()    { echo -e "${GREEN}✔${RESET} $*"; }
fi

# ─── Plugin setup ────────────────────────────────────────────────────────────

setup_plugins() {
  if ! command -v claude &>/dev/null; then
    warn "claude CLI not found — skipping plugin setup"
    return 0
  fi

  echo ""
  echo -e "${BOLD}Plugin Setup${RESET}"

  # Marketplace
  local marketplace="cloudbeds-ai-agents"
  local marketplace_repo="cloudbeds/ai-agents"

  if claude plugin marketplace list 2>/dev/null | grep -q "$marketplace"; then
    claude plugin marketplace update "$marketplace" &>/dev/null \
      && ok "Marketplace $marketplace up to date" \
      || warn "Failed to update marketplace $marketplace"
  else
    if claude plugin marketplace add "$marketplace_repo" &>/dev/null; then
      ok "Added marketplace $marketplace"
    else
      warn "Failed to add marketplace $marketplace — skipping plugin installs"
      return 0
    fi
  fi

  # Default plugins to install (plugin@marketplace)
  local -a default_plugins=(
    "cb-design@$marketplace"
  )

  for plugin_spec in "${default_plugins[@]}"; do
    local plugin_name="${plugin_spec%%@*}"
    if claude plugin list 2>/dev/null | grep -q "$plugin_spec"; then
      ok "Plugin $plugin_name already installed"
    else
      if claude plugin install "$plugin_spec" &>/dev/null; then
        ok "Installed plugin $plugin_name"
      else
        warn "Failed to install plugin $plugin_name"
      fi
    fi
  done
}

# Run directly if not sourced
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  setup_plugins
fi
