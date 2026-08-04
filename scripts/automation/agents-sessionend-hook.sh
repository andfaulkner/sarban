#!/usr/bin/env bash
# SessionEnd bookkeeping hook — appends a JSON line to the sidecar event log.
# Reads the hook's stdin JSON and extracts {id, name, cwd, endedAt}.
# Output: one JSON line per session end, appended to ~/.claude/aiw-agents-events.jsonl

set -euo pipefail

EVENTS_FILE="${HOME}/.claude/aiw-agents-events.jsonl"

input="$(cat)"

session_id="$(printf '%s' "$input" | /usr/bin/python3 -c "
import json, sys
d = json.load(sys.stdin)
print(d.get('session_id', d.get('sessionId', '')))" 2>/dev/null || echo "")"

session_name="$(printf '%s' "$input" | /usr/bin/python3 -c "
import json, sys
d = json.load(sys.stdin)
print(d.get('session_title', d.get('session_name', d.get('name', ''))))" 2>/dev/null || echo "")"

cwd="$(printf '%s' "$input" | /usr/bin/python3 -c "
import json, sys
d = json.load(sys.stdin)
print(d.get('cwd', ''))" 2>/dev/null || echo "")"

ended_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

if [[ -z "$session_id" ]]; then
  exit 0
fi

mkdir -p "$(dirname "$EVENTS_FILE")"

/usr/bin/python3 -c "
import json, sys
print(json.dumps({
    'id': sys.argv[1],
    'name': sys.argv[2],
    'cwd': sys.argv[3],
    'endedAt': sys.argv[4],
}, ensure_ascii=False))" "$session_id" "$session_name" "$cwd" "$ended_at" >> "$EVENTS_FILE"
