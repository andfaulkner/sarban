#!/usr/bin/env bash
# =============================================================================
# process-slack-data.sh — Process raw Slack NDJSON into a catchup report
#
# Reads NDJSON files written by Claude (from MCP tool results) and produces
# a structured markdown report. All analysis logic lives here, not in Claude.
#
# Usage:
#   process-slack-data.sh <tmp-dir>
#
# Expected input files in <tmp-dir>:
#   mentions.ndjson     — messages where I'm mentioned/addressed
#   my-messages.ndjson  — my own messages (for promise detection)
#   dm-messages.ndjson  — DM conversations
#   threads.ndjson      — thread context (parent + replies)
#
# NDJSON schema per line:
#   {
#     "ts": "1234567890.123456",
#     "thread_ts": "1234567890.000000",
#     "channel_id": "C123ABC",
#     "channel_name": "payments-dev",
#     "channel_type": "channel|dm|group_dm",
#     "sender_id": "U456DEF",
#     "sender_name": "Jane Doe",
#     "text": "Hey Sam can you look at this?",
#     "permalink": "https://your-workspace.slack.com/archives/...",
#     "has_my_reply": false,
#     "reply_count": 5,
#     "source": "search_mention|search_dm|thread_read"
#   }
#
# Output: <tmp-dir>/report.md
# =============================================================================

set -euo pipefail

TMP_DIR="${1:?Usage: process-slack-data.sh <tmp-dir>}"

if ! command -v jq &>/dev/null; then
  echo "ERROR: jq is required but not found. Install via: brew install jq" >&2
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"

# .env value lookup (process env wins); never sources the file.
env_value() {
  local key="$1" val="${!1:-}"
  if [[ -z "$val" && -f "$ROOT_DIR/.env" ]]; then
    val="$(grep -E "^${key}=" "$ROOT_DIR/.env" | tail -1 | cut -d= -f2- | tr -d "\"'" || true)"
  fi
  printf '%s' "$val"
}

# Your Slack user ID: MY_USER_ID in the environment, else slack_user_id in .env
MY_USER_ID="${MY_USER_ID:-$(env_value slack_user_id)}"
if [[ -z "$MY_USER_ID" ]]; then
  echo "ERROR: set slack_user_id in $ROOT_DIR/.env (or export MY_USER_ID)" >&2
  exit 1
fi
# Workspace base URL for building deep links (SLACK_WORKSPACE_URL in .env)
SLACK_BASE="$(env_value SLACK_WORKSPACE_URL)"
SLACK_BASE="${SLACK_BASE%/}"
SLACK_BASE="${SLACK_BASE:-https://app.slack.com}"
REPORT="$TMP_DIR/report.md"

# ─── Helpers ────────────────────────────────────────────────────────────────

ts_to_date() {
  local ts="${1%%.*}"
  if [[ "$(uname)" == "Darwin" ]]; then
    date -r "$ts" "+%Y-%m-%d %H:%M" 2>/dev/null || echo "unknown"
  else
    date -d "@$ts" "+%Y-%m-%d %H:%M" 2>/dev/null || echo "unknown"
  fi
}

days_ago() {
  local ts="${1%%.*}"
  local now
  now=$(date +%s)
  echo $(( (now - ts) / 86400 ))
}

safe_read() {
  local file="$1"
  if [[ -f "$file" && -s "$file" ]]; then
    cat "$file"
  fi
}

# Build a Slack deep link from channel_id + ts when permalink is missing
# Format: {SLACK_WORKSPACE_URL}/archives/{channel_id}/p{ts_no_dot}
slack_msg_url_jq() {
  # Returns a jq expression that produces a clickable URL for any message
  # Prefers .permalink, falls back to constructing from channel_id + ts
  printf 'def slack_base: "%s";\n' "$SLACK_BASE"
  cat << 'JQFUNC'
def slack_url:
  if .permalink and .permalink != "" and .permalink != "null" then .permalink
  else slack_base + "/archives/" + .channel_id + "/p" + (.ts | gsub("\\."; ""))
  end;
def channel_url:
  slack_base + "/archives/" + .channel_id;
def channel_link:
  "[#" + .channel_name + "](" + channel_url + ")";
def msg_date:
  .ts | split(".")[0] | tonumber | todate | split("T")[0];
def truncate(n):
  if length > n then .[:n] + "..." else . end;
def clean_text:
  gsub("\n"; " ") | truncate(120);
JQFUNC
}

# ─── Step 1: Deduplicate ───────────────────────────────────────────────────

