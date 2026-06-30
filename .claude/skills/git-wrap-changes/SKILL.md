---
name: git-wrap-changes
description: Organize all uncommitted changes across repos, commit each file individually with good messages, push, and create PRs
argument-hint: "[all|parent-only] [commits-only] — 'all' includes repos/ without prompting, 'parent-only' skips repos/, 'commits-only' skips branch creation and PRs"
tools: Bash(git *), Bash(gh *), Bash(ls *), Bash(cat *), Bash(find *), Bash(cd *), Bash(for *), Bash(if *), Read, Grep, Glob, AskUserQuestion
---

## Overview

Wrap up uncommitted changes in the top-level workspace repo. By default, only the top-level repo is processed automatically. For each repo under `repos/` that has changes, the user is asked whether to include it. Pass the `all` argument to skip prompts and process everything.

### Arguments

Check for an `ARGUMENTS:` line at the bottom of this prompt. Arguments can be combined (e.g., `all commits-only`).

**First argument (scope):**
- If `ARGUMENTS:` contains `all` → process all repos under `repos/` without asking
- If `ARGUMENTS:` contains `parent-only` → skip `repos/` entirely, only process the top-level repo
- Otherwise → prompt the user for each repo under `repos/` that has changes

**Second argument (mode):**
- If `ARGUMENTS:` contains `commits-only` → **stay on the current branch** in every repo (never create new branches) and **skip PR creation** (just push). This is useful when you want to commit and push changes to existing branches without the overhead of branch creation and PRs.

## Step 0: Survey All Changes

Run `git status --porcelain` in:
1. The top-level repo (the repo root where this skill lives)
2. Every repo under `repos/` that has uncommitted changes (check each directory that contains a `.git/`)

Build a map of **repository → list of changed files**. For the top-level repo, further split into:
- **`.claude/` changes** — these get their own branch
- **Other top-level changes** — handled separately

## Step 1: Handle `.claude/` Changes (Top-Level Repo)

**Normal mode:** These always go on a **new branch** created from the current branch.

1. Generate a descriptive branch name based on what changed (e.g., `claude/update-standup-skills`, `claude/add-ship-skill`). Keep it short and kebab-case with a `claude/` prefix.
2. Create and checkout the new branch: `git checkout -b <branch-name>`
3. For each changed file under `.claude/`:
   a. `git add <file>`
   b. Generate a commit message following the `/commit` skill conventions (see "Commit Message Rules" below)
   c. `git commit -m "<message>"`
4. `git push -u origin <branch-name>`
5. Create a PR using `gh pr create` (see "PR Creation" below)

**`commits-only` mode:** Stay on the current branch. Skip steps 1-2 (no branch creation). Commit each file (step 3), push (step 4), and skip PR creation (step 5).

## Step 2: Handle Other Top-Level Repo Changes

For changed files in the top-level repo that are NOT under `.claude/`:

**Normal mode:**
1. Check the current branch name. Evaluate whether it makes sense for these changes:
   - If on `main` or a branch whose name is clearly unrelated to the changes: **ask the user** to confirm a new branch name. Suggest one based on the changes.
   - If the branch name reasonably fits the changes: commit on the current branch.
2. For each changed file:
   a. `git add <file>`
   b. Generate a commit message
   c. `git commit -m "<message>"`
3. `git push -u origin <branch-name>`
4. **Only create a PR if the branch is NOT `main`.** If on `main`, just push — no PR needed since this is the top-level workspace repo and direct main commits are fine.

**`commits-only` mode:** Skip step 1 (stay on current branch, no branch creation). Commit each file (step 2), push (step 3), and skip PR creation (step 4).

## Step 3: Handle `repos/` Changes

**Default behavior:** For each repo under `repos/` that has changes, show the repo name and a brief summary of what changed (number of modified files, new files, etc.), then **ask the user**: "Include <repo-name>? (y/n)". Only proceed if they say yes. Skip if they say no.

**With `all` argument:** Process every repo with changes without asking.

For each repo that is being processed:

1. `cd` into the repo directory
2. Check if the repo has its own commit skill/command by looking for:
   - `<repo>/.claude/skills/commit/SKILL.md`
   - `<repo>/.claude/commands/commit.md`
   If found, **read it** and incorporate its commit message conventions (types, format, attribution rules, etc.) alongside this skill's process. This skill's one-file-at-a-time workflow still applies — the repo's commit skill only informs the message format.
3. Evaluate the current branch:
   - **Normal mode:** If on `main` or `dev` or a branch unrelated to the changes: **ask the user** for a branch name. Suggest one. If the branch name fits: commit on it.
   - **`commits-only` mode:** Stay on the current branch. Skip branch creation entirely.
4. For each changed file:
   a. `git add <file>`
   b. Generate a commit message (using repo-specific conventions if found)
   c. `git commit -m "<message>"`
5. `git push -u origin <branch-name>`
6. **Normal mode only:** Create a PR using `gh pr create`. **Skip in `commits-only` mode.**

## Commit Message Rules

Default format (used unless a repo-specific commit skill overrides it):

```
type: concise description
```

- **Max 100 characters** per line
- **Types:** `feat` | `fix` | `docs` | `style` | `refactor` | `test` | `chore` | `build` | `ci` | `perf` | `revert` | `claude`
- Use `claude` type for Claude Code configuration changes (skills, agents, settings)
- Focus on the **why**, not the **what**
- **Required co-authorship trailer:** Every commit must include the trailer. Use two `-m` flags:
  ```bash
  git commit -m "type: description" -m "Co-Authored-By: Claude <noreply@anthropic.com>"
  ```

## PR Creation

Use `gh pr create` with:
```bash
gh pr create --title "<short title>" --body "$(cat <<'EOF'
## Summary
- <bullet points describing changes>

## Test plan
- [ ] Review changes
EOF
)"
```

- PR title should be concise (under 70 characters)
- Group the individual commits into a coherent summary
- **Do NOT create a PR when on `main` in the top-level repo** — those are direct workspace commits

## Execution Order

1. `.claude/` changes first (cleanest separation)
2. Other top-level changes second
3. `repos/` changes last (one repo at a time)

After each repository is fully committed and pushed, report what was done before moving to the next.

## Important Rules

- **One file per commit** for modified files — never batch unrelated modified files into a single commit
- **New directories get one commit** — if a new untracked directory is being added, `git add` and commit the entire directory as a single commit (not one file at a time)
- **package.json + package-lock.json together** — if both are changed in the same repo, stage and commit them as a single commit
- **Always push** — every branch gets pushed after committing
- **Ask before creating branches** for non-`.claude/` changes when the current branch doesn't fit. For `.claude/` changes, just create the branch (no need to ask). In `commits-only` mode, never create branches — always use the current branch.
- **Check for repo-specific commit conventions** before committing in `repos/`
- **Show progress** — after each repo is done, summarize what was committed and where
- If there are no changes anywhere, just say so and stop

## Final Summary

After all changes are committed, pushed, and PRs created, display a full summary in this format:

```
## Wrap-up Summary

### <repo name> — `<branch-name>` → <PR link or "pushed to main" or "pushed (commits-only)">
- `abc1234` type: commit message one
- `def5678` type: commit message two
- `ghi9012` type: commit message three

### <another repo> — `<branch-name>` → <PR link or "pushed (commits-only)">
- `jkl3456` type: commit message
```

Rules for the summary:
- Group by repository, then by branch
- Show the short commit hash and full commit message for each commit
- Include the PR link if one was created, or note "pushed to main" / "pushed to dev" if no PR
- Keep it scannable — one line per commit, no extra prose
