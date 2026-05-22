---
name: write-standup-info
description: Generate a daily morning standup write-up based on recent work across all selected repos
argument-hint: "[day-name] [blockers...] — e.g. friday, thursday"
tools: Bash(git log:*), Bash(git status:*), Bash(git branch:*), Bash(git for-each-ref:*), Bash(gh api:*), Bash(gh pr list:*), Bash(gh pr view:*), Bash(date:*), Bash(if:*), Bash(cat:*), Bash(grep:*), Bash(find:*), Bash(ls:*), Bash(cd:*), Bash(for:*), Bash(while:*), Bash(stat:*), Read, Grep, Glob
---

## Command Overview

This command generates a concise standup update based on git commits and GitHub activity across all locally selected repositories since a configurable 9AM EST boundary.

### Optional Argument: Start Day

The user can optionally specify a **day name** — the cutoff becomes **9AM EST on that day**:

- `/write-standup-info` — default: since the previous 9AM EST
- `/write-standup-info friday` — since **Friday 9AM EST** (use on **Mondays** to cover Fri–Sun)
- `/write-standup-info thursday` — since **Thursday 9AM EST** (use on **Tuesdays after a holiday Monday** to cover Thu–Mon)

The user can also pass a **number** of days back instead:

- `/write-standup-info 3` — look back 3 days to 9AM EST

Any text after the day name or number is treated as blocker/context input (e.g., `/write-standup-info friday blocked on API access`).

**Parsing rules for the first token:**
1. If it matches a day name (monday, tuesday, wednesday, thursday, friday, saturday, sunday — case-insensitive, abbreviations like mon/tue/fri also accepted): use 9AM EST on the most recent past occurrence of that day as the cutoff.
2. If it's a positive integer: use it as days-back from today.
3. If it's anything else or absent: default to previous 9AM EST (1 day back).

### How Arguments Are Passed

When the user invokes this skill with arguments (e.g., `/write-standup-info friday` or `/write-standup-info 3 blocked on X`), the arguments appear at the very end of this prompt as `ARGUMENTS: <value>`. Look for the `ARGUMENTS:` line at the bottom of this entire prompt to find the user's input. If no `ARGUMENTS:` line is present, use default behavior (1 day back).

## Setup: Load User Config

Before doing anything else, read the `.env` file at the repository root to obtain the following user-specific values:
- `full_name` — the user's full name (used to filter git commits by author)
- `email` — the user's email address (used to filter git commits by author)
- `github_username` — the user's GitHub username (used to query GitHub activity)

If `.env` does not exist, inform the user they need to create it (see `.env.example` for the template) and stop.

Use these values as variables throughout the rest of this command. **Do not hardcode any personal information.**

## Step 1: Determine the Time Window

If the user provided a **day name** (e.g., "friday"), find the most recent past occurrence of that day and use **9AM EST on that day** as the cutoff. For example, if today is Monday and the user says "friday", the cutoff is **Friday 9AM EST**. Use `date -v-friday` (macOS) to calculate.

If the user provided a **number** (N), calculate the cutoff as 9AM EST **N days ago**.

Otherwise, use the default "last 9AM EST" logic:
- If current time is >= 9AM EST today: use 9AM EST today
- If current time is < 9AM EST today: use 9AM EST yesterday

Use `TZ=America/New_York date` commands to calculate this timestamp for git and GitHub filtering.

Store the cutoff as both:
- A git-compatible timestamp string (for `--since`)
- An ISO 8601 timestamp (for GitHub API filtering)

## Step 2: Determine Which Repos to Scan

Read `.claude/selected-repos.txt` for the list of repository directory names.

For each repo in that list, check if the directory exists at the project root. Then check if it has been modified within the time window. Use `find <repo-dir> -maxdepth 3 -newer` (against a reference timestamp) or `stat` to determine recency. A repo qualifies if **any** tracked file or git ref was updated within the window (N days × 24 hours, or 24 hours by default).

Collect the list of qualifying repos.

## Step 3: Gather Commit History Across Repos

