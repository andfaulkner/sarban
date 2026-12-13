#!/usr/bin/env bash
# =============================================================================
# setup-plugins.sh — Register marketplaces and install project plugins
#
# Ensures all required marketplaces are registered and up to date, then
# installs plugins declared in .claude/settings.json enabledPlugins.
# SB_PLUGIN_SETTINGS names another settings file to read the list from, and
# SB_PLUGIN_SCOPE the --scope of every claude plugin call (default: project).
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

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Marketplace → GitHub repo mapping ───────────────────────────────────────

# Maps marketplace name to the GitHub repo that hosts it.
# Add new marketplaces here as needed.
declare -A MARKETPLACE_REPOS=(
  [claude-plugins-official]="anthropics/claude-plugins-official"
)

# ─── Plugin setup ────────────────────────────────────────────────────────────

setup_plugins() {
  if ! command -v claude &>/dev/null; then
    warn "claude CLI not found — skipping plugin setup"
    return 0
  fi

  local settings_file="$SB_PLUGIN_SETTINGS"
  if [[ ! -f "$settings_file" ]]; then
    warn "No settings.json found at $settings_file — skipping plugin setup"
    return 0
  fi

  echo ""
  echo -e "${BOLD}Plugin Setup${RESET}"

  # Discover which marketplaces are referenced by enabledPlugins
  local -a marketplaces
  mapfile -t marketplaces < <(
    jq -r '.enabledPlugins // {} | keys[] | split("@")[1]' \
      "$settings_file" 2>/dev/null | sort -u
  )

  if [[ ${#marketplaces[@]} -eq 0 ]]; then
    info "No plugins declared in enabledPlugins"
    return 0
  fi

  local installed_list
  # `|| true`: a failed list means "nothing installed yet", not the end of a
  # `set -e` caller such as setup.sh.
  installed_list=$(claude plugin list 2>/dev/null) || true

  for marketplace in "${marketplaces[@]}"; do
    local repo="${MARKETPLACE_REPOS[$marketplace]:-}"
    if [[ -z "$repo" ]]; then
      warn "No repo mapping for marketplace $marketplace — skipping"
      continue
    fi

    # Add or update the marketplace
    if claude plugin marketplace list 2>/dev/null | grep -q "$marketplace"; then
      claude plugin marketplace update "$marketplace" &>/dev/null \
        && ok "Marketplace $marketplace up to date" \
        || warn "Failed to update marketplace $marketplace"
    else
      if claude plugin marketplace add "$repo" --scope "$SB_PLUGIN_SCOPE" &>/dev/null; then
        ok "Added marketplace $marketplace"
      else
        warn "Failed to add marketplace $marketplace — skipping its plugins"
        continue
      fi
    fi

    # Install plugins from this marketplace
    local -a plugins
    mapfile -t plugins < <(
      jq -r ".enabledPlugins // {} | keys[] | select(endswith(\"@${marketplace}\"))" \
        "$settings_file" 2>/dev/null
    )

    for plugin_spec in "${plugins[@]}"; do
      local plugin_name="${plugin_spec%%@*}"
      if echo "$installed_list" | grep -q "$plugin_spec"; then
        ok "Plugin $plugin_name already installed"
      else
        if claude plugin install "$plugin_spec" --scope "$SB_PLUGIN_SCOPE" &>/dev/null; then
          ok "Installed plugin $plugin_name"
        else
          warn "Failed to install plugin $plugin_name"
        fi
      fi
    done
  done
}

# Run directly if not sourced
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  setup_plugins
fi
