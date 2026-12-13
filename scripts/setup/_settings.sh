#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _settings.sh — setup_env: the .env questions (moved out of setup.sh); and,
#   for a folder that is not a Sarban checkout, reuse_settings, settings_get
#   and settings_lists (the base file is read live, never copied).
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"
# shellcheck source=_env-utils.sh
source "$(dirname "${BASH_SOURCE[0]}")/_env-utils.sh"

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

# ─── Settings for a folder that is not a Sarban checkout ─────────────────────
#
# A set-up folder reads Sarban's base settings file (the Sarban dir's .env)
# live and has its own small file, $SB_ENV_FILE (<root>/.sarban/.env), that
# holds only what differs: a value typed for this folder, or KEY= with no
# value for a setting not used here. Reusing a setting writes nothing, so no
# token is ever copied into the folder.
#
# Callers set SB_BASE_ENV_FILE to the base file (empty: there is none) and
# SB_ENV_FILE to the folder file before calling these.

: "${SB_BASE_ENV_FILE:=}"

# _env_has KEY FILE — true when FILE has an uncommented KEY= line (any value).
_env_has() {
  local key="$1" file="$2"
  [[ -f "$file" ]] || return 1
  KEY="$key" awk '
    {
      line = $0; sub(/^[ \t]+/, "", line)
      if (line ~ /^#/ || index(line, "=") == 0) next
      k = substr(line, 1, index(line, "=") - 1); gsub(/[ \t]+$/, "", k)
      if (k == ENVIRON["KEY"]) { found = 1; exit }
    }
    END { exit found ? 0 : 1 }
  ' "$file"
}

# _env_keys FILE — the uncommented keys of FILE in file order, each once.
_env_keys() {
  local file="$1"
  [[ -f "$file" ]] || return 0
  awk '
    {
      line = $0; sub(/^[ \t]+/, "", line)
      if (line ~ /^#/ || index(line, "=") == 0) next
      k = substr(line, 1, index(line, "=") - 1); gsub(/[ \t]+$/, "", k)
      if (k != "" && !(k in seen)) { seen[k] = 1; print k }
    }
  ' "$file"
}

# _env_unset KEY FILE — drop every uncommented KEY= line of FILE. Other lines
# and the file mode are kept.
_env_unset() {
  local key="$1" file="$2" tmp
  [[ -f "$file" ]] || return 0
  tmp=$(mktemp)
  KEY="$key" awk '
    {
      line = $0; sub(/^[ \t]+/, "", line)
      if (line !~ /^#/ && index(line, "=") > 0) {
        k = substr(line, 1, index(line, "=") - 1); gsub(/[ \t]+$/, "", k)
        if (k == ENVIRON["KEY"]) next
      }
      print
    }
  ' "$file" > "$tmp" && cat "$tmp" > "$file"
  rm -f "$tmp"
}

# settings_get KEY — the folder file's value when it has KEY (even an empty
# one: the user said not to use the setting here), else the base file's.
settings_get() {
  local key="$1"
  if _env_has "$key" "$SB_ENV_FILE"; then
    env_get "$key" "$SB_ENV_FILE"
  elif [[ -n "$SB_BASE_ENV_FILE" ]]; then
    env_get "$key" "$SB_BASE_ENV_FILE"
  fi
}

# _settings_offered KEY TYPE — true when reuse_settings may offer KEY. Repo
# discovery settings belong to the Sarban dir and are never offered; the
# GitHub org only matters to a polyrepo workspace.
_settings_offered() {
  case "$1" in
    REPO_SOURCES|REPO_EXTERNAL_*) return 1 ;;
    GITHUB_ORG) [[ "$2" == polyrepo ]] ;;
    *) return 0 ;;
  esac
}

# _settings_secret KEY — true when the key's name says its value is secret.
_settings_secret() {
  case "${1^^}" in
    *TOKEN*|*SECRET*|*PASSWORD*|*WEBHOOK*|*KEY*) return 0 ;;
    *) return 1 ;;
  esac
}

# _settings_show KEY VALUE — the value as shown in a prompt: a secret shows as
# its first 4 characters, … and its length.
_settings_show() {
  local key="$1" value="$2"
  if _settings_secret "$key"; then
    printf '%s… (%d characters)' "${value:0:4}" "${#value}"
  else
    printf '%s' "$value"
  fi
}

# _settings_offer_keys BASE — the keys reuse_settings goes through: the
# uncommented keys of $SB_ENV_EXAMPLE in file order, then any other key of
# BASE in its order.
_settings_offer_keys() {
  local base="$1"
  { _env_keys "$SB_ENV_EXAMPLE"; _env_keys "$base"; } | awk '!seen[$0]++'
}

