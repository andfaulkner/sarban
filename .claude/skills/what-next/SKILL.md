---
name: what-next
description: >
  Figure out what the user should work on next. One script call gathers the
  deterministic signals — in-flight git work (incl. worktrees), own / review /
  involved PRs from the PR cache, Jira tickets bucketed by the action they need
  (work, verify in staging, verify in prod, nudge review), finished background
  agents, a per-ticket cross-reference and the delta since the last run. The
  skill adds Slack, Calendar and (full mode) Confluence via MCP, then writes a
  comprehensive TODO plus a short prioritized "Suggested Next" list that
  always includes work already in flight, and saves a dated snapshot.
when_to_use: >
  what should I do next, what's next, generate my todo list, help me prioritize,
  what should I work on, my outstanding work, plan my day, daily triage,
  what's on my plate, what do I have to do
argument-hint: "[quick|full|git|github|jira|agents]"
allowed-tools:
  - Bash(./sb what-next *)
  - Bash(date *)
  - Bash(mkdir *)
  - Read
  - Write
  - ToolSearch
  - mcp__slack__slack_search_public_and_private
  - mcp__slack__slack_read_thread
  - mcp__claude_ai_Google_Calendar__list_events
  - mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql
  - mcp__claude_ai_Atlassian__searchConfluenceUsingCql
---

# What Should I Do Next?

`./sb what-next` (`scripts/what-next.py`) does every deterministic step: git
across all selected repos and worktrees, the PR cache, the Jira cache,
`sb agents` jobs, the per-ticket cross-reference, and the delta against the
previous snapshot. It prints `=== Section ===` blocks that this skill reads
verbatim. The skill adds the three sources only an MCP can reach — Slack,
Google Calendar, Confluence — and composes the two lists.

**A default run is two model turns.** Turn 1 fires every call in one message.
Turn 2 prints the status table, composes, saves.

**Input:** `$ARGUMENTS`

| Argument | Script flags | MCP calls |
|---|---|---|
| absent | `./sb what-next` | Slack + Calendar |
| `quick` | `./sb what-next` | Calendar only |
| `full` | `./sb what-next --cache-max-age 30` | Slack + Calendar + Confluence; reuse `slack-catchup` raw data when fresh |
| `git` / `github` / `jira` / `agents` | `./sb what-next --sources <arg>` | none |

Several focus args may be combined with commas (`github,jira`).

## Hosts

- **Claude Code:** `gh` cannot reach GitHub from inside the Bash sandbox. Run
  the script with `dangerouslyDisableSandbox: true` so a stale PR cache can be
  refreshed. Load MCP schemas with `ToolSearch` first. Never mix the script
  call with network-free Bash calls in one parallel batch — a sandbox failure
  cancels its siblings.
- **Devin:** no sandbox flag exists; run the script as-is. MCP tools above are
  written the Claude Code way; resolve the logical server (`slack`,
  `atlassian`, Google Calendar) by slug from `mcp_list_servers`. If a logical server is not connected,
  its row in the status table is ❌ and the run continues without it — never
  substitute another source or recall from memory.

## Turn 1 — Fire everything in one message

### 1. Run the script

```bash
./sb what-next [flags from the table]
```

Exit 1 means `.env` is missing or lacks `full_name` / `email` /
`github_username` — relay the message and stop. Any other outcome is a report:
failed sources are named in `=== Status ===`, never silently dropped.

The `=== Status ===` block carries everything the rest of the run needs:
`now:` / `timestamp:` (the clock — **never compute a date, an age, or a
timestamp yourself**), `identity:` (`slack_user_id=` for the Slack queries),
and the `slack:` row that spells out the queries to run.

### 2. Slack (default and `full`)

Skip when `quick` or a focus arg. Three `slack_search_public_and_private`
calls (four in `full`), all in this message, each `limit: 20`, `response_format: "concise"`,
`sort: "timestamp"`, `sort_dir: "desc"`. `ID` is the `slack_user_id` from the
`identity:` line — **user IDs only; display-name queries silently return zero
results.** `after:` is `now − 7 days` → use the date portion of the `now:` line
minus 7 as `YYYY-MM-DD`; if `slack_user_id` is empty, mark the Slack row ❌
(`.env` lacks slack_user_id) and skip.

| # | query | extra | surfaces |
|---|---|---|---|
| 1 | `<@ID>` | — | @-mentions in channels |
| 2 | `to:<@ID>` | — | messages addressed to the user |
| 3 | `to:<@ID>` | `channel_types: "im,mpim"` | DMs / group DMs |
| 4 | `"required training" OR "compliance training"` | `after: now − 14d` | HR / training reminders (`full` only; adjust the terms to your HR tooling) |

