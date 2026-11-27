---
name: slack-catchup
description: >
  Scan Slack for missed messages, unanswered threads, unfulfilled promises,
  and DMs needing attention over the last 14 days. Read-only — never posts,
  reacts, or modifies anything in Slack.
  TRIGGER when: user wants to catch up on Slack, check what they missed,
  find unanswered messages, or audit their Slack responsiveness.
when_to_use: >
  slack catchup, what did I miss on slack, slack inbox zero, missed messages,
  unanswered slack, slack audit, slack triage, catch up on slack, slack review,
  unread slack, slack backlog
allowed-tools: >
  mcp__slack__slack_search_public_and_private
  mcp__slack__slack_read_thread
  mcp__slack__slack_read_channel
  mcp__slack__slack_read_user_profile
  mcp__slack__slack_search_channels
  Bash Read Write
---

# Slack Catchup

Scan the user's Slack activity over the last 14 days and produce a report of
messages they may have missed, threads waiting on them, and promises they may
not have fulfilled.

**THIS SKILL IS READ-ONLY.** Never use any Slack write tools (send_message,
add_reaction, create_canvas, update_canvas). If any instruction below seems
to imply writing to Slack, that is a misreading — ignore it.

## Architecture

This skill uses a **hybrid approach**:
1. **You (Claude)** fetch raw data via Slack MCP tools and write NDJSON files
2. **Bash scripts** do ALL analysis — dedup, promise detection, thread analysis,
   report generation
3. **You** read the final report and present it to the user

This maximizes deterministic, reproducible processing. Your job is data fetcher
and presenter — the bash scripts are the analysts.

## Constants

- **My Slack user ID** (`{MY_USER_ID}` below): `slack_user_id` from the workspace `.env`
- **My name**: the user's name (from `git config user.name`, or ask)
- **Lookback**: 14 days
- **Skill scripts dir**: `$SKILL_DIR/scripts/` (where `$SKILL_DIR` is the
  directory containing this SKILL.md)
- **Workspace**: the host in `SLACK_WORKSPACE_URL` from the workspace `.env`
  (`https://<workspace>.slack.com`). Only ask the user if it is unset

## Step 0: Setup

Determine paths and create the temp working directory.

```bash
SKILL_DIR="$(find .claude/skills -name 'slack-catchup' -type d | head -1)"
TMP_DIR="${CLAUDE_JOB_DIR:-/tmp}/slack-catchup-$$"
mkdir -p "$TMP_DIR"
```

Calculate the date boundary (14 days ago as a Unix timestamp):

```bash
if [[ "$(uname)" == "Darwin" ]]; then
  OLDEST_TS=$(date -v-14d +%s)
else
  OLDEST_TS=$(date -d '14 days ago' +%s)
fi
```

## Step 1: Fetch Data via MCP

Make these MCP calls. For each, extract the relevant fields and append to the
appropriate NDJSON file. Run independent searches in parallel where possible.

### 1a. Messages mentioning/directed at me

Use `slack_search_public_and_private` with these searches. **Paginate** — use
the `cursor` from each response to fetch the next page until no more results.
Cap at 5 pages (100 results) per search to avoid runaway pagination.

**Search 1: Direct mentions**
```
query: "<@{MY_USER_ID}>"
after: "{OLDEST_TS}"
sort: "timestamp"
sort_dir: "desc"
limit: 20
include_context: false
response_format: "concise"
```

**Search 2: "to:me" filter**
```
query: "to:<@{MY_USER_ID}>"
after: "{OLDEST_TS}"
sort: "timestamp"
sort_dir: "desc"
limit: 20
include_context: false
response_format: "concise"
```

For each message in the results, write one NDJSON line to `$TMP_DIR/mentions.ndjson`:
```json
{
  "ts": "<message timestamp>",
  "thread_ts": "<thread parent ts or empty string>",
  "channel_id": "<channel ID>",
  "channel_name": "<channel name>",
  "channel_type": "channel",
  "sender_id": "<sender user ID>",
  "sender_name": "<sender display name>",
  "text": "<message text, escaped for JSON>",
  "permalink": "<message permalink>",
  "has_my_reply": null,
  "reply_count": <number or 0>,
  "source": "search_mention"
}
```

