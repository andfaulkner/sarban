# Skill Plan: fix-pr-checks

## What This Skill Does

Diagnoses and automatically fixes failing CI checks on a GitHub PR. Takes a PR URL, fetches all check statuses, reads failure logs, and applies automated fixes for common failure categories. For failures it can't auto-fix, it provides structured diagnosis to minimize human debugging time.

## Why This Skill Exists (Differentiation from Neighbors)

| Existing Skill | What It Does | Gap This Skill Fills |
|---|---|---|
| `cb:babysit-pr` | **Monitors** PRs on a cron loop, categorizes failures, notifies via Slack. Never modifies code. | babysit-pr watches; this skill **acts**. babysit-pr could invoke this skill when it detects a code failure. |
| `cb:address-review` | Full PR remediation: CI failures + merge conflicts + review comments. Analyzes logs and fixes code via Claude reasoning. | address-review is a comprehensive orchestrator that uses Claude's judgment for each fix. This skill adds a **scripted first pass** — deterministic, instant fixes for known patterns before Claude needs to reason about anything. |
| `cb:build-fix` (plugin) | Quick targeted fix for build/type errors. | build-fix is narrow (build errors only). This skill covers the full spectrum of CI checks and adds a scripted automation layer. |

The core value proposition: **a script that parses CI output and applies deterministic fixes in seconds**, reducing the number of issues that require Claude's reasoning. Think of it as a preprocessor — it handles the mechanical stuff so Claude (and the developer) can focus on the interesting failures.

## Architecture

```
fix-pr-checks/
├── SKILL.md                    # Orchestration instructions for Claude
└── scripts/
    └── fix-pr-checks.sh        # Bash script that does the heavy lifting
```

The skill has two layers:

1. **`scripts/fix-pr-checks.sh`** — A standalone bash script that:
   - Fetches PR check statuses via `gh`
   - Downloads failure logs for each failing check
   - Pattern-matches against a library of known failure types
   - Applies automated fixes where possible
   - Outputs a structured JSON report of what it found, what it fixed, and what needs human/Claude attention

2. **`SKILL.md`** — Instructions for Claude to:
   - Run the script and parse its output
   - For issues the script couldn't auto-fix, apply Claude-level reasoning
   - Commit fixes, push, and optionally wait for re-checks
   - Provide a final summary

## The Script: `fix-pr-checks.sh`

### Interface

```bash
./fix-pr-checks.sh <pr-url> [--dry-run] [--json] [--verbose]
```

- `--dry-run`: Report what would be fixed without making changes
- `--json`: Output structured JSON instead of human-readable text
- `--verbose`: Include full log excerpts in the report

### Output Format (JSON mode)

```json
{
  "pr": {
    "url": "https://github.com/cloudbeds/mfd-payments/pull/42",
    "repo": "cloudbeds/mfd-payments",
    "number": 42,
    "branch": "feat/PAYM-1234-add-widget",
    "head_sha": "abc123"
  },
  "checks": {
    "total": 5,
    "passing": 3,
    "failing": 2,
    "pending": 0
  },
  "failures": [
    {
      "check_name": "lint",
      "run_id": "12345",
      "category": "lint",
      "auto_fixable": true,
      "fix_applied": true,
      "fix_description": "Ran `npm run lint -- --fix` — resolved 3 ESLint violations",
      "files_modified": ["src/components/Widget.tsx", "src/hooks/useWidget.ts"]
    },
    {
      "check_name": "unit-tests",
      "run_id": "12346",
      "category": "test_failure",
      "auto_fixable": false,
      "fix_applied": false,
      "diagnosis": {
        "failing_tests": ["Widget.test.tsx > renders payment form"],
        "error_summary": "TypeError: Cannot read properties of undefined (reading 'amount')",
        "likely_cause": "Missing mock for usePaymentContext hook",
        "relevant_files": ["src/components/__tests__/Widget.test.tsx"]
      }
    }
  ],
  "actions_taken": [
    "Applied ESLint auto-fix (3 violations)",
    "Staged modified files"
  ],
  "needs_attention": [
    "unit-tests: test assertion failure in Widget.test.tsx — likely needs mock update"
  ]
}
```

### Failure Categories and Auto-Fix Library

This is the heart of the script. Each category has: detection patterns (regex against log output), an auto-fix action (or null if not automatable), and a diagnostic extractor.

