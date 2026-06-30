#!/usr/bin/env bash
# =============================================================================
# slack-catchup.sh — Run the /slack-catchup skill via Claude Code
#
# Invokes Claude Code in print mode with the Slack MCP server available.
# Produces a catchup report of missed messages, unanswered threads, and
# unfulfilled promises from the last 14 days.
#
# Usage:
#   slack-catchup.sh              # Run catchup report (interactive or piped)
#   slack-catchup.sh --save       # Save report to docs/slack-catchup/
#   slack-catchup.sh --help       # Show usage
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/.." && pwd)"
SAVE_DIR="$WORKSPACE/docs/slack-catchup"
RAW_DATA_DIR="$WORKSPACE/temp/slack-catchup-raw"
CATCHUP_ARCHIVE_DIR="$WORKSPACE/temp/slack-catchups"
PROCESS_SCRIPT="$WORKSPACE/.claude/skills/slack-catchup/scripts/process-slack-data.sh"

# ─── Colors ──────────────────────────────────────────────────────────────────
if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m'
  YELLOW=$'\033[33m' RED=$'\033[31m' CYAN=$'\033[36m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' RED='' CYAN='' RESET=''
fi

info()  { echo -e "${DIM}[slack-catchup]${RESET} $*" >&2; }
ok()    { echo -e "${GREEN}[slack-catchup]${RESET} $*" >&2; }
error() { echo -e "${RED}[slack-catchup]${RESET} $*" >&2; }

# Convert markdown links to clickable terminal hyperlinks (OSC 8).
# [**text**](url) and [text](url) become clickable text in iTerm2 and other
# terminals that support OSC 8. Falls through to cat when stdout is not a TTY.
format_terminal_links() {
  if [[ -t 1 ]]; then
    perl -pe '
      s/\[\*\*([^\]]+)\*\*\]\(([^)]+)\)/\e]8;;$2\e\\$1\e]8;;\e\\/g;
      s/\[([^\]]+)\]\(([^)]+)\)/\e]8;;$2\e\\$1\e]8;;\e\\/g;
    '
  else
    cat
  fi
}

# ─── Flags ───────────────────────────────────────────────────────────────────

SAVE=false
PREV=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --save)
      SAVE=true
      shift
      ;;
    --prev)
      PREV=true
      shift
      ;;
    --help|-h)
      echo ""
      echo -e "${BOLD}slack-catchup${RESET} — Catch up on Slack messages"
      echo ""
      echo "  Scans the last 14 days of Slack for missed messages, unanswered"
      echo "  threads, unfulfilled promises, and DMs needing attention."
      echo ""
      echo -e "  ${BOLD}Usage:${RESET}"
      echo "    ./cb slack-catchup              Run the catchup report"
      echo "    ./cb slack-catchup --save       Also save to docs/slack-catchup/"
      echo "    ./cb slack-catchup --prev       Re-display the last catchup report"
      echo ""
      echo -e "  ${BOLD}Requires:${RESET}"
      echo "    - Claude Code CLI (claude)"
      echo "    - Slack MCP integration authenticated"
      echo "    - jq (brew install jq)"
      echo ""
      exit 0
      ;;
    *)
      shift
      ;;
  esac
done

# ─── Preflight checks ───────────────────────────────────────────────────────

if ! command -v claude &>/dev/null; then
  error "Claude Code CLI not found. Install from https://code.claude.com"
  exit 1
fi

if ! command -v jq &>/dev/null; then
  error "jq not found. Install via: brew install jq"
  exit 1
fi

# ─── Prev mode ───────────────────────────────────────────────────────────────

if [[ "$PREV" == true ]]; then
  if [[ ! -d "$RAW_DATA_DIR" ]]; then
    error "No previous Slack data found. Run without --prev first."
    exit 1
  fi
  info "Re-processing last Slack catchup data..."
  eval "$(bash "$PROCESS_SCRIPT" "$RAW_DATA_DIR")"
  report="$RAW_DATA_DIR/report.md"
  if [[ ! -f "$report" ]]; then
    error "Processing failed — no report generated."
    exit 1
  fi
  cat "$report" | format_terminal_links
  echo ""
  ok "Re-displayed from stored data"
  exit 0
fi

# ─── Run ─────────────────────────────────────────────────────────────────────

start_time=$SECONDS
info "Scanning Slack for the last 14 days..."
info "This typically takes 1-3 minutes depending on message volume."
echo ""

output=$(cd "$WORKSPACE" && claude \
  -p "/slack-catchup" \
  --dangerously-skip-permissions \
  --model sonnet \
  2>/dev/null) || {
    error "Claude invocation failed."
    error "Make sure your Slack MCP integration is authenticated."
    error "Run 'claude' interactively and type '/mcp' to check."
    exit 1
  }

# ─── Display ─────────────────────────────────────────────────────────────────

if [[ -z "$output" || ${#output} -lt 50 ]]; then
  error "No meaningful output from Claude. The Slack MCP may not be connected."
  error "Run 'claude' interactively and try '/slack-catchup' directly."
  exit 1
fi

echo "$output" | format_terminal_links

# ─── Save ────────────────────────────────────────────────────────────────────

if [[ "$SAVE" == true ]]; then
  mkdir -p "$SAVE_DIR"
  filename="$SAVE_DIR/$(date +%Y-%m-%d_%H-%M).md"
  echo "$output" > "$filename"
  ok "Saved to $filename"
fi

# ─── Archive ─────────────────────────────────────────────────────────────────

mkdir -p "$CATCHUP_ARCHIVE_DIR"
archive_file="$CATCHUP_ARCHIVE_DIR/$(date +%Y-%m-%d_%H-%M).md"
echo "$output" > "$archive_file"
ok "Archived to $archive_file"

archive_count=$(find "$CATCHUP_ARCHIVE_DIR" -maxdepth 1 -name '*.md' | wc -l | tr -d ' ')
if [[ "$archive_count" -gt 10 ]]; then
  oldest=$(ls -1t "$CATCHUP_ARCHIVE_DIR"/*.md | tail -1)
  rm -f "$oldest"
  info "Pruned oldest archive: $(basename "$oldest")"
fi

elapsed=$(( SECONDS - start_time ))
echo ""
ok "Completed in ${elapsed}s"
