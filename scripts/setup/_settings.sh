#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _settings.sh — setup_env: the .env questions (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Phase 0: Environment setup ──────────────────────────────────────────────

setup_env() {
  local env_file="$SB_ENV_FILE"
  local env_example="$SB_ENV_EXAMPLE"

  [[ ! -f "$env_example" ]] && return

  echo ""
  echo -e "${BOLD}Environment Configuration${RESET}"
  if [[ -f "$env_file" ]]; then
    echo -e "${DIM}.env already exists — reconfigure? (other keys are kept as-is)${RESET}"
    echo -n "  [y/N] > "
    local answer
    read -r answer
    case "$answer" in
      [Yy]*) ;;
      *) ok "Keeping existing .env"; return ;;
    esac
  else
    echo -e "${DIM}Creating .env (see .env.example for every supported key)...${RESET}"
    echo ""
  fi

  # Auto-detect GitHub username if gh is available
  local detected_gh=""
  if command -v gh &>/dev/null && gh auth status &>/dev/null 2>&1; then
    detected_gh=$(gh api user --jq '.login' 2>/dev/null || true)
  fi

  # Auto-detect git user info
  local detected_name detected_email
  detected_name=$(git config user.name 2>/dev/null || true)
  detected_email=$(git config user.email 2>/dev/null || true)

  local cur_username cur_github_username
  cur_username=$(env_get username "$env_file")
  cur_github_username=$(env_get github_username "$env_file")

  local value

  value=$(prompt_env_value "Full name" "$(env_get full_name "$env_file")" "$detected_name")
  env_set full_name "$value" "$env_file"

  value=$(prompt_env_value "Email" "$(env_get email "$env_file")" "$detected_email")
  env_set email "$value" "$env_file"

  # One handle shared by GitHub, Slack and the other tools (./sb agents → S → Username)
  local username
  username=$(prompt_env_value "Username (shared GitHub / Slack handle)" \
    "$cur_username" "${cur_github_username:-$detected_gh}")
  env_set username "$username" "$env_file"

  value=$(prompt_env_value "GitHub username" "$cur_github_username" "${detected_gh:-$username}")
  env_set github_username "$value" "$env_file"

  value=$(prompt_env_value "Slack member ID (optional, starts with U — profile > ⋮ > Copy member ID)" \
    "$(env_get slack_user_id "$env_file")" "")
  env_set slack_user_id "$value" "$env_file"

  value=$(prompt_env_value "Slack webhook URL (optional)" "$(env_get slack_webhook_url "$env_file")" "")
  env_set slack_webhook_url "$value" "$env_file"

  ok "Saved .env"
}
