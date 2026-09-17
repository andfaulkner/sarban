---
name: write-standup-info
description: >
  Generate a daily standup write-up from git, GitHub, Slack, Jira, and
  Calendar activity. One script call gathers git, GitHub, Jira, Slack, and
  renders the activity log; the skill adds Calendar, prints the source-status
  table, and composes the spoken standup.
  Suggest when the user mentions standup, daily update, or what they did
  yesterday.
argument-hint: "[day-name|N|YYYY-MM-DD] [--dry-run] [blockers...]"
allowed-tools:
  - Bash(./scripts/standup.sh *)
  - Read
  - ToolSearch
  - mcp__slack__slack_search_public
  - mcp__slack__slack_search_public_and_private
  - mcp__slack__slack_read_user_profile
  - mcp__claude_ai_Google_Calendar__list_events
  - mcp__claude_ai_Google_Calendar__list_calendars
---

# write-standup-info — Daily Standup Generator

## Overview

`scripts/standup.sh --activity-log` does all the data gathering: local repo
scanning, every GitHub query, Jira, Slack (when configured), and it renders the
Comprehensive Activity Log. This skill runs it once, adds Google Calendar, and
composes the write-up.

**A default run is two model turns.** Turn 1 fires every call in one message.
Turn 2 prints and composes. The only thing that adds a turn is the script
printing `=== Slack MCP Queries To Run ===` (see Turn 2).

**Input:** `$ARGUMENTS`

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
/write-standup-info 3 --dry-run         → raw data only, no standup compose
/write-standup-info friday blocked on X → include blocker note
```

A day name always resolves to the most recent occurrence strictly before
today. `STANDUP_NOW=<ISO datetime>` overrides "now" for the whole script —
for tests and for backfilling a missed day.

`--dry-run`: print the status table and the script output, then stop.
Remaining text after the first token is blocker context.

## Turn 1 — Fire everything in one message

Put **all four** of these tool calls in a single message. Do not run them one
at a time, and do not wait for one before firing the next.

### 1. Load MCP tools

```
ToolSearch("select:mcp__claude_ai_Google_Calendar__list_events,mcp__slack__slack_search_public_and_private")
```

Calendar is always used. The Slack tools are loaded here only so they are ready
if the script prints `=== Slack MCP Queries To Run ===` — do not call them in
this turn.

### 2. Run the script — **sandbox disabled**

```bash
./scripts/standup.sh --activity-log [ARGUMENT]
```

Run this with `dangerouslyDisableSandbox: true`. **`gh` cannot reach GitHub from
inside the Bash sandbox**, so the script checks up front and **exits 2** with
`[standup] ERROR: gh cannot reach GitHub...`. If you see that, rerun the same
command with the sandbox disabled. Do **not** fall back to running `gh`
yourself, and do not use `--allow-partial` unless the user asks for a degraded
run. `--activity-log` implies `--data-only`; they cannot be requested
separately.

### 3. Google Calendar

Two `mcp__claude_ai_Google_Calendar__list_events` calls, both in this message:
- the standup window (lookback, for OOO and work context)
- today 00:00 → 23:59 local (for the "Today:" section), `pageSize: 20`

You do not have the script's cutoff yet in this turn. Use the argument to pick
a reasonable window (default: yesterday 00:00 → now). Trim against the real
`Cutoff ISO:` in Turn 2.

### 4. Squad members

```
Read .claude/coworkers-common.md
```

## Turn 2 — Print, then compose

### 2a. Status table

Build it from the script's `=== Source Status ===` lines plus what you know:

```
Data source status:
  GitHub CLI       ✅ andrew-s-faulkner
  Jira             ✅ ok
  Slack            ✅ via script (user-ID search)
  Google Calendar  ✅ connected
  Gmail            ❌ not available — email activity excluded
  Breadcrumbs      ❌ not installed — local session work excluded
