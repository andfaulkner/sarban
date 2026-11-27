---
name: post-pr-to-channel
description: >
  Post a PR review request to a Slack channel. Collects PR URL, reviewers,
  additional info, and early feedback, then posts directly to Slack via API.
when_to_use: >
  post PR to Slack, share PR with team, send PR to the team channel,
  tag reviewers, post PR for review, share PR link, PR review request
argument-hint: "<PR_URL> [--channel <channel-name>]"
allowed-tools: Bash Read
---

# Post PR to Channel

Post a PR review request to a Slack channel in a fixed, easy-to-scan format.

## Configuration

Nothing here is hardcoded. Read these from the workspace:

| Value | Where it comes from |
|-------|---------------------|
| Review channels (name and Slack ID) | `SLACK_PR_CHANNELS` in `.env` (`name\|ID,name\|ID`, first is the default). If none is configured, ask the user for the channel name and ID. |
| Requester's Slack user ID | `slack_user_id` in `.env` |
| Slack workspace (team) ID and URL | `SLACK_WORKSPACE_URL` in `.env` for the URL. For the team ID, ask once, or read it from the open Slack tab (`localConfig_v2` in the browser's local storage lists the team IDs) |
| Reviewer names and Slack IDs | `.claude/coworkers-common.md` (generate it with `./sb setup` if missing) |

## Step 1: Collect inputs

1. **PR URL** — Use `$ARGUMENTS` if it contains a URL, otherwise ask.
2. **Reviewers** — Read `.claude/coworkers-common.md`. Present the names
   (skip the requester). Ask who should review.
   Extract each reviewer's `Slack ID` field from the file.
3. **Additional info** — Ask. Can be empty.
4. **Early feedback** — Ask (yes/no, default no).
5. **Channel** — Use `--channel` from `$ARGUMENTS` if given, otherwise the
   first configured channel. If several are configured and none was named,
   ask.

## Step 2: Post via Slack API

### 2a. Ensure a Slack tab is open in Chrome

Use PinchTab to check for an existing Slack tab or open one:

```bash
# Check existing tabs for Slack
pinchtab tab | grep -i slack

# If no Slack tab, open one and wait for it to load
pinchtab nav "https://app.slack.com/client/<TEAM_ID>"
pinchtab wait --text "Slack" --timeout 15000
```

### 2b. Build the message

Exact format — no trailing newline, no space between `*Reviewers*` and the
first mention:

```
:point_right: *PR link* <PR_URL>
:mag_right: *Reviewers*<@SLACK_ID1>, <@SLACK_ID2>
:technologist: *Requested by* <@REQUESTER_SLACK_ID>
:noted: *Additional info* INFO_TEXT
```

If early feedback, append a fifth line:
```
:eyes: *Early feedback request*
```

### 2c. Post with PinchTab eval

Run this JavaScript in the Slack tab via PinchTab. Substitute `TEAM_ID`,
`CHANNEL_ID` and `MSG` with the actual values. Escape any backticks or `${`
sequences in the message text.

```bash
pinchtab eval '(async () => {
  const lc = JSON.parse(localStorage.getItem("localConfig_v2") || "{}");
  const token = lc.teams?.["TEAM_ID"]?.token;
  if (!token) return JSON.stringify({ ok: false, error: "no_token" });
  const fd = new FormData();
  fd.append("token", token);
  fd.append("channel", "CHANNEL_ID");
  fd.append("text", "MSG");
  fd.append("unfurl_links", "false");
  fd.append("unfurl_media", "false");
  const r = await fetch("/api/chat.postMessage", {
    method: "POST", body: fd, credentials: "include"
  });
  const d = await r.json();
  return JSON.stringify({ ok: d.ok, ts: d.ts, channel: d.channel, error: d.error });
})()'
```

**Critical**: The `fetch` call MUST use the relative path `/api/chat.postMessage`
(not an absolute URL). This is same-origin on `app.slack.com` and the browser
sends the required auth cookies automatically.

## Step 3: Confirm

- `ok: true` — Report success: "Posted to #channel_name".
- `no_token` — "Open Slack in Chrome and log in, then retry."
- `not_authed` / `invalid_auth` — "Slack session expired. Refresh the Slack
  tab, then retry."
- `channel_not_found` — "Check the channel ID and that you're a member."
- Any other error — Report the error and suggest manual posting via
  `./sb post-pr`.

## Standalone terminal mode

For posting without Claude Code:
```bash
./sb post-pr <PR_URL>
```
Interactive TUI for reviewer selection. Copies formatted message to clipboard
and opens the Slack channel in the browser.
