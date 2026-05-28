#!/usr/bin/env bash
# =============================================================================
# generate-briefing.sh — Morning standup briefing daemon
#
# Gathers git/GitHub/Jira data via standup.sh, formats via claude -p,
# delivers to clipboard + file + notification.
#
# Called by launchd at 8:15 AM EST weekdays, or manually via ./cb briefing.
#
# Usage:
#   generate-briefing.sh              # Generate fresh briefing
#   generate-briefing.sh --view       # Show today's cached briefing
#   generate-briefing.sh --fresh      # Force regeneration (same as no args)
#   generate-briefing.sh --install    # Install launchd daemon
#   generate-briefing.sh --uninstall  # Remove launchd daemon
#   generate-briefing.sh --status     # Check daemon status
#   generate-briefing.sh yesterday    # Show archived briefing
#   generate-briefing.sh 2026-05-26   # Show specific date's briefing
# =============================================================================

set -euo pipefail

# ─── PATH bootstrap (critical for launchd) ────────────────────────────────────
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.nvm/versions/node/$(ls "$HOME/.nvm/versions/node/" 2>/dev/null | tail -1)/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/../.." && pwd)"
BRIEFING_DIR="$HOME/briefings"
TODAY=$(TZ=America/New_York date +%Y-%m-%d)
BRIEFING_FILE="$BRIEFING_DIR/${TODAY}.md"
RAW_FILE="$BRIEFING_DIR/${TODAY}-raw.txt"
LOG_FILE="$BRIEFING_DIR/.log"
SQUAD_FILE="$WORKSPACE/.claude/squad-members.md"
PROMPT_FILE="$SCRIPT_DIR/prompt.txt"

mkdir -p "$BRIEFING_DIR"

# ─── Colors (only for interactive use) ─────────────────────────────────────────
if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m'
  YELLOW=$'\033[33m' RED=$'\033[31m' CYAN=$'\033[36m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' RED='' CYAN='' RESET=''
fi

info()  { echo -e "${DIM}[briefing]${RESET} $*" >&2; }
ok()    { echo -e "${GREEN}[briefing]${RESET} $*" >&2; }
warn()  { echo -e "${YELLOW}[briefing]${RESET} $*" >&2; }
error() { echo -e "${RED}[briefing]${RESET} $*" >&2; }

log_entry() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') | $*" >> "$LOG_FILE"
}

notify() {
  osascript -e "display notification \"$1\" with title \"Cloudbeds Standup\" sound name \"Glass\"" 2>/dev/null || true
}

# ─── Handle flags ──────────────────────────────────────────────────────────────

