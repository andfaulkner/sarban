---
name: post-pr-to-channel
description: >
  Post a PR review request to a Slack channel. Collects PR URL, reviewers,
  additional info, and early feedback, then posts directly to Slack via API.
when_to_use: >
  post PR to Slack, share PR with team, send PR to payments_devs,
  tag reviewers, post PR for review, share PR link, PR review request
argument-hint: "<PR_URL> [--channel payments_devs|squad_payment_processing]"
allowed-tools: Bash Read mcp__claude-in-chrome__tabs_context_mcp mcp__claude-in-chrome__tabs_create_mcp mcp__claude-in-chrome__navigate mcp__claude-in-chrome__javascript_tool
---

# Post PR to Channel

Post a PR review request to a Slack channel. Produces the same message format
as the "PAYM - PR review request" workflow.

## Channels

| Channel | Slack ID |
|---------|----------|
| payments_devs (default) | G01ED169CQY |
| squad_payment_processing | C010V8G4XQT |

## Step 1: Collect inputs

1. **PR URL** — Use `$ARGUMENTS` if it contains a URL, otherwise ask.
2. **Reviewers** — Read `.claude/coworkers-common.md`. Present the names
   (skip the requester "Andrew Faulkner"). Ask who should review.
   Extract each reviewer's `Slack ID` field from the file.
3. **Additional info** — Ask. Can be empty.
4. **Early feedback** — Ask (yes/no, default no).
5. **Channel** — Default `payments_devs`. Only ask if `$ARGUMENTS` includes
   `--channel`.

## Step 2: Post via Slack API

### 2a. Ensure Chrome has a Slack tab

1. Call `tabs_context_mcp`.
2. If any tab URL contains `app.slack.com`, use that tab.
3. Otherwise `tabs_create_mcp` then `navigate` to
   `https://app.slack.com/client/T028G86JN`. Wait until the title contains
   "Slack".

### 2b. Build the message

Exact format — no trailing newline, no space between `*Reviewers*` and the
first mention:

```
:point_right: *PR link* <PR_URL>
:mag_right: *Reviewers*<@SLACK_ID1>, <@SLACK_ID2>
:technologist: *Requested by* <@U073M8K9A73>
:noted: *Additional info* INFO_TEXT
```

If early feedback, append a fifth line:
```
:eyes: *Early feedback request*
```

### 2c. Post with javascript_tool

Run this JavaScript in the Slack tab. Substitute `CHANNEL_ID` and
`MSG` with the actual values. Escape any backticks or `${` sequences
in the message text.

```javascript
(async () => {
  const lc = JSON.parse(localStorage.getItem('localConfig_v2') || '{}');
  const token = lc.teams?.['T028G86JN']?.token;
  if (!token) return JSON.stringify({ ok: false, error: 'no_token' });
  const fd = new FormData();
  fd.append('token', token);
  fd.append('channel', 'CHANNEL_ID');
  fd.append('text', `MSG`);
  fd.append('unfurl_links', 'false');
  fd.append('unfurl_media', 'false');
  const r = await fetch('/api/chat.postMessage', {
    method: 'POST', body: fd, credentials: 'include'
  });
  const d = await r.json();
  return JSON.stringify({ ok: d.ok, ts: d.ts, channel: d.channel, error: d.error });
})()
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
  `./cb post-pr`.

## Standalone terminal mode

For posting without Claude Code:
```bash
./cb post-pr <PR_URL>
```
Interactive TUI for reviewer selection. Copies formatted message to clipboard
and opens the Slack channel in the browser.