Skip messages whose sender is `ID`. For each other message decide: actionable
(question, request, review ask, "can you…", unanswered DM) vs FYI. Pull a
thread with `slack_read_thread` only when the search result does not show
whether the user already replied — cap at 10 thread reads. Every item keeps a
permalink; if the result lacks one, build
`https://<workspace>.slack.com/archives/{channel_id}/p{ts_without_dot}`.

In `full` mode, if the `slack-catchup raw:` status row shows data younger than
24h, run `./sb slack-catchup --prev` instead of queries 1–3 and fold its
unanswered / promises / DM sections in — it already did the thread analysis.

### 3. Google Calendar (every mode except focus args)

Two `list_events` calls: `now → now + 24h` and `now + 24h → now + 72h`
(`pageSize: 20`). Use the `now:` line for both bounds.

### 4. Confluence (`full` only)

```
searchConfluenceUsingCql
cql: (mention = currentUser() OR contributor = currentUser()) AND lastmodified >= -7d
```

Surface only: a recent comment @-mentioning the user, a page the user authored
with unresolved inline comments, or a page the user owns marked needs-update.
Otherwise the row reads "Nothing actionable in Confluence". Do not pad.

### 5. Jira refresh (only when the script says so)

The script never calls Jira; it reads the sb-agents Jira cache. If the
`jira:` status row says `missing` or `stale` **and** the run is default or
`full`, run one JQL through the Atlassian MCP and treat the result as the Jira
section, bucketing each issue with the `=== Jira Bucket Map ===` block the
script prints in exactly this case:

```
searchJiraIssuesUsingJql
cloudId: your-org.atlassian.net   # your Jira site hostname
jql: assignee = currentUser() AND (resolution = Unresolved OR resolutiondate >= -14d) ORDER BY updated DESC
fields: ["summary","status","issuetype","priority","updated","resolutiondate","sprint","parent"]
maxResults: 100
```

A second query, `full` only, gives the "mentioned / follow-up" tickets the
cache cannot: `text ~ "<full_name>" AND assignee != currentUser() AND updated >= -14d`.

## Turn 2 — Print, then compose

### 2a. Status table — first thing printed, every run

```
Data source status:
  Git repos        ✅ 12 repos, 2 in flight, 1 worktree
  GitHub PRs       ✅ cache 2h55m old (fresh)          | ⚠️ stale cache, refresh failed: … | ❌ missing
  Jira             ✅ cache 29m old, 73 issues          | ⚠️ stale — refreshed via MCP | ❌ …
  Background jobs  ✅ 6 need attention                  | ❌ unavailable: …
  Slack            ✅ 3 queries, N actionable           | ⏭ skipped (quick) | ❌ not connected
  Google Calendar  ✅ N events next 72h                 | ❌ not connected
  Confluence       ⏭ skipped (not full)                 | ✅ … | ❌ …
  Snapshot delta   ✅ vs what-next-items-<ts>.json      | — first run
```

Git / GitHub / Jira / jobs / snapshot rows copy the script's `=== Status ===`
wording. MCP rows reflect what actually returned. **HARD RULE: never produce
partial output silently — every gap is a row here and a one-line note in the
file.**

### 2b. Comprehensive TODO

Group by source, one bullet per item, one line each, clickable links
(`https://github.com/<org>/<repo>/pull/N`,
`https://<jira-site>/browse/KEY`, Slack permalinks). Build the
sections from the script blocks; do not re-derive, re-sort or drop lines.

```
## Comprehensive TODO

### In-Flight Work (git)                 ← === In-Flight (git) ===, every line
- my-frontend · ci/PROJ-101-… · 2 uncommitted, 1 unpushed · PR #552 → commit + push
- my-backend [worktree] · fix/PROJ-7-foo · no PR → open a PR or drop the branch

### My Open PRs                          ← === My PRs ===, flags drive the verb
- [#552 my-frontend](url) ready · 4 unresolved threads → address review comments
- [#473 …](url) approved → merge
- [#869 …](url) CI failing · conflicts → fix
- [#1726 …](url) draft, 4w idle → finish or close
- [#547 …](url) ready, no activity 7d → nudge reviewers

### PRs Awaiting My Review               ← === PRs Awaiting My Review ===, stalest first, every human line
- the section's `bots:` line becomes ONE bullet: "12 dependabot PRs in my-backend — batch-review or dismiss"
- `review=100 [cap]` in the status row means the cache hit the search cap: say "100+ requested" rather than a count
### PRs I'm Mentioned On                 ← === PRs I'm Involved In === (same bot rule)

### Jira — In Progress                   ← bucket in-progress
### Jira — Verify in Staging             ← verify-stage (Staged / Staging: assignee verifies)
### Jira — Verify in Prod                ← verify-prod (Deployed)
### Jira — In Review                     ← in-review (check PR state from cross-ref; nudge if PR idle)
### Jira — Blocked / Flagged             ← blocked
### Jira — Ready (active sprint)         ← ready-sprint
### Jira — Backlog (assigned)            ← ready-backlog, compact
### Jira — Stale                         ← any line the script marked `stale` (>14d): close, reassign or update
(not-ready / done / other buckets: one summary line each with counts, not itemised)

### Background Agents                    ← === Background Agents === → "review output of <name>"
### Slack                                ← actionable items only, one line + permalink each
### Calendar — next 72h                  ← events; "PREP NEEDED" when title has demo / present / review / shareout and it is within 24h
### Confluence                           ← full only
### Since last run                       ← === Snapshot Delta ===: new (N) / cleared (N) / carried ≥3 runs
### Housekeeping
- Jira hygiene from the Stale section; branches with no PR; drafts > 7d
- HR / training reminder only if query 4 (full) returned one
- Load note (see 2d)
```

