---
name: write-standup-info-async
description: Generate an async standup write-up with linked Jira tickets, PRs, and Slack threads
argument-hint: "[day-name] [blockers...] — e.g. friday, thursday"
tools: Bash(git log:*), Bash(git status:*), Bash(git branch:*), Bash(git for-each-ref:*), Bash(gh api:*), Bash(gh pr list:*), Bash(gh pr view:*), Bash(date:*), Bash(if:*), Bash(cat:*), Bash(grep:*), Bash(find:*), Bash(ls:*), Bash(cd:*), Bash(for:*), Bash(while:*), Bash(stat:*), Bash(curl:*), Read, Grep, Glob, AskUserQuestion
---

## Command Overview

This command generates a concise async standup update based on git commits and GitHub activity across all locally selected repositories since a configurable 9AM EST boundary. Unlike the verbal standup variant (`/write-standup-info`), this variant formats output for written/async consumption — ticket titles are hyperlinked to Jira, PRs are linked, and Slack threads are linked where relevant.

### Optional Argument: Start Day

The user can optionally specify a **day name** — the cutoff becomes **9AM EST on that day**:

- `/write-standup-info-async` — default: since the previous 9AM EST
- `/write-standup-info-async friday` — since **Friday 9AM EST** (use on **Mondays** to cover Fri–Sun)
- `/write-standup-info-async thursday` — since **Thursday 9AM EST** (use on **Tuesdays after a holiday Monday** to cover Thu–Mon)

The user can also pass a **number** of days back instead:

- `/write-standup-info-async 3` — look back 3 days to 9AM EST

Any text after the day name or number is treated as blocker/context input (e.g., `/write-standup-info-async friday blocked on API access`).

**Parsing rules for the first token:**
1. If it matches a day name (monday, tuesday, wednesday, thursday, friday, saturday, sunday — case-insensitive, abbreviations like mon/tue/fri also accepted): use 9AM EST on the most recent past occurrence of that day as the cutoff.
2. If it's a positive integer: use it as days-back from today.
3. If it's anything else or absent: default to previous 9AM EST (1 day back).

### How Arguments Are Passed

When the user invokes this skill with arguments (e.g., `/write-standup-info-async friday` or `/write-standup-info-async 3 blocked on X`), the arguments appear at the very end of this prompt as `ARGUMENTS: <value>`. Look for the `ARGUMENTS:` line at the bottom of this entire prompt to find the user's input. If no `ARGUMENTS:` line is present, use default behavior (1 day back).

## Setup: Load User Config

Before doing anything else, read the `.env` file at the repository root to obtain the following user-specific values:
- `full_name` — the user's full name (used to filter git commits by author)
- `email` — the user's email address (used to filter git commits by author)
- `github_username` — the user's GitHub username (used to query GitHub activity)
- `slack_webhook_url` — Slack incoming webhook URL for posting to `#squad_payment_proc`

If `.env` does not exist, inform the user they need to create it (see `.env.example` for the template) and stop.

If `slack_webhook_url` is empty or missing, the command will still generate the standup but will skip the Slack posting step (copy-paste mode only).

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

## Step 5: Extract Jira Ticket IDs

Scan all commit messages, branch names, and PR titles for Jira ticket IDs (patterns like `PAYM-12345`, `FOLIO-678`, `COMMON-999`, etc.).

For each ticket ID found, construct the Jira URL: `https://cloudbeds.atlassian.net/browse/<TICKET-ID>`

The ticket title should be used as the link text wherever possible. To get the ticket title, check:
1. The PR title (often contains the ticket title)
2. The branch name (sometimes descriptive)
3. The commit message (may contain a summary)

If the actual Jira ticket title is unclear from git/PR data, use the best description available from the commit/PR context.

## Step 6: Analyze the Work

From the commits, PRs, and GitHub activity, determine:
- What specific features, fixes, or improvements were made
- Any testing or documentation work completed
- Any refactoring or technical debt addressed
- Cross-repo work patterns (e.g., changes in mfd-common that support work in mfd-payments)