#### Category 1: Lint Errors (auto-fixable)

**Detection patterns:**
```
- "eslint" + ("error" | "warning")
- "Run `npm run lint`" / "lint failed"
- ESLint rule IDs like "@typescript-eslint/no-unused-vars"
- "X errors? and Y warnings? potentially fixable with the `--fix` option"
```

**Auto-fix:**
```bash
# Detect package manager
if [ -f "yarn.lock" ]; then PM="yarn"; elif [ -f "pnpm-lock.yaml" ]; then PM="pnpm"; else PM="npm"; fi

# Try the project's lint:fix script first
if jq -e '.scripts["lint:fix"]' package.json > /dev/null 2>&1; then
  $PM run lint:fix
elif jq -e '.scripts["lint"]' package.json > /dev/null 2>&1; then
  $PM run lint -- --fix
fi
```

**Diagnostic extraction:** Parse ESLint output for rule IDs, file paths, and line numbers.

#### Category 2: Formatting (auto-fixable)

**Detection patterns:**
```
- "prettier" + ("error" | "check failed")
- "biome" + ("format" | "error" | "check")
- "dprint" + ("check" | "error")
- "Code style issues found"
- "Run Prettier to fix" / "Run `biome format`"
- "format:check" / "format:verify"
- "Formatting issues found"
```

**Auto-fix:**
```bash
# Strategy: use the project's own format script first (tool-agnostic),
# then fall back to detecting the specific formatter from config files.

if jq -e '.scripts["format"]' package.json > /dev/null 2>&1; then
  $PM run format
elif jq -e '.scripts["format:fix"]' package.json > /dev/null 2>&1; then
  $PM run format:fix
elif jq -e '.scripts["format:write"]' package.json > /dev/null 2>&1; then
  $PM run format:write
else
  # Detect formatter from config files / devDependencies
  if [ -f "biome.json" ] || [ -f "biome.jsonc" ] || jq -e '.devDependencies["@biomejs/biome"]' package.json > /dev/null 2>&1; then
    npx @biomejs/biome format --write .
  elif [ -f ".prettierrc" ] || [ -f ".prettierrc.json" ] || [ -f "prettier.config.js" ] || [ -f "prettier.config.mjs" ] || jq -e '.devDependencies["prettier"]' package.json > /dev/null 2>&1; then
    npx prettier --write .
  elif [ -f "dprint.json" ] || jq -e '.devDependencies["dprint"]' package.json > /dev/null 2>&1; then
    npx dprint fmt
  fi
fi
```

The key principle: always prefer the project's `format` / `format:fix` npm script over invoking a specific tool directly. The npm script knows the right flags and file globs for that repo. Direct tool invocation is only the fallback.

#### Category 3: PHP Code Style (auto-fixable)

**Detection patterns:**
```
- "php-cs-fixer" / "phpcs"
- "Found X error(s) affecting Y line(s)"
- "coding standards" + "error"
```

**Auto-fix:**
```bash
if [ -f "vendor/bin/php-cs-fixer" ]; then
  php vendor/bin/php-cs-fixer fix
elif [ -f "vendor/bin/phpcbf" ]; then
  php vendor/bin/phpcbf
fi
```

#### Category 4: TypeScript Type Errors (not auto-fixable, rich diagnosis)

**Detection patterns:**
```
- "error TS\d{4}:"
- "tsc" + "error"
- "Type '.*' is not assignable to type"
- "Property '.*' does not exist on type"
```

**Diagnostic extraction:** Parse TSC output for error codes, file paths, line numbers, and the actual error messages. Group by file.

#### Category 5: Test Failures (not auto-fixable, rich diagnosis)

**Detection patterns:**
```
- "FAIL" + test file paths
- "Test Suites: X failed"
- "Tests: X failed"
- "AssertionError" / "expect(" / "toEqual" / "toBe"
- PHPUnit: "FAILURES!" / "Tests: X, Assertions: Y, Failures: Z"
```

**Diagnostic extraction:** Extract failing test names, assertion errors, expected vs actual values, and stack traces pointing to source files.

#### Category 6: Lockfile Out of Sync (auto-fixable)

**Detection patterns:**
```
- "npm ci" + "npm ERR!"
- "Your lockfile needs to be updated"
- "yarn.lock is out of date"
- "frozen-lockfile" + "error"
- "composer.lock is out of date"
```

