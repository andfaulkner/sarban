# Speed up `/write-standup-info`

Date: 2026-09-09. No Jira ticket. Chain: `docs/prompts/standup-speedup-2026-09-09-prompt.md`.

## Problem

A default `/write-standup-info` run took 2m29s on 2026-09-09. The script itself is
fast. The time goes to model round trips and re-fetching data the script should
already provide.

Measured breakdown of that run:

| Phase | Time | Notes |
|---|---|---|
| `scripts/standup.sh --data-only` | ~12s | 22 repos scanned, GitHub + Jira fetched in parallel |
| Extra data-gathering turns (2) | ~50s | 5 `gh search` calls, 5 `gh pr view` calls, Slack, Jira, Calendar |
| Model turns (5 total) | ~30s | thinking between each step |
| Composing the output | ~50s | the Comprehensive Activity Log is most of the generated text |

## Root cause found

The skill runs `./scripts/standup.sh --data-only` inside the Bash sandbox. `gh`
cannot reach GitHub from the sandbox. Every `gh` call in the script is wrapped in
`2>/dev/null || true`, so the failures are silent and the `=== Pull Requests ===`
section (authored PRs, PRs reviewed, PRs awaiting review) simply disappears from
the output. The skill then re-fetches all of it by hand over two more turns.

Verified: sandboxed run printed only `Standup Data Collection`, `Commits & Work
Per Repo`, `Referenced Jira Tickets`. Unsandboxed run (12s, 220 lines) also
printed `Pull Requests` with authored PRs, PRs reviewed, and PRs awaiting review.

## Current script facts (for implementers)

- File: `scripts/standup.sh` (582 lines, `set -euo pipefail`).
- Reads `.env` for `full_name`, `email`, `github_username`, `JIRA_EMAIL`,
  `JIRA_API_TOKEN`, `SLACK_BOT_TOKEN`. `.env` also has `slack_user_id`, which the
  script does not read yet.
- Prints `Cutoff ISO:` and `Cutoff epoch:` lines. The skill treats those as the
  authoritative window. Keep them.
- GitHub section (from ~line 276): background jobs for `gh api /users/X/events`,
  a GraphQL `reviewed-by` search, `gh search prs --review-requested`, and a
  per-repo `gh pr list --author` loop. Missing: PRs created in the window
  (`gh search prs --author --created`), commits in the window
  (`gh search commits --author --committer-date`), and per-PR detail (author,
  mergedBy, review states, check rollup) for PRs that were merged or reviewed in
  the window.
- Jira section (~line 434): extracts ticket IDs from all text, fetches the
  summary for each via REST. Missing: "assigned to me and updated in window"
  query with comments.
- Slack section (~line 462): uses `SLACK_BOT_TOKEN` and searches
  `from:@Full Name`. Display-name searches return nothing. The skill already
  says only user-ID searches (`from:<@U073M8K9A73>`) work.
- Output sections are assembled into `DATA_PAYLOAD` starting ~line 480.
- Skill file: `.claude/skills/write-standup-info/SKILL.md` (symlinked from
  `~/.claude/skills/`). The Bash sandbox denies writes under `.claude/skills`,
  so edits must go through the Edit/Write tools, not `sed` or heredocs.
- Async variant `.claude/skills/write-standup-info-async/SKILL.md` calls the
  same script (lines ~82-84, 158, 168). Keep it working.
- Workspace tests: `npm test` (vitest). No shellcheck installed.

## Plan

Six changes, in payoff order. Each is one chain step except 2 and 3, which share
a step.

1. **Fail loudly when gh is unreachable, and report source health.** The script
   checks `gh api user` up front. If it fails, print an error naming the sandbox
   as the likely cause and exit non-zero (a `--allow-partial` flag may downgrade
   this to a warning). Add a `=== Source Status ===` section listing
   GitHub / Jira / Slack as `ok`, `not configured`, or `failed`, so the skill can
   print its status table from script output instead of running its own checks.
2. **Move the remaining GitHub queries into the script.** PRs created in the
   window, commits in the window, and per-PR detail for any PR touched in the
   window (authored, merged, reviewed): author, createdAt, mergedAt, mergedBy,
   review states with submittedAt, review requests, check rollup summary. Emit
   enough for the skill to classify Bucket A (author is the user) vs Bucket B
   (user only reviewed/merged) without more calls.
