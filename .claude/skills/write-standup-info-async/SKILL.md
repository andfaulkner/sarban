---
name: write-standup-info-async
description: >
  Generate an async standup update formatted for Slack. One script call gathers
  git, GitHub, Jira, and Slack, renders the activity log, and pre-builds a
  composer-safe Slack draft; the skill prints the source-status table, rewrites
  the draft's prose, and hands back a paste block.
  Suggest when the user mentions async standup, a written standup, posting a
  standup to Slack, or a daily update they want to paste into a channel.
argument-hint: "[day-name|N|YYYY-MM-DD] [--dry-run] [blockers...]"
allowed-tools:
  - Bash(./scripts/standup.sh *)
  - Bash(./scripts/standup-post.sh *)
  - Read
  - ToolSearch
  - mcp__slack__slack_search_public
  - mcp__slack__slack_search_public_and_private
  - mcp__slack__slack_read_user_profile
---

# write-standup-info-async — Async Standup for Slack

## Overview

`scripts/standup.sh --activity-log` does all the data gathering: local repo
scanning, every GitHub query, Jira, Slack (when configured), the Comprehensive
Activity Log, and a composer-safe `=== Slack Draft ===`. This skill runs it once
and turns that draft into a paste block. The sibling skill `/write-standup-info`
produces a spoken standup from the same script.

**A default run is two model turns.** Turn 1 fires every call in one message.
Turn 2 prints and composes. The only thing that adds a turn is the script
printing `=== Slack MCP Queries To Run ===` (see Turn 2).

## Input

`$ARGUMENTS` is a first token (day name, number of days back, ISO date, or
absent), optionally `--dry-run`, and any remaining text as blocker context.

The script decides the window. **Never compute a date, a cutoff, or a day
boundary yourself.** Pass the first token through verbatim; strip `--dry-run`
and the blocker text before passing.

All boundaries are midnight America/New_York. The window always ends now.

| First token | Window start |
|---|---|
| absent | 00:00 on the previous working day (Mon–Fri) |
| day name (`friday`, `fri`) | 00:00 of the day **after** that day — it names the last day your previous update already covered |
| positive integer `N` | 00:00 on the day N calendar days before today |
| `YYYY-MM-DD` | 00:00 on that day |

```
Monday, no argument            → Friday 00:00 (weekend rolls back to Friday)
Monday, "thursday"             → Friday 00:00 (same window as the default)
Monday, "friday"               → Saturday 00:00 (weekend only)
Tuesday after a holiday Monday → "wednesday" gives Thursday 00:00
Any day, "2026-09-11"          → Sep 11 00:00 — the unambiguous form
/write-standup-info-async 3 --dry-run         → raw data only
/write-standup-info-async friday blocked on X → include blocker note
```

A day name always resolves to the most recent occurrence strictly before today.
`STANDUP_NOW=<ISO datetime>` overrides "now" for the whole script — for tests
and for backfilling a missed day.

## Turn 1 — Fire everything in one message

Put **all three** of these calls in a single message. Do not run them one at a
time, and do not wait for one before firing the next.

### 1. Load MCP tools

```
ToolSearch("select:mcp__slack__slack_search_public_and_private,mcp__slack__slack_read_user_profile")
```

Loaded only so they are ready if the script asks for them. Do not call them in
this turn.

### 2. Run the script — **sandbox disabled**

```bash
./scripts/standup.sh --activity-log [ARGUMENT]
```

Run this with `dangerouslyDisableSandbox: true`. **`gh` cannot reach GitHub from
inside the Bash sandbox**, so the script checks up front and **exits 2** with
`[standup] ERROR: gh cannot reach GitHub...`. If you see that, rerun with the
sandbox disabled. Do **not** fall back to running `gh` yourself, and do not use
`--allow-partial` unless the user asks for a degraded run. `--activity-log`
implies `--data-only`.

### 3. Squad members — `Read .claude/coworkers-common.md`

## Turn 2 — Print, then compose

Print these in order. The paste block is **last**, so it sits at the bottom of
the terminal where it is easy to copy.

### 2a. Status table — from the script's `=== Source Status ===` lines

