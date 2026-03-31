---
category: git
description: Create a pull request from the current branch with auto-generated description
allowed-tools: Bash(git status:*), Bash(git log:*), Bash(git diff:*), Bash(git push:*), Bash(git rev-parse:*), Bash(gh pr create:*), Bash(gh pr view:*)
---

## Instructions

Create a pull request from the current branch to main with an auto-generated description.

1. **Check branch status and analyze changes** (run in parallel where possible)
   - `git status` - ensure all changes are committed; if on main, inform the user and stop
   - `git rev-parse --abbrev-ref HEAD` - get current branch name
   - `git log main..HEAD --oneline` - commits in this branch
   - `git diff main...HEAD --stat` - changed files summary
   - `git diff main...HEAD` - detailed changes (read selectively if large)

2. **Push if needed**
   - Run `git push origin <current_branch_name>` (safe; no-ops if already up to date)

3. **Generate PR title and description**

   **Title format:**
   - If only one package changed, prefix with `[PKG]` (e.g. `[PEW]`, `[SDK]`)
   - If a Jira ticket is referenced, include it: `[PEW] PAYM-15184: Description`
   - Keep concise. May add `etc` at the end for refactor PRs with many small changes.

   **Body format** (generate directly as concise - no verbose-then-simplify):
   - **Summary**: 1-2 sentences on what and why
   - **Changes**: 3-5 key bullets max
   - **Testing**: Brief, actionable test plan (not just a list of changes). Exclude for docs-only PRs.
   - **Links**: Jira tickets as bullet links:
     ```
     - [PAYM-15184](https://cloudbeds.atlassian.net/browse/PAYM-15184)
     - Parent epic: [PAYM-12821](https://cloudbeds.atlassian.net/browse/PAYM-12821)
     ```

   If the argument after the colon at the end of this command is VERBOSE (or a variant: verbose, --verbose, -v), make the description more detailed instead of concise.

4. **Create the PR**
   ```
   gh pr create --title "<title>" --body "<body>" --base main
   ```

5. **Output the PR URL.**

## Rules

- Don't ask the user if they want to commit uncommitted changes.
- If already on main branch, inform the user and stop.
- Keep the description professional and concise - focus on what changed and why.
- NEVER include "Generated with Claude Code" or similar tags.
- NEVER mention a TODO list file change unless it's the only change in the PR.
- Ensure Jira ticket links are present if any were found.

