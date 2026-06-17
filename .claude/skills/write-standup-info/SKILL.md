---
name: write-standup-info
description: Generate a daily morning standup write-up based on recent work across all selected repos
argument-hint: "[day-name|N] [blockers...] — e.g. friday, thursday, 3"
tools: Bash, Read, Grep, Glob, ToolSearch
---

## Command Overview

This command generates a concise standup update based on git commits, GitHub activity, Slack activity, and Jira context across all locally selected repositories since a configurable 9AM EST boundary.

### Optional Argument: Start Day

The user can optionally specify a **day name** — the cutoff becomes **9AM EST on that day**:

- `/write-standup-info` — default: since the previous 9AM EST
- `/write-standup-info friday` — since **Friday 9AM EST** (use on **Mondays** to cover Fri–Sun)
- `/write-standup-info thursday` — since **Thursday 9AM EST** (use on **Tuesdays after a holiday Monday**)

The user can also pass a **number** of days back instead:

- `/write-standup-info 3` — look back 3 days to 9AM EST

Any text after the day name or number is treated as blocker/context input (e.g., `/write-standup-info friday blocked on API access`).

**Parsing rules for the first token:**
1. If it matches a day name (monday–sunday, case-insensitive, abbreviations accepted): use 9AM EST on the most recent past occurrence of that day.
2. If it's a positive integer: use it as days-back from today.
3. If it's anything else or absent: default to previous 9AM EST (1 day back).

### How Arguments Are Passed

When invoked with arguments (e.g., `/write-standup-info friday`), the arguments appear at the very end of this prompt as `ARGUMENTS: <value>`. Look for the `ARGUMENTS:` line at the bottom. If absent, use default behavior (1 day back).

## Setup: Load User Config

Read `.env` at the repository root for:
- `full_name` — filter git commits by author
- `email` — filter git commits by author
- `github_username` — query GitHub activity

If `.env` doesn't exist, tell the user to create it from `.env.example` and stop.

## Data Accuracy Rules

These rules are non-negotiable. Violations have caused repeated corrections in past sessions.

### Slack search syntax
- **Always use Slack user IDs** (e.g., `from:<@U12345>`) for Slack queries, never display names (e.g., NOT `from:@Andrew Faulkner`). Display-name queries silently return zero results.
- To find the user ID: read `.env` for `slack_user_id`. If empty or missing, look it up via `mcp__slack__slack_search_users` using the `full_name` from `.env`, then use the returned user ID for all queries.

### PR attribution timing
- **Attribute PRs by creation date**, not push/update date. A PR created on Monday and pushed on Tuesday belongs to Monday's standup window.
- The standup.sh script already handles this correctly — do not override its timestamps.

### Tool availability
- **If any MCP tool is unavailable** (Slack, Jira, Calendar), **state this explicitly** in the output: "Note: Slack data unavailable — standup reflects git/GitHub activity only."
- **Never silently produce partial output.** The user must know what's missing so they can supplement manually.

## Step 1: Parallel Data Gathering

**DO NOT compute the time window yourself.** The script calculates it correctly from the argument you pass. You will extract the cutoff from its output for use in Slack queries.

**CRITICAL: Fire ALL of the following tool calls in a SINGLE message.** These are independent and must run concurrently for performance.

### 1a — Git + GitHub Data (via script)
```bash
./scripts/standup.sh --data-only [day-name-or-number-if-provided]
```
Pass the user's day-name or number argument directly (e.g., `./scripts/standup.sh --data-only friday`). If no argument, just `./scripts/standup.sh --data-only`.

The script outputs a `Cutoff ISO:` line (e.g., `Cutoff ISO: 2026-05-26T13:00:00Z`) and a `Time window: since ...` line — **extract the `Cutoff ISO` value and use it for ALL subsequent time-bounding** (Slack queries, etc.). Do NOT calculate timestamps yourself.

### 1b — Squad Members
```
Read .claude/squad-members.md
```

### 1c — Load Slack MCP Tools
```
ToolSearch: select:mcp__slack__slack_search_public_and_private,mcp__slack__slack_read_thread
```

### 1d — Load Jira MCP Tool
```
ToolSearch: select:mcp__claude_ai_Atlassian__getJiraIssue
```

## Step 2: Slack + Jira Enrichment

