---
name: write-standup-info
description: >
  Generate a daily standup write-up from git, GitHub, Slack, Jira, and
  Calendar activity. Verifies each data source at startup and reports gaps.
  Gathers all sources in parallel, filters by creation date, and produces a
  detailed activity log plus a concise spoken standup.
  Suggest when the user mentions standup, daily update, or what they did
  yesterday.
argument-hint: "[day-name|N] [--dry-run] [blockers...]"
allowed-tools:
  - Bash(./scripts/standup.sh *)
  - Bash(date *)
  - Bash(cat *)
  - Bash(test *)
  - Bash(find *)
  - Bash(gh api *)
  - Bash(gh search *)
  - Bash(gh pr *)
  - Read
  - ToolSearch
  - mcp__slack__slack_search_public
  - mcp__slack__slack_search_public_and_private
  - mcp__slack__slack_read_thread
  - mcp__slack__slack_read_user_profile
  - mcp__slack__slack_search_users
  - mcp__claude_ai_Atlassian__atlassianUserInfo
  - mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql
  - mcp__claude_ai_Atlassian__getJiraIssue
  - mcp__claude_ai_Google_Calendar__list_events
  - mcp__claude_ai_Google_Calendar__list_calendars
---

# write-standup-info — Robust Daily Standup Generator

## Overview

Generate a standup update from git commits, GitHub PRs, Slack messages, Jira
tickets, and Google Calendar events across all selected repos.

**Input:** `$ARGUMENTS`
- First token: a **day name** (`friday`, `mon`), a **number** of days back
  (`3`), or absent (default: since previous 9 AM EST).
- `--dry-run`: print raw gathered data and stop before composing the report.
- Remaining text: blocker context.

Examples:
```
/write-standup-info                     → since yesterday 9 AM EST
/write-standup-info friday              → since Friday 9 AM EST (for Mondays)
/write-standup-info 3                   → three working days back
/write-standup-info 3 --dry-run         → raw data only, no standup compose
/write-standup-info friday blocked on X → include blocker note
```

---

## Step 0 — Verify Data Sources

**Before doing anything else**, check every data source and build a status
table. The user must know what is and isn't available.

### 0a. Fire these checks in a SINGLE parallel message:

1. **GitHub CLI** — `gh api user -q '.login'`
2. **Slack MCP (local)** — `ToolSearch("select:mcp__slack__slack_search_public,mcp__slack__slack_search_public_and_private,mcp__slack__slack_read_thread")`
3. **Jira/Atlassian MCP** — `ToolSearch("select:mcp__claude_ai_Atlassian__atlassianUserInfo,mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql,mcp__claude_ai_Atlassian__getJiraIssue")`
4. **Google Calendar MCP** — `ToolSearch("select:mcp__claude_ai_Google_Calendar__list_events,mcp__claude_ai_Google_Calendar__list_calendars")`
5. **Config file** — `Read .env` for `full_name`, `email`, `github_username`, `slack_user_id`
6. **Slack user ID** — read `slack_user_id` from `.env`. If missing, call
   `mcp__slack__slack_read_user_profile` (no args) and extract the user ID.

### 0b. Print the status table

After all checks return, print this **before any data gathering**:

```
Data source status:
  GitHub CLI       ✅ andrew-s-faulkner
  Slack MCP        ✅ U073M8K9A73 (searched by user ID)
  Jira/Atlassian   ✅ Andrew Faulkner
  Google Calendar  ✅ connected
  Gmail            ❌ not available — email activity excluded
  Breadcrumbs      ❌ not installed — local session work excluded
```

For each source, show ✅ or ❌ with a brief note. **If Slack or GitHub fails,
STOP** — the standup will be too incomplete. If Jira or Calendar fails, continue
but note it.

**HARD RULE:** Never silently produce partial output. Every gap must appear in
this table.

---

## Step 1 — Compute Time Window

Run the standup.sh script in data-only mode — it handles all day-name parsing,
9 AM EST boundary logic, and local repo scanning:

```bash
./scripts/standup.sh --data-only [ARGUMENT_IF_PROVIDED]
```

**Extract the `Cutoff ISO:` line** from its output. This is the authoritative
cutoff timestamp. Use it for ALL subsequent queries. Do NOT compute your own
timestamps.

Also extract `Cutoff epoch:` for any epoch-based comparisons.

---

## Step 2 — Parallel Data Gathering

**Fire ALL of the following in a SINGLE message.** These are independent
queries that must run concurrently:

### 2a. Slack: your messages (by user ID)

**MUST use Slack user ID**, never display name. Display-name queries silently
return zero results.

For each day in the window, search:
```
mcp__slack__slack_search_public
query: "from:<@SLACK_USER_ID> on:YYYY-MM-DD"
sort: "timestamp"
response_format: "concise"
```

If the window spans multiple days, fire one search per day — all in the same
parallel message.

### 2b. Slack: blocker detection

```
mcp__slack__slack_search_public_and_private
query: "from:<@SLACK_USER_ID> (blocked OR blocking OR waiting on OR stuck)"
```