### 2c. Suggested Next — 3 to 6 items

**Dedupe by ticket first.** Every `=== Cross-Reference ===` line is one
candidate item that names all its parts (ticket, PR, branch) — never list a
ticket's branch, PR and Jira row as three suggestions.

Priority order:
1. **In flight, always first** — anything in `=== In-Flight (git) ===`, Jira
   `in-progress`, and own PRs with `changes-requested` / `N-unresolved` /
   `ci-failing` / `conflicts`. These lead even when nothing is urgent.
2. Hard time pressure — demo/present within 24h, a review request older than
   3 days, a Slack ask that blocks a teammate, `verify-stage` tickets (a
   release may be waiting on them).
3. High value, low effort — own PRs flagged `approved` (merge), quick Slack
   replies, `verify-prod` checks.
4. Carried-over items with `runs ≥ 3` get a `[carried N runs]` tag and move up
   one tier — they are the things that keep slipping.
5. If fewer than 3 items qualify, add the top `ready-sprint` ticket ("start
   next"); if none, say so.

Format:

```
## Suggested Next

1. **[In progress]** PROJ-101 — commit + push `ci/PROJ-101-…` (2 files, 1 unpushed), then clear 4 review threads on [#552](url)
2. **[Verify staging]** PROJ-55 — Staged 4d, check in staging and move on
3. **[Unblock team]** Review [my-org/my-backend#567](url) (requested 3d ago)
4. **[Merge]** [#473](url) approved, CI green
5. **[Quick reply]** Alice in #team-dev: "can you look at X?" ([thread](permalink))
```

### 2d. Load note — one sentence, always

- **Under-loaded:** 0 in-flight git items, ≤ 1 `in-progress`, and no
  actionable own-PR flags → "Light plate — pick up `<top ready-sprint key>` or
  ask your lead for the next ticket."
- **Overloaded:** ≥ 4 `in-progress` tickets, or ≥ 10 candidates for Suggested
  Next → "Plate is full — consider deferring X and Y" (name the two lowest
  priority in-progress items).
- Otherwise: "Load looks normal."

### 2e. Save the snapshot

Use the script's `timestamp:` line verbatim — the items sidecar it already
wrote uses the same stamp, so the two files pair up:

```bash
mkdir -p docs/todos/user
```
Then `Write` `docs/todos/user/what-next-todo-<timestamp>.md` with: a one-line
header (`# What next — <now>`), the status table, the Comprehensive TODO, the
Suggested Next list, the load note. Finish the reply with the saved path.
`docs/todos/user/` is gitignored; snapshots are local.

## Data Accuracy Rules (Non-Negotiable)

1. **Clock from the script.** `now:` and `timestamp:` are the only time
   source. Ages (3d, 7d, 14d) are already computed in the script lines — reuse
   them, do not re-derive from raw dates.
2. **Slack user IDs only.** `<@U…>` and `to:<@U…>`; never a display name.
3. **No per-PR API loops.** PR state comes from the cache; if it is stale the
   script refreshes it once. Do not run `gh pr view` per PR — the GitHub quota
   is shared.
4. **Jira buckets are the script's.** They come from `STATUS_BUCKETS` in
   `scripts/what-next.py` (an example map; edit it to match your Jira
   workflow). By default `Staged` / `Staging` mean the assignee must verify in
   staging and `Deployed` means verify in prod. Do not file them under
   "waiting on someone else".
5. **Missing sources are visible** in the status table and noted in the file.
6. **Nothing fabricated.** Every item traces to a script line, an MCP result,
   or a Calendar event. No HR/training item without a matching Slack message.
7. **Sensitive content** (HR topics, compensation, customer PII, security
   incidents) stays out of the saved file; mention only "1 sensitive Slack
   thread omitted" in the terminal.

## If a script section is missing or wrong

Report it as a bug in `scripts/what-next.py` (tests:
`npx vitest run --project what-next`). Do not work around it by running `git`,
`gh`, or Jira calls yourself in the session.