```
Data source status:
  GitHub CLI       ✅ andrew-s-faulkner
  Jira             ✅ ok
  Slack            ✅ via script (user-ID search)
  Gmail            ❌ not available — email activity excluded
  Breadcrumbs      ❌ not installed — local session work excluded
```

Copy the GitHub / Jira / Slack rows verbatim (`ok`, `not configured`,
`failed (...)`, `ok ... — degraded: ...`). Gmail and Breadcrumbs are always ❌.
If GitHub is `failed`, the script already exited 2 and there is nothing to
compose — say so and stop. If Jira failed, continue with the ❌.

**HARD RULE:** Never silently produce partial output. Every gap appears here.

### 2b. Slack MCP queries (only if the script printed them)

If the output contains `=== Slack MCP Queries To Run ===`, run **exactly** the
queries listed there with `mcp__slack__slack_search_public_and_private`, all in
one message. This is the one case that costs an extra turn. Do not rewrite,
merge, drop, or invent a query, and do not substitute a channel or a date of
your own. Page past the first 20 results — a busy day truncates otherwise. Fold
the results into the activity log's day sections and into `*Blockers*`.

If that section is absent, the script already did the Slack work and printed
`=== Slack Messages In Window ===` and `=== Slack Blocker Signals ===`. Use
those and make no Slack calls.

### 2c. Print the activity log verbatim

The script's `=== Comprehensive Activity Log ===` block is the reference artifact.
**Print it as-is.** Do not regenerate, re-sort, summarize, or drop lines from it.
Weave in Slack lines from 2b if that ran; change nothing else.

### 2d. `Suggested next steps`

A reference section, outside the paste block. 3–6 items, e.g.
`1. [In progress] Finish auth widget — mfd-folio PR #586 needs feedback addressed`.

Priority order:
1. In-flight work (uncommitted, unpushed, draft PRs — from the log's
   `Uncommitted / unpushed` and `Other open PRs (pre-window)` sections)
2. PRs needing your action (from `state=`, `checks=`, and `reviewers=` in
   `=== PR Detail ===`)
3. PRs awaiting your review (unblock teammates)
4. Jira follow-through
5. Slack follow-ups

### 2e. The paste block — print it last

Start from the script's `=== Slack Draft ===` section. It already carries the
`=== Paste into Slack ===` / `=== End paste ===` delimiters, the right sections,
and one link per bullet. **Rewrite the prose only. Keep every link and
delimiter.**

```
=== Paste into Slack ===
*Since Friday*
• Shipped the locale redirect fix for the BE dev tools extension https://github.com/cloudbeds/bookingengine-extension/pull/6
• Reviews: payment-sdk-workspaces#497, payment-sdk-workspaces#500
*Today*
• Land BENG-4441 once review comes back https://cloudbeds.atlassian.net/browse/BENG-4441
=== End paste ===
```

- Lead each bullet with the **outcome**, not the PR number. Group bullets by
  ticket; collapse several PRs serving one goal into one bullet.
- The section label comes from the script's `Header hint:` line — `*Yesterday*`
  for a one-working-day window, `*Since <Weekday>*` otherwise.
- `*Today*` comes from open Bucket A PRs and in-progress tickets, plus any
  calendar context the user gave you. This skill does not call Calendar.
- `*Blockers*` only when a real blocking signal exists — from
  `=== Slack Blocker Signals ===`, the 2b queries, or the user's own blocker
  text. Omit the section entirely otherwise. Never fabricate a blocker.
- One link per bullet, at the end: the PR URL for PR items, the Jira browse URL
  for ticket-only items, a Slack permalink for discussion items.

**Composer-safe syntax only.** The Slack composer renders these from pasted
plain text: `*bold*` labels, `• ` bullets, two-space indent for sub-bullets,
`_italic_`, and bare URLs (it auto-links them). **Never use** `<url|text>`,
`[text](url)`, `**`, `#` headings, or code fences — they paste as literal
characters and the message looks broken.

## Dry-Run Mode

If `--dry-run` was passed: print the status table (2a), print the full raw
script output, then **STOP**. Do not run Slack queries, compose the paste
block, or post.

## Review gate and posting

After printing the paste block, ask the user plainly: post it, or edit it first?
Then wait.