```

- GitHub / Jira / Slack rows: copy the script's status verbatim
  (`ok`, `not configured`, `failed (...)`, `ok ... — degraded: ...`).
- Calendar row: ✅ if `list_events` returned, ❌ with the reason if it failed.
- Gmail and Breadcrumbs are always ❌ — those rows are fixed.
- If GitHub is `failed`, the script already exited 2 and there is nothing to
  compose — say so and stop. If Jira or Calendar failed, continue with the ❌.

**HARD RULE:** Never silently produce partial output. Every gap appears here.

### 2b. Slack MCP queries (only if the script printed them)

If the output contains `=== Slack MCP Queries To Run ===`, run **exactly** the
queries listed there with `mcp__slack__slack_search_public_and_private`, all in
one message. This is the one case that costs an extra turn. Do not rewrite,
merge, drop, or invent a query, and do not substitute a channel or a date of
your own. Page past the first 20 results — a busy day truncates otherwise. Fold
the results into the activity log's day sections and the Blockers section.

If that section is absent, the script already did the Slack work and printed
`=== Slack Messages In Window ===` and `=== Slack Blocker Signals ===`. Use
those and make no Slack calls.

### 2c. Print the activity log verbatim

The script's `=== Comprehensive Activity Log ===` block is the final artifact.
**Print it as-is.** Do not regenerate, re-sort, summarize, or drop lines from
it. It is already grouped by day → repo, and already contains the
`Uncommitted / unpushed`, `Other open PRs (pre-window)`,
`PRs awaiting your review`, and `Filtered: ...` sections.

Two additions are allowed, woven into the matching day:
- Calendar context lines (`Calendar: OOO 10:30–12:30`), after the filtering
  rules below.
- Slack lines from 2b, if it ran.

### 2d. Compose the rest

Then write `=== Standup Summary ===`, `Suggested next steps`, and `Blockers`
using the rules below.

## Dry-Run Mode

If `--dry-run` was passed:

1. Print the status table (2a).
2. Print the full script output.
3. **STOP.** Do not compose the summary, next steps, or blockers.

## Reading the script's output

### Bucket A / Bucket B — read `bucket=` from `=== PR Detail ===`

```
#492 payment-sdk-workspaces | OPEN | author=andrew-s-faulkner | created=... |
merged=... by=... | bucket=A | state=OPENED | checks=12/14 |
reviewers=leandro,cindy | squad_reviewers=Leandro
```

- **`bucket=A`** — the user authored it. Eligible to become a primary standup
  line item.
- **`bucket=B`** — the user only reviewed or merged it. Eligible **only** for
  the single `• Reviews` bullet.

**HARD RULE:** A Bucket B PR never becomes a primary line item, however
significant it looks. Do not recompute the bucket — the script derived it from
the real PR author. `state=` is `OPENED`, `DRAFT`, `APPROVED`,
`CHANGES_REQUESTED`, or `MERGED`; use it for phrasing. `squad_reviewers=` holds
the first names of squad members reviewing it.

### Jira cross-validation — read the assignee-only marker

Under `=== Jira Assigned Updated In Window ===`, a ticket with no comment the
user authored inside the window prints
`  (no user activity in window: assignee only)`. Those tickets do **not** become
standup items — being the assignee alone is not enough. A ticket qualifies when
it has an in-window comment line, or when its key appears in a Bucket A commit
or PR title. The query is assignee-scoped, so a ticket the user transitioned
but does not own will not appear — a known limitation, not a bug to work
around.

`=== Commits In Unselected Repos ===` holds work in repos outside
`.claude/selected-repos.txt`. It counts exactly like the main commit sections.

### PR dates

The script already applies creation-date attribution: a PR belongs to the day
it was **created**, not the day it was merged or pushed. A merge in-window of a
PR opened earlier shows up with an `(opened <date>, context only)` note — treat
it as context, never as a headline.

### If a section is missing or wrong

Report it as a script bug. `gh`, `gh search`, `gh pr view`, and Jira MCP queries
belong in `scripts/standup.sh` — do not work around a gap by running them
yourself in the session.

## Calendar Event Filtering

**Skip:** private/confidential events, declined events, team ceremonies
everyone attends (standup, refinement, retro, open hour). Note OOO/PTO
separately.

**Redact:** 1:1s and interviews — include as "1:1" or "interview" without
naming the other person.

**Include:** demos, cross-team syncs, planning sessions, shareouts.

## Output: `=== Standup Summary ===`

A natural, spoken-aloud standup.

### Voice and Tone
- First person, conversational ("I shipped…", "got it working…",
  "took another crack at…")
- Goal-first: lead with the OUTCOME, not the PR number
- 30–50 seconds spoken when read aloud
- Group by theme/ticket, not mechanically by repo
- Mention what matters to the team: things close to done, things needing
  review, things being iterated on

### Structure
```
What I worked on [since DATE]:
- [Goal-first bullet] (supporting PRs/tickets in parens or sub-bullets)
- [Goal-first bullet]
- Reviews (if any Bucket B activity)