After Step 1 completes, **extract the `Cutoff ISO:` value from the script output** — this is your authoritative cutoff timestamp for all time-bounding below. Do NOT recompute or estimate the cutoff yourself.

Fire these MCP calls **in parallel** in a single message:

### 2a — Slack: Your Activity

Search for messages you sent or that mention you within the standup time window.
**Use Slack user ID syntax** (from `.env` `slack_user_id`), NOT display names:
```
mcp__slack__slack_search_public_and_private
query: "from:<@SLACK_USER_ID>"
```
Time-bound the search to the standup window. Look for: discussions participated in, questions answered, decisions made, reviews discussed, work coordination, status updates posted.

### 2b — Slack: #payment_devs PR Context

Search for PR-related discussion in the team channel:
```
mcp__slack__slack_search_public_and_private
query: "in:#payment_devs (PR OR pull request OR review OR merged)"
```
Use this to determine who your PRs are relevant to, find discussion context, and identify if anyone is waiting on your review.

### 2c — Slack: Blocker Detection (DEEP SCAN — last 2 days)

**This step is critical. Run MULTIPLE search queries to find blocking signals.**

Query 1 — Direct blocker language from you (use Slack user ID):
```
query: "from:<@SLACK_USER_ID> (blocked OR blocking OR waiting on OR stuck OR can't proceed OR need from OR dependent on)"
```

Query 2 — Others identifying blockers involving you (use Slack user ID):
```
query: "<@SLACK_USER_ID> (blocked OR blocking OR waiting OR need OR can you OR are you)"
```

Query 3 — Stale request threads (questions you asked with no response):
```
query: "from:<@SLACK_USER_ID> in:#payment_devs"
```
For results from the last 2 days, read the thread via `mcp__slack__slack_read_thread` and check if the last message is yours (unanswered question = potential blocker).

Query 4 — Environment/infrastructure blockers:
```
query: "in:#payment_devs (down OR broken OR failing OR outage OR degraded)"
```
Filter to last 2 days. These affect everyone on the squad.

Combine all signals. A blocker is real if: you explicitly said "blocked", a question went unanswered for 24h+, or an environment issue is preventing work.

### 2d — Jira: Ticket Name Lookup

For each Jira ticket ID found in the standup.sh output (listed under `=== Referenced Jira Tickets ===`), look up the ticket name:
```
mcp__claude_ai_Atlassian__getJiraIssue
issueKey: <TICKET-ID>
fields: ["summary"]
```
Build a map of ticket ID to ticket name (e.g., `PAYM-15355` -> `"Add error reporting for payment processing errors"`).

**If there are many tickets (>5), fire all lookups in parallel.**

## Step 3: PR Classification and Enrichment

The standup.sh script outputs enriched PR data with these status classifications:
- `OPENED` — PR exists, not yet reviewed or merged
- `DRAFT` — draft PR, not ready for review
- `APPROVED` — PR has been approved, ready to merge
- `CHANGES_REQUESTED` — reviewer requested changes
- `MERGED` — PR has been merged

**Apply these rules when writing the standup:**

| Status | Standup Language |
|--------|-----------------|
| OPENED | `PR opened for '[ticket name]' ticket` |
| DRAFT | `Draft PR up for '[ticket name]' ticket` |
| APPROVED | `PR approved for '[ticket name]' ticket — ready to merge` |
| CHANGES_REQUESTED | `PR for '[ticket name]' ticket — addressing review feedback` |
| MERGED | `PR merged for '[ticket name]' ticket` |

**Reviewer identification:**
1. The script outputs `REVIEWERS: user1, user2` for each PR
2. Cross-reference these GitHub usernames against squad members in `.claude/squad-members.md`
3. If a requested reviewer is a squad member, put their **first name** at the START of that bullet point
4. This tells the team who needs to take action

Example: `Leandro — PR opened for 'Bulk VCC Card Ingestion Page' ticket, needs your review`

**#payment_devs cross-reference:**
Check Slack results from Step 2b. If a PR was discussed in #payment_devs, note who engaged with it — that person may be relevant to the standup item.

## Step 4: Output — Comprehensive Activity Log

Output a dense, exhaustive inventory under `=== Comprehensive Activity Log ===`. Include:

