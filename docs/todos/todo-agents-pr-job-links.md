# cb agents: PR ↔ job links

How the `./cb agents` dashboard ties PRs on the PRs tab to the Claude jobs and
Devin sessions that touched them, and what could be built on top of it next.

## Shipped - 2026-10-08

Link sources, in display order (`job_pr_links` in `scripts/cb-agents-dash.py`):

1. Manual: `prLinks` on the job's sidecar entry (`~/.claude/aiw-agents-meta.json`).
2. The job's name or initial prompt (`intent` / Devin title) mentions a PR URL
   or `repo#N` / `owner/repo#N` for a repo present in the PR cache (so the
   `R`-dispatched "Review mfd-core#2674" jobs link themselves).
3. The job's transcript: PR URLs the job itself typed (user prompts, assistant
   text) or ran (tool-call inputs such as `gh pr view <url>`). Tool *output* is
   deliberately ignored so a job that lists 20 PRs doesn't link to all of them.
   Scanned incrementally by byte offset (Claude JSONL) or file size (Devin
   ATIF) in a background thread; cache `~/.claude/aiw-agents-pr-links.json`
   (`CB_AGENTS_PR_LINKS_CACHE`). First full scan over ~280 jobs: ~1 s; rescans
   ~0.03 s.
4. `prUnlinks` on the sidecar entry removes an auto-detected link; a manual
   link always wins.

Jobs tab:
- `PRs` column (hideable in `S`): first two linked PRs, comma-separated, as
  `<repo initials>#<n>` - `MF#234` = mfd-folio #234. Colliding initials grow the
  last segment until unique (`MCor#2674` mfd-core vs `MCom#…` mfd-common).
- `L` links/unlinks a PR on the selected job(s) via a fuzzy picker over the PR
  cache (✓ = already linked, Enter toggles); paste a PR URL to link a PR that
  isn't in the list. `P` opens every linked PR in the browser.

PRs tab:
- PRs with linked jobs show `▸`/`▾` and `[N jobs]`; `e` expands the PR into an
  accordion of job rows (running/blocked first, then newest), `E` toggles all,
  `←` collapses. Enter / `o` / click on a job row opens the job (same bounce-back
  as the Jobs tab), `v` peeks its transcript. `L` picks a job to link to the
  selected PR(s); on a job row it unlinks that job. Expansion is remembered in
  the dash prefs (`expanded_prs`).
- `/` filter also matches linked job names and ids.
- `--render --tab prs --prs-from-cache --expand-prs` prints the accordion
  without calling `gh`.

Tests: `tests/cb-agents/test_dash_pr_links.py` (38), wired into `unit.test.ts`.

## Ideas - what to build on top of this

Ordered roughly by value / effort. None started.

### Make links reliable at the source
- [ ] `./cb agents-cli link <job> <pr-url>` / `unlink` subcommands so skills can
      register the PR they just opened. `/create-pr` and `/cb:ship` would call
      it with `$CLAUDE_JOB_ID` (or the Devin session id), making the transcript
      scan a fallback rather than the primary signal.
- [ ] Branch matching: a job's `cwd` + the branch checked out there (or the
      worktree name under `./cb worktree`) vs the PR's `headRefName`. Needs
      `headRefName` in the PR fetch (`gh search prs` lacks it; one GraphQL batch
      per fetch, same shape as `_graphql_pr_states`). Catches jobs that created
      the PR in a subagent whose transcript we don't scan.
- [ ] Jira-key bridge: `feature/PAYM-123-…` branch or `PAYM-123` in the job name
      ↔ `PAYM-123` in a PR title, same repo. Lower confidence; show as a dimmed
      "suggested" link the user confirms with `L`.
- [ ] Confidence per link (manual > name/prompt > branch > transcript > Jira),
      shown as a glyph in the accordion, and a setting for the minimum
      confidence that counts in the `PRs` column.
- [ ] Scan subagent / sidechain transcripts (`isSidechain`) and `./cb chain`
      step siblings, attributing the PR to the parent job.

### PRs tab
- [ ] PR state on the accordion: CI status (✓/✗/●), review decision, mergeable,
      and unresolved thread count, from one GraphQL call per visible PR, cached
      alongside the PR cache. Then `R` could skip PRs that are already approved.
- [ ] "Jobs with PRs that need me" section: PRs where a linked job is `blocked`
      or `done` and CI is red / a review is pending - the PRs that need a human
      next, surfaced above "My PRs".
- [ ] `n` on a PR: new job pre-filled with the PR URL (e.g. `/fix-pr-checks
      <url>` or `/cb:address-review <url>`), auto-linked. `d` on a job row:
      duplicate that job against the same PR.
- [ ] Section for merged/closed PRs still linked to running jobs ("stale work"),
      so a job grinding on a merged PR is obvious.
- [ ] Per-PR Slack thread: the review-request post we already track from
      `CB_AGENTS_REVIEW_CHANNELS` - open it from the accordion (`s`).

### Jobs tab
- [ ] `g` grouping mode "pr": one accordion per PR, jobs without a PR last.
      Reuse the job-group header rendering.
- [ ] Click on the `PRs` cell opens that PR; `P` with a count prefix (`2P`)
      opens only the Nth; `Shift-P` copies the URLs.
- [ ] Show the PR state glyph next to the label in the `PRs` column
      (`MF#234✓`) once CI/review state is fetched.
- [ ] Sort by "prs" (jobs with PRs first, then by PR number) and a filter token
      `pr:mfd-folio#234` / `pr:none`.
- [ ] Devin sessions: read `sessions.db` `metadata` for a PR URL (the Devin
      harness records PRs it opens) instead of relying on the ATIF transcript.

### Hygiene and data
- [ ] `agents-cli doctor` checks: `prLinks` pointing at PRs that no longer exist,
      cache entries for archived jobs, abbreviation collisions that changed
      between runs.
- [ ] Repo abbreviation overrides in `~/.claude/aiw-repo-abbrevs.json`
      (`{"mfd-common": "COM"}`) editable from `S` → "Repo abbreviations", so
      labels stay stable when the repo set changes.
- [ ] Prune scan-cache entries when a job is archived or deleted (today they
      linger harmlessly).
- [ ] `--render-json` exposes `prs` per job; `./cb prs` shortcut for
      `--render --tab prs --prs-from-cache --expand-prs`.
- [ ] Notifications: when a linked job finishes, the macOS notification names
      the PR (`mfd-core#2674 review done`) and clicking it opens the PR, not
      just the job.

### Interpretation note
The brief said "associate a specific ticket with a specific PR". In this
dashboard the entities are jobs and PRs, so `L` links a job ↔ PR. If "ticket"
meant a Jira issue, the Jira-key bridge above is the hook: PR titles already
carry the key, so a `ticket` column / filter on the PRs tab would be a small
follow-up (`JIRA_KEY_RE` already exists in `cb-agents-helper.py`).
