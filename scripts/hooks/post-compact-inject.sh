#!/usr/bin/env bash
# PostCompact hook: tell Claude where the pre-compaction dump file is
# so it can read it to recover details the compaction summary missed.

set -uo pipefail

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
LATEST="$PROJECT_DIR/tmp/compact-dumps/.latest-dump"

if [[ ! -f "$LATEST" ]]; then
  exit 0
fi

DUMP_FILE=$(cat "$LATEST")

if [[ ! -f "${DUMP_FILE:-}" ]]; then
  exit 0
fi

LINE_COUNT=$(wc -l < "$DUMP_FILE" | tr -d ' ')
FILE_SIZE=$(du -h "$DUMP_FILE" 2>/dev/null | cut -f1 | tr -d ' ')

# Extract the files-touched list from the dump for a quick summary
FILES_TOUCHED=""
if grep -q '### Files Touched' "$DUMP_FILE" 2>/dev/null; then
  FILES_TOUCHED=$(sed -n '/### Files Touched/,/^$/p' "$DUMP_FILE" | grep '^- ' | head -20 | tr '\n' ' ')
fi

# Extract the last user request from the dump
LAST_REQUEST=""
if grep -q '### Most Recent User Request' "$DUMP_FILE" 2>/dev/null; then
  LAST_REQUEST=$(sed -n '/### Most Recent User Request/,/^$/p' "$DUMP_FILE" | grep -v '^#' | head -5 | tr '\n' ' ')
fi

CONTEXT="A pre-compaction context dump of this conversation (${FILE_SIZE}, ${LINE_COUNT} lines) was saved to: ${DUMP_FILE}

Read it if you need details the compaction summary didn't preserve — file paths, specific error messages, exact changes, decisions and reasoning, task progress."

if [[ -n "$FILES_TOUCHED" ]]; then
  CONTEXT="${CONTEXT}

Files touched: ${FILES_TOUCHED}"
fi

if [[ -n "$LAST_REQUEST" ]]; then
  CONTEXT="${CONTEXT}

Last user request: ${LAST_REQUEST}"
fi

# Use jq to safely escape the context string into JSON
jq -n --arg ctx "$CONTEXT" '{
  hookSpecificOutput: {
    hookEventName: "PostCompact",
    additionalContext: $ctx
  }
}'
