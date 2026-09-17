---
name: write-standup-info-async
description: Generate an async standup write-up with linked Jira tickets, PRs, and Slack threads
argument-hint: "[day-name|N] [blockers...] — e.g. friday, thursday, 3"
tools: Bash, Read, Grep, Glob, ToolSearch, AskUserQuestion
---

## Command Overview

This command generates a concise async standup update based on git commits, GitHub activity, Slack activity, and Jira context across all locally selected repositories since a midnight America/New_York boundary. Unlike the verbal standup variant (`/write-standup-info`), this variant formats output for Slack — ticket titles are hyperlinked to Jira, PRs are linked, and Slack threads are linked where relevant.

### Optional Argument: Start Day

The user can optionally specify a **day name** — the cutoff becomes **midnight America/New_York on that day**:

- `/write-standup-info-async` — default: since the previous working day, midnight
- `/write-standup-info-async friday` — since **Friday midnight** (use on **Mondays** to cover Fri–Sun)
- `/write-standup-info-async thursday` — since **Thursday midnight** (use on **Tuesdays after a holiday Monday**)

The user can also pass a **number** of days back, or an **ISO date**, instead:

- `/write-standup-info-async 3` — look back 3 days, midnight boundary
- `/write-standup-info-async 2026-09-11` — since midnight on that date

Any text after the day name, number, or date is treated as blocker/context input.

**Parsing rules for the first token:**
1. Day name (monday–sunday, case-insensitive, abbreviations accepted): use midnight America/New_York on the most recent past occurrence strictly before today.
2. Positive integer: use as days-back from today.
3. `YYYY-MM-DD`: use midnight America/New_York on that date.
4. Anything else or absent: default to the previous working day, midnight.

### How Arguments Are Passed

Arguments appear at the very end of this prompt as `ARGUMENTS: <value>`. If absent, use default behavior.

## Setup: Load User Config

Read `.env` at the repository root for:
- `full_name` — filter git commits by author
- `email` — filter git commits by author
- `github_username` — query GitHub activity
- `slack_webhook_url` — Slack incoming webhook URL for posting (optional)

If `.env` doesn't exist, tell the user to create it from `.env.example` and stop.
If `slack_webhook_url` is empty or missing, the command will still generate the standup but skip posting (copy-paste mode only).

## Data Accuracy Rules

These rules are non-negotiable. Violations have caused repeated corrections in past sessions.

### Slack search syntax
- **Always use Slack user IDs** (e.g., `from:<@U12345>`) for Slack queries, never display names (e.g., NOT `from:@Andrew Faulkner`). Display-name queries silently return zero results.
- To find the user ID: read `.env` for `slack_user_id`. If empty or missing, look it up via `mcp__slack__slack_search_users` using the `full_name` from `.env`, then use the returned user ID for all queries.

### PR attribution timing
- **Attribute PRs by creation date**, not push/update/merge date. A PR created on Monday and pushed on Tuesday belongs to Monday's standup window.
- When searching GitHub PRs, use `--created=RANGE` (not `--updated`).
- The standup.sh script already handles this correctly — do not override its timestamps.

### Tool availability
- **At startup, verify every data source** (GitHub CLI, Slack MCP, Jira MCP, Calendar MCP) and print a status table with ✅/❌ before gathering data.
- **If any MCP tool is unavailable**, state it explicitly in the output: "Note: Slack data unavailable — standup reflects git/GitHub activity only."
- **Never silently produce partial output.** The user must know what's missing so they can supplement manually.

### Bucket A / Bucket B classification
- **Bucket A (own work):** PRs authored by the user (created in window), commits authored by the user. Eligible for primary standup bullets.
- **Bucket B (review-only):** PRs the user reviewed, approved, or merged but did NOT author. Eligible ONLY for a "Reviews" summary bullet.
- A Bucket B PR NEVER becomes a primary standup line item.

### Completeness and concision
- **Scan ALL active work-in-progress** (uncommitted changes, recently-touched branches, active PRs) before composing the output — never compose from a partial picture.
- Filter out trivial/minor items unless explicitly requested.
- Prefer concise summaries by default; expand only on request.

## Step 1: Parallel Data Gathering

**DO NOT compute the time window yourself.** The script calculates it correctly from the argument you pass. You will extract the cutoff from its output for use in Slack queries.

**CRITICAL: Fire ALL of the following tool calls in a SINGLE message.** These are independent and must run concurrently.

### 1a — Git + GitHub Data (via script)
```bash
./scripts/standup.sh --data-only [day-name-or-number-if-provided]
```
Pass the user's day-name or number argument directly (e.g., `./scripts/standup.sh --data-only friday`). If no argument, just `./scripts/standup.sh --data-only`.

**Run this with the sandbox disabled (`dangerouslyDisableSandbox: true`).** `gh` cannot reach GitHub from inside the Bash sandbox; the script detects that and exits 2 with an error naming the sandbox. Rerun unsandboxed rather than running `gh` yourself.

You may use `--activity-log` instead of `--data-only` (it implies `--data-only`) to have the script also render the `=== Comprehensive Activity Log ===` section for you.

