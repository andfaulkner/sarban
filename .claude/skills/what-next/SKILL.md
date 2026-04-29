---
name: what-next
description: >
  Figure out what the user should work on next by aggregating signals from their
  local repos, GitHub PRs (authored and review-requested), Slack mentions and
  active threads, Jira tickets (assigned or referencing them), upcoming Google
  Calendar events, and recent Confluence activity. Produces a comprehensive
  TODO list and a shorter prioritized "what to work on next" list that always
  includes tasks currently in flight.
when_to_use: >
  what should I do next, what's next, generate my todo list, help me prioritize,
  what should I work on, my outstanding work, plan my day, daily triage,
  what's on my plate, what do I have to do
tools: Bash, Read, Grep, Glob
---

# What Should I Do Next?

Aggregate signals from every system the user interacts with, then produce two lists:
1. **Comprehensive TODO** — every actionable thing discovered, grouped by source.
2. **Suggested Next** — a short, prioritized shortlist. **Always include tasks the user is currently working on** (uncommitted changes, open draft PRs, in-progress Jira tickets) even if nothing urgent is pushing on them, plus whatever else genuinely matters most today.

Be generous with suggestions. Don't be shy about recommending administrative chores, Jira hygiene, requesting a new ticket if they look under-loaded, required Workday training, documentation updates, follow-ups on stale PRs, etc.

## Setup: Load User Config

Read `.env` at the repo root to get:
- `full_name`
- `email`
- `github_username`

If `.env` is missing, tell the user and stop.

## Sandbox and Network Access

Several data-gathering steps require network access to hosts that may not be in the sandbox allowlist (notably `api.github.com` for `gh` CLI). Follow these rules:

1. **Always use `dangerouslyDisableSandbox: true`** for any Bash call that runs `gh` commands (including `my-github-prs.sh`) or `curl` to external APIs (including `my-jira-tickets.sh`).
2. **Prefer MCP tools over shell scripts when both exist.** The Atlassian MCP (`mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql`) is more reliable than `my-jira-tickets.sh` because it doesn't depend on `.env` tokens or sandbox network rules. Use the MCP as the primary Jira source and only fall back to the script if the MCP is unavailable.
3. **Isolate network calls from local-only calls in parallel batches.** If one Bash call in a parallel batch errors, all sibling calls in that batch get cancelled. To prevent a GitHub API failure from killing your git-status scan:
   - **Batch A (local, no network):** git status across repos, ToolSearch calls to load MCP tool schemas
   - **Batch B (network, after Batch A):** `gh` CLI calls (with `dangerouslyDisableSandbox`), MCP tool calls (Jira, Slack, Calendar), Slack canvas reads
   - Never mix `gh`/`curl` Bash calls with local-only Bash calls in the same parallel batch.

## Data Gathering

Run gathering steps in **parallel where possible**, respecting the batching rules above. Each step below is independent; fire them concurrently using multiple tool calls in the same message. Order listed is by priority — Confluence is intentionally **LAST** and should often be skipped if time/context is tight.

### 1. Local Repos — In-Flight Work

For each repo in `.claude/selected-repos.txt` (that exists locally):

1. `git status --porcelain=v1` — uncommitted/staged/untracked files.
2. `git log @{u}..HEAD --pretty=format:"%h %s" --no-merges 2>/dev/null` — local commits not pushed.
3. `git branch --show-current` and check if it's a feature branch (matches `feature/*`, `feat/*`, `fix/*`, `defect/*`).
4. Note any branch whose name references a Jira ticket — match against Jira data from step 4.

**Filter:** If the only uncommitted change is a lockfile (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `composer.lock`), ignore it.

Flag:
- Repos with uncommitted work → "finish and commit X in {repo}"
- Repos with unpushed commits → "push {branch} in {repo}"
- Feature branches with no corresponding open PR → "open a PR for {branch}"

### 2. GitHub — PRs Out and PRs to Review

**All `gh` CLI calls require `dangerouslyDisableSandbox: true`** because the sandbox does not allow `api.github.com`.

