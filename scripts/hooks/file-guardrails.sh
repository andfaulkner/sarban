#!/usr/bin/env bash
# PreToolUse guard for Edit/Write/MultiEdit. Blocks manual edits to files that
# are generated or managed elsewhere (translation exports, lockfiles, vendored
# code) — deterministic enforcement of what would otherwise be prose in CLAUDE.md.
#
# Protected paths come from .claude/protected-paths.txt (optional, local to you).
# One rule per line, TAB-separated:   <glob><TAB><message shown to Claude>
# The glob is matched against the full file path (use a leading * to match any
# directory). Blank lines and lines starting with # are ignored.
#
#   */my-repo/lang/*.json<TAB>Managed by the translation sync; add keys via the repo's workflow.
#
# With no file, nothing is blocked.
set -uo pipefail

payload=$(cat)
path=$(printf '%s' "$payload" | jq -r '.tool_input.file_path // ""')

root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
rules="$root/.claude/protected-paths.txt"
[[ -n "$path" && -f "$rules" ]] || exit 0

while IFS=$'\t' read -r glob message; do
  [[ -z "$glob" || "$glob" == \#* ]] && continue
  # shellcheck disable=SC2254  # the glob is meant to be a pattern
  case "$path" in
    $glob)
      echo "Blocked by guardrail: $path matches protected path '$glob'. ${message:-Edit it through the tool that manages it.}" >&2
      exit 2
      ;;
  esac
done < "$rules"

exit 0