case "${1:-}" in
  --view)
    if [[ -f "$BRIEFING_FILE" ]]; then
      cat "$BRIEFING_FILE"
    else
      echo "No briefing for today yet. Run './cb briefing' to generate one."
    fi
    exit 0
    ;;

  --install)
    exec "$SCRIPT_DIR/install-launchd.sh"
    ;;

  --uninstall)
    exec "$SCRIPT_DIR/uninstall-launchd.sh"
    ;;

  --status)
    if launchctl list 2>/dev/null | grep -q com.cloudbeds.morning-briefing; then
      echo "Daemon: ${GREEN}loaded${RESET}"
    else
      echo "Daemon: ${RED}not loaded${RESET}"
    fi
    if [[ -f "$LOG_FILE" ]]; then
      echo ""
      echo "Last 5 runs:"
      tail -5 "$LOG_FILE"
    fi
    exit 0
    ;;

  --list|list)
    # Find all briefing .md files (exclude raw files)
    mapfile -t files < <(ls -t "$BRIEFING_DIR"/*.md 2>/dev/null | grep -v '\-raw\.txt$' || true)

    if [[ ${#files[@]} -eq 0 ]]; then
      echo "No briefings found in ~/briefings/"
      exit 0
    fi

    # Build display list
    labels=()
    for f in "${files[@]}"; do
      name=$(basename "$f" .md)
      lines=$(wc -l < "$f" | tr -d ' ')
      # Get the day of week for the date
      dow=$(TZ=America/New_York date -j -f "%Y-%m-%d" "$name" "+%A" 2>/dev/null || echo "")
      if [[ "$name" == "$TODAY" ]]; then
        labels+=("$name ($dow) — ${lines} lines  ${CYAN}← today${RESET}")
      else
        labels+=("$name ($dow) — ${lines} lines")
      fi
    done

    # Interactive selector with arrow keys
    selected=0
    total=${#files[@]}

    # Hide cursor
    tput civis 2>/dev/null || true
    trap 'tput cnorm 2>/dev/null; exit' EXIT INT TERM

    while true; do
      # Clear and draw
      tput clear 2>/dev/null || clear
      echo -e "${BOLD}Morning Briefings${RESET}  (${total} files in ~/briefings/)"
      echo -e "${DIM}↑/↓ navigate  ·  Enter select  ·  q quit${RESET}"
      echo ""

      for i in "${!labels[@]}"; do
        if [[ $i -eq $selected ]]; then
          echo -e "  ${BOLD}▸ ${labels[$i]}${RESET}"
        else
          echo -e "    ${labels[$i]}"
        fi
      done

      # Read keypress
      IFS= read -rsn1 key
      case "$key" in
        $'\x1b')
          read -rsn2 -t 0.1 seq || true
          case "$seq" in
            '[A') (( selected > 0 )) && (( selected-- )) ;;          # Up
            '[B') (( selected < total - 1 )) && (( selected++ )) ;;  # Down
          esac
          ;;
        '') # Enter
          tput cnorm 2>/dev/null || true
          echo ""
          cat "${files[$selected]}"
          exit 0
          ;;
        q|Q)
          tput cnorm 2>/dev/null || true
          exit 0
          ;;
      esac
    done
    ;;

  --fresh)
    shift
    ;; # Fall through to generation

  [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9])
    # Specific date
    target="$BRIEFING_DIR/${1}.md"
    if [[ -f "$target" ]]; then
      cat "$target"
    else
      echo "No briefing found for $1"
      echo "Available: $(ls "$BRIEFING_DIR"/*.md 2>/dev/null | xargs -I{} basename {} .md | tail -10 | tr '\n' ' ')"
    fi
    exit 0
    ;;

  yesterday)
    target="$BRIEFING_DIR/$(TZ=America/New_York date -v-1d +%Y-%m-%d).md"
    if [[ -f "$target" ]]; then
      cat "$target"
    else
      echo "No briefing found for yesterday."
    fi
    exit 0
    ;;
esac

# ─── Generate briefing ────────────────────────────────────────────────────────

start_time=$SECONDS
info "Generating morning briefing..."

# Determine day argument (Monday → friday to cover weekend)
DAY_ARG=""
if [[ $(TZ=America/New_York date +%u) -eq 1 ]]; then
  DAY_ARG="friday"
  info "Monday detected — covering since Friday"
fi

# ─── Step 1: Gather raw data ──────────────────────────────────────────────────

info "Collecting git, GitHub, and Jira data..."
raw_data=$("$WORKSPACE/scripts/standup.sh" --data-only $DAY_ARG 2>/dev/null || true)

if [[ -z "$raw_data" ]]; then
  error "No data collected from standup.sh"
  log_entry "FAIL | no data from standup.sh"
  notify "Briefing failed — no data collected"
  exit 1
fi

echo "$raw_data" > "$RAW_FILE"
info "Raw data saved to $RAW_FILE"

# ─── Step 2: Build the Claude prompt ──────────────────────────────────────────

if [[ ! -f "$PROMPT_FILE" ]]; then
  error "Prompt file not found at $PROMPT_FILE"
  # Fallback: copy raw data to clipboard
  echo "$raw_data" | pbcopy 2>/dev/null || true
  notify "Raw data on clipboard (prompt file missing)"
  exit 1
fi

prompt_content=$(cat "$PROMPT_FILE")

# Append squad members if available
if [[ -f "$SQUAD_FILE" ]]; then
  squad_members=$(cat "$SQUAD_FILE")
  prompt_content+=$'\n'"$squad_members"
else
  prompt_content+=$'\n'"(No squad members file found — skip developer tagging)"
fi

prompt_content+=$'\n\n'"--- RAW STANDUP DATA ---"$'\n'"$raw_data"

# ─── Step 3: Format with Claude ───────────────────────────────────────────────

info "Formatting with Claude (sonnet)..."
formatted=""

if command -v claude &>/dev/null; then
  formatted=$(timeout 120 claude -p \
    --model sonnet \
    --no-session-persistence \
    "$prompt_content" 2>/dev/null || true)
fi

if [[ -z "$formatted" || ${#formatted} -lt 100 ]]; then
  warn "Claude formatting failed or produced empty output — using raw data"
  echo "$raw_data" > "$BRIEFING_FILE"
  echo "$raw_data" | pbcopy 2>/dev/null || true
  notify "Raw data on clipboard (Claude unavailable)"
  log_entry "PARTIAL | $(( SECONDS - start_time ))s | raw data only (Claude failed)"
  exit 0
fi

# ─── Step 4: Deliver ──────────────────────────────────────────────────────────

echo "$formatted" > "$BRIEFING_FILE"

# Clipboard
echo "$formatted" | pbcopy 2>/dev/null || true

# Slack webhook (if properly configured)
slack_webhook=$(grep '^slack_webhook_url=' "$WORKSPACE/.env" 2>/dev/null | cut -d= -f2- || true)
if [[ "$slack_webhook" == https://hooks.slack.com/* ]]; then
  # Extract just the standup summary section for Slack
  standup_section=$(echo "$formatted" | sed -n '/=== Standup Summary (Slack mrkdwn) ===/,/^===/p' | head -n -1 | tail -n +2)
  if [[ -n "$standup_section" ]]; then
    curl -sf -X POST -H 'Content-type: application/json' \
      --data "{\"text\": $(echo "$standup_section" | jq -Rs .)}" \
      "$slack_webhook" &>/dev/null || true
  fi
fi

# macOS notification
notify "Morning briefing ready — on clipboard"

elapsed=$(( SECONDS - start_time ))
ok "Briefing saved to $BRIEFING_FILE (${elapsed}s)"
log_entry "OK | ${elapsed}s | $(wc -l < "$BRIEFING_FILE" | tr -d ' ') lines"

# Display if interactive
if [[ -t 1 ]]; then
  echo ""
  cat "$BRIEFING_FILE"
fi