dedup_file="$TMP_DIR/all-deduped.ndjson"

{
  safe_read "$TMP_DIR/mentions.ndjson"
  safe_read "$TMP_DIR/dm-messages.ndjson"
} | jq -c -s '
  group_by(.ts + "_" + .channel_id)
  | map(.[0])
  | sort_by(.ts)
  | reverse
  | .[]
' 2>/dev/null > "$dedup_file" || true

total_messages=$(wc -l < "$dedup_file" 2>/dev/null | tr -d ' ')

# ─── Step 2: Find unanswered messages ──────────────────────────────────────
# Messages directed at me where I haven't replied in the same thread

unanswered_file="$TMP_DIR/unanswered.ndjson"

if [[ -f "$TMP_DIR/threads.ndjson" && -s "$TMP_DIR/threads.ndjson" ]]; then
  # Build a set of thread_ts values where I've replied
  my_reply_threads="$TMP_DIR/my-reply-threads.txt"
  jq -r "select(.sender_id == \"$MY_USER_ID\") | .thread_ts // .ts" \
    "$TMP_DIR/threads.ndjson" 2>/dev/null \
    | sort -u > "$my_reply_threads"

  # Messages to me where I haven't replied in the thread
  jq -c "select(.sender_id != \"$MY_USER_ID\")" "$dedup_file" 2>/dev/null \
    | while IFS= read -r line; do
        thread_ts=$(echo "$line" | jq -r '.thread_ts // .ts')
        if ! grep -qxF "$thread_ts" "$my_reply_threads" 2>/dev/null; then
          echo "$line"
        fi
      done > "$unanswered_file"
else
  # Without thread data, use the has_my_reply field from search results
  jq -c "select(.sender_id != \"$MY_USER_ID\" and (.has_my_reply == false or .has_my_reply == null))" \
    "$dedup_file" 2>/dev/null > "$unanswered_file" || true
fi

unanswered_count=$(wc -l < "$unanswered_file" 2>/dev/null | tr -d ' ')

# ─── Step 3: Detect promises I made ────────────────────────────────────────
# Scan my messages for commitment language

promises_file="$TMP_DIR/promises.ndjson"
my_messages_file="$TMP_DIR/my-messages.ndjson"