3. **Move Jira into the script.** Add the "assignee = currentUser() AND updated
   >= cutoff" query via REST with `summary,status,issuetype,updated,comment`
   fields. Print per ticket: key, summary, status, updated, and the comments the
   user authored inside the window. Keep the ticket-name enrichment for IDs
   found in commits.
4. **Slack search in the script by user ID.** If `SLACK_USER_TOKEN` is set,
   search `from:<@slack_user_id> on:YYYY-MM-DD` once per day in the window and
   print channel, time, and text. Otherwise print `Slack: not configured` so
   the skill falls back to the Slack MCP. Delete the display-name bot search.
5. **Print the Comprehensive Activity Log from the script.** New
   `--activity-log` flag (implies `--data-only`) that renders the log grouped by
   date, then repo, plus the "Filtered:" lines for out-of-window items. The
   skill prints it verbatim instead of generating it.
6. **Collapse the skill to two turns.** Turn one: load the Calendar (and, if the
   script reports Slack not configured, Slack) MCP tools, run the script with
   the sandbox disabled, and fire the Calendar/Slack calls in the same message.
   Turn two: print the status table, the activity log, and compose the
   Standup Summary, Suggested Next Steps, and Blockers. Keep every Data Accuracy
   Rule and the dry-run mode.

## Target

Under 60 seconds for a default run, with no loss of sections compared with the
2026-09-09 run.

## Git policy for this work

- Top-level ai-workspace: work in place, no worktrees.
- Branch `feat/standup-speedup` off `origin/main`. Step 1 records the branch
  the checkout was on before switching. Unrelated uncommitted files may ride
  along unstaged; never stash, reset, or commit them.
- Stage only the files each step changed, by explicit path. Conventional
  commits, lines under 100 chars, `Co-Authored-By: Claude <noreply@anthropic.com>`
  trailer. Never `--no-verify`.
- `gh`, `git push`, and `npm install` run with the sandbox disabled.
- Final step opens a PR against `main` with `/create-pr`. Never merge.

## Status — 2026-09-09 — step 1: gh health check + GitHub detail

Branch: `feat/standup-speedup` off `origin/main`. Previous branch:
`feat/agents-dashboard-improvements` (uncommitted status at start: only this
untracked doc file — `?? docs/investigations/standup-skill-speedup-2026-09-09.md`).
`git checkout -B ... $(git branch --show-current)` isn't needed to get back —
just `git checkout feat/agents-dashboard-improvements`.

**Recovery note:** the first `git checkout -b feat/standup-speedup origin/main`
ran inside the Bash sandbox and died partway through with `Operation not
permitted` on files under `.claude/skills/` (sandbox denies writes there). That
left the working tree with staged deletions and a modified `.gitignore` while
HEAD was still on the original branch — the `.gitignore` diff had un-ignored
several pre-existing gitignored files, which is why they briefly appeared as
untracked. Recovered with `git restore --staged --worktree .` (targeted, not
`--hard`, which a repo hook blocks anyway), deleted the stray branch ref, and
redid the checkout with the sandbox disabled — clean on the second attempt.
Nothing was lost; the working tree matched the pre-attempt state exactly
before retrying.

**Baseline** (`./scripts/standup.sh --data-only`, unsandboxed): 16.3s wall
time. Sections: `Standup Data Collection`, `Commits & Work Per Repo`,
`Pull Requests`, `Referenced Jira Tickets`.

**Changes made** (all 7 items from plan step 1/2, in `scripts/standup.sh`):
1. `gh api user -q .login` health check right after flag parsing (before any
   repo scanning). Exits 2 with the exact required stderr text on failure;
   `--allow-partial` downgrades to a warning and continues.
2. `=== Source Status ===` section, printed first after the cutoff/author
   lines: `GitHub: ok (<login>)` / `failed (<reason>)`, with a `— degraded:
   <calls> failed` suffix if the health check passed but a later `gh` call in
   this run failed (tracked via `gh_fail_*` marker files in `$TMPDIR_STANDUP`,
   since the calls run in background subshells). `Jira`/`Slack` lines are
   `ok`/`not configured` based on env-var presence only, as directed (step 2
   owns real Jira/Slack verification).
3. `=== PRs Created In Window ===` — `gh search prs --author --created`.
4. `=== GitHub Commits In Window ===` — `gh search commits --author
   --committer-date`, `repo sha(8) author.date subject`, using
   `commit.author.date`.
