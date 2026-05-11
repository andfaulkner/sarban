---
name: fix-pr-checks
description: >
  Diagnose and automatically fix failing CI checks on a GitHub PR. Runs a
  scripted first pass that auto-fixes lint, formatting, code style, lockfile
  sync, snapshots, and CSS lint, then uses Claude reasoning for remaining
  issues. Iterates: fix → commit → push → wait for checks → retry if needed
  (max 3 cycles). Suggest when the user mentions failing checks, red CI,
  broken build, PR checks not passing, or wants to fix a PR before merge.
  Also trigger on "fix checks", "CI failed", "make the build green", or as
  follow-up to cb:babysit-pr failure notifications.
allowed-tools:
  - Bash(gh pr view *)
  - Bash(gh pr checks *)
  - Bash(gh pr checkout *)
  - Bash(gh run view *)
  - Bash(gh run rerun *)
  - Bash(git *)
  - Bash(npm *)
  - Bash(yarn *)
  - Bash(pnpm *)
  - Bash(npx *)
  - Bash(php *)
  - Bash(composer *)
  - Bash(bash *)
argument-hint: <pr-url>
---

# Fix PR Checks

Two-layer approach with iterative retry:

1. **Scripted pass** — `scripts/fix-pr-checks.sh` auto-fixes mechanical issues
2. **Claude pass** — reason about type errors, test failures, build errors
3. **Verify** — push, wait for checks, retry if still failing (max 3 cycles)

**Input:** `$ARGUMENTS` — PR URL, `owner/repo#N`, or just a PR number.

---

## Step 1: Setup

Parse `$ARGUMENTS` to extract `OWNER/REPO` and `PR_NUMBER`. If only a number,
derive repo from `git remote get-url origin`.

Navigate to the repo using the bundled script:
```
REPO_DIR=$(bash "<skill-dir>/scripts/navigate-to-repo.sh" "<OWNER/REPO>")
cd "$REPO_DIR"
```

Checkout the PR branch:
```
gh pr checkout <PR_NUMBER>
git pull --ff-only
```

---

## Step 2: Fix Loop (max 3 iterations)

Track `ITERATION=1` and `PREV_FAILING=""`. On each iteration:

### 2a: Run scripted first pass

```
bash "<skill-dir>/scripts/fix-pr-checks.sh" "<PR_URL>" --json
```

Parse the JSON output. Key fields per failure:
- `category` — what kind of failure
- `fix_applied` — whether the script auto-fixed it
- `suggested_commit_msg` — ready-to-use commit message
- `diagnosis` — affected files, error summaries for Claude

If no checks are failing, skip to Step 3.

### 2b: Commit script auto-fixes

For each failure where `fix_applied: true`, commit using `suggested_commit_msg`.
Group same-category fixes into one commit.

### 2c: Claude reasoning fixes

For each failure where `fix_applied: false` and category is not `infrastructure`:

1. Read `diagnosis.affected_files` from the JSON
2. Read those source files
3. Fix based on category:
   - **typescript** — fix type mismatches, missing properties
   - **test_failure** — fix the test or the source code
   - **build** — fix imports, missing exports
   - **phpstan** — fix type annotations, null checks
   - **translations** — invoke `/cb-mfe:add-mfe-translations`
   - **security** — report to user, do not auto-fix
   - **unknown** — re-run script with `--verbose`, diagnose from logs
4. Commit each logical fix: `fix(<scope>): <description>`

For `infrastructure` failures: offer to re-run with
`gh run rerun <run_id> --failed --repo <OWNER/REPO>`.

### 2d: Push and wait for checks

```
bash "<skill-dir>/scripts/push-and-wait.sh" <PR_NUMBER> <OWNER/REPO>
```

Parse the JSON output. If `status: "pass"` → go to Step 3.

### 2e: Evaluate retry

If `status: "fail"`:
- Extract failing check names from the response
- If same checks are failing as last iteration (`PREV_FAILING`), the fix
  didn't work — report to user and stop
- If different checks are failing, or this is iteration 1-2, update
  `PREV_FAILING` and loop back to 2a
- If `ITERATION >= 3`, stop and report remaining failures

Increment `ITERATION`.

---

## Step 3: Report

Print a summary of what was fixed, what was pushed, and what (if anything)
still needs attention. Keep it concise — category, check name, outcome.

---

## Rules

- One commit per fix category — don't mix lint with test fixes
- Never force push
- Read files before editing
- Only touch files related to failing checks
- Infrastructure failures → re-run, never code fixes
- Security issues → report, never auto-fix
- Max 3 fix-push-verify cycles