if [[ -f "$my_messages_file" && -s "$my_messages_file" ]]; then
  # Promise patterns — case insensitive grep on the text field
  # These match common commitment language
  promise_patterns=(
    "i'll"
    "i will"
    "let me"
    "i can"
    "i'll get back"
    "get back to you"
    "follow up"
    "circle back"
    "take a look"
    "look into"
    "look at"
    "check on"
    "dig into"
    "will do"
    "on it"
    "i'll handle"
    "i'll take"
    "i'll check"
    "i'll send"
    "i'll share"
    "i'll update"
    "i'll fix"
    "i'll review"
    "tomorrow"
    "next week"
    "this week"
    "end of day"
    "eod"
    "by friday"
    "by monday"
    "after lunch"
    "this afternoon"
    "later today"
    "first thing"
    "ack"
    "will review"
    "will look"
    "will check"
    "will send"
    "will share"
    "will update"
  )

  # Build a jq-compatible regex from patterns
  # We use grep -i for case-insensitive matching since jq's test() is case-sensitive by default
  pattern_regex=$(printf '%s\n' "${promise_patterns[@]}" | paste -sd '|' -)

  jq -c --arg pat "$pattern_regex" '
    select(.text | ascii_downcase | test($pat))
  ' "$my_messages_file" 2>/dev/null > "$promises_file" || true

  # Now check which promises might be unfulfilled
  # A promise is potentially unfulfilled if:
  # 1. It's in a thread where the LAST message is from someone else (waiting on me)
  # 2. OR there's no follow-up message from me after the promise in the same thread

  unfulfilled_file="$TMP_DIR/unfulfilled-promises.ndjson"

  if [[ -f "$TMP_DIR/threads.ndjson" && -s "$TMP_DIR/threads.ndjson" ]]; then
    # For each promise, check if there's a later message from me in the same thread
    while IFS= read -r promise_line; do
      promise_ts=$(echo "$promise_line" | jq -r '.ts')
      promise_thread=$(echo "$promise_line" | jq -r '.thread_ts // .ts')
      promise_channel=$(echo "$promise_line" | jq -r '.channel_id')

      # Check if I sent a later message in the same thread
      later_reply=$(jq -c "
        select(
          .sender_id == \"$MY_USER_ID\"
          and .channel_id == \"$promise_channel\"
          and (.thread_ts // .ts) == \"$promise_thread\"
          and .ts > \"$promise_ts\"
        )
      " "$TMP_DIR/threads.ndjson" 2>/dev/null | head -1)

      if [[ -z "$later_reply" ]]; then
        echo "$promise_line"
      fi
    done < "$promises_file" > "$unfulfilled_file"
  else
    # Without thread data, flag all promises older than 2 days as potentially unfulfilled
    now=$(date +%s)
    two_days=$((now - 172800))
    jq -c --arg cutoff "$two_days" '
      select((.ts | split(".")[0] | tonumber) < ($cutoff | tonumber))
    ' "$promises_file" 2>/dev/null > "$unfulfilled_file" || true
  fi

  promise_count=$(wc -l < "$promises_file" 2>/dev/null | tr -d ' ')
  unfulfilled_count=$(wc -l < "$unfulfilled_file" 2>/dev/null | tr -d ' ')
else
  promise_count=0
  unfulfilled_count=0
  touch "$promises_file" "$TMP_DIR/unfulfilled-promises.ndjson"
fi

# ─── Step 4: Identify active threads ───────────────────────────────────────
# Threads where there's been recent activity and I'm a participant

active_threads_file="$TMP_DIR/active-threads.ndjson"

if [[ -f "$TMP_DIR/threads.ndjson" && -s "$TMP_DIR/threads.ndjson" ]]; then
  # Group by thread, find threads where:
  # - I've participated (at least one message from me)
  # - There's been activity from others after my last message
  jq -c -s --arg my_id "$MY_USER_ID" '
    group_by(.channel_id + "_" + (.thread_ts // .ts))
    | map(
        sort_by(.ts)
        | {
            thread_ts: (.[0].thread_ts // .[0].ts),
            channel_id: .[0].channel_id,
            channel_name: .[0].channel_name,
            channel_type: .[0].channel_type,
            parent_text: .[0].text,
            parent_sender: .[0].sender_name,
            permalink: .[0].permalink,
            total_replies: length,
            last_message: .[-1],
            my_messages: [.[] | select(.sender_id == $my_id)],
            i_participated: ([.[] | select(.sender_id == $my_id)] | length > 0),
            last_is_me: (.[-1].sender_id == $my_id),
            waiting_on_me: (
              ([.[] | select(.sender_id == $my_id)] | length > 0)
              and (.[-1].sender_id != $my_id)
            )
          }
      )
    | map(select(.i_participated and .total_replies > 1))
    | sort_by(.last_message.ts)
    | reverse
    | .[]
  ' "$TMP_DIR/threads.ndjson" 2>/dev/null > "$active_threads_file" || true
else
  touch "$active_threads_file"
fi

active_thread_count=$(wc -l < "$active_threads_file" 2>/dev/null | tr -d ' ')

# ─── Step 5: Categorize DMs needing attention ─────────────────────────────

dm_attention_file="$TMP_DIR/dm-attention.ndjson"

if [[ -f "$TMP_DIR/dm-messages.ndjson" && -s "$TMP_DIR/dm-messages.ndjson" ]]; then
  # DMs from others that I haven't replied to
  jq -c "select(.sender_id != \"$MY_USER_ID\" and .channel_type == \"dm\")" \
    "$TMP_DIR/dm-messages.ndjson" 2>/dev/null > "$dm_attention_file" || true
else
  touch "$dm_attention_file"
fi

dm_count=$(wc -l < "$dm_attention_file" 2>/dev/null | tr -d ' ')

# ─── Step 6: Compile report ───────────────────────────────────────────────

{
  echo "# Slack Catchup Report"
  echo ""
  echo "_Generated $(date '+%Y-%m-%d %H:%M') — covering the last 14 days_"
  echo ""

  # ── Summary ──
  echo "## Summary"
  echo ""
  echo "| Category | Count |"
  echo "|----------|-------|"
  echo "| Messages directed at me | $total_messages |"
  echo "| Potentially unanswered | $unanswered_count |"
  echo "| Promises I made | $promise_count |"
  echo "| Possibly unfulfilled promises | $unfulfilled_count |"
  echo "| Active threads I'm in | $active_thread_count |"
  echo "| DMs needing attention | $dm_count |"
  echo ""

  # ── Shared jq function definitions ──
  JQ_FUNCS=$(slack_msg_url_jq)

  # ── Unanswered messages (highest priority) ──
  if [[ -s "$unanswered_file" ]]; then
    echo "## Unanswered Messages"
    echo ""
    echo "_Messages directed at you where no reply from you was detected._"
    echo ""

    jq -r "$JQ_FUNCS"'
      "- **\(.sender_name)** in \(channel_link) (\(msg_date))\n  \(.text | clean_text)\n  [Open message →](\(slack_url))"
    ' "$unanswered_file" 2>/dev/null || true
    echo ""
  fi

  # ── Unfulfilled promises ──
  if [[ -s "$TMP_DIR/unfulfilled-promises.ndjson" ]]; then
    echo "## Possibly Unfulfilled Promises"
    echo ""
    echo "_Things you said you'd do where no follow-up from you was detected._"
    echo ""

    jq -r "$JQ_FUNCS"'
      "- **You said** in \(channel_link) (\(msg_date)):\n  \"\(.text | clean_text)\"\n  [Open message →](\(slack_url))"
    ' "$TMP_DIR/unfulfilled-promises.ndjson" 2>/dev/null || true
    echo ""
  fi

  # ── Active threads waiting on me ──
  waiting_threads=$(jq -c 'select(.waiting_on_me == true)' "$active_threads_file" 2>/dev/null || true)
  if [[ -n "$waiting_threads" ]]; then
    echo "## Threads Waiting on You"
    echo ""
    echo "_Active threads where the last message is from someone else._"
    echo ""

    echo "$waiting_threads" | jq -r "$JQ_FUNCS"'
      def thread_url:
        if .permalink and .permalink != "" and .permalink != "null" then .permalink
        else slack_base + "/archives/" + .channel_id + "/p" + (.thread_ts | gsub("\\."; ""))
        end;
      def last_msg_url:
        if .last_message.permalink and .last_message.permalink != "" and .last_message.permalink != "null"
        then .last_message.permalink
        else slack_base + "/archives/" + .channel_id + "/p" + (.last_message.ts | gsub("\\."; ""))
        end;
      "- \(channel_link): \(.parent_text | gsub("\n"; " ") | truncate(80)) (\(.total_replies) replies)\n  Last from **\(.last_message.sender_name)**: \(.last_message.text | gsub("\n"; " ") | truncate(80))\n  [Open thread →](\(thread_url)) · [Jump to latest →](\(last_msg_url))"
    ' 2>/dev/null || true
    echo ""
  fi

  # ── Active threads (other) ──
  other_threads=$(jq -c 'select(.waiting_on_me == false)' "$active_threads_file" 2>/dev/null || true)
  if [[ -n "$other_threads" ]]; then
    echo "## Other Active Threads"
    echo ""
    echo "_Threads you're part of — last message is from you or FYI._"
    echo ""

    echo "$other_threads" | jq -r "$JQ_FUNCS"'
      def thread_url:
        if .permalink and .permalink != "" and .permalink != "null" then .permalink
        else slack_base + "/archives/" + .channel_id + "/p" + (.thread_ts | gsub("\\."; ""))
        end;
      "- \(channel_link): \(.parent_text | gsub("\n"; " ") | truncate(80)) (\(.total_replies) replies)\n  [Open thread →](\(thread_url))"
    ' 2>/dev/null || true
    echo ""
  fi

  # ── DMs needing attention ──
  if [[ -s "$dm_attention_file" ]]; then
    echo "## DMs Needing Attention"
    echo ""

    jq -r "$JQ_FUNCS"'
      def dm_url:
        if .permalink and .permalink != "" and .permalink != "null" then .permalink
        else slack_base + "/archives/" + .channel_id + "/p" + (.ts | gsub("\\."; ""))
        end;
      "- **\(.sender_name)** (\(msg_date))\n  \(.text | clean_text)\n  [Open DM →](\(dm_url))"
    ' "$dm_attention_file" 2>/dev/null || true
    echo ""
  fi

  # ── No items ──
  if [[ "$unanswered_count" -eq 0 && "$unfulfilled_count" -eq 0 && "$dm_count" -eq 0 ]]; then
    echo "## All Clear"
    echo ""
    echo "No unanswered messages, unfulfilled promises, or DMs needing attention were detected."
    echo ""
  fi

} > "$REPORT"

# ── Output summary to stdout ──
echo "REPORT_PATH=$REPORT"
echo "TOTAL_MESSAGES=$total_messages"
echo "UNANSWERED=$unanswered_count"
echo "PROMISES=$promise_count"
echo "UNFULFILLED=$unfulfilled_count"
echo "ACTIVE_THREADS=$active_thread_count"
echo "DMS=$dm_count"