5. `=== PR Detail ===` — collects (repo, number) from authored-in-window PRs,
   PRs created in window, PRs reviewed (GraphQL), and PRs whose merge commit
   appears in the commits-in-window output (`Merge pull request #N`); fetches
   each via `gh pr view` at 8-concurrent, prints the one-line summary
   (bucket A/B, checks, reviewers) plus one `review:` line per review the user
   authored, skipping bot reviewers (greptile-apps, unblocked,
   github-advanced-security, dependabot).
6. Fixed the reviewed-by GraphQL query to use the full cutoff timestamp
   (`updated:>=<ISO>`) and `first: 50` (was date-only + `first: 20`). Verified
   directly against the GraphQL API: `payment-sdk-workspaces#490` (missed on
   2026-09-08 per this doc) now appears.
7. Every existing section/format is untouched; the Jira and Slack blocks were
   not touched (step 2's scope).

**Verification performed** (all commands run with the sandbox disabled except
the two explicitly marked sandboxed):
- `bash -n scripts/standup.sh` — syntax OK.
- Unsandboxed `--data-only` run: exit 0, all 4 baseline sections present plus
  `Source Status`; `GitHub: ok (andrew-s-faulkner)`.
- Sandboxed `--data-only` run (gh genuinely unreachable): exit 2, stderr is
  exactly `[standup] ERROR: gh cannot reach GitHub. If this is running inside
  the Claude Bash sandbox, rerun with the sandbox disabled.`
- Sandboxed `--data-only --allow-partial` run: exit 0, warns and continues,
  `Source Status` correctly shows `GitHub: failed (<gh's own error text>)`.
- Hit GitHub's secondary search-API rate limit (30/min) partway through
  testing from running the script repeatedly plus manual `gh search` checks in
  a tight loop — confirmed via `gh api rate_limit` and by reproducing the
  degraded state on purpose: that run correctly showed `GitHub: ok
  (andrew-s-faulkner) — degraded: commits_window,prs_created,review_awaiting
  failed` instead of silently dropping those sections, which is exactly what
  item 1 required. Waited for the limit to reset (confirmed 30/30 remaining)
  and reran clean.
- Verified `PRs Created In Window` / `GitHub Commits In Window` being absent
  on today's window is correct (not a bug) by running the equivalent `gh
  search prs --created` / `gh search commits --committer-date` commands
  directly — both returned `[]` for today.
- Verified the `=== PR Detail ===` formatter against a real PR
  (`payment-methods-service-php#180`) outside the rate-limited search path
  (`gh pr view`) — bucket, checks count, and reviewers rendered correctly.
- Final timed unsandboxed run (post rate-limit reset): **18.3s** (baseline was
  16.3s — the increase is 2 more search-API calls plus the PR-detail loop,
  which found zero targets today; it scales with the number of PRs touched in
  the window, bounded by the 8-concurrent cap).
- `npm test` not run for this step (no test files touch `standup.sh`, and no
  shellcheck is installed per the doc's own note).

**For the next step (Jira into the script, step 2):** the `Source Status`
Jira/Slack lines currently only check env-var presence — replacing that with
real verification (e.g. a live Jira query) is explicitly this step's job to
hand off, not something already done. `SLACK_USER_TOKEN` handling (item 4 of
the overall plan) is untouched. The `=== PR Detail ===` block's `reviewers=`
list is built from `reviewRequests`, matching the existing per-repo section's
convention — worth confirming that's still what's wanted once step 6
(collapsing the skill to two turns) is written, since the skill is what
actually consumes this.

## Status — 2026-09-09 — step 2: Jira and Slack into the script (plan items 3 and 4)

Branch: `feat/standup-speedup` (already on it from step 1). Worked in place at
the workspace root, no worktrees. No unrelated dirty files were touched.

**Jira (plan item 3), in `scripts/standup.sh`:**
- Added a background job (runs concurrently with the existing referenced-ticket
  enrichment loop) that calls `GET /rest/api/3/myself` once for the account ID,
  then `POST /rest/api/3/search/jql` with
  `assignee = currentUser() AND updated >= "<cutoff, America/Toronto>" ORDER BY
  updated DESC`, fields `summary,status,issuetype,updated,created,comment`,
  `maxResults: 50`.
- New `=== Jira Assigned Updated In Window ===` section: one line per ticket
  (`KEY | status | issuetype | updated=ISO | summary | browse URL`), then one
  `  comment <created>: <text>` line per comment authored by the resolved
  account ID with `created >= cutoff` (ADF body flattened to plain text,
  whitespace-collapsed, truncated to 300 chars). Tickets with no qualifying
  comment get `  (no user activity in window: assignee only)`.
- `Source Status` `Jira:` line now reflects real verification: `not configured`
  (no creds), `failed (myself HTTP <code>)` / `failed (search HTTP <code>)` on
  a bad response, or `ok`. Replaced the old presence-only check.
- Existing `=== Referenced Jira Tickets ===` enrichment (IDs found in commits/PR
  titles) is untouched and confirmed still running in parallel with the new
  query — both are backgrounded before either `wait`.

**Slack (plan item 4), in `scripts/standup.sh`:**
- `.env` parsing now reads `slack_user_id` and `SLACK_USER_TOKEN` (dropped
  `SLACK_BOT_TOKEN` entirely — deleted the old display-name `from:@Full Name`
  search, which never returned results).
- When both are set: one `search.messages` call per calendar day from the
  cutoff date to today (`from:<@ID> on:YYYY-MM-DD`, URL-encoded, run
  concurrently across days), printed under
  `=== Slack Messages In Window ===` as `YYYY-MM-DD HH:MM #channel: <text>`
  plus the permalink. One additional call for
  `from:<@ID> after:<cutoff date - 1> blocked`, printed under
  `=== Slack Blocker Signals ===` in the same format.
- When either is missing: `Slack: not configured (set slack_user_id and
  SLACK_USER_TOKEN in .env, or the skill will use the Slack MCP)` in
  `Source Status`, and neither Slack section is printed. No token value is
  ever printed; no display-name search remains.
- `.env.example`: replaced the `SLACK_BOT_TOKEN=` line with
  `SLACK_USER_TOKEN=` and a comment noting it must be a user token
  (`search:read`), since the bot token cannot call `search.messages` as the
  user.

**Verification performed** (sandbox disabled unless noted):
- `bash -n scripts/standup.sh` — syntax OK.
- Unsandboxed `--data-only`: exit 0, 17.5s. `Jira: ok`; `Slack: not configured
  (...)` (no `SLACK_USER_TOKEN` in this `.env`). `=== Jira Assigned Updated In
  Window ===` printed with real tickets.
- Unsandboxed `--data-only 2` (widened window): confirmed **PAYM-17589**
  appears with both the 2026-09-08 comment ("E2E and unit test work for this
  ticket is up in two PRs...") and the 2026-09-09 comment ("Tested in
  stage..."), each on its own `  comment <created>: ...` line. Also confirmed
  the cross-validation "assignee only" case: PAYM-17518 and PAYM-13196 (updated
  in window, no comments by the user in window) correctly print
  `  (no user activity in window: assignee only)`.
- Temporarily appended a fake `SLACK_USER_TOKEN` to `.env` (restored
  immediately after from a backup) to verify the configured-but-failing path
  doesn't crash the script: `curl -sf` fails silently on the bad token per
  existing `|| true` conventions, script still exits 0. Confirmed `.env` was
  byte-for-byte restored afterward (gitignored, `git status --short .env`
  shows nothing).
- Sandboxed `--data-only --allow-partial`: exit 0; `GitHub: failed (...)` as
  before (unrelated, pre-existing sandbox limitation); `Jira: ok` — Jira's
  network calls are not blocked by the sandbox, unlike `gh`; `Slack: not
  configured` printed cleanly.
- Sandboxed `--data-only` (no `--allow-partial`): exit 2, stderr unchanged from
  step 1 (`gh cannot reach GitHub...`) — confirms this step didn't disturb the
  existing gh health-check gate.
- `npm test`: 2 pre-existing failures in `tests/cb-agents/unit.test.ts`
  (`cb-agents-dash.py` mouse handling, `_is_wheel_down` — unrelated to this
  work, not touched by this step), 548 passed. No test file exercises
  `standup.sh` directly.
- No shellcheck installed (per step 1's note, still true).

**For the next step (plan item 5, Comprehensive Activity Log into the
script):** `jira_status_line`, `slack_status_line`, `jira_assigned_section`,
`slack_messages_section`, and `slack_blocker_section` are now assigned late in
the script (after the GitHub PR-detail loop, before `DATA_PAYLOAD` assembly) —
if item 5 reorders sections or extracts a function, preserve that these must
run after `CUTOFF_ISO`/`CUTOFF_EPOCH` are set and before `DATA_PAYLOAD` is
built. The Slack day-loop assumes `CUTOFF_EPOCH` and "today" are both UTC
midnight-aligned via `date -u -r`; per-day boundaries follow UTC, not
America/Toronto — worth a look if a future step needs the Slack window to
match Jira's Toronto-local cutoff exactly.
