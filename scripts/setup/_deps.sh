#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _deps.sh — dependency checks, install_pinchtab, parse_remote (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Dependency checks ──────────────────────────────────────────────────────

check_dependencies() {
  if ! command -v git &>/dev/null; then
    error "git is required but not found"; exit 1
  fi
  if ! command -v gh &>/dev/null; then
    warn "gh CLI not found — skipping GitHub repo verification"
    warn "Install: https://cli.github.com"
    GH_AVAILABLE=false
  elif ! gh auth status &>/dev/null 2>&1; then
    warn "gh CLI not authenticated — skipping GitHub repo verification"
    warn "Run: gh auth login"
    GH_AVAILABLE=false
  else
    GH_AVAILABLE=true
  fi
}

# Ensure `pinchtab` CLI is installed globally. Claude Code's project-local
# `.mcp.json` entries invoke `pinchtab mcp` as a stdio subprocess, so the
# binary must be on PATH for browser automation MCP tools to work.
# Strips proxy env vars during npm install because local VPN/corporate proxy
# ports are frequently unreachable and cause ECONNREFUSED.
install_pinchtab() {
  if command -v pinchtab &>/dev/null; then
    local version
    version=$(pinchtab --version 2>/dev/null | awk '{print $NF}')
    if [[ -n "$version" ]]; then
      ok "pinchtab $version already installed"
      return 0
    fi
    warn "pinchtab found on PATH but version probe failed — reinstalling"
  else
    info "pinchtab not found — installing browser automation MCP CLI"
  fi

  if ! command -v npm &>/dev/null; then
    warn "npm not found — skipping pinchtab install"
    warn "Install Node.js (with npm), then run: npm install -g pinchtab"
    return 0
  fi

  if env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
         -u ALL_PROXY -u all_proxy \
         npm install -g pinchtab &>/dev/null; then
    local version
    version=$(pinchtab --version 2>/dev/null | awk '{print $NF}')
    ok "pinchtab ${version:-installed}"
  else
    warn "Failed to install pinchtab — MCP browser automation will be unavailable"
    warn "Install manually with: npm install -g pinchtab"
  fi
}

# Extract repo owner/name from a git remote URL
# Handles both SSH and HTTPS formats
parse_remote() {
  local url="$1"
  echo "$url" | sed -E 's|.*github\.com[:/]||; s|\.git$||'
}