- Every commit (hash, subject, branch, time) grouped by repo
- All uncommitted/staged/unpushed work (lockfile-only repos filtered out)
- Every PR with enriched status (OPENED/MERGED/APPROVED/etc., reviewers, Jira ticket name)
- Slack activity highlights (threads participated in, questions answered, decisions made)
- Jira tickets referenced (ID and name from Step 2d)
- PRs awaiting YOUR review (from script output)
- Blocker signals from Slack (from Step 2c)
- Cross-repo work patterns

This section uses ticket IDs since it's for the user's own reference, not the public standup.

## Step 5: Output — Standup Summary

Write a conversational standup update. Natural, concise, 30-50 seconds spoken.

**Structure:**
- 3-5 top-level bullets for major work themes
- Sub-bullets for details when needed
- "Today:" section at end
- No "Blockers:" unless real blockers found (see Step 7)

**PR language — MUST follow the classification rules from Step 3.** Always use the Jira ticket name (from Step 2d), never the ticket ID.

**Include Slack-sourced activity.** Discussions, decisions, and coordination in Slack channels are real work — include them alongside git activity. If you spent time discussing architecture in a thread, that's standup-worthy.

**Tone:**
- First person, conversational ("I'll", "got it working", "took another crack at")
- Group by ticket/theme, not mechanically by repo
- Mention what matters to the team: upcoming demos, things close to done, things being iterated on

**Formatting:**
- MUST NOT reference tickets by ID — use names/descriptions
- MUST NOT include AI attribution of any kind
- Keep brief — max 1 minute spoken
- Don't include minor config/tooling changes unless significant

## Step 6: Output — Suggested Next Steps

Generate a prioritized list of 3-6 actionable items. Priority order:

1. **In-flight work** — uncommitted changes, unpushed branches, open draft PRs
2. **PRs needing your action** — approved PRs to merge, PRs with changes requested
3. **PRs awaiting your review** — unblock teammates (include PR # and repo)
4. **Jira follow-through** — in-progress tickets, upcoming tickets
5. **Slack follow-ups** — unanswered questions, threads needing response
6. **Prep work** — upcoming demos, presentations, design reviews

Format:
```
Suggested next steps:
1. [In progress] Finish and open PR for 'VCC bulk ingestion' work in mfd-payments
2. [Merge ready] Merge approved PR for 'payment error reporting'
3. [Unblock team] Review Leandro's PR #567 in mfd-common (3 days waiting)
4. [Follow up] Reply to Cindy's question in #payment_devs about PBL testing
```

Don't pad to 6 if only 3 things matter.

## Step 7: Output — Blockers

If Step 2c found genuine blocking signals, list them clearly:

```
Blockers:
- Waiting on API access from platform team (asked in #platform-eng 2 days ago, no response)
- Staging VCC environment is down (reported in #payment_devs yesterday)
```

If NO blockers found, omit this section entirely. Do not fabricate blockers.

## Example Output

```
=== Comprehensive Activity Log ===
[Dense listing of commits, PRs, Slack activity, Jira tickets...]

=== Standup Summary ===

- PR merged for 'payment error reporting' ticket — landed yesterday afternoon
- Leandro — PR opened for 'Bulk VCC Card Ingestion Page' ticket, needs your review
  - Multi-repo changes across mfd-common and mfd-payments
- Continued on the PBL v3 migration — most endpoints converted, couple edge cases left
- Had a thread with Cindy about PBL test scenarios, clarified the multi-currency flow

Today:
- Address any feedback on the VCC PR
- Finish PBL migration edge cases
- Start on default error handling in Payment SDK

Suggested next steps:
1. [In progress] Finish PBL v3 migration edge cases in mfd-payments
2. [Merge ready] Merge approved PBL migration PR
3. [Unblock team] Review Marcos's PR #89 in mfd-folio (2 days waiting)
4. [Follow up] Reply to Alex's thread about VCC testing in #payment_devs

Blockers:
- Waiting on staging env fix from devops (asked in #infrastructure 2 days ago)
```

## Notes

- Time window always looks back to a 9AM EST boundary (or specified day/N days back)
- Common patterns: normal day (Tue-Fri) = default, Monday = `friday`, post-holiday = `thursday`/`friday`
- The first token is a day name or number; remaining text is blocker context
- Adapt the header accordingly: "What I did yesterday" for 1-day, "What I did since Friday" for friday, etc.
- Keep conversational but professional — this is for team standup