**Prioritize Jira tickets.** The standup should be organized around tickets, not repos or commits. If a commit references a Jira key (in the branch name, commit message, or PR title), that ticket is the organizing unit. Group commits by ticket, not by repo. Work that doesn't map to a ticket goes at the end.

**Identify developer relevance.** Read `.claude/squad-members.md` for the list of squad members. For each item, check if it directly involves or affects another squad member — e.g., you reviewed their PR, your change depends on their work, you're blocked on something they own, or you collaborated on it. If so, put their name at the start of the bullet to draw their attention during standup (e.g., "Leandro — reviewed your auth widget PR, left a couple of comments"). **Only use names that appear in `.claude/squad-members.md`** — do not guess or invent names.

**Focus on features, architectural changes, and major bug fixes — this is what people care about.** Technical work (e.g., adding feature flag override capabilities, refactoring architecture, infrastructure changes) is absolutely worth mentioning — describe both the technical capability added and the business problem it solves.

## Step 7: Check for User Input on Blockers/Next

After gathering data, check if the user provided any text after the command invocation. If they described blockers, next steps, or additional context, incorporate it into the output.

## Step 8: Output the Comprehensive Activity Log

**Before** generating the async standup summary, output a full, exhaustive list of everything that was done during the time window. This is raw material the user can mine from when manually editing the standup update — so err on the side of including too much, not too little.

Structure it under a clearly labeled section (plain text, not Slack mrkdwn — e.g., `=== Comprehensive Activity Log ===` or `--- Everything I did ---`). This section is for the user's own consumption, NOT for posting to Slack. Include:

- **Every commit** found in Step 3, grouped by repo, with: short hash, subject, branch(es) it appears on, and relative time. Do not collapse or summarize — list each commit individually.
- **All uncommitted, staged, untracked, and unpushed work** from Step 3b — list the files changed per repo and a one-line sense of what's in flight. Apply the lockfile-only filter from Step 3b. If there's extensive uncommitted work, flag it prominently so it can be summarized in the Slack-posted standup itself.
- **Every PR** touched (authored, updated, reviewed, commented on, merged), with: repo, number, title, state, URL.
- **Every GitHub event** of note from Step 4 (reviews submitted, issue comments, etc.).
- **Every distinct Jira ticket** referenced, with ticket ID, best-guess title, and the Jira URL.
- **Branch work** — any branches created or pushed, even if commits are few.
- **Cross-repo threads** — note when work in one repo supports work in another.

Ticket IDs and raw URLs are fine here (no need for Slack mrkdwn hyperlink syntax) — this section is not copy-pasted to Slack.

After this section, output a visual separator (e.g., a blank line plus `=== Standup Summary (for Slack) ===`) and then proceed to the Slack-formatted summary below. Only the summary section (from the separator down) is what gets reviewed in Step 9 and posted in Step 10.

## Step 9: Generate the Async Standup Write-up

The output MUST use **Slack mrkdwn format** so it can be directly copy-pasted into Slack. Slack mrkdwn differs from standard markdown:
- Links: `<url|display text>` (NOT `[display text](url)`)
- Bold: `*bold*` (NOT `**bold**`)
- Italic: `_italic_` (NOT `*italic*`)
- Bulleted lists: `- ` or `• ` both work
- No heading syntax — use `*bold*` for section labels

Create a standup update following this format:

```
- <https://cloudbeds.atlassian.net/browse/TICKET-ID|Ticket title> brief status - <https://github.com/cloudbeds/repo/pull/number|PR>
  - Sub-detail if needed
  - Sub-detail if needed
- Non-ticket work description
- Another item

*Next:*
- What's planned next
- Another planned item
```

**Key formatting rules for async output:**
- Jira tickets MUST be hyperlinked using Slack format: `<https://cloudbeds.atlassian.net/browse/TICKET-ID|Ticket title>`
- PRs MUST be hyperlinked: `<https://github.com/cloudbeds/repo/pull/number|PR>` or `<url|PR #number>`
- Slack threads, if referenced in commits/PRs, should be hyperlinked: `<slack-url|this issue>` or `<slack-url|discussion>`
- Use sub-bullets for details within a ticket's work (completions, edge cases found, etc.)
- The "Next:" section uses a bold label (`*Next:*`), followed by bullet points
- No "Blockers:" section unless there are actual blockers — just omit it if none

