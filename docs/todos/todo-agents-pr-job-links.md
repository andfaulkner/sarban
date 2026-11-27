# cb agents: PR ↔ job links

How the `./sb agents` dashboard ties PRs on the PRs tab to the Claude jobs and
Devin sessions that touched them, and what could be built on top of it next.

## Shipped - 2026-10-08

Link sources, in display order (`job_pr_links` in `scripts/sb-agents-dash.py`):

1. Manual: `prLinks` on the job's sidecar entry (`~/.claude/aiw-agents-meta.json`).
2. The job's name or initial prompt (`intent` / Devin title) mentions a PR URL
   or `repo#N` / `owner/repo#N` for a repo present in the PR cache (so the
   `R`-dispatched "Review mfd-core#2674" jobs link themselves).
3. The job's transcript: PR URLs the job itself typed (user prompts, assistant
   text) or ran (tool-call inputs such as `gh pr view <url>`). Tool *output* is
   deliberately ignored so a job that lists 20 PRs doesn't link to all of them.
   Scanned incrementally by byte offset (Claude JSONL) or file size (Devin
   ATIF) in a background thread; cache `~/.claude/aiw-agents-pr-links.json`
   (`SB_AGENTS_PR_LINKS_CACHE`). First full scan over ~280 jobs: ~1 s; rescans
   ~0.03 s.
4. `prUnlinks` on the sidecar entry removes an auto-detected link; a manual
   link always wins.

Jobs tab:
- `PRs` column (hideable in `S`): first two linked PRs, comma-separated, as
  `<repo initials>#<n>` - `MF#234` = mfd-folio #234. Colliding initials grow the
  last segment until unique (`MCor#2674` mfd-core vs `MCom#…` mfd-common).
- `L` links/unlinks a PR on the selected job(s) via a fuzzy picker over the PR
  cache (✓ = already linked, Enter toggles); paste a PR URL to link a PR that
  isn't in the list. `P` opens every linked PR in the browser. `J` jumps to the linked PR in the PRs tab.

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

Tests: `tests/sb-agents/test_dash_pr_links.py` (38), wired into `unit.test.ts`.

## Shipped - 2026-10-08 (round 2)

Link model:
- Every link has a `source`: `manual` > `name` (job name/prompt) >
  `transcript` > `jira`. Glyph after the label: none / none / `~` / `?`
  (`MF#234~`, `MF#234?`). Jira-suggested job rows are dimmed in the PRs-tab
  accordion. `S` → "Min PR link confidence" (`any` / `medium` / `certain`,
  pref `pr_link_min_confidence`) hides weaker links from the Jobs tab; the
  PRs-tab accordion always shows everything.
- Jira-key bridge (`jira`): a key (`JIRA_KEY_RE`) in the job name / prompt /
  the branch checked out in its `cwd` (read from `.git/HEAD`, worktrees
  followed, no subprocess) ↔ the same key in a PR title or `head_ref`. A job
  running inside a known repo only matches that repo's PRs. `L` on a suggested
  link confirms it (lands in `prLinks`), on a confirmed one unlinks it.
- Devin sessions are scanned from `sessions.db` `message_nodes` (user and
  assistant text + tool-call arguments, never `tool` output; incremental by
  `row_id`) instead of the ATIF file, which is now the fallback. Note:
  `sessions.metadata` holds only ACU costs — no PR data — so this is still a
  transcript-confidence source, not a "Devin told us" one.
- Cache is v2: `{scan, links (per job, with source), abbrevs, abbrevs_prev}`,
  migrated from the flat v1 on load. Repo-label overrides in
  `~/.claude/aiw-repo-abbrevs.json` (`SB_AGENTS_REPO_ABBREVS`), edited from
  `S` → "Repo abbreviations"; overridden labels are reserved so other repos
  grow past them.

PRs tab:
- `Checks` column (7 cells): CI `✓`/`✗`/`●`/`·`, review `A`/`C`/`R`/`·`, `!`
  when conflicting, `N⚑` unresolved review threads. One batched GraphQL call
  per 50 PRs on each fetch (`attach_pr_states`), persisted in the PRs cache
  as `ci`, `review_decision`, `mergeable`, `unresolved_threads`, `head_ref`.