Today:
- [What I'll work on, inferred from open PRs, in-progress tickets, calendar]
```

### Formatting Rules
- Lead each bullet with the outcome/goal in plain English
- Supporting PRs/tickets go in parentheses or as sub-bullets
- Collapse multiple PRs serving the same goal into one bullet
- Include full PR links: `https://github.com/cloudbeds/repo/pull/N`
- Include Jira links: `https://cloudbeds.atlassian.net/browse/TICKET-ID`
- When a PR has multiple ticket numbers in its title, include ALL of them
- Use ticket names when available, not raw IDs, for the spoken standup

### Content Rules
- Only Bucket A work becomes primary bullets
- Bucket B gets a single `• Reviews` line if any occurred
- Omit CAB tickets (release artifacts)
- Omit closed tickets unless closed during the window
- DO NOT include: private DMs, private calendar events, admin housekeeping,
  process details (who approved, who you requested review from)
- DO NOT fabricate activity not found in any data source

### Sensitive Content
Filter before composing: HR topics (performance reviews, compensation,
disciplinary), customer PII, security incidents, confidential business
discussions.

Log anything filtered to the terminal, not into the standup:
```
Filtered from standup: PAYM-XXXX omitted — HR-sensitive content
```

## Output: `Suggested next steps`

Prioritized list of 3–6 items:

```
Suggested next steps:
1. [In progress] Finish auth widget — mfd-folio PR #586 needs review feedback addressed
2. [Merge ready] Land approved PR for payment error reporting
3. [Unblock team] Review Leandro's PR #567 in mfd-common (3 days waiting)
4. [Follow up] Reply to Cindy's question in #booking-engine-support
```

Priority order:
1. In-flight work (uncommitted, unpushed, draft PRs — from the log's
   `Uncommitted / unpushed` and `Other open PRs (pre-window)` sections)
2. PRs needing your action (approved to merge, changes requested — from
   `state=`, `checks=`, and `reviewers=` in `=== PR Detail ===`)
3. PRs awaiting your review (unblock teammates)
4. Jira follow-through
5. Slack follow-ups
6. Prep work (demos, upcoming meetings from Calendar)

## Output: `Blockers`

If genuine blocking signals turned up (script `=== Slack Blocker Signals ===`,
the 2b queries, or the user's own blocker text in `$ARGUMENTS`):

```
Blockers:
- Waiting on API access from platform team (asked in #platform-eng 2 days ago)
```

If none, omit this section entirely. Do not fabricate blockers.

## Data Accuracy Rules (Non-Negotiable)

These have caused repeated corrections in past sessions. They are absolute.

### 1. Slack user IDs only
Any Slack search you run uses `from:<@USER_ID>`, never `from:@Display Name`.
Display-name queries silently return zero results.

### 2. PR attribution = creation date
A PR belongs to the window in which it was **created**. A PR created Monday and
merged Tuesday is Monday's work. The script handles this — do not override its
timestamps or re-derive dates from `updatedAt`.

### 3. Tool unavailability must be explicit
Every unavailable source appears in the status table, and the standup notes
what's missing:
```
Note: Calendar data unavailable — meeting context excluded.
```
Never silently produce partial output.

### 4. Do not compute timestamps
The window comes from the script's `Window start:`, `Window end:`, `Covers:`,
`Header hint:`, `Cutoff ISO:`, and `Cutoff epoch:` lines. Use `on:YYYY-MM-DD`
for Slack. Do not calculate UTC offsets or epoch timestamps by hand.

### 5. Bucket B never promotes
A PR the user only reviewed, approved, or merged (`bucket=B`) belongs in the
Reviews bullet or nowhere.

### 6. Compose from the whole picture
The activity log already covers uncommitted work, recently-touched branches,
and active PRs. Read all of it before composing — never compose from the day
headings alone.

### 7. Filter trivial items; stay concise
Filter trivial/minor items out of the summary unless asked otherwise. The
activity log stays exhaustive; the summary stays short.

## Notes

- The window always looks back to a midnight America/New_York boundary.
  Common patterns: normal day (Tue–Fri) = default, Monday = `friday`,
  post-holiday = `thursday`.
- Use the script's `Header hint:` line for the header, verbatim: "What I did
  yesterday" when it says `yesterday`, "What I worked on since Friday" when it
  says `since Friday`. Never derive the header yourself.
- Ticket IDs are fine in the activity log — it is for the user's own reference.
  The spoken summary uses ticket names instead.