The script outputs a `Cutoff ISO:` line (e.g., `Cutoff ISO: 2026-05-26T13:00:00Z`) and a `Time window: since ...` line — **extract the `Cutoff ISO` value and use it for ALL subsequent time-bounding** (Slack queries, etc.). Do NOT calculate timestamps yourself.

### 1b — Squad Members
```
Read .claude/coworkers-common.md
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
Look for: discussions, questions answered, decisions made, reviews discussed, work coordination. Capture Slack thread URLs for linking in the async standup.

### 2b — Slack: #payment_devs PR Context

Search for PR-related discussion:
```
mcp__slack__slack_search_public_and_private
query: "in:#payment_devs (PR OR pull request OR review OR merged)"
```
Determine who your PRs are relevant to and capture thread URLs for linking.

### 2c — Slack: Blocker Detection (DEEP SCAN — last 2 days)

**Run MULTIPLE search queries to find blocking signals.**

Query 1 — Direct blocker language from you (use Slack user ID):
```
query: "from:<@SLACK_USER_ID> (blocked OR blocking OR waiting on OR stuck OR can't proceed OR need from OR dependent on)"
```

Query 2 — Others identifying blockers involving you (use Slack user ID):
```
query: "<@SLACK_USER_ID> (blocked OR blocking OR waiting OR need OR can you OR are you)"
```

Query 3 — Stale request threads:
```
query: "from:<@SLACK_USER_ID> in:#payment_devs"
```
For recent results, read the thread and check if the last message is yours (unanswered question = potential blocker). Capture thread URLs.

Query 4 — Environment/infrastructure blockers:
```
query: "in:#payment_devs (down OR broken OR failing OR outage OR degraded)"
```
Filter to last 2 days.

A blocker is real if: you explicitly said "blocked", a question went unanswered for 24h+, or an environment issue is preventing work.

### 2d — Jira: Ticket Name Lookup

For each Jira ticket ID in the standup.sh output (under `=== Referenced Jira Tickets ===`):
```
mcp__claude_ai_Atlassian__getJiraIssue
issueKey: <TICKET-ID>
fields: ["summary"]
```
Build a map of ticket ID to ticket name and Jira URL. **Fire all lookups in parallel if >5 tickets.**

## Step 3: PR Classification and Enrichment

The standup.sh script outputs enriched PR data with status classifications:
- `OPENED` — PR exists, not yet reviewed or merged
- `DRAFT` — draft PR
- `APPROVED` — approved, ready to merge
- `CHANGES_REQUESTED` — reviewer requested changes
- `MERGED` — merged

**Apply these rules in the standup (using Slack mrkdwn hyperlink format):**

| Status | Standup Language |
|--------|-----------------|
| OPENED | `PR opened for <jira-link\|'[ticket name]'> ticket — <pr-link\|PR>` |
| DRAFT | `Draft PR up for <jira-link\|'[ticket name]'> ticket — <pr-link\|PR>` |
| APPROVED | `PR approved for <jira-link\|'[ticket name]'> ticket — ready to merge — <pr-link\|PR>` |
| CHANGES_REQUESTED | `PR for <jira-link\|'[ticket name]'> ticket — addressing review feedback — <pr-link\|PR>` |
| MERGED | `PR merged for <jira-link\|'[ticket name]'> ticket — <pr-link\|PR>` |

Where `<jira-link>` = `https://cloudbeds.atlassian.net/browse/TICKET-ID` and `<pr-link>` = the PR URL.

**Reviewer identification:**
1. Cross-reference PR `REVIEWERS` against squad members in `.claude/coworkers-common.md`
2. If a reviewer is a squad member, put their **first name** at the START of the bullet
3. Example: `Leandro — PR opened for <https://cloudbeds.atlassian.net/browse/PAYM-123|'Bulk VCC Card Ingestion Page'> ticket, needs your review — <https://github.com/cloudbeds/mfd-payments/pull/456|PR>`

## Step 4: Output — Comprehensive Activity Log

**This section is NOT for Slack posting — it's for the user's reference (plain text, not mrkdwn).**

Output under `=== Comprehensive Activity Log ===`:

- Every commit (hash, subject, branch, time) grouped by repo
- All uncommitted/staged/unpushed work
- Every PR with enriched status, reviewers, Jira ticket name, and URL
- Slack activity highlights (threads, discussions, decisions) with thread URLs
- Jira tickets referenced (ID, name, URL)
- PRs awaiting YOUR review
- Blocker signals from Slack
- Cross-repo patterns

## Step 5: Output — Async Standup (Slack mrkdwn)

The standup MUST use **Slack mrkdwn format** — directly copy-pasteable into Slack.

**Slack mrkdwn rules:**
- Links: `<url|display text>` (NOT `[display text](url)`)
- Bold: `*bold*` (NOT `**bold**`)
- Italic: `_italic_` (NOT `*italic*`)
- Bulleted lists: `- ` or `• ` both work
- No heading syntax — use `*bold*` for section labels

**Structure:**
```
- <https://cloudbeds.atlassian.net/browse/TICKET-ID|Ticket title> brief status — <https://github.com/cloudbeds/repo/pull/N|PR>
  - Sub-detail if needed
- Another work item

*Next:*
- What's planned
```

