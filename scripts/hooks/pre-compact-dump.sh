#!/usr/bin/env bash
# PreCompact hook: dump the full conversation to a temp file before compaction.
# The dump goes to tmp/compact-dumps/ so Claude can read it after compaction
# to recover details the summary didn't preserve.

set -uo pipefail

STDIN_JSON=$(cat)
SESSION_ID=$(echo "$STDIN_JSON" | jq -r '.session_id // .sessionId // empty' 2>/dev/null)

if [[ -z "${SESSION_ID:-}" ]]; then
  exit 0
fi

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DUMP_DIR="$PROJECT_DIR/tmp/compact-dumps"
mkdir -p "$DUMP_DIR"

# Run the node script to dump the conversation
DUMP_FILE=$(node "$SCRIPT_DIR/pre-compact-dump.js" "$SESSION_ID" "$PROJECT_DIR" 2>/dev/null)

if [[ -z "${DUMP_FILE:-}" ]] || [[ ! -f "${DUMP_FILE:-}" ]]; then
  exit 0
fi

# Append current git state to the dump
{
  echo ""
  echo "## Git State at Compaction"
  echo ""
  echo '```'
  cd "$PROJECT_DIR" 2>/dev/null
  echo "Branch: $(git branch --show-current 2>/dev/null || echo unknown)"
  echo ""
  git status --short 2>/dev/null || echo "(no git)"
  echo ""
  echo "Recent commits:"
  git log --oneline -10 2>/dev/null || true
  echo '```'
} >> "$DUMP_FILE"

# Write pointer to latest dump so the PostCompact hook can find it
echo "$DUMP_FILE" > "$DUMP_DIR/.latest-dump"

# Inject a note into the pre-compaction context so the summarizer preserves key facts.
# Keep it short — this goes into the context that's about to be compressed.
FILES_LIST=$(grep -c '^- ' "$DUMP_FILE" 2>/dev/null | head -1)
cat <<HOOK_JSON
{
  "hookSpecificOutput": {
    "hookEventName": "PreCompact",
    "additionalContext": "Pre-compaction dump saved to $DUMP_FILE — read it after compaction to recover conversation details."
  }
}
HOOK_JSON