Use `gh search prs` directly (the `my-github-prs.sh` script wraps the same command but adds terminal formatting that isn't useful in this context):

```bash
# Your open PRs (note: reviewDecision is NOT available on gh search prs, only on gh pr view)
gh search prs --author=@me --state=open --json number,title,url,repository,updatedAt,isDraft --limit 50 --sort updated --order desc

# PRs awaiting your review
gh search prs --review-requested=@me --state=open --json number,title,url,repository,updatedAt,isDraft --limit 50
```

To get review/CI status for individual PRs, use `gh pr view` (which supports `reviewDecision`, `statusCheckRollup`, `reviews`, `mergeable`). Loop over your open PRs to check which are approved, which have failing checks, etc.

For your own PRs, flag:
- Draft PRs that have been sitting (author should finalize or close)
- Ready PRs with no activity in > 3 days (nudge reviewers)
- PRs with requested changes or failing checks (action needed from author)
- PRs that are approved (merge them)

For review-requested PRs, flag every one — each is a "review PR #N in {repo}" task. Sort stalest first.

### 3. Slack — Mentions and Active Threads

**Slack MCP tools are available.** Load them via ToolSearch if needed:
- `mcp__slack__slack_search_public_and_private` — search for `@<user>` mentions (recent)
- `mcp__slack__slack_search_users` — resolve the user's Slack user ID from their name/email if unknown
- `mcp__slack__slack_read_thread` — read threads the user is part of

Strategy:
1. Resolve the user's Slack handle (try their full name or email).
2. Search recent messages containing `@<handle>` (past ~7 days).
3. For each mention, determine whether it looks actionable (question directed at user, request, ask for review, etc.) vs FYI.
4. If threads surface, check whether the last message is from the user or someone else — if from someone else and looks like a question/ask, flag as "reply to {channel}/{thread summary}".

Be concise — summarize each actionable mention in one line with a clickable link.

### 4. Jira — Assigned and Referencing

**Prefer the Atlassian MCP** over the shell script — it doesn't require `.env` tokens or sandbox bypasses. Load the tool schema via ToolSearch first, then query:

```
mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql
cloudId: cloudbeds.atlassian.net
jql: assignee = currentUser() OR (reporter = currentUser() AND updated >= -14d) ORDER BY updated DESC
fields: ["summary", "status", "issuetype", "priority", "updated", "assignee"]
maxResults: 30
```

If the MCP result is too large (>100K chars), it will be saved to a file — use `jq` to extract the fields you need rather than reading the full JSON.

**Fallback only:** If the Atlassian MCP is unavailable, use the shell script with `dangerouslyDisableSandbox: true`:

```bash
./.claude/skills/my-jira-tickets/my-jira-tickets.sh
```

Categorize:
- **In Progress** — currently being worked on → include in suggestions list
- **To Do / Open** — assigned, not started
- **In Review / Blocked** — waiting on someone else (may need nudge)
- **Mentions** — recent comments tagging the user, need reply
- **Stale** — assigned tickets untouched for > 14 days → candidate for cleanup/close

### 5. Google Calendar — Upcoming Events

Use the Calendar MCP:

```
mcp__claude_ai_Google_Calendar__list_events
timeMin: now
timeMax: now + 24h
```

Also peek at the next 3 days for anything that needs prep (demos, presentations, design reviews).

Do not suggest meetings as TODOs (they'll happen automatically), but:
- If an event has "demo", "present", "review" in the title and is within 24h → "prep for {event}"
- If a meeting conflicts with focused work blocks, note the constraint on available work time
- List upcoming events briefly so the user knows their day's shape

### 6. Confluence — LAST, Often Skippable

Use sparingly. Only flag something if it's **obviously actionable**:

```
mcp__claude_ai_Atlassian__searchConfluenceUsingCql
CQL: (mention = currentUser() OR contributor = currentUser()) AND lastmodified >= -7d
```

Surface only:
- Pages where the user was @-mentioned in a recent comment
- Pages the user authored that have unresolved inline comments
- Pages marked "needs update" or with stale "last reviewed" metadata owned by user

If nothing clearly actionable turns up, say "Nothing actionable in Confluence" and move on. Don't pad.

## Synthesis

After gathering, build both lists.

## Output Destination

After building the comprehensive and suggested lists, save them to a timestamped file:

1. Create the output directory: `mkdir -p docs/todos/user`
2. Generate a timestamp: `TIMESTAMP=$(date +%Y-%m-%d_%H-%M)`
3. Write the file: `docs/todos/user/what-next-todo-${TIMESTAMP}.md`
4. Include both lists in the markdown file (comprehensive first, then suggested)
5. Report the saved file path to the user (e.g., "Saved to `docs/todos/user/what-next-todo-2026-04-23_14-30.md`")

The TODO file should be a self-contained markdown snapshot that the user can review and keep for reference.

## List Formats

### Comprehensive List

Group by source, one bullet per actionable item, with clickable links where available. Use this structure:

```
## Comprehensive TODO

### In-Flight Work (local repos)
- Finish and commit changes in `mfd-payments` (3 files, feature/PAYM-123)
- Push `feature/FOLIO-456` in `mfd-folio` (2 local commits)

### My Open PRs
- [#123] Fix payment validation (draft, 5 days stale) — finalize or close
- [#124] ...

### PRs Awaiting My Review
- [cloudbeds/mfd#567] ... (requested 3 days ago)

### Slack
- @mention in #payments-team from Alice: "can you look at X?" → reply needed

### Jira — In Progress
- PAYM-123 ...

### Jira — To Do
- PAYM-456 ...

### Jira — Mentions / Follow-ups
- FOLIO-789 — commented at you 2 days ago

### Jira — Stale (consider cleanup)
- OLD-111 — untouched 45 days, likely close or reassign

### Calendar Today / Tomorrow
- 10:00 — Payments standup
- 14:00 — Demo to stakeholders (PREP NEEDED)

### Confluence
- (Usually empty. Only mention if clearly actionable.)

### Administrative / Housekeeping
- Required Workday training overdue? (if signal available)
- If the user has very little on their plate: "Ask your lead for the next ticket" or "Pick up something from the backlog"
- Jira cleanup: close stale in-review tickets, update statuses, etc.
```

### Suggested Next

Pick 3–6 items. Rules:
1. **Always include in-flight work first** (current branch w/ uncommitted changes, In Progress Jira ticket). These go at the top even if they aren't urgent.
2. Then add items with hard time pressure (demo today, overdue review, blocking teammate).
3. Then high-value items (unblocked PRs ready to merge, quick Slack replies).
4. Keep it focused — don't pad to 6 if only 3 things matter.

Format:

```
## Suggested Next

1. **[In progress]** Finish `feature/PAYM-123` in mfd-payments — 3 files staged, commit and open PR
2. **[Demo prep]** 14:00 demo — walk through slides, dry run
3. **[Unblock team]** Review cloudbeds/mfd#567 (3 days waiting)
4. **[Quick reply]** Alice in #payments-team asked about X
```

## Output Rules

- Display both lists every run — comprehensive first, then suggested.
- Use clickable markdown links for PRs, Jira tickets, Slack messages, Calendar events.
- Reference Jira tickets by ID and title.
- Keep each bullet to one line.
- If a data source fails (auth missing, MCP unavailable), say so inline and continue with the rest rather than aborting.
- End with a one-sentence note if the user looks under-loaded or overloaded (e.g., "Looks like a light plate — consider picking up a backlog ticket" or "Plate is full — suggest deferring X").
- Save the TODO snapshot to `docs/todos/user/what-next-todo-YYYY-MM-DD_HH-MM.md` and report the file path to the user at the end.

## Argument Handling

If the user passes an argument, interpret it as a focus filter:
- `/what-next github` — only GitHub data sources
- `/what-next jira` — only Jira
- `/what-next quick` — skip Slack and Confluence; fast triage from repos + GitHub + Jira only
- `/what-next full` — include Confluence (off by default if time-sensitive)

No argument → run all sources, Confluence light.