### 2c. GitHub: PRs authored (BY CREATION DATE)

```bash
gh search prs --author=USERNAME --created=YYYY-MM-DD..YYYY-MM-DD \
  --json title,url,state,createdAt,repository,number --limit 50 \
  -- org:cloudbeds
```

**CRITICAL: use `--created`, not `--updated`.** A PR belongs to the day it was
created, not the day it was pushed or merged.

### 2d. GitHub: commits authored

```bash
gh search commits --author=USERNAME --committer-date=YYYY-MM-DD..YYYY-MM-DD \
  --json sha,commit,repository --limit 100 -- org:cloudbeds
```

### 2e. GitHub: PRs reviewed (Bucket B)

```bash
gh search prs --reviewed-by=USERNAME --updated=YYYY-MM-DD..YYYY-MM-DD \
  --json title,url,state,repository,number,author --limit 50 \
  -- org:cloudbeds
```

### 2f. GitHub: open PRs (for "today" section)

```bash
gh search prs --author=USERNAME --state=open \
  --json title,url,state,createdAt,repository,number --limit 20 \
  -- org:cloudbeds
```

### 2g. Jira: assigned tickets with activity

```
mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql
jql: assignee = currentUser() AND updated >= "START_DATE" AND updated <= "END_DATE" ORDER BY updated DESC
fields: ["summary", "status", "issuetype", "priority", "assignee", "created", "updated", "comment"]
maxResults: 50
cloudId: cloudbeds.atlassian.net
```

### 2h. Google Calendar: today's events (if MCP available)

```
mcp__claude_ai_Google_Calendar__list_events
startTime: today 00:00 local
endTime: today 23:59 local
pageSize: 20
```

### 2i. Google Calendar: lookback events (if MCP available)

Query events in the standup window for OOO detection and work context.

### 2j. Breadcrumbs (if installed)

```bash
for date in <each day in window>; do
  [ -f "$HOME/.claude/breadcrumbs/$date.md" ] && cat "$HOME/.claude/breadcrumbs/$date.md"
done
```

### 2k. Squad members

```
Read .claude/coworkers-common.md
```

---

## Step 3 — Date-Window Cross-Check

After gathering, validate EVERY item against the cutoff:

### PRs: creation date only
- A PR's standup date = its `createdAt` timestamp. NOT `updatedAt`, NOT
  `mergedAt`, NOT `closedAt`.
- If a PR was created before the window but merged/updated during it, it does
  NOT count as a primary work item for this standup. It may appear as context
  ("merged previously-opened PR") but not as a headline.
- If a PR was created during the window, it IS a standup item regardless of its
  current state.

### Commits: author date
- Use the `author.date` field, not `committer.date`. These diverge during
  rebases and cherry-picks.

### Slack: message timestamp
- The `on:YYYY-MM-DD` modifier already scopes results. Verify any results that
  look like they might be from adjacent days due to timezone offsets.

### Jira: cross-validate
- A ticket appears in the standup only if:
  1. **Assigned to the user**, AND
  2. **Has in-window activity** (comment authored, worklog logged, status
     transition, or referenced by a Bucket A commit/PR)
- Being the assignee alone is not enough. Being a commenter on someone else's
  ticket is not enough.

### Discard out-of-window items
Log discarded items to the terminal:
```
Filtered: PR #45 in mfd-core excluded — created 2026-06-08 (before window)
Filtered: PAYM-16200 excluded — only automation transition in window
```

---

## Step 4 — Classify GitHub Activity

Split into two buckets. This classification drives the entire standup.

### Bucket A — Own Work
Eligible to become primary standup line items:
- PRs where `author` = the user (created in window)
- Commits where `author` = the user
- PRs linked to Bucket A commits

### Bucket B — Review-Only
Eligible ONLY for a `• Reviews` summary bullet:
- PRs the user reviewed, approved, or commented on but did NOT author
- PRs the user merged but did NOT author any commits in

**HARD RULE:** A Bucket B PR never becomes a primary line item. It goes in the
Reviews bullet or nowhere.

---

## Step 5 — Calendar Event Filtering (if available)

**Skip these from the standup:**
- Private/confidential events
- Declined events
- Team ceremonies everyone attends (standup, refinement, retro, open hour)
- OOO/PTO events (note these separately)

**Redact:** 1:1s and interviews — include as "1:1" or "interview" without
naming the other person.

**Include:** Demos, cross-team syncs, planning sessions, shareouts.

---

## Dry-Run Mode

If `--dry-run` was passed in arguments:

1. Print the status table (Step 0)
2. Print the raw standup.sh output
3. Print raw Slack search results
4. Print raw Jira query results
5. Print raw Calendar events
6. Print the date-window cross-check log (what was kept, what was filtered)
7. Print the Bucket A / Bucket B classification
8. **STOP.** Do not compose either report.

This lets the user inspect exactly what data feeds the standup before it's
composed.

---

## Step 6 — Output: Comprehensive Activity Log