**Auto-fix:**
```bash
# JavaScript
if [ -f "package-lock.json" ]; then
  npm install --package-lock-only
elif [ -f "yarn.lock" ]; then
  yarn install
elif [ -f "pnpm-lock.yaml" ]; then
  pnpm install --lockfile-only
fi

# PHP
if [ -f "composer.lock" ]; then
  composer update --lock
fi
```

#### Category 7: Missing Translation Keys (auto-fixable via skill invocation)

**Detection patterns:**
```
- "Missing translation key"
- "Translation key .* not found"
- "i18n" + "missing"
```

**Auto-fix:** This can't be fixed by the script alone, but the script can flag it with `"auto_fixable_via_skill": "cb-mfe:add-mfe-translations"` so Claude knows to invoke that skill.

#### Category 8: Build/Bundle Errors (partially auto-fixable)

**Detection patterns:**
```
- "Module not found" / "Cannot find module"
- "webpack" + "error"
- "Build failed"
- "SyntaxError" in build output
```

**Auto-fix (partial):**
- If error is "Module not found" for a package: check if it's in package.json dependencies. If yes, run `npm install`.
- Otherwise: not auto-fixable, extract the error for Claude.

#### Category 9: Branch Behind Base (auto-fixable)

**Detection patterns:**
```
- "This branch is out-of-date"
- "required status check" + "branch protection"
- Merge conflict indicators
```

**Auto-fix:** This is better handled by Claude (rebase can have conflicts), but the script can detect it and flag it clearly.

#### Category 10: Docker / Infrastructure Failures (not auto-fixable)

**Detection patterns:**
```
- "docker" + ("timeout" | "pull" | "failed")
- "container" + "exited"
- "Connection refused"
- "dependency failed to start"
- "SpringApplication - Application run failed" (in non-PR files)
```

**Diagnosis:** Flag as infrastructure, suggest re-running via `gh run rerun <id> --failed`.

#### Category 11: PHP Static Analysis (not auto-fixable, rich diagnosis)

**Detection patterns:**
```
- "phpstan" / "psalm"
- "Found X error(s)"
- "PHPStan" + "error"
```

**Diagnostic extraction:** Parse for error levels, file paths, line numbers, and messages.

#### Category 12: Security / Audit Failures (not auto-fixable)

**Detection patterns:**
```
- "npm audit" + "vulnerability"
- "X vulnerabilities found"
- "high" / "critical" severity indicators
```

**Diagnosis:** Extract vulnerability list, affected packages, and suggested fixes.

### Script Flow

```
1. Parse arguments (PR URL, flags)
2. Validate gh CLI is authenticated
3. Fetch PR metadata (repo, branch, head SHA)
4. Fetch all check statuses via `gh pr checks --json`
5. For each failing check:
   a. Download failure logs via `gh run view <id> --log-failed`
   b. Match logs against all category patterns
   c. If auto-fixable and not --dry-run:
      - cd to repo root
      - Apply the fix
      - Track modified files
   d. Extract diagnostic info regardless
6. If any fixes were applied:
   - git add the modified files
   - Report what was fixed
7. Output the structured report (JSON or human-readable)
```

### Error Handling in the Script

- `gh` auth failure → exit with clear message
- PR not found → exit with clear message
- Log download failure → skip that check, note in report
- Fix command failure → report the fix attempt failed, include stderr
- No failing checks → exit 0 with "all checks passing" report

## The SKILL.md: Claude Orchestration Layer

### Triggering

```yaml
name: fix-pr-checks
description: >
  Diagnose and automatically fix failing CI checks on a GitHub PR. Runs a
  scripted first pass that auto-fixes lint, formatting, lockfile sync, and
  other mechanical failures, then uses Claude reasoning for remaining issues.
  Suggest when the user mentions failing checks, red CI, broken build, PR
  checks not passing, or wants to fix a PR before merge. Also useful as a
  follow-up to cb:babysit-pr failure notifications.
```

### Skill Flow