**Paste is the normal path.** Copying the block into Slack posts as the user, in
whatever channel they choose. Posting is optional: `slack_webhook_url` is an
incoming webhook, so `./scripts/standup-post.sh` posts **as a bot**, under the
app's name and icon, in the one channel the webhook is bound to.

Only on an explicit yes, run the post script on the confirmed text:

```bash
./scripts/standup-post.sh --dry-run draft.txt   # prints the payload, posts nothing
./scripts/standup-post.sh draft.txt             # posts
```

**Never post without explicit confirmation**, and never post text the user has
not seen. If they asked for edits, show the revised block and ask again.

## Reading the script's output

### Bucket A / Bucket B — read `bucket=` from `=== PR Detail ===`

```
#492 payment-sdk-workspaces | OPEN | author=andrew-s-faulkner | created=... |
merged=... by=... | bucket=A | state=OPENED | checks=12/14 |
reviewers=leandro,cindy | squad_reviewers=Leandro
```

- **`bucket=A`** — the user authored it. Eligible as a primary bullet.
- **`bucket=B`** — the user only reviewed or merged it. Eligible **only** for
  the single `• Reviews` bullet.

**HARD RULE:** A Bucket B PR never becomes a primary bullet, however significant
it looks. Do not recompute the bucket — the script derived it from the real PR
author. `state=` is `OPENED`, `DRAFT`, `APPROVED`, `CHANGES_REQUESTED`, or
`MERGED`; use it for phrasing. `squad_reviewers=` holds the first names of squad
members reviewing it.

### Jira cross-validation — read the assignee-only marker

Under `=== Jira Assigned Updated In Window ===`, a ticket with no comment the
user authored inside the window prints
`  (no user activity in window: assignee only)`. Those tickets do **not** become
standup items — being the assignee alone is not enough. A ticket qualifies when
it has an in-window comment line, or when its key appears in a Bucket A commit
or PR title. The query is assignee-scoped, so a ticket the user transitioned but
does not own will not appear — a known limitation, not a bug to work around.

`=== Commits In Unselected Repos ===` holds work in repos outside
`.claude/selected-repos.txt`. It counts exactly like the main commit sections.

### PR dates

The script already applies creation-date attribution: a PR belongs to the day it
was **created**, not the day it was merged or pushed. A merge in-window of a PR
opened earlier shows up with an `(opened <date>, context only)` note — treat it
as context, never as a headline.

### A missing or wrong section is a script bug

Report it. `gh`, `gh search`, `gh pr view`, Jira calls, and `curl` to a webhook
belong in `scripts/`, not in the session. Do not work around a gap by running
them yourself.

## Data Accuracy Rules (Non-Negotiable)

These have caused repeated corrections in past sessions. They are absolute.

### 1. Slack user IDs only
Any Slack search you run uses `from:<@USER_ID>`, never `from:@Display Name`.
Display-name queries silently return zero results.

### 2. PR attribution = creation date
A PR belongs to the window in which it was **created**; one created Monday and
merged Tuesday is Monday's work. The script handles this — do not override its
timestamps or re-derive dates from `updatedAt`.

### 3. Tool unavailability must be explicit
Every unavailable source appears in the status table, and the update notes
what's missing (`Note: Slack data unavailable — discussion context excluded.`).
Never silently produce partial output.

### 4. Do not compute timestamps
The window comes from the script's `Window start:`, `Window end:`, `Covers:`,
`Header hint:`, `Cutoff ISO:`, and `Cutoff epoch:` lines. Use `on:YYYY-MM-DD`
for Slack. Do not calculate UTC offsets or epoch timestamps by hand.

### 5. Bucket B never promotes
A PR the user only reviewed, approved, or merged (`bucket=B`) belongs in the
`• Reviews` bullet or nowhere.

### 6. Compose from the whole picture
The activity log already covers uncommitted work, recently-touched branches, and
active PRs. Read all of it — never compose from the day headings alone.

### 7. Filter trivial items; stay concise
Filter trivial/minor items out of the paste block unless asked otherwise. The
activity log stays exhaustive; the paste block stays short.

## Sensitive content

Filter before composing: HR topics, customer PII, security incidents,
confidential business discussions, private DMs, private calendar events. Omit
CAB tickets. Log anything filtered to the terminal, never into the paste
block — `Filtered from standup: PAYM-XXXX — HR-sensitive`.