Under `=== Comprehensive Activity Log ===`, produce a dense, exhaustive
inventory grouped by date, then by repo:

For each day in the window:
```
### Thursday Jun 12

**ai-workspace** (3 commits, 1 PR merged)
  - b6e4257 refactor(post-pr-to-channel): use Slack API instead of Chrome automation
  - 9a890b8 docs: clarify conversation norms
  - PR #6 merged: feat: add UI testing framework…
  Slack: discussed PAYM-16807 in #booking-engine-support
  Calendar: OOO 10:30–12:30 (doctor appointment)

**mfd-folio** (1 PR open)
  - PR #586 still open: feat(payments): PAYM-16579 auth widget pre-pilot fixes
```

Include:
- Every commit (hash, subject, time) grouped by repo
- All PRs with status, URLs, reviewers
- Uncommitted/unpushed work from standup.sh
- Slack activity highlights (channel, topic, thread URLs)
- Jira tickets referenced (ID, name, status, URL)
- Calendar events for context
- PRs awaiting the user's review
- Blocker signals
- Breadcrumb entries not already captured by other sources

Use ticket IDs freely — this section is for the user's reference, not for
posting.

---

## Step 7 — Output: Standup Summary

Under `=== Standup Summary ===`, write a natural, spoken-aloud standup.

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
- Only include Bucket A work as primary bullets
- Bucket B (reviews) gets a single `• Reviews` line if any occurred
- Omit CAB tickets (release artifacts)
- Omit closed tickets unless closed during the window
- DO NOT include: private DMs, private calendar events, admin housekeeping,
  process details (who approved, who you requested review from)
- DO NOT fabricate activity not found in any data source

### Sensitive Content
Filter before composing:
- HR topics (performance reviews, compensation, disciplinary)
- Customer PII
- Security incidents
- Confidential business discussions

If anything is filtered, log to terminal (not to the standup):
```
Filtered from standup: PAYM-XXXX omitted — HR-sensitive content
```

---

## Step 8 — Output: Suggested Next Steps

Prioritized list of 3–6 items:

```
Suggested next steps:
1. [In progress] Finish auth widget — mfd-folio PR #586 needs review feedback addressed
2. [Merge ready] Land approved PR for payment error reporting
3. [Unblock team] Review Leandro's PR #567 in mfd-common (3 days waiting)
4. [Follow up] Reply to Cindy's question in #booking-engine-support
```

Priority order:
1. In-flight work (uncommitted, unpushed, draft PRs)
2. PRs needing your action (approved to merge, changes requested)
3. PRs awaiting your review (unblock teammates)
4. Jira follow-through
5. Slack follow-ups
6. Prep work (demos, upcoming meetings from Calendar)

---

## Step 9 — Output: Blockers

If Step 2b found genuine blocking signals:
```
Blockers:
- Waiting on API access from platform team (asked in #platform-eng 2 days ago)
```

If NO blockers found, omit this section entirely. Do not fabricate blockers.

---

## Data Accuracy Rules (Non-Negotiable)

These rules have caused repeated corrections in past sessions. They are
absolute.

### 1. Slack user IDs only
**Always** use `from:<@USER_ID>` syntax, never `from:@Display Name`.
Display-name queries silently return zero results. Get the ID from `.env`
`slack_user_id` or from `mcp__slack__slack_read_user_profile`.

### 2. PR attribution = creation date
A PR belongs to the standup window in which it was **created**. A PR created
Monday and merged Tuesday is Monday's work. The standup.sh script handles this
correctly for local PRs — do not override its timestamps. For GitHub search
results, use `createdAt`, not `updatedAt`.

### 3. Tool unavailability must be explicit
If any MCP tool is unavailable, state it in the status table. The standup
output must note what's missing:
```
Note: Calendar data unavailable — meeting context excluded.
```
Never silently produce partial output.

### 4. Do not compute timestamps
The cutoff comes from standup.sh. For Slack queries use `on:YYYY-MM-DD`. For
GitHub searches use `--created` date ranges. Do NOT calculate UTC offsets or
epoch timestamps manually — let the script or query syntax handle it.

### 5. Bucket B never promotes
A PR where the user is only a reviewer, approver, or merger (not author)
belongs in Bucket B. It NEVER becomes a primary standup line item, regardless
of how significant it looks.

### 6. Scan ALL active work-in-progress before composing
Uncommitted changes, recently-touched branches, and active PRs must all be
scanned before the output is composed — never compose from a partial picture.

### 7. Filter trivial items; stay concise
Filter out trivial/minor items unless explicitly requested. Prefer concise
summaries by default; expand only on request.

---

## Notes

- Time window always looks back to a 9 AM EST boundary (configurable by day
  name or N days back)
- Common patterns: normal day (Tue–Fri) = default, Monday = `friday`,
  post-holiday = `thursday`/`friday`
- The first token is a day name or number; `--dry-run` can appear anywhere;
  remaining text is blocker context
- Adapt the header: "What I did yesterday" for 1-day, "What I worked on since
  Friday" for friday, etc.
- Keep conversational but professional — this is for team standup
