---
category: reporting
description: Generate a daily morning standup write-up based on recent work across all selected repos
allowed-tools: Bash(git log:*), Bash(git status:*), Bash(git branch:*), Bash(git for-each-ref:*), Bash(gh api:*), Bash(gh pr list:*), Bash(gh pr view:*), Bash(date:*), Bash(if:*), Bash(cat:*), Bash(grep:*), Bash(find:*), Bash(ls:*), Bash(cd:*), Bash(for:*), Bash(while:*), Bash(stat:*), Read, Grep, Glob
---

## Command Overview

This command generates a concise standup update based on git commits and GitHub activity across all locally selected repositories since the previous 9AM EST.

## Setup: Load User Config

Before doing anything else, read the `.env` file at the repository root to obtain the following user-specific values:
- `full_name` — the user's full name (used to filter git commits by author)
- `email` — the user's email address (used to filter git commits by author)
- `github_username` — the user's GitHub username (used to query GitHub activity)

If `.env` does not exist, inform the user they need to create it (see `.env.example` for the template) and stop.

Use these values as variables throughout the rest of this command. **Do not hardcode any personal information.**

## Step 1: Determine the Time Window

Calculate the "last 9AM EST" timestamp:
- If current time is >= 9AM EST today: use 9AM EST today
- If current time is < 9AM EST today: use 9AM EST yesterday

Use `TZ=America/New_York date` commands to calculate this timestamp for git and GitHub filtering.

Store the cutoff as both:
- A git-compatible timestamp string (for `--since`)
- An ISO 8601 timestamp (for GitHub API filtering)

## Step 2: Determine Which Repos to Scan

Read `.claude/selected-repos.txt` for the list of repository directory names.

For each repo in that list, check if the directory exists at the project root. Then check if it has been modified within the last 24 hours. Use `find <repo-dir> -maxdepth 3 -newer` (against a reference timestamp) or `stat` to determine recency. A repo qualifies if **any** tracked file or git ref was updated within the 24-hour window.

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

**Focus on features, architectural changes, and major bug fixes — this is what people care about.** Technical work (e.g., adding feature flag override capabilities, refactoring architecture, infrastructure changes) is absolutely worth mentioning — describe both the technical capability added and the business problem it solves.

## Step 6: Check for User Input on Blockers

After gathering data, check if the user provided any text after the command invocation. If they described blockers or issues, include them in the Blockers section.

## Step 7: Generate the Standup Write-up

Create a standup update following this format:

```
## What I did [yesterday/since last 9AM]:
- [Point form list of accomplishments]
- [Keep it readable but concise]
- [Focus on value delivered, not technical implementation details]
- [Group related work across repos into coherent bullet points]

## What I'm planning to do today:
[If you can deduce from branch names, commit messages, or open PRs: state it]
[If you cannot deduce: ask the user what they're planning and then write it up]

## Blockers:
[Check user input after command for blockers]
[Check git history for obvious blockers - e.g., repeated failed attempts, error messages in commits]
[Leave empty if no blockers - this is usually the case]
```

## Formatting Rules

- **MUST NOT** reference tickets by their IDs (e.g., PAYM-12821, FOLIO-123) — reference by title/summary instead
- **SHOULD** create a point-form list for section 1, but keep it readable and flowing
- **SHOULD** keep the entire update brief — speakers get 30-50 seconds (up to 1 min max)
- **MAY** combine related commits into single bullet points
- **SHOULD** describe work in terms of both the technical change and the problem it solves — the audience is primarily engineers and an engineering manager, not product stakeholders
- **SHOULD** mention Jira ticket titles (not IDs) when commits or PRs reference them, to give context on the broader effort
- **SHOULD NOT** shy away from technical details when the work itself is technical (architecture, infrastructure, tooling) — just keep it concise
- **SHOULD** mention which repo(s) work was done in when it adds clarity, but don't be pedantic about it
- **DO NOT** include minor changes to logs, configs, or tooling unless they're significant

## Example Output

```
## What I did yesterday:
- Made progress on webcomponent refactoring in payment-sdk — improved demo setup with Handlebars
  templating, fixed path resolution, and cleaned up demo file naming (merged PR #269)
- Enhanced Claude Code tooling with new agents for Atlassian/Jira ops and infrastructure work
  (merged PR #270)
- Started validation error handling improvements in mfd-payments — got the non-TokenEx properties
  working, passing validation errors properly to the onValidation callback
- Fixed a race condition in mfd-common's query cache that was causing stale data on the dashboard

## What I'm planning to do today:
- Implement validation error handling for TokenEx properties
- Continue the embedded Payment SDK work: integrating with the new terraform-configured server
  and modifying GitHub workflows to publish versions to S3

## Blockers:
None
```

## Notes

- The time window logic ensures we always look back to the most recent 9AM EST boundary
- If the user provides text after the command (e.g., `/write-standup-info I'm blocked on API access`), parse that for blockers
- Keep it conversational but professional — this is for a team standup meeting
- Don't be overly detailed — hit the highlights that matter to the team
