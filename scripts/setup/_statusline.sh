#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _statusline.sh — setup_statusline (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Phase 11: Setup statusline ──────────────────────────────────────────────

setup_statusline() {
  local statusline_src="$CLAUDE_DIR/statusline.sh"
  local statusline_dest="$HOME/.claude/statusline.sh"
  local settings_file="$HOME/.claude/settings.json"
  local backup_dir="$HOME/tmp"
  local backup_path="$backup_dir/statusline.sh"
  local did_backup=false

  [[ ! -f "$statusline_src" ]] && return

  echo ""
  echo -e "${BOLD}Statusline Configuration${RESET}"
  echo ""
  echo "  This workspace includes an advanced Claude Code status line that shows"
  echo "  context about your current repos, branch, and environment."
  echo ""
  echo -n "  Install advanced status line? [Y/n] > "
  local want_statusline
  read -r want_statusline
  want_statusline="${want_statusline:-y}"

  case "$want_statusline" in
    [Yy]*) ;;
    *)
      warn "Skipped statusline setup"
      return
      ;;
  esac

  # --- Symlink ---
  if [[ -L "$statusline_dest" ]]; then
    local current_target
    current_target=$(readlink "$statusline_dest" 2>/dev/null || true)
    if [[ "$current_target" == "$statusline_src" ]]; then
      ok "Statusline symlink already configured"
    else
      warn "~/.claude/statusline.sh is already symlinked to: $current_target"
      echo -n "  Back up original and replace? [y/N] > "
      local answer
      read -r answer
      case "$answer" in
        [Yy]*)
          mkdir -p "$backup_dir"
          cp -P "$statusline_dest" "$backup_path"
          did_backup=true
          ln -sf "$statusline_src" "$statusline_dest"
          ok "Replaced symlink (original backed up)"
          ;;
        *) warn "Keeping existing symlink" ;;
      esac
    fi
  elif [[ -f "$statusline_dest" ]]; then
    warn "~/.claude/statusline.sh already exists as a regular file"
    echo -n "  Back up original and replace with symlink? [y/N] > "
    local answer
    read -r answer
    case "$answer" in
      [Yy]*)
        mkdir -p "$backup_dir"
        cp "$statusline_dest" "$backup_path"
        did_backup=true
        ln -sf "$statusline_src" "$statusline_dest"
        ok "Replaced with symlink (original backed up)"
        ;;
      *) warn "Keeping existing file" ;;
    esac
  else
    mkdir -p "$HOME/.claude"
    ln -sf "$statusline_src" "$statusline_dest"
    ok "Created statusline symlink: ~/.claude/statusline.sh → workspace copy"
  fi

  if [[ "$did_backup" == true ]]; then
    info "Original statusline.sh backed up to: $backup_path"
  fi

  # --- settings.json statusLine entry ---
  if [[ -f "$settings_file" ]] && command -v jq &>/dev/null; then
    local has_statusline
    has_statusline=$(jq -r '.statusLine // empty' "$settings_file" 2>/dev/null)
    if [[ -n "$has_statusline" ]]; then
      ok "statusLine already configured in ~/.claude/settings.json"
    else
      echo -e "${DIM}Add statusLine configuration to ~/.claude/settings.json?${RESET}"
      echo -n "  [Y/n] > "
      local answer
      read -r answer
      answer="${answer:-y}"
      case "$answer" in
        [Yy]*)
          local tmp_settings
          tmp_settings=$(mktemp)
          jq '. + {"statusLine": {"type": "command", "command": "~/.claude/statusline.sh", "padding": 2}}' \
            "$settings_file" > "$tmp_settings" && mv "$tmp_settings" "$settings_file"
          ok "Added statusLine to settings.json"
          ;;
        *) warn "Skipped — add manually when ready" ;;
      esac
    fi
  elif [[ ! -f "$settings_file" ]]; then
    warn "~/.claude/settings.json not found — skipping statusLine configuration"
  fi
}
