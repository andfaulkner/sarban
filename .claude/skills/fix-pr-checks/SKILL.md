---
name: fix-pr-checks
description: >
  Diagnose and automatically fix failing CI checks on a GitHub PR. Runs a
  scripted first pass that auto-fixes lint, formatting, code style, lockfile
  sync, and other mechanical failures, then uses Claude reasoning for the
  remaining issues (type errors, test failures, build errors). Accepts a PR
  URL or shorthand. Suggest when the user mentions failing checks, red CI,
  broken build, PR checks not passing, wants to fix a PR before merge, or
  as a follow-up to cb:babysit-pr failure notifications. Also trigger when
  the user says "fix checks", "checks are failing", "CI failed", "make the
  build green", or "why is my PR failing".
allowed-tools:
  - Bash(gh pr view *)
  - Bash(gh pr checks *)
  - Bash(gh pr checkout *)
  - Bash(gh run view *)
  - Bash(gh run rerun *)
  - Bash(git *)
  - Bash(npm run *)
  - Bash(yarn *)
  - Bash(pnpm *)
  - Bash(npx *)
  - Bash(php *)
  - Bash(composer *)
argument-hint: <pr-url> [--watch]
---

# Fix PR Checks

Diagnose and fix failing CI checks on a GitHub PR. Two-layer approach:

1. **Scripted first pass** — the bundled `scripts/fix-pr-checks.sh` handles
   mechanical fixes instantly (lint, formatting, code style, lockfile sync)
2. **Claude reasoning pass** — for anything the script can't auto-fix
   (type errors, test failures, build errors), read the diagnosis and fix
   using code understanding

**Input:** `$ARGUMENTS` — a GitHub PR URL, shorthand like `owner/repo#123`,
or just a PR number if already inside the repo.

---

## Step 0: Parse Arguments

Extract from `$ARGUMENTS`:
- **PR URL** (required): `https://github.com/org/repo/pull/123` or `org/repo#123`
- **`--watch`** (optional): after fixing, wait for checks to re-run

Derive `OWNER/REPO` and `PR_NUMBER`.

If the user provided only a PR number and you're inside a git repo, derive
the repo from `git remote get-url origin`.

---

## Step 1: Navigate to the Correct Repo

1. Check the current directory's git remote:
   ```bash
   git remote get-url origin 2>/dev/null
   ```
2. If it matches the PR's repo, stay here.
3. Otherwise, look for the repo in common locations:
   - `./repos/<repo-name>/` (ai-workspace layout)
   - `./<repo-name>/`
   - Parent directory siblings
4. If found, `cd` into it. If not, clone it:
   ```bash
   gh repo clone <owner/repo>
   cd <repo-name>
   ```

---

## Step 2: Checkout the PR Branch

```bash
gh pr checkout <PR_NUMBER>
```

Pull latest to make sure we have the current state:
```bash
git pull --ff-only
```

---

## Step 3: Run the Scripted First Pass

Run the bundled script from the skill's directory. The script path is
relative to this SKILL.md file:

```bash
bash "<skill-dir>/scripts/fix-pr-checks.sh" "<PR_URL>" --json
```

The script outputs a JSON report. Parse it and store the result.

If the script exits non-zero, it will still print an error message — read
it and report to the user.

---

## Step 4: Process Script Results

Read the JSON output. It contains:

```json
{
  "pr": { "url": "...", "repo": "...", "number": 42, "branch": "...", "head_sha": "..." },
  "checks": { "total": 5, "passing": 3, "failing": 2, "pending": 0 },
  "failures": [
    {
      "check_name": "lint",
      "run_id": "12345",
      "category": "lint|formatting|php_codestyle|lockfile|typescript|test_failure|build|infrastructure|translations|phpstan|security|unknown",
      "auto_fixable": true,
      "fix_applied": true,
      "fix_description": "Ran lint:fix — auto-fixed lint violations",
      "files_modified": ["src/file.tsx"],
      "diagnosis": {}
    }
  ],
  "actions_taken": ["..."],
  "needs_attention": ["..."]
}
```

### 4a: Commit auto-fixes

For each failure where `fix_applied: true`:

1. Verify the staged changes look correct (quick scan of `git diff --cached`)
2. Commit with a clear message:
   ```
   fix: auto-fix <category> violations
   ```
3. Group related auto-fixes into a single commit when they're from the same
   category (e.g., all lint fixes in one commit, all formatting in another)

### 4b: Handle failures needing Claude reasoning

For each failure where `fix_applied: false` and `category` is NOT
`infrastructure`:

1. Read the `diagnosis` object — it contains affected files, error summaries,
   and extracted details
2. Read each affected file to understand the context
3. Apply a fix based on the error:

   | Category | Approach |
   |---|---|
   | `typescript` | Read the TS error messages and fix type mismatches, missing properties, etc. |
   | `test_failure` | Read failing test files + source files. Fix the test or the code depending on what's wrong |
   | `build` | Read build error, fix import/export issues, missing dependencies |
   | `phpstan` | Read PHPStan errors and fix type annotations, null checks, etc. |
   | `translations` | Invoke `/cb-mfe:add-mfe-translations` to add missing keys |
   | `security` | Report to user — security fixes need human review |
   | `unknown` | Read the raw logs (re-run script with `--verbose`), diagnose manually |

4. Commit each logical fix separately:
   ```
   fix(<scope>): <what was fixed>
   ```

### 4c: Handle infrastructure failures

For failures with `category: infrastructure`:

1. Do NOT attempt to fix code — these are CI environment issues
2. Offer to re-run the failed jobs:
   ```bash
   gh run rerun <run_id> --failed --repo <OWNER/REPO>
   ```
3. Report to the user that this appears to be an infrastructure flake

---

## Step 5: Push Fixes

After all commits are made:

```bash
git push
```

---

## Step 6: Wait for Re-checks (if --watch)

If the user passed `--watch` or asked to verify:

```bash
gh pr checks <PR_NUMBER> --repo <OWNER/REPO> --watch --fail-fast
```

If checks fail again:
- If it's a NEW failure (different check), go back to Step 3
- If it's the SAME failure, report to the user that the fix didn't work
- Max 2 retry cycles to avoid infinite loops

---

## Step 7: Report Summary

Print a clear summary:

```
## PR Check Fix Summary

PR: <url>
Branch: <branch>

### Auto-fixed (scripted)
- [lint] Ran lint:fix — 3 violations resolved
- [formatting] Ran biome format — 2 files reformatted

### Fixed (Claude reasoning)
- [typescript] Fixed type error in PaymentForm.tsx — added missing `amount` prop

### Infrastructure (re-run requested)
- [integration-tests] Docker container timeout — re-ran failed jobs

### Still failing (needs human attention)
- [security] npm audit found 2 high-severity vulnerabilities

Commits: 3 new commits pushed
```

---

## Rules

- **One commit per fix category** — don't mix lint fixes with test fixes
- **Never force push** — always use `git push`
- **Read before editing** — always read files before modifying them
- **Don't fix what's not broken** — only touch files related to failing checks
- **Infrastructure failures are never code fixes** — only re-run
- **Max 2 retry cycles** — don't loop forever on persistent failures
- **Security issues get reported, not auto-fixed** — they need human review
- **Always quote variables** in shell commands