# reuse_settings BASE FOLDER TYPE [KNOWN] — offer each base setting for this
# folder, one prompt per value:
#   y (Enter)  use the base value here: nothing is written, the folder reads
#              it live (an earlier folder entry for it is removed)
#   n          write KEY= to FOLDER, so the setting is not used here
#   e          type another value, written to FOLDER
#   a          yes to all the rest
# A key FOLDER already has shows its earlier answer, and Enter (or a, or
# SB_SETUP_DEFAULTS=1) keeps it. KNOWN is a newline-separated list of keys
# asked about before (a rerun that does not go through the settings again):
# those are skipped, so only keys that are new since are asked. Keys with an
# empty base value, REPO_SOURCES, REPO_EXTERNAL_* and (for single) GITHUB_ORG
# are not offered. With no BASE file it returns at once.
reuse_settings() {
  local base="$1" folder="$2" type="$3" known="${4:-}"
  [[ -n "$base" && -f "$base" ]] || return 0
  local key value shown answer all=0 earlier
  local -a keys=()
  mapfile -t keys < <(_settings_offer_keys "$base")
  local asked=0
  for key in "${keys[@]}"; do
    [[ -n "$key" ]] || continue
    _settings_offered "$key" "$type" || continue
    value=$(env_get "$key" "$base")
    [[ -n "$value" ]] || continue
    if [[ -n "$known" ]] && grep -Fxq -- "$key" <<<"$known"; then
      continue
    fi
    earlier=""
    if _env_has "$key" "$folder"; then
      local mine
      mine=$(env_get "$key" "$folder")
      if [[ -n "$mine" ]]; then
        earlier="this folder has its own value: $(_settings_show "$key" "$mine")"
      else
        earlier="not used in this folder"
      fi
    fi
    if (( asked == 0 )); then
      echo "" >&2
      printf '  Settings from %s\n' "$base" >&2
      asked=1
    fi
    shown=$(_settings_show "$key" "$value")
    printf '  %s = %s\n' "$key" "$shown" >&2
    [[ -n "$earlier" ]] && printf '    (now: %s; Enter keeps it)\n' "$earlier" >&2
    if (( all )) || [[ "${SB_SETUP_DEFAULTS:-}" == 1 ]]; then
      if [[ -n "$earlier" ]]; then
        printf '    kept\n' >&2
      else
        printf '    use it in this folder? yes%s\n' \
          "$( (( all )) && echo ' (yes to all)' || echo ' (default)')" >&2
      fi
      continue
    fi
    while true; do
      printf '    use it in this folder? [Y/n/e=type another value/a=yes to all the rest] ' >&2
      if ! IFS= read -r answer; then
        printf '\n' >&2
        answer=""
      fi
      case "${answer,,}" in
        "")
          [[ -n "$earlier" ]] || _env_unset "$key" "$folder"
          break ;;
        y|yes)
          _env_unset "$key" "$folder"
          break ;;
        n|no)
          env_set "$key" "" "$folder"
          break ;;
        e)
          local typed
          typed=$(ask_line "Value of $key for this folder" "")
          env_set "$key" "$typed" "$folder"
          break ;;
        a)
          all=1
          [[ -n "$earlier" ]] || _env_unset "$key" "$folder"
          break ;;
        *)
          printf '    Please answer y, n, e or a.\n' >&2 ;;
      esac
    done
  done
  return 0
}

# settings_lists BASE FOLDER TYPE — set SB_SETTINGS_REUSED, SB_SETTINGS_DECLINED
# and SB_SETTINGS_OWN (comma lists, for the record) from the two files:
# a key FOLDER has with no value is declined, with a value it is own; an
# offered key with a base value that FOLDER does not have is reused.
settings_lists() {
  local base="$1" folder="$2" type="$3" key
  local -a reused=() declined=() own=()
  while IFS= read -r key; do
    [[ -n "$key" ]] || continue
    if [[ -n "$(env_get "$key" "$folder")" ]]; then own+=("$key"); else declined+=("$key"); fi
  done < <(_env_keys "$folder")
  if [[ -n "$base" && -f "$base" ]]; then
    while IFS= read -r key; do
      [[ -n "$key" ]] || continue
      _settings_offered "$key" "$type" || continue
      _env_has "$key" "$folder" && continue
      [[ -n "$(env_get "$key" "$base")" ]] && reused+=("$key")
    done < <(_settings_offer_keys "$base")
  fi
  SB_SETTINGS_REUSED=$(IFS=,; echo "${reused[*]}")
  SB_SETTINGS_DECLINED=$(IFS=,; echo "${declined[*]}")
  SB_SETTINGS_OWN=$(IFS=,; echo "${own[*]}")
}