## Formatting Rules

- **MUST** output in Slack mrkdwn format — the output should be directly copy-pasteable into a Slack message
- **MUST** hyperlink Jira ticket titles using `<url|text>` Slack link syntax
- **MUST** hyperlink PR references using `<url|text>` Slack link syntax
- **SHOULD** create a point-form list, but keep it readable and concise
- **MAY** combine related commits into single bullet points
- **SHOULD** describe work in terms of both the technical change and the problem it solves — the audience is primarily engineers and an engineering manager, not product stakeholders
- **SHOULD NOT** shy away from technical details when the work itself is technical (architecture, infrastructure, tooling) — just keep it concise
- **SHOULD** mention which repo(s) work was done in when it adds clarity, but don't be pedantic about it
- **DO NOT** include minor changes to logs, configs, or tooling unless they're significant
- **MUST NOT** use bare ticket IDs without links — always wrap in a Slack hyperlink

## Example Output

```
- <https://cloudbeds.atlassian.net/browse/PAYM-15355|Add error reporting for payment processing errors> is code complete - <https://github.com/cloudbeds/payment-sdk-workspaces/pull/404|PR>
  - Fixed <https://cloudbeds.slack.com/archives/C04TETL4YE8/p1773765183948069|this issue> with creating a payment when CVV is optional - <https://github.com/cloudbeds/payment-sdk-workspaces/pull/406|PR>
- <https://cloudbeds.atlassian.net/browse/PAYM-15339|Migrated the rest of PBL to v3 endpoints>
- Working on setting up a "more parallel" Claude Code workflow

*Next:*
- Test PBL migration work
- Test and merge payment processing errors code work
- <https://cloudbeds.atlassian.net/browse/PAYM-15357|Add default handling for all errors, to Payment SDK>
```

## Step 10: Review with User (MANDATORY — NEVER SKIP)

**THIS STEP IS ABSOLUTELY MANDATORY. NEVER post to Slack without completing this step.**

1. Display the generated standup message to the user in a code block so they can see exactly what will be posted.
2. Ask the user to review the message. Explicitly offer:
   - "Would you like to edit anything before posting?"
   - "If you'd like to make changes, just tell me what to change or paste the edited version."
3. If the user requests edits, apply them and show the updated message again.
4. Repeat until the user explicitly confirms the message is ready.
5. Only after the user gives clear, explicit confirmation (e.g., "looks good", "post it", "send it", "yes") should you proceed to Step 11.

**If the user says "no", "cancel", "don't post", or anything indicating they don't want to post, STOP. Do not post.**

## Step 11: Post to Slack

Only execute this step after receiving explicit user confirmation in Step 10.

If `slack_webhook_url` is empty or missing from `.env`:
- Inform the user the message is ready for manual copy-paste (it's already in Slack mrkdwn format)
- Tell them to add a webhook URL to `.env` to enable auto-posting in future
- STOP here

If `slack_webhook_url` is present, post the message using:
```bash
curl -X POST -H 'Content-type: application/json' \
  --data '{"text":"<the standup message>"}' \
  "<slack_webhook_url>"
```

After posting:
- Check the curl response for success (should return `ok`)
- If successful, confirm to the user: "Posted to #squad_payment_proc"
- If failed, show the error and provide the message for manual copy-paste

## Notes

- The time window logic ensures we always look back to the most recent 9AM EST boundary (or to the specified day/N days back)
- Common usage patterns:
  - **Normal day (Tue–Fri):** `/write-standup-info-async` (defaults to previous 9AM)
  - **Monday:** `/write-standup-info-async friday` (covers Friday 9AM through the weekend)
  - **Tuesday after holiday Monday:** `/write-standup-info-async thursday` or `/write-standup-info-async friday`
- The first token is checked for a day name or number; remaining text is parsed for blockers (e.g., `/write-standup-info-async friday blocked on API access`)
- Keep it concise — same brevity as the verbal standup, just with links added
- Don't be overly detailed — hit the highlights that matter to the team
- **NEVER post to Slack without showing the user the message first and getting explicit confirmation**