- `n` launches a fix job: `/fix-pr-checks <url>` (or `/cb:address-review` when
  that skill isn't installed), opened in the prompt editor for one PR,
  confirmed in bulk for a selection, manually linked to the PR on launch.
- `s` on an accordion job row opens the parent PR's Slack review thread.

Jobs tab:
- `g` → "pr" grouping: one collapsible header per PR (`MF#234✓  <title>
  [N jobs]`), running/blocked first, jobs without a PR under "No PR" last.
  Collapsed state in pref `collapsed_pr_groups`.
- Filter token `pr:` (`pr:none`, `pr:any`, `pr:mfd-folio#234`, `pr:#234`,
  `pr:MF`, free text falls back to url/label/title substring); tokens AND the
  usual fuzzy text. Sort mode `prs` (PRs header click sorts by it).
- Per-job PR rows (`▸ 2 PRs` badge, expand with `e`) carry the CI + source
  glyph (`PSW#547✓~`) and the checks cell; clicking one opens the PR.
  (The badge replaced the inline "first two labels" column in a concurrent
  change to the dashboard; the labels moved onto these rows.)

Hygiene:
- `agents-cli doctor` checks dead `prLinks`/`prUnlinks` (one batched GraphQL
  state lookup), cache entries for unknown jobs, and abbreviation drift
  (`abbrevs_prev` vs `abbrevs`). Recommendations print as a checklist;
  digits toggle, `a` selects all, `n` clears, Enter applies, `q` quits;
  `--fix` applies all, `--no-fix` / non-TTY just prints. Exit 1 while issues
  remain.
- Archive and delete prune the job's cache entries. `./sb prs` prints the PRs
  accordion from cache (`./sb prs --filter foo`). `agents-cli pr-for <job>`
  prints the job's first linked PR.
- Notifications: subtitle `mfd-core#2674 · <job name>`; clicking opens the PR
  in the browser as well as the job.
- CI: `.github/workflows/sb-agents-tests.yml` runs `vitest --project
  sb-agents` on PRs and pushes to `main` touching the agents code; the
  long-standing env-dependent local failures were made hermetic (TMUX
  stripped, temp HOME, `login_tty` fallback) rather than skipped.

Tests: `test_dash_pr_links_sources.py` (25), `test_dash_pr_state.py` (54),
`test_dash_pr_grouping.py` (59), `test_cli_doctor_prs.py` (19), plus updates.

## Ideas - what to build on top of this

Ordered roughly by value / effort. None started.

### Make links reliable at the source
- [ ] `./sb agents-cli link <job> <pr-url>` / `unlink` subcommands so skills can
      register the PR they just opened. `/create-pr` and `/cb:ship` would call
      it with `$CLAUDE_JOB_ID` (or the Devin session id), making the transcript
      scan a fallback rather than the primary signal.
- [ ] Branch matching: `branch_of_cwd(job["cwd"])` vs the PR's `head_ref` (now
      in the cache) - a `branch` source between `name` and `transcript`.
      Catches jobs that opened the PR from a subagent.
- [ ] Scan subagent / sidechain transcripts and `./sb chain` step siblings,
      attributing the PR to the parent job. Today only a job's main transcript
      is read: a PR opened by a Task-tool subagent lives in a sidechain JSONL
      the scan never sees, and in a chain the PR links to the step that opened
      it but not to the chain row or the step that later fixed its checks.
      Scan the sidechain files (`isSidechain`, same session dir) crediting the
      parent job, and union links across chain steps onto the chain header.

### PRs tab
- [ ] "Jobs with PRs that need me" section: PRs where a linked job is `blocked`
      or `done` and `ci` is `FAILURE` / `review_decision` is pending - the PRs
      that need a human next, surfaced above "My PRs".
- [ ] `R` skips PRs whose `review_decision` is already `APPROVED`.
- [ ] `d` on an accordion job row: duplicate that job against the same PR.
- [ ] Section for merged/closed PRs still linked to running jobs ("stale work").

### Jobs tab
- [ ] `P` with a count prefix (`2P`) opens only the Nth PR; `Shift-P` copies
      the URLs.
- [ ] `pr:` token completion from the PR cache while typing.

### Hygiene and data
- [ ] Doctor: offer to confirm Jira-suggested links that have survived N days
      (promote to `prLinks`) or drop them.
- [ ] A Linux pass over the sb-agents suite (CI runs on ubuntu-latest; the
      attach PTY scenarios were only verified on macOS).

### Interpretation note
The brief said "associate a specific ticket with a specific PR". In this
dashboard the entities are jobs and PRs, so `L` links a job ↔ PR. If "ticket"
meant a Jira issue, the Jira-key bridge above is the hook: PR titles already
carry the key, so a `ticket` column / filter on the PRs tab would be a small
follow-up (`JIRA_KEY_RE` already exists in `sb-agents-helper.py`).
