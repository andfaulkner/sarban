#!/usr/bin/env bash
# PreToolUse guard for Edit/Write/MultiEdit. Blocks manual edits to
# Crowdin-managed translation files — deterministic enforcement of what
# previously lived as prose in CLAUDE.md's Translation Workflow section.
set -uo pipefail

payload=$(cat)
path=$(printf '%s' "$payload" | jq -r '.tool_input.file_path // ""')

case "$path" in
  */mfd-translations/lang/*.json)
    echo "Blocked by guardrail: mfd-translations/lang/*.json is Crowdin-managed — the next sync overwrites manual edits. Route new keys through /cb-mfe:add-mfe-translations instead." >&2
    exit 2
    ;;
esac

exit 0