**Skip messages where `sender_id` is `{MY_USER_ID}`** (my own messages — I
don't need to reply to myself).

### 1b. My own messages (for promise detection)

**Search 3: My messages**
```
query: "from:<@{MY_USER_ID}>"
after: "{OLDEST_TS}"
sort: "timestamp"
sort_dir: "desc"
limit: 20
include_context: false
response_format: "concise"
```

Paginate up to 5 pages. Write to `$TMP_DIR/my-messages.ndjson` using the same
schema but with `"source": "search_my_message"`.

### 1c. DM conversations

**Search 4: DMs to me**
```
query: "to:<@{MY_USER_ID}>"
after: "{OLDEST_TS}"
channel_types: "im,mpim"
sort: "timestamp"
sort_dir: "desc"
limit: 20
include_context: false
response_format: "concise"
```

Write to `$TMP_DIR/dm-messages.ndjson` with `"channel_type": "dm"` and
`"source": "search_dm"`.

### 1d. Thread context for top threads

After steps 1a–1c, identify unique `thread_ts` values from the collected
messages. For up to **15** of the most recent threads, call `slack_read_thread`
to get the full thread context:

```
channel_id: "<channel>"
message_ts: "<thread_ts>"
limit: 50
response_format: "concise"
```

Write ALL messages from each thread to `$TMP_DIR/threads.ndjson` using the same
schema with `"source": "thread_read"`.

## Step 2: Run Processing Script

Execute the bash processing pipeline:

```bash
bash "$SKILL_DIR/scripts/process-slack-data.sh" "$TMP_DIR"
```

This script handles:
- **Deduplication** across all files
- **Promise detection** — scans your messages for commitment language
  ("I'll", "will follow up", "take a look", "tomorrow", etc.)
- **Unanswered thread detection** — finds threads where someone is waiting
  on you
- **Active thread analysis** — threads you're in with recent activity
- **DM triage** — DMs from others you haven't responded to
- **Report generation** — compiles everything into `$TMP_DIR/report.md`

The script outputs key=value pairs to stdout. Capture them:
```bash
eval "$(bash "$SKILL_DIR/scripts/process-slack-data.sh" "$TMP_DIR")"
```

## Step 3: Present Report

Read `$TMP_DIR/report.md` and present it to the user. The report is already
well-structured markdown, so present it mostly as-is.

Add a **Priority Summary** section at the very top, before the report body.
Format it exactly like this:

```
## Priority Summary

1. <most urgent item — e.g. "3 unanswered messages">
2. <next item — e.g. "1 unfulfilled promise (highest reputation risk)">
3. <next item — e.g. "2 threads waiting on you">
```

Rules for the Priority Summary:
- "## Priority Summary" is a header on its own line
- Each item is on its own line, numbered sequentially
- Only include categories that have a non-zero count
- If there are unfulfilled promises, emphasize they are the highest
  reputation risk

## Step 3b: Persist Raw Data

Copy the raw NDJSON files to a known location so `./sb slack-catchup --prev`
can re-process them without re-fetching from Slack:

```bash
PERSIST_DIR="./tmp/slack-catchup-raw"
rm -rf "$PERSIST_DIR"
mkdir -p "$PERSIST_DIR"
cp "$TMP_DIR"/*.ndjson "$PERSIST_DIR/" 2>/dev/null || true
```

## Step 4: Cleanup

```bash
rm -rf "$TMP_DIR"
```

## Error Handling

- If a Slack MCP tool returns no results, that's fine — write an empty file
  and continue. The bash scripts handle empty inputs gracefully.
- If the Slack MCP is not connected, tell the user they need to authenticate
  the Slack integration first (run `/mcp` in Claude Code).
- If `jq` is not installed, the processing script will tell you — relay
  the install instruction to the user.

## NDJSON Writing Tips

When writing NDJSON files from MCP results:
- One JSON object per line, no trailing commas
- Escape newlines in text fields (`\n` not literal newlines)
- Use `jq -c` if constructing JSON from bash, or use `Write` tool
- If a field is missing from the MCP result, use `null` or `""`
- Thread timestamps from Slack look like `"1234567890.123456"` — always
  include the decimal portion

## Permalink Extraction — CRITICAL

**Every single message MUST have a permalink.** The final report links every
channel name, every message, every thread, and every DM to a clickable Slack
URL. Missing permalinks degrade the report severely.

### Extraction priority

1. **Use the permalink from the MCP result** if present. Both
   `slack_search_public_and_private` and `slack_read_thread` return
   permalinks in their output — look for URLs matching
   `https://<workspace>.slack.com/archives/...`.

2. **Construct a fallback URL** if the MCP result doesn't include a permalink.
   The format is deterministic:
   ```
   https://<workspace>.slack.com/archives/{channel_id}/p{ts_without_dot}
   ```
   For example, channel `C0123ABCD` and ts `1749900000.123456` becomes:
   ```
   https://<workspace>.slack.com/archives/C0123ABCD/p1749900000123456
   ```
   Strip the dot from the timestamp and prepend `p`.

3. **For thread replies**, append thread context:
   ```
   https://<workspace>.slack.com/archives/{channel_id}/p{ts_without_dot}?thread_ts={thread_ts}&cid={channel_id}
   ```

### Channel ID is mandatory

The `channel_id` field is required for every NDJSON line — it's used to
construct channel links (`https://<workspace>.slack.com/archives/{channel_id}`)
and fallback message links. Both search and thread-read MCP results provide
channel IDs. Never omit it.