**PR language — MUST follow classification rules from Step 3 using Slack hyperlink format.**

**Include Slack-sourced activity.** Link to Slack threads where relevant: `<slack-thread-url|thread>`.

**Formatting rules:**
- MUST output in Slack mrkdwn format
- MUST hyperlink Jira ticket titles using `<url|text>` syntax
- MUST hyperlink PR references using `<url|text>` syntax
- MUST NOT use bare ticket IDs without links
- SHOULD describe work in terms of both technical change and problem solved
- SHOULD mention repos when it adds clarity
- DO NOT include minor config/tooling changes unless significant

## Step 6: Output — Suggested Next Steps (Slack mrkdwn)

Generate a prioritized list of 3-6 items using Slack mrkdwn format:

```
*Suggested next steps:*
- _[In progress]_ Finish and open PR for <jira-link|'VCC bulk ingestion'> work in mfd-payments
- _[Merge ready]_ Merge approved PR for <jira-link|'payment error reporting'>
- _[Unblock team]_ Review Leandro's <pr-link|PR #567> in mfd-common (3 days waiting)
- _[Follow up]_ Reply to <slack-link|Cindy's question> in #payment_devs
```

Priority order:
1. In-flight work (uncommitted, unpushed, draft PRs)
2. PRs needing your action (approved to merge, changes requested)
3. PRs awaiting your review (unblock teammates)
4. Jira follow-through
5. Slack follow-ups
6. Prep work (demos, presentations)

## Step 7: Output — Blockers (Slack mrkdwn)

If Step 2c found genuine blockers:

```
*Blockers:*
- Waiting on API access from platform team (<slack-link|asked 2 days ago>, no response)
- Staging VCC environment down (<slack-link|reported yesterday>)
```

If NO blockers found, omit this section. Do not fabricate blockers.

## Step 8: Review with User (MANDATORY — NEVER SKIP)

**THIS STEP IS ABSOLUTELY MANDATORY. NEVER post to Slack without completing this step.**

1. Display the generated standup message (Steps 5-7 combined) in a code block so the user sees exactly what will be posted.
2. Ask the user to review. Offer: "Would you like to edit anything before posting?"
3. If the user requests edits, apply them and show updated message.
4. Repeat until explicit confirmation ("looks good", "post it", "send it", "yes").
5. Only proceed to Step 9 after clear confirmation.

**If the user says "no", "cancel", "don't post" — STOP. Do not post.**

## Step 9: Post to Slack

Only after explicit user confirmation in Step 8.

If `slack_webhook_url` is empty/missing:
- Inform the user the message is ready for manual copy-paste
- Suggest adding a webhook URL to `.env` for auto-posting
- STOP

If `slack_webhook_url` is present:
```bash
curl -X POST -H 'Content-type: application/json' \
  --data '{"text":"<the standup message>"}' \
  "<slack_webhook_url>"
```

Check for success (`ok` response). Confirm or show error for manual fallback.

## Example Output

```
=== Comprehensive Activity Log ===
[Dense listing of commits, PRs, Slack activity, Jira tickets...]

=== Standup Summary (for Slack) ===

- PR merged for <https://cloudbeds.atlassian.net/browse/PAYM-15355|'Payment error reporting'> ticket — <https://github.com/cloudbeds/payment-sdk-workspaces/pull/404|PR>
- Leandro — PR opened for <https://cloudbeds.atlassian.net/browse/PAYM-15400|'Bulk VCC Card Ingestion Page'> ticket, needs your review — <https://github.com/cloudbeds/mfd-payments/pull/456|PR>
  - Multi-repo changes across mfd-common and mfd-payments
- Continued on the <https://cloudbeds.atlassian.net/browse/PAYM-15339|PBL v3 migration> — most endpoints converted
- Discussed PBL test scenarios with Cindy in <https://cloudbeds.slack.com/archives/C04TETL4YE8/p1773765183|this thread>

*Next:*
- Address VCC PR feedback
- Finish PBL migration edge cases
- Start on default error handling in Payment SDK

*Suggested next steps:*
- _[In progress]_ Finish PBL v3 migration in mfd-payments
- _[Merge ready]_ Merge approved <https://github.com/cloudbeds/mfd-payments/pull/450|PBL migration PR>
- _[Unblock team]_ Review Marcos's <https://github.com/cloudbeds/mfd-folio/pull/89|PR #89> in mfd-folio
- _[Follow up]_ Reply to <https://cloudbeds.slack.com/archives/C04TETL4YE8/p1773800000|Alex's thread> about VCC testing

*Blockers:*
- Waiting on staging env fix from devops (<https://cloudbeds.slack.com/archives/C01INFRA/p1773700000|asked 2 days ago>)
```

## Notes

- Time window always looks back to a midnight America/New_York boundary
- Common patterns: normal day = default, Monday = `friday`, post-holiday = `thursday`/`friday`
- Keep concise — same brevity as the verbal standup, just with links added
- **NEVER post to Slack without showing the user the message first and getting explicit confirmation**
