# Speed up `/write-standup-info`

Date: 2026-09-09. No Jira ticket. Chain: `docs/prompts/standup-speedup-2026-09-09-prompt.md`.

**Superseded by** `docs/investigations/standup-async-improvements-2026-09-17.md`, which fixes
the script bugs and window-boundary issues this doc's speedup work left in place (the 9 AM
cutoff, the dead `=== PR Detail ===`/`=== PRs Created In Window ===` sections, and unselected-repo
coverage), and rewrites `/write-standup-info-async` around the same script.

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

## Status — 2026-09-09 — step 3: Comprehensive Activity Log into the script (plan item 5)

Branch `feat/standup-speedup`, worked in place at the workspace root, no
worktrees. On starting this step, `scripts/standup.sh` already had uncommitted
changes on disk implementing the `--activity-log` data-collection scaffolding
from steps 1/2 (the `ACTIVITY_LOG` flag, `activity_local_commits.tsv`,
`activity_uncommitted_unpushed.txt`, `commits_window.json`,
`pr_data_${repo}.json`, `review_awaiting.json` snapshots, and — unexpectedly —
the `Unpushed (ahead of upstream)` fix this step's brief also asked to check)
that had never been committed. This step finished the rendering half of item 5
on top of that: nothing from steps 1/2 was redone, only the log-printing logic
was added.

**Unpushed-logic check (this step's other task):** already fixed on disk.
`scripts/standup.sh` now prefers `refs/remotes/origin/<branch>` over the
possibly-stale `@{u}`, falls back to `@{u}` only if the named remote branch is
absent, and prints `Unpushed (ahead of upstream): no upstream` (instead of
silently listing the whole branch) when neither exists. This matches exactly
what the 2026-09-09 `payment-sdk-workspaces` bug required. No further change
needed; verified by reading the code and by this step's own runs (no false
"unpushed" listings appeared for repos with a real upstream).

**Changes made (in `scripts/standup.sh`):**
1. New `scripts/_standup-activity-log.py` helper (standalone, matching the
   `cb-agents-*.py` convention of separate `.py` files in `scripts/`) — reads
   the intermediate files `TMPDIR_STANDUP` already writes when
   `--activity-log` is set (or, for `prdetail_*`/`pr_data_*`/Jira/Slack files,
   always writes) and renders `=== Comprehensive Activity Log ===` per
   SKILL.md's Step 6 format and Step 3's date-window rules. Invoked from
   `standup.sh` right after `echo "$DATA_PAYLOAD"`, guarded by
   `if [[ "$ACTIVITY_LOG" == "true" ]]` — the existing `DATA_PAYLOAD` assembly
   and printing is untouched, so nothing from a plain `--data-only` run is
   lost; the log is strictly appended after it.
2. Extended the `jira_ids` extraction (`all_text=...`) to also scan
   `commits_window_section`, `prs_created_section`, and `pr_detail_section` —
   previously only `$OUTPUT$prs_section$gh_events_section` were scanned, so a
   ticket ID that only appeared in a GitHub-search commit message or a PR
   detail title was invisible to both the existing "Referenced Jira Tickets"
   enrichment and this step's "matching commit or PR" Filtered-Jira check.
   Pre-existing gap, fixed as part of making the Filtered-Jira logic correct.
3. Renderer logic, by SKILL.md section:
   - **Day grouping**: `America/Toronto` calendar days from
     `CUTOFF_DATE_TORONTO` to `TODAY_DATE_TORONTO` inclusive, newest last,
     `### <Weekday> <Mon> <D>` headings (no leading zero on the day number).
   - **Per-repo commit dedup**: local commits (`activity_local_commits.tsv`,
     already Toronto-bucketed by the existing scan) merged with GitHub search
     commits (`commits_window.json`, bucketed by the real Toronto day of
     `commit.author.date`), deduped by 8-char sha prefix, local wins on
     collision.
   - **PRs opened/merged that day**: sourced from `pr_data_${repo}.json` (the
     per-repo `gh pr list --author --state all` snapshot already saved when
     `ACTIVITY_LOG=true`) — the only reliably-authored-PR superset available,
     since `prs_created.json` was not additionally saved (redundant with
     `pr_data`, which also carries `mergedAt`/`mergedBy`). `createdAt`/
     `mergedAt` converted to Toronto days; a same-day merge whose PR was
     created before the cutoff gets the `(opened <date>, context only)` note.
   - **Bucket B reviews**: from `prdetail_${repo}_${num}` (always written,
     regardless of `--activity-log`, for every PR in the existing
     `pr_targets` set) — `review:` entries authored by the user on a PR whose
     `author.login != github_username`, bucketed by the review's Toronto day;
     multiple review events on the same PR/day collapse to one bullet.
   - **Slack**: `slack/day_*.json` messages re-bucketed by the *real* Toronto
     day of each message's `ts` (not the UTC-named source file) — this also
     fixes the UTC/Toronto day-boundary mismatch step 2 flagged as a known
     gap, since grouping now happens on the actual per-message timestamp
     rather than trusting the fetch-day file name.
   - **Jira**: `jira_assigned_raw` comments authored by the resolved
     `jira_account_id`, bucketed by the comment's Toronto day; a ticket with
     no in-window user comment is silently omitted from the day view if its
     key also appears in a commit subject or PR title (visible there already)
     and otherwise gets a `Filtered: KEY excluded, no user activity in
     window` line.
   - **Filtered PRs**: only PRs with an in-window signal (`updatedAt >=
     CUTOFF_ISO`) that didn't get promoted to an opened/merged headline —
     restricting to `updatedAt`-in-window was necessary; without it every PR
     the user has ever authored in every repo (up to the existing 15-per-repo
     scan limit — up to ~150 across 22 repos) printed a Filtered line. With
     the restriction, only genuinely relevant near-window PRs show up.
   - **Other open PRs (pre-window)**: all currently-`OPEN` authored PRs
     created before the cutoff, regardless of `updatedAt` — this one
     deliberately is NOT restricted to recent activity, since its purpose is
     surfacing in-flight work as context (mirrors Step 8's "in-flight work"
     priority in SKILL.md), and the `state == OPEN` filter alone already keeps
     it small.
   - **PRs awaiting your review**: from `review_awaiting.json`, with
     `dependabot`/`dependabot[bot]` authors collapsed to one
     `Dependabot PRs awaiting review: N` line.
   - **Uncommitted/unpushed**: `activity_uncommitted_unpushed.txt` passed
     through verbatim.

**Verification performed** (sandbox disabled for all `./scripts/standup.sh`
and `npm test` runs):
- `bash -n scripts/standup.sh` and `python3 -m py_compile
  scripts/_standup-activity-log.py` — both OK.
- `./scripts/standup.sh --activity-log`: exit 0, **15.3s** (baseline from step
  2 was 17.5s; well within normal run-to-run variance — no regression from
  adding the renderer, which runs as one extra local `python3` pass over
  already-collected files). Confirmed the plain data-only sections
  (`Standup Data Collection` through `Referenced Jira Tickets`) are byte-for-
  byte the same set of `===` headers as a plain `--data-only`-equivalent run
  from step 2 — nothing lost. `=== Comprehensive Activity Log ===` follows,
  correctly grouped: one day heading (today), `ai-workspace` repo block with
  23 correctly-deduped commits, the day's `Jira:` comment line, then
  `Uncommitted / unpushed`, `Other open PRs (pre-window)` (5 PRs, all
  genuinely open), `PRs awaiting your review` (with dependabot collapsed to
  one count line), and zero Filtered lines (nothing had both an in-window
  signal and a non-promoted status today).
- `./scripts/standup.sh --activity-log 2` (widened window): exit 0, 16.2s.
  Correctly produced 3 day headings (Mon/Tue/Wed, Monday empty since no
  activity that day), with `payment-sdk-workspaces` correctly split across
  Tuesday (PR #492 opened, PR #486 merged-with-context-note since it was
  opened 2026-08-28, one deduped Bucket B review of PR #490) and Wednesday
  (10 more commits, no PR events that day) — matches the real activity
  described in step 2's status notes. Confirmed the two-days-back window
  before this fix showed the same review line duplicated (two review events,
  same PR, same day); after the dedup fix it collapsed to one bullet.
  Confirmed 3 Filtered lines total across both runs (2 pre-window reviews, 0
  spurious PR entries) versus 100+ before restricting the PR-filtered check to
  `updatedAt`-in-window PRs — the initial unrestricted version dumped every
  authored PR back to 2024 as "excluded as a headline", which was wrong.
- `npm test`: 7 failed / 561 passed / 20 skipped — all 7 failures are in
  `tests/cb-agents/*` (curses/mouse/editor handling in `cb-agents-dash.py`),
  unrelated to this step and not touching `standup.sh`. No test file
  exercises `standup.sh` or the new `_standup-activity-log.py` directly. No
  shellcheck installed (unchanged from steps 1/2).

**Sample activity-log output** (from the `--activity-log` run above, one
repo block):
```
### Wednesday Sep 9

**ai-workspace** (23 commits, 0 PRs opened, 0 PRs merged)
  - b073902a Merge pull request #18 from cloudbeds/feat/agents-dashboard-improvements
  - 2516b5b6 docs: update agents dashboard todo with completed settings, help, and PBL fixes
  ...
Jira: PAYM-17589 | In Progress | [SDK] E2E suites for payment-sdk-workspaces UI packages and unit tests for side packages — comment: Tested in stage: ...

**Uncommitted / unpushed**
[bookingengine-front] (branch: main)
  Uncommitted changes:
     M package-lock.json
     M package.json
...

**Other open PRs (pre-window)**
  - PR #869 in gx-whistle-guest: PAYM-17182: Add automated @cloudbeds/payment-sdk bump workflow https://github.com/cloudbeds/gx-whistle-guest/pull/869
  ...

**PRs awaiting your review**
  #10418 [mfd] fix(occupancy): attribute a linked reservation's occupancy to its group
    URL: https://github.com/cloudbeds/mfd/pull/10418
  ...
  Dependabot PRs awaiting review: 11
```

**For the next step (plan item 6, collapse the skill to two turns):** the
renderer's day/repo grouping intentionally does not re-derive anything the
skill already gets from `DATA_PAYLOAD` — it only reshapes the same
intermediate files. If item 6 changes what the skill asks for or drops any of
`--activity-log`'s prerequisite flags/sections, keep in mind `--activity-log`
implies `--data-only` (set at flag-parsing time), so the two can never be
requested independently. Also: `pr_data_${repo}.json` (used for the
opened/merged/filtered logic) has the same 15-PR-per-repo cap as the rest of
the script — a repo with more than 15 authored PRs (open+closed+merged
combined) in its history could silently miss an "Other open PRs (pre-window)"
entry if it's PR #16+ by recency; not observed in this workspace's repos
today, but worth knowing if a very active repo trips it later.

## Status — 2026-09-09 — step 4: collapse the skill to two turns (plan item 6)

Branch `feat/standup-speedup`, in place at the workspace root, no worktrees.
Both SKILL.md files were edited with the Write/Edit tools (the Bash sandbox
denies writes under `.claude/skills`, confirmed again this step when a
`python3` rewrite failed with `Operation not permitted`). No unrelated dirty
files touched.

**Reference run** (`./scripts/standup.sh --activity-log`, sandbox disabled):
exit 0, 15.8s. Sections printed today: `Standup Data Collection`,
`Source Status` (`GitHub: ok (andrew-s-faulkner)`, `Jira: ok`,
`Slack: not configured (...)`), `Commits & Work Per Repo`, `Pull Requests`,
`GitHub Commits In Window`, `Jira Assigned Updated In Window`,
`Referenced Jira Tickets`, `Comprehensive Activity Log`.
`PRs Created In Window` and `PR Detail` were legitimately absent (no PRs
created or touched in today's window) — both exist in the script and are
emitted when non-empty.

**`.claude/skills/write-standup-info/SKILL.md` — rewritten (485 → 351 lines):**
- Structure is now Turn 1 / Turn 2 instead of Steps 0–9.
- **Turn 1**, one message, four parallel calls: `ToolSearch` loading
  `mcp__claude_ai_Google_Calendar__list_events` and
  `mcp__slack__slack_search_public_and_private` together (Slack loaded only so
  it's ready for the fallback, not called in this turn);
  `./scripts/standup.sh --activity-log [ARGUMENT]` with
  `dangerouslyDisableSandbox: true`; two Calendar `list_events` (window +
  today); `Read .claude/coworkers-common.md`.
- States plainly that the GitHub CLI cannot reach GitHub inside the sandbox,
  that the script exits 2 in that case, and that the fix is to rerun
  unsandboxed — never to run the CLI in-session. Notes `--activity-log` implies
  `--data-only`.
- **Turn 2**: status table built from the script's `=== Source Status ===`
  lines plus a Calendar ok/failed row and the fixed `Gmail` / `Breadcrumbs`
  failure rows; the per-day Slack MCP searches by user ID run here **only**
  when the script reported `Slack: not configured` (documented as the one case
  that adds a turn); the script's `=== Comprehensive Activity Log ===` is
  printed verbatim (Calendar lines and fallback Slack lines are the only
  permitted additions); then `=== Standup Summary ===`, `Suggested next
  steps`, `Blockers` are composed.
- `--dry-run` now means: print the status table, print the full script output,
  stop.
- Bucket A/B is read from `bucket=` in `=== PR Detail ===` (with the real line
  format quoted) rather than re-derived; the Jira cross-validation rule is read
  from the `(no user activity in window: assignee only)` marker.
- Removed every instruction telling the model to run GitHub CLI searches, PR
  views, an auth check, or Jira MCP JQL itself. Added: those belong in
  `scripts/standup.sh`, and a missing or wrong section is a script bug to
  report, not to work around in the session.
- `allowed-tools` trimmed accordingly (dropped the GitHub CLI entries, the
  `date`/`cat`/`test`/`find` Bash entries, and the Atlassian MCP entries).
- Unchanged in substance: argument parsing and examples, calendar filtering,
  sensitive-content filtering, voice/tone/structure/formatting/content rules for
  the summary, the Suggested-next-steps priority order, the Blockers rule, and
  all seven Data Accuracy Rules (rules 5 and 6 reworded to point at `bucket=`
  and at the script-rendered log; the rules themselves are intact).

**`.claude/skills/write-standup-info-async/SKILL.md` — minimal edit:** its
`./scripts/standup.sh --data-only` step now says to run with the sandbox
disabled (with the exit-2 explanation) and notes `--activity-log` may be used
instead. Nothing else restructured.

**Verification performed:**
- Every `=== ... ===` header the skill names exists in `scripts/standup.sh` or
  `scripts/_standup-activity-log.py`: Comprehensive Activity Log, Jira Assigned
  Updated In Window, PR Detail, Slack Blocker Signals, Slack Messages In
  Window, Source Status, Standup Summary — all matched by grep.
- Every flag named (`--activity-log`, `--data-only`, `--allow-partial`) exists
  in the script's flag parser. `--dry-run` is skill-level only, as before.
- Every activity-log sub-heading and marker the skill references
  (`Uncommitted / unpushed`, `Other open PRs (pre-window)`, `PRs awaiting your
  review`, `Filtered:`, `(opened ..., context only)`, `(no user activity in
  window: assignee only)`, `Slack: not configured`) matched by grep.
- `=== PR Detail ===` field names quoted in the skill (`bucket=`, `checks=`,
  `reviewers=`, `author=`, `created=`, `merged=`) match the f-string at
  `scripts/standup.sh:664`.
- Read the finished SKILL.md top to bottom as a fresh agent would; no step
  depends on conversation context.

**For anyone picking this up next:** the two-turn claim is structural, not yet
timed end-to-end — a real `/write-standup-info` run should be measured against
the 2m29s baseline and the under-60s target, ideally on a day with PR activity
so `=== PRs Created In Window ===` and `=== PR Detail ===` actually render and
the Bucket A/B path gets exercised. Slack still goes through the MCP fallback
in this `.env` (no `SLACK_USER_TOKEN`); setting one moves it into the script and
makes the default a true two turns. `mcp__slack__slack_search_public` and
`mcp__claude_ai_Google_Calendar__list_calendars` remain in `allowed-tools`
though the body no longer calls them — harmless pre-approval, worth dropping if
the list is ever tidied.

## Status — 2026-09-09 — step 5: final verification, PR

Branch `feat/standup-speedup`, worked in place at the workspace root, no
worktrees. Re-verified PR/branch state at run time rather than trusting step
4's notes: local `origin/main` was stale (cached at `3988030`); fetched fresh
and confirmed the two step-1/step-2 commits (`0e9d198`, `5691316`) had already
landed on `origin/main` independently by the time this step ran, so
`git log origin/main..HEAD` correctly shows only this branch's remaining two
commits.

**Verification performed** (sandbox disabled except item 4, run sandboxed as
required):
1. `bash -n scripts/standup.sh` — OK.
2. `./scripts/standup.sh --activity-log` x3 (unsandboxed): 17.61s / 15.06s /
   15.28s — **median 15.28s**. All 4 baseline headers from step 1
   (`Standup Data Collection`, `Commits & Work Per Repo`, `Pull Requests`,
   `Referenced Jira Tickets`) present in the output.
3. `./scripts/standup.sh --activity-log friday` and `--activity-log 3`: both
   exit 0.
4. Sandboxed `./scripts/standup.sh --data-only`: exit 2, stderr is the exact
   gh-unreachable error. Sandboxed `--data-only --allow-partial`: exit 0,
   `GitHub: failed (...)` present in `=== Source Status ===`.
5. `npm test`: 6 failed / 581 passed / 1 skipped. All 6 failures are in
   `tests/cb-agents/unit.test.ts` (curses/mouse handling in
   `cb-agents-dash.py`) — confirmed unrelated by `git diff origin/main..HEAD
   --stat`, which touches only `scripts/standup.sh`,
   `scripts/_standup-activity-log.py`, both SKILL.md files, and this doc.
   These failures were already flagged as pre-existing/flaky in steps 2 and 3
   (failure count fluctuated 2 → 7 → 6 across runs with no code in this branch
   touching that file).
6. Grepped every `--flag` and `=== Section ===` named in both SKILL.md files
   against `scripts/standup.sh` / `scripts/_standup-activity-log.py`: all
   present (`--data-only`, `--activity-log`, `--allow-partial`; `Source
   Status`, `PR Detail`, `Jira Assigned Updated In Window`, `Slack Messages In
   Window`, `Slack Blocker Signals`, `Referenced Jira Tickets`,
   `Comprehensive Activity Log`). `--dry-run` is skill-level only (expected,
   per step 4). The async skill's `--created`/`--updated`/`--data` matches
   were `gh search` syntax examples and a Slack `curl --data` flag, not script
   flags — not applicable.
7. `git log origin/main..HEAD --oneline`: only `30c03de` and `c2d0282` (this
   chain's remaining commits). `git status --short`: clean (no unrelated dirty
   files at all, a strict subset of what step 1 recorded).

**Push and PR:** `git push -u origin feat/standup-speedup` (sandbox disabled).
Opened via `/create-pr`, base `main`, **not merged**:
**https://github.com/cloudbeds/ai-workspace/pull/21**

**Next step for the user:** time a real `/write-standup-info` run end-to-end
and record it in this doc against the 2m29s baseline and the under-60s target
— that measurement was explicitly deferred by step 4 and is still outstanding.

**To return to the pre-chain branch:** `git checkout feat/agents-dashboard-improvements`
(the branch checked out before step 1 started this work).

## Status — 2026-09-09 — duplicate dispatch of the plan-item-5 chain step

This chain step ("Deliver plan item 5 in `scripts/standup.sh`") was dispatched
to a second agent (this one) while another agent was already executing steps
3–5 above on the same shared `feat/standup-speedup` checkout (no worktree
isolation for this top-level repo, per `.claude/rules/no-top-level-worktrees.md`
— both agents shared one working directory).

**What happened:** this agent independently implemented the same deliverable —
`--activity-log` flag, the `origin/<branch>`-preferred unpushed-logic fix, and a
Python renderer — reaching the same design (own script, `activity_local_commits`
capture, `pr_data_${repo}.json`/`review_awaiting.json` snapshots) as the other
agent's step 3, in parallel. Partway through, the shared checkout was switched
to `feat/agents-dashboard-improvements` by the other agent's process and this
agent's in-progress edits were stashed out from under it. After a supervised
wait (`AskUserQuestion`, user chose to wait rather than force anything) the
other agent's foreign uncommitted files cleared and this agent checked out
`feat/standup-speedup` again — by then the other agent had already finished
steps 3–5, pushed, and merged **PR #21**. This agent's own stashed WIP was
therefore superseded and was not reapplied (left in the stash list untouched,
in case it's ever wanted for comparison).

**Verification performed by this agent** (independent of the other agent's
step-5 verification, sandbox disabled): `bash -n scripts/standup.sh` — OK;
`git fetch` confirmed local `feat/standup-speedup` matches
`origin/feat/standup-speedup` exactly (no divergence either direction), working
tree clean; `gh pr view 21` confirms **state: MERGED**, all 3 CodeQL checks
`SUCCESS`; a fresh `./scripts/standup.sh --activity-log` run: exit 0, **18.3s**,
all 8 expected `===` sections present including
`=== Comprehensive Activity Log ===`.

**Outcome:** no code change made by this agent survived (the one on-disk edit
made before the collision, to `jira_ids` handling, was on the wrong branch and
was reverted with `git restore`). Plan item 5 and the Unpushed-logic fix are
confirmed delivered, verified, and merged via PR #21. Nothing further to do.