For each qualifying repo:

1. `cd` into the repo directory
2. Find branches with recent activity: `git for-each-ref --sort=-committerdate --format='%(refname:short) %(committerdate:iso8601)' refs/heads/` and filter to branches with commits within the time window
3. For each recent branch, run:
   ```
   git log --since="<last_9am_timestamp>" --author="<full_name>" --author="<email>" --pretty=format:"%h - %s (%cr) [%D]" --no-merges
   ```
   (Use `--author` for both the name and email from `.env` to catch commits under either identity)
4. Deduplicate commits across branches (same commit hash = same commit)

Collect all unique commits grouped by repo.

### Step 3b: Capture Uncommitted / Unpushed Work

Work that hasn't been committed yet still counts — don't miss it. For each qualifying repo:

1. Run `git status --porcelain=v1` to list staged, unstaged, and untracked changes.
2. Run `git log @{u}..HEAD --pretty=format:"%h - %s (%cr)" --no-merges 2>/dev/null` (or equivalent) to capture **pushed-locally-but-not-to-remote** commits ahead of upstream.
3. For uncommitted files, capture the file list and a rough sense of scope (e.g., `git diff --stat` and `git diff --stat --staged`).

**Filter rule:** If the ONLY uncommitted change in a repo is `package-lock.json` (or only lockfiles like `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `composer.lock` with no other files), **ignore it** — these are build artifacts, not real work. If there are other changes alongside a lockfile, keep everything but note that the lockfile is incidental.

Collect this uncommitted/unpushed work per repo alongside the commits from Step 3.

## Step 4: Check GitHub Activity

Using the `github_username` from `.env`, query GitHub for recent activity:

```bash
gh api "/users/<github_username>/events" --paginate --jq '.[] | select(.created_at > "<iso_cutoff>")' | head -100
```

Look for:
- Pull requests opened, merged, or reviewed
- Issues commented on or closed
- Code reviews submitted

Also check for PRs authored by the user across all qualifying repos:
```bash
gh pr list --author <github_username> --state all --limit 10 --json number,title,createdAt,state,url --repo cloudbeds/<repo-name>
```
Filter to PRs created or updated since the cutoff.

## Step 5: Analyze the Work

From the commits, PRs, and GitHub activity, determine:
- What specific features, fixes, or improvements were made
- Any testing or documentation work completed
- Any refactoring or technical debt addressed
- Cross-repo work patterns (e.g., changes in mfd-common that support work in mfd-payments)

**Prioritize Jira tickets.** The standup should be organized around tickets, not repos or commits. If a commit references a Jira key (in the branch name, commit message, or PR title), that ticket is the organizing unit. Group commits by ticket, not by repo. Work that doesn't map to a ticket goes at the end.

**Identify developer relevance.** Read `.claude/squad-members.md` for the list of squad members. For each item, check if it directly involves or affects another squad member — e.g., you reviewed their PR, your change depends on their work, you're blocked on something they own, or you collaborated on it. If so, put their name at the start of the bullet to draw their attention during standup (e.g., "Leandro — reviewed your auth widget PR, left a couple of comments"). **Only use names that appear in `.claude/squad-members.md`** — do not guess or invent names.

**Focus on features, architectural changes, and major bug fixes — this is what people care about.** Technical work (e.g., adding feature flag override capabilities, refactoring architecture, infrastructure changes) is absolutely worth mentioning — describe both the technical capability added and the business problem it solves.

## Step 6: Check for User Input on Blockers

After gathering data, check if the user provided any text after the command invocation. If they described blockers or issues, include them in the Blockers section.

## Step 7: Output the Comprehensive Activity Log

**Before** generating the standup summary, output a full, exhaustive list of everything that was done during the time window. This is raw material the user can mine from when manually editing the standup update — so err on the side of including too much, not too little.

Structure it under a clearly labeled section (plain text, no markdown headers — e.g., `=== Comprehensive Activity Log ===` or `--- Everything I did ---`). Include:

- **Every commit** found in Step 3, grouped by repo, with: short hash, subject, branch(es) it appears on, and relative time. Do not collapse or summarize — list each commit individually.
- **All uncommitted, staged, untracked, and unpushed work** from Step 3b — list the files changed per repo and a one-line sense of what's in flight. Apply the lockfile-only filter from Step 3b. If there's extensive uncommitted work, flag it prominently so it can be summarized in the standup itself.
- **Every PR** touched (authored, updated, reviewed, commented on, merged), with: repo, number, title, state, URL.
- **Every GitHub event** of note from Step 4 (reviews submitted, issue comments, etc.).
- **Every distinct Jira ticket** referenced, with ticket ID and the best-guess title from context.
- **Branch work** — any branches created or pushed, even if commits are few.
- **Cross-repo threads** — note when work in one repo supports work in another.

Include ticket IDs (e.g., PAYM-12821) here since this is for the user's own reference, not the public standup. Keep this section dense and information-rich; it does NOT need to be conversational or polished.

After this section, output a visual separator (e.g., a blank line plus `=== Standup Summary ===`) and then proceed to the summary in Step 8.

## Step 8: Generate the Standup Write-up

Write a standup update that sounds like a person talking to their team — natural, conversational, concise. Not a formatted report.

**Structure:**
- **3-5 top-level bullets max** for major themes of work — if you have more, merge related items
- Sub-bullets for details when a theme has multiple pieces (don't force sub-bullets if unnecessary)
- Mention upcoming context when relevant (e.g., "I'll present it Thursday", "waiting on review")
- "Today:" section — direct, no markdown header
- **No "Blockers:" section** unless there are actual blockers. Just omit it entirely if none.

**Tone:**
- Write like you're speaking at standup, not filling out a form
- Use first person naturally ("I'll", "took another crack at", "got it working")
- Group related work by Jira ticket, not mechanically by repo
- It's okay to be informal — "took another crack at X", "it's better but not perfect"
- Mention what matters to the team: upcoming demos, things that are close to done, things you're iterating on

## Formatting Rules

- **MUST NOT** reference tickets by their IDs (e.g., PAYM-12821, FOLIO-123) — reference by title/summary instead
- **MUST** keep the entire update brief — speakers get 30-50 seconds (up to 1 min max). Default to concise; expand only if the user explicitly asks
- **SHOULD** group related commits into coherent narrative bullets, not one bullet per commit
- **SHOULD** mention which repo(s) or area work was done in when it adds clarity
- **SHOULD NOT** shy away from technical details when the work itself is technical — just keep it concise
- **DO NOT** include minor changes to logs, configs, or tooling unless they're significant
- **DO NOT** use markdown headers (`##`) — just plain text with bullets

## Example Output

```
- Authorization widget for the reservation drawer — got the multi-repo changes across mfd-common and mfd-folio working, PRs are up and CI is green
  - Leandro — this touches the payment form component you own, would appreciate a review
- VCC manual import UX improvements — updated the import flow to show validation errors inline instead of in a modal
- Took another crack at the ai-workspace repo tooling, added a new repo migration script and integration tests

Today:
- Address review comments on the auth widget PRs
- Start on the booking engine date picker fix
```

## Notes

- The time window logic ensures we always look back to the most recent 9AM EST boundary (or to the specified day/N days back)
- Common usage patterns:
  - **Normal day (Tue–Fri):** `/write-standup-info` (defaults to previous 9AM)
  - **Monday:** `/write-standup-info friday` (covers Friday 9AM through the weekend)
  - **Tuesday after holiday Monday:** `/write-standup-info thursday` or `/write-standup-info friday` (covers since that day)
- The first token is checked for a day name or number; remaining text is parsed for blockers (e.g., `/write-standup-info friday blocked on API access`)
- Adapt the header accordingly: "What I did yesterday" for 1-day, "What I did since Friday" for friday, etc. Use the **day name** of the cutoff date for clarity.
- Keep it conversational but professional — this is for a team standup meeting
- Don't be overly detailed — hit the highlights that matter to the team
