#!/usr/bin/env bash
# =============================================================================
# standup-post.sh — Post a standup paste block to Slack via an incoming webhook
#
# Usage:
#   ./scripts/standup-post.sh [--dry-run] [file]
#   ./scripts/standup.sh --activity-log | ./scripts/standup-post.sh --dry-run
#   ./scripts/standup-post.sh draft.txt
#
# Reads the '=== Paste into Slack ===' / '=== End paste ===' block from a
# file argument or stdin (the markers are stripped if present, so a bare
# paste block works too), rewrites bare URLs to Slack's <url> mrkdwn form,
# and posts {"text": ...} to slack_webhook_url from .env.
#
# The webhook always posts as the app bound to it, in the one channel it was
# created for — it cannot post as you or choose a channel. Pasting into
# Slack yourself is the primary path; this is the convenience fallback. See
# docs/investigations/standup-async-improvements-2026-09-17.md, decision D6.
#
# --dry-run prints the exact JSON payload and posts nothing.
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"

DRY_RUN=false
INPUT_FILE=""
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=true ;;
    *) INPUT_FILE="$arg" ;;
  esac
done

if [[ -n "$INPUT_FILE" ]]; then
  if [[ ! -f "$INPUT_FILE" ]]; then
    echo "standup-post: file not found: $INPUT_FILE" >&2
    exit 1
  fi
  raw="$(cat "$INPUT_FILE")"
else
  raw="$(cat)"
fi

# ─── slack_webhook_url from .env (only required for a real post) ───────────

slack_webhook_url=""
if [[ -f "$ENV_FILE" ]]; then
  while IFS= read -r line; do
    line="${line%%#*}"
    [[ -z "$line" || "$line" != *=* ]] && continue
    key="${line%%=*}"
    val="${line#*=}"
    val="${val#\"}" ; val="${val%\"}"
    val="${val#\'}" ; val="${val%\'}"
    [[ "$key" == "slack_webhook_url" ]] && slack_webhook_url="$val"
  done < "$ENV_FILE"
fi

# ─── Strip delimiters, wrap bare URLs, build the JSON payload, post ─────────
# Never echoes slack_webhook_url. No hand-built JSON — json.dumps does the
# escaping. The text to post goes through stdin (not the heredoc), so the
# python source is passed as a -c argument instead.

printf '%s' "$raw" | python3 -c '
import json
import re
import sys
import urllib.error
import urllib.request

dry_run = sys.argv[1] == "true"
webhook_url = sys.argv[2]

raw = sys.stdin.read()

start_marker = "=== Paste into Slack ==="
end_marker = "=== End paste ==="
text = raw
if start_marker in text:
    text = text.split(start_marker, 1)[1]
if end_marker in text:
    text = text.split(end_marker, 1)[0]
text = text.strip("\n")

if not text.strip():
    print("standup-post: no content to post (empty input or paste block)", file=sys.stderr)
    sys.exit(1)

# Slack webhook mrkdwn needs angle brackets around links; the Slack composer
# auto-links bare URLs, but the webhook API does not.
url_re = re.compile(r"(?<!<)\bhttps?://\S+")
text = url_re.sub(lambda m: "<" + m.group(0) + ">", text)

payload = json.dumps({"text": text})

if dry_run:
    print(payload)
    sys.exit(0)

if not webhook_url or not webhook_url.startswith(("http://", "https://")):
    print("standup-post: slack_webhook_url is not set (or not a URL) in .env", file=sys.stderr)
    sys.exit(1)

req = urllib.request.Request(
    webhook_url,
    data=payload.encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = resp.read().decode("utf-8", errors="replace")
except (urllib.error.URLError, ValueError) as exc:
    print(f"standup-post: failed to reach Slack: {exc}", file=sys.stderr)
    sys.exit(1)

if body.strip() != "ok":
    print(f"standup-post: Slack did not confirm delivery: {body.strip()}", file=sys.stderr)
    sys.exit(1)

print("standup-post: posted")
' "$DRY_RUN" "$slack_webhook_url"