```
Step 0: Parse PR URL from arguments
Step 1: Navigate to the correct repo (same pattern as address-review)
Step 2: Checkout the PR branch
Step 3: Run fix-pr-checks.sh --json
Step 4: Parse the JSON output
Step 5: For each failure where fix_applied=true:
  - Verify the fix looks correct (quick sanity check)
  - Commit: "fix: auto-fix <category> violations"
Step 6: For each failure where auto_fixable=false:
  - Read the diagnosed files
  - Apply Claude-level reasoning to fix
  - Commit each fix separately
Step 7: Push all commits
Step 8: Optionally wait for re-checks (--watch flag)
Step 9: Report summary
```

### Integration Points

| Skill | How fix-pr-checks integrates |
|---|---|
| `cb:babysit-pr` | babysit-pr detects a code failure → user runs `/fix-pr-checks <url>` to remediate |
| `cb:address-review` | address-review can delegate the CI-fix portion to this skill's script as a fast first pass |
| `cb:build-fix` | If the script identifies a build error it can't auto-fix, Claude can use build-fix patterns |
| `cb-mfe:add-mfe-translations` | Script detects missing translation keys → Claude invokes the translations skill |

## Implementation Plan

### Phase 1: Script Foundation (the `fix-pr-checks.sh` script)

1. **Scaffold the script** with argument parsing, `gh` auth validation, and PR metadata fetching
2. **Implement check status fetching** — `gh pr checks --json` parsing, log downloading
3. **Implement the pattern matching engine** — a function per category that takes log text and returns a match result with confidence, category, and extracted details
4. **Implement auto-fixers** for each fixable category:
   - Lint (ESLint --fix)
   - Formatting (Prettier --write)
   - PHP code style (php-cs-fixer / phpcbf)
   - Lockfile sync (npm install --package-lock-only / composer update --lock)
   - Build dependency missing (npm install)
5. **Implement diagnostic extractors** for non-fixable categories:
   - TypeScript errors
   - Test failures
   - PHPStan/Psalm errors
   - Infrastructure failures
   - Security audit
6. **Implement the JSON output renderer**
7. **Implement the human-readable output renderer**
8. **Add `--dry-run` mode** (run detection, skip fixes)

### Phase 2: SKILL.md (Claude orchestration)

1. **Write the SKILL.md** with the full orchestration flow
2. **Handle repo navigation** (reuse the pattern from address-review)
3. **Handle Claude-level fixes** for non-auto-fixable issues
4. **Handle commit and push** with proper message formatting
5. **Handle the optional `--watch` for re-check verification**

### Phase 3: Testing

Test prompts for evaluation:

1. **Lint-only failure:** "Fix the checks on https://github.com/cloudbeds/mfd-payments/pull/42" (where the only failure is ESLint)
2. **Multiple failure types:** A PR with lint + test failures — verify the script fixes lint and provides good diagnosis for tests
3. **Infrastructure failure:** A PR where Docker containers failed — verify it correctly identifies this as infrastructure and suggests re-run
4. **All checks passing:** "Fix the checks on <url>" where nothing is broken — should exit gracefully
5. **Dry-run mode:** Verify `--dry-run` reports without modifying anything

### Phase 4: Description Optimization

Run the skill-creator description optimization loop to ensure the skill triggers correctly on phrases like:
- "fix my PR checks"
- "CI is failing on my PR"
- "the build is broken"
- "checks aren't passing"
- "red CI on this PR"

And does NOT trigger on:
- "review my PR" (→ address-review or review)
- "watch my PR" (→ babysit-pr)
- "create a PR" (→ create-pr)

## Open Questions

1. **Script language: Bash vs Node?** The plan uses bash because: `gh` CLI is already bash-native, pattern matching with grep/sed is natural, no build step needed, and it matches the existing skill patterns in this workspace (my-github-prs.sh, setup.sh). Node would give better JSON handling but adds a dependency. **Recommendation: Bash with `jq` for JSON parsing.**

2. **Should the script auto-commit?** Current plan: the script only stages files. Claude handles committing with proper messages. This keeps the script safe for `--dry-run` and gives Claude control over commit granularity.

3. **How to handle monorepo check failures?** MFD has checks that run across multiple packages. The script should detect the failing package/workspace from the log context and `cd` into it before running fixes.

4. **Should we support running without a PR URL?** Could be useful to run against local uncommitted changes (essentially "pre-flight check fix"). Deferred to a future version.

5. **Rate limiting:** `gh run view --log-failed` can be slow for large logs. Consider adding a timeout and truncation strategy.
