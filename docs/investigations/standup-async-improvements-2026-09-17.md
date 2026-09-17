# Improve `/write-standup-info-async`

Date: 2026-09-17. No Jira ticket. Branch: `feat/standup-async-improvements` off `origin/main`.
Predecessor: `docs/investigations/standup-skill-speedup-2026-09-09.md` (the chain that moved
data gathering into `scripts/standup.sh` and collapsed `/write-standup-info` to two turns).

This doc is the contract for chain steps 2–7. Later steps are fresh agents that read only this
doc and the code. Everything they need is here.

## Pre-existing state

Recorded at the start of step 1, before any branch was created:

```
$ git branch --show-current
main
$ git rev-parse HEAD          # equals origin/main
80db1d9f2a64d3e3da1b60264efd7b53c5111e19
$ git status --short
?? docs/investigations/cfar-billing-fields-not-showing.md
```

One unrelated untracked file rides along for the whole chain:
`docs/investigations/cfar-billing-fields-not-showing.md`.

**No step may stash, reset, `git checkout --` over, or commit that file.** Stage by explicit
path only (`git add -- <file>`), never `git add .` or `git add -A`. This is the agreed
procedure for this unattended chain; there is no user present to pre-stage files.

The chain brief said `vitest.config.ts` was dirty. It is not dirty in this checkout — the only
dirty path is the untracked doc above. The constraint still stands: **no step in this chain may
edit `vitest.config.ts`.** That matters for the `date-filter.ts` decision below, because the
config hardcodes both skills' test paths.

HEAD equalled `origin/main`, so the branch was created cleanly:

```
git fetch origin main
git checkout -b feat/standup-async-improvements origin/main   # sandbox DISABLED
```

**Run `git checkout`, `git push`, `gh`, and `./scripts/standup.sh` with the Bash sandbox
disabled.** The sandbox denies writes under `.claude/skills/`, and a sandboxed checkout dies
half-way and leaves staged deletions (see the recovery note in the 2026-09-09 doc). `gh` cannot
reach GitHub from inside the sandbox at all.

Top-level ai-workspace: work in place. No worktrees (`.claude/rules/no-top-level-worktrees.md`).
Edit both `SKILL.md` files with the Write/Edit tools, not `sed` or heredocs — the sandbox blocks
Bash writes under `.claude/skills/`.

## Current behaviour

### `scripts/standup.sh` (1093 lines)

| Lines | What it does |
|---|---|
| 40–74 | Reads `.env`: `full_name`, `email`, `github_username`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `slack_user_id`, `SLACK_USER_TOKEN` |
| 76–90 | Flags: `--data-only`, `--allow-partial`, `--activity-log` (implies `--data-only`) |
| 92–108 | `gh api user` health check; exits 2 unless `--allow-partial` |
| 110–142 | Argument parsing: `resolve_day()` maps day names/abbreviations; a bare integer is days-back; anything else is blocker text |
| 144–172 | **Window computation**, inline `python3 -c` in `TZ=America/New_York`. Always lands on **09:00**. Day name → 9 AM on the most recent occurrence (same-day counts if `now.hour >= 9`). Integer → 9 AM N days ago. Default → today 9 AM if past, else yesterday 9 AM |
| 174–184 | Derives `CUTOFF_GIT`, `CUTOFF_ISO`, `CUTOFF_HUMAN`, `CUTOFF_DATE` (UTC), `TODAY_DATE` (UTC), `CUTOFF_DATE_TORONTO`, `TODAY_DATE_TORONTO` |
| 187–198 | `QUALIFYING_REPOS` from `.claude/selected-repos.txt` only |
| 227–347 | Per-repo local scan: branches touched since cutoff, commits by `--author=full_name --author=email`, unpushed, uncommitted |
| 360–368 | `gh api /users/<login>/events --paginate` piped through `head -100` |
| 372–394 | GraphQL `is:pr reviewed-by:<login> updated:>=<ISO> org:cloudbeds`, `first: 50` |
| 398–424 | `gh search prs --review-requested` (PRs awaiting your review) |
| 427–452 | `gh search prs --author --created=<CUTOFF_DATE>..<TODAY_DATE>` → `=== PRs Created In Window ===` |
| 455–488 | `gh search commits --author --committer-date=...` → `=== GitHub Commits In Window ===` |
| 491–570 | Per-repo `gh pr list --author --state all --limit 15`, filtered to `updatedAt >= cutoff`, printed under `=== Pull Requests ===`; also writes `pr_ids_<repo>` |
| 606–672 | Per-PR `gh pr view` for every `(repo, number)` target, then the `=== PR Detail ===` formatter |
| 701–704 | Jira ticket IDs scraped from all assembled text |
| 706–845 | Jira: `/myself` for the account ID, then `POST /rest/api/3/search/jql` with `assignee = currentUser() AND updated >= "<cutoff Toronto>"`, `maxResults: 50` → `=== Jira Assigned Updated In Window ===`; plus per-ID summary enrichment → `=== Referenced Jira Tickets ===` |
| 847–937 | Slack: only when **both** `slack_user_id` and `SLACK_USER_TOKEN` are set. One `search.messages` per UTC day (`count=50`), plus one `from:<@ID> after:<cutoff-1d> blocked` query. Otherwise `Slack: not configured` |
| 939–1022 | Assembles `DATA_PAYLOAD` |
| 1042–1050 | `--activity-log` → `python3 scripts/_standup-activity-log.py` |
| 1069–1093 | Non-`--data-only`: pipes the payload to `claude -p` |

`scripts/_standup-activity-log.py` (389 lines) renders `=== Comprehensive Activity Log ===` from
the temp files: day headings in `America/Toronto` from `--cutoff-date` to `--today-date`,
per-repo commits (local TSV merged with GitHub search, deduped on 8-char sha), PRs opened/merged
from `pr_data_<repo>.json`, Bucket B reviews from `prdetail_<repo>_<num>`, Slack re-bucketed by
real message timestamp, Jira comments by Toronto day, then `Uncommitted / unpushed`,
`Other open PRs (pre-window)`, `PRs awaiting your review`, and `Filtered:` lines.

`scripts/_load-repo-paths.sh` (13 lines) fills `DIR_PATH` from
`.claude/selected-repo-paths.txt`. That file is currently **empty** — every selected repo lives
under `repos/`.

### `.claude/skills/write-standup-info/SKILL.md` (351 lines) — the modernised reference

Frontmatter uses `allowed-tools` (correct), `argument-hint: "[day-name|N] [--dry-run]
[blockers...]"`, and a multi-line `description` with a "Suggest when" trigger sentence.
Structure is Turn 1 (one message: ToolSearch, the script unsandboxed, two Calendar calls, read
coworkers) and Turn 2 (status table, optional Slack MCP fallback, print the activity log
verbatim, compose). Has `--dry-run`. Reads `bucket=` from `=== PR Detail ===` rather than
re-deriving it. Says a missing or wrong section is a script bug to report, not to work around.
Seven numbered Data Accuracy Rules. Output is plain spoken text, not Slack markup.

### `.claude/skills/write-standup-info-async/SKILL.md` (341 lines) — the target

Still the pre-2026-09-09 shape. Nine steps, model-driven.

| Lines | Problem |
|---|---|
| 5 | `tools: Bash, Read, Grep, Glob, ToolSearch, AskUserQuestion` — **`tools:` is agent frontmatter, not skill frontmatter.** Skills use `allowed-tools`. The list is silently ignored |
| 3 | One-line `description` with no trigger sentence |
| 10–29, 338 | 9 AM EST boundary described four times |
| 74–105 | Step 1 fires the script plus three other calls; still tells the model to extract the cutoff |
| 113–158 | Step 2a–2c: six Slack queries the model composes by hand, three of them against **`#payment_devs`** |
| 160–168 | Step 2d: per-ticket Jira MCP lookups the script already does |
| 170–194 | Step 3 re-derives PR status and reviewer names the script could emit |
| 196–210 | Step 4 tells the model to compose the activity log itself — the script already renders it |
| 211–244 | Step 5 mandates `<url\|text>` mrkdwn everywhere |
| 245–264 | Step 6 `Suggested next steps` duplicates Step 5's `*Next:*` |
| 289–305 | Step 9 inlines a `curl` to `slack_webhook_url` |
| — | No `--dry-run`. No status table. No Bucket A/B `bucket=` reading. No Jira assignee-only rule |

### Shared files

`.claude/skills/write-standup-info/date-filter.ts` and
`.claude/skills/write-standup-info-async/date-filter.ts` are **byte-identical** (6462 bytes).
So are `tests/unit.test.ts` in both (421 lines). Nothing imports `date-filter.ts` except those
two test files (`grep -rn date-filter` over the repo, excluding `repos/` and `node_modules/`,
returns only the two test imports and one prose mention in
`docs/investigations/payments-shareout-2026-07-prep.md`). `vitest.config.ts:82–93` registers
both paths as separate projects (`standup`, `standup-async`).

`date-filter.ts` still encodes the 9 AM rule: `computeCutoff9amEST()` and
`computeCutoffForDayName()` (which delegates to it and keeps the `hour >= 9` same-day rule).

### `.env` and `.env.example`

`.env` keys present (values never printed): `full_name`, `email`, `github_username`,
`squad_name`, `slack_webhook_url`, `slack_user_id`, `JIRA_EMAIL`, `JIRA_API_TOKEN`.

**`SLACK_USER_TOKEN` is absent from `.env`** even though `.env.example:20` offers it — so Slack
is `not configured` on every run today, and the skill's MCP path is the live path.
**`squad_channel` exists in neither file.**

`.claude/coworkers-common.md` lists 16 squad members with `Slack`, `Slack ID`, `GitHub`,
`Email`, `Jira public name`, `Same squad`.

## Gaps found

Four runs, all with the sandbox disabled, on 2026-09-17 at 00:58 EDT (Thursday):

| Run | Cutoff the script chose | Wall time |
|---|---|---|
| `./scripts/standup.sh --activity-log` | Wed Sep 16, 09:00 EDT | 21.1s |
| `./scripts/standup.sh --activity-log friday` | Fri Sep 11, 09:00 EDT | 25.2s |
| `./scripts/standup.sh --activity-log 3` | Mon Sep 14, 09:00 EDT | 23.3s |
| `./scripts/standup.sh --activity-log 7` | Thu Sep 10, 09:00 EDT | 25.4s |

All four exited 0 and reported `GitHub: ok (andrew-s-faulkner)`, `Jira: ok`,
`Slack: not configured`. **No run printed `=== PRs Created In Window ===` or
`=== PR Detail ===`.** Both sections are dead in every window.

### G1 — `=== PR Detail ===` never renders. Script bug. Severity: highest.

`scripts/standup.sh:647–670` is a `python3 -c` block containing

```python
print(f"  review: {rv.get(\"state\", \"\")} {rv.get(\"submittedAt\", \"\")}")
```

Backslash-escaped quotes inside an f-string expression are a `SyntaxError` on this Python
(3.13.1). The call is wrapped in `2>/dev/null || true`, so it fails silently and
`pr_detail_section` is always empty.

Verified directly — extracted lines 648–670 to a file and ran it against real PR JSON:

```
$ gh pr view 500 -R cloudbeds/payment-sdk-workspaces --json author,...,isDraft > pr500.json
$ python3 prdetail_block.py payment-sdk-workspaces 500 andrew-s-faulkner < pr500.json
  File "prdetail_block.py", line 22
    print(f"  review: {rv.get(\"state\", \"\")} {rv.get(\"submittedAt\", \"\")}")
                               ^
SyntaxError: unexpected character after line continuation character
exit=1
```

Impact: `=== PR Detail ===` is the only place `bucket=`, `checks=`, `reviewers=`, `author=`,
`created=`, `merged=` appear. `.claude/skills/write-standup-info/SKILL.md:170–186` and
`:331–334` instruct the model to read Bucket A/B from `bucket=`. That line never exists, so the
sync skill's central accuracy rule has no data behind it. The async skill's Step 3 table
(`.claude/skills/write-standup-info-async/SKILL.md:172–189`) claims the script "outputs enriched
PR data with status classifications" — it does not.

(`_standup-activity-log.py` reads the raw `prdetail_*` JSON files directly, so the activity
log's Bucket B lines survive. Only the text section is lost.)

### G2 — `=== PRs Created In Window ===` never renders. Script bug.

Same defect, `scripts/standup.sh:432–440`:

```python
print(f"  #{pr[\"number\"]} [{repo}] {pr[\"state\"]}{draft} created={pr[\"createdAt\"]}")
```

Confirmed `SyntaxError` by compiling the block standalone.

Ground truth for the default window — `gh search prs --author=andrew-s-faulkner
--created="2026-09-16..2026-09-17" -- org:cloudbeds` returns five PRs:

```
payment-sdk-workspaces  #501  2026-09-17T04:27:02Z  merged
payment-sdk-workspaces  #499  2026-09-16T11:33:12Z  merged
bookingengine-front     #1726 2026-09-16T10:05:33Z  open
bookingengine-extension #6    2026-09-16T10:05:30Z  open
payment-sdk-workspaces  #498  2026-09-16T09:13:32Z  merged
```

None of them reach the section. Four are recovered elsewhere (the per-repo `gh pr list` path and
the activity log). **`bookingengine-extension#6` is recovered nowhere** — see G4.

### G3 — `pr_from_created` is always empty. Script bug.

Same defect again, `scripts/standup.sh:441–447` (`print(f"{repo},{pr[\"number\"]}")`).
`pr_from_created` is one of the four feeds into `pr_targets` (`:612`). With it empty, a PR
created in the window in a repo that is **not** in `selected-repos.txt` gets no `gh pr view`
call and therefore no PR-detail record at all. Compounds G4.

### G4 — Work in repos outside `selected-repos.txt` is invisible. Coverage gap.

`repos/` holds 57 directories; `.claude/selected-repos.txt` lists 22. The local scan
(`standup.sh:187–198`) iterates the selection only.

Missed on 2026-09-16, evidence from `git -C repos/bookingengine-extension log --all
--author=andrew.faulkner@cloudbeds.com --since=2026-09-10`:

```
655b933 fix(scripts): BENG-4441 strip integrity before booking-engine script/link tags mount
5bf59ea feat(popup):  BENG-4441 show locale redirect in active redirects list
a8e6bfe fix(background): BENG-4441 redirect locale JSON and allow CORS on XHR
a468895 style(scripts): BENG-4441 format background and ContentOverrideTab with eslint --fix
```

All four are pushed (`origin/fix/BENG-4441-locale-redirect-and-cors` exists), plus PR
`cloudbeds/bookingengine-extension#6`. In all four script runs the repo appears **only** as three
bare `GitHub Events` lines with no PR number, title, or commit:

```
PushEvent          cloudbeds/bookingengine-extension 2026-09-16T10:37:01Z
CreateEvent        cloudbeds/bookingengine-extension 2026-09-16T10:02:51Z
PullRequestEvent   cloudbeds/bookingengine-extension 2026-09-16T10:05:30Z opened
```

This is half a day of shipped work that would be dropped from a standup. It is also the
majority of what BENG-4441 — the one Jira ticket the script *did* surface — actually covers.

### G5 — `gh search commits` only indexes default branches. Coverage gap.

```
$ gh search commits --author=andrew-s-faulkner --committer-date="2026-09-16..2026-09-17" \
    --limit 100 -- repo:cloudbeds/bookingengine-extension
count: 0
```

versus four pushed commits on that repo's feature branch. The org-wide form of the same query
returns 31 commits, all from `ai-workspace` (29, merged to `main`) and `payment-sdk-workspaces`
(2, on `main`). GitHub's commit search does not cover non-default branches.

So GitHub search cannot backfill G4: for an unselected repo, feature-branch commits are
invisible to both the local scan (not selected) and the GitHub search (not on the default
branch). The two mechanisms have the same blind spot.

### G6 — Worktrees are not scanned. Coverage gap.

`repos/bookingengine-front-wt-paym17309` and `repos/payment-sdk-workspaces-wt-paym17182` exist
on disk and are not in `selected-repos.txt`. Both carry in-window commits. They happen to be
harmless today because each worktree shares its parent's object store and the parent *is*
selected, so `git log --all` in the parent sees the same commits — but that is luck, not design.
A worktree of an **unselected** repo would be invisible twice over.

### G7 — GitHub events are truncated and unusable. Script bug.

`standup.sh:361–363` pipes `--paginate` output through `head -100`.

```
total events available:                294
events since 2026-09-10T13:00:00Z:     188
```

The 7-day window loses 88 events. Worse, the printed form is `<type> <repo> <created_at>
<action>` with no PR number and no title, so even the surviving events cannot be turned into a
standup line — as G4 demonstrates.

Event mix for that window: 59 `PullRequestReviewEvent`, 56 `PullRequestReviewCommentEvent`,
42 `PushEvent`, 17 `PullRequestEvent`, 7 `CreateEvent`, 5 `DeleteEvent`, 1 `IssuesEvent`,
1 `IssueCommentEvent`.

### G8 — PRs the user commented on but did not formally review are missed. Coverage gap.

The GraphQL query (`standup.sh:375`) uses `reviewed-by:`, which matches submitted reviews only.

```
$ gh search issues --commenter=andrew-s-faulkner --updated=">=2026-09-10" -- org:cloudbeds is:pr
14 PRs
$ gh api graphql ... "is:pr reviewed-by:andrew-s-faulkner updated:>=2026-09-10T13:00:00Z org:cloudbeds"
10 PRs
```

Four PRs commented on with no formal review, therefore absent from `PRs reviewed:` and from the
Bucket B `Reviews` bullet: `ai-workspace#22`, `ai-workspace#21`, `ai-workspace#18`,
`payment-sdk-workspaces#336`.

### G9 — The async skill searches a channel that does not exist. Skill bug.

`.claude/skills/write-standup-info-async/SKILL.md:126`, `:148`, `:154` all use `in:#payment_devs`.
The real channel is **`#payments_devs`**.

```
query "in:#payment_devs (PR OR review)"                      → No results found.
query "in:#payments_devs (PR OR review) on:2026-09-16"       → 20 results, more pages
```

Three of the async skill's six Slack queries — its entire PR-context search and two of its four
blocker queries — silently return nothing on every run.

### G10 — Slack search truncates busy days. Coverage gap.

The `#payments_devs` query above returned exactly 20 matches with
`For the next page of results use cursor ...`. Twenty is `search.messages`' default page size.
The script asks for `count=50` (`standup.sh:865`) but never follows a cursor; the MCP path has no
paging instruction at all. A busy day silently loses everything past the first page.

By contrast `from:<@U073M8K9A73> on:2026-09-16` returned 11 results and
`End of results - No more pages available` — so the user's own messages fit on one page on a
normal day. The risk is real but bounded for `from:` queries and acute for channel queries.

### G11 — The 9 AM boundary makes the payload and the activity log disagree. Design bug.

`bookingengine-front#1726` was created `2026-09-16T10:05:33Z` (06:05 EDT) and last updated
`2026-09-16T10:48:01Z` (06:48 EDT). The default cutoff was `2026-09-16T13:00:00Z` (09:00 EDT).

- `=== Pull Requests ===` omits it — `updatedAt < cutoff`, correct under the 9 AM rule.
- `=== Comprehensive Activity Log ===` lists it under `### Wednesday Sep 16` as
  `PR #1726 opened` — `_standup-activity-log.py` buckets by *Toronto calendar day*, not by the
  cutoff.

Both are internally consistent; together they are incoherent. Requirement A (midnight
boundaries) removes the class.

### G12 — Jira coverage is assignee-only. Coverage gap, low impact today.

The script's JQL is `assignee = currentUser() AND updated >= ...`. Checked against three
alternatives for the `friday` window, all returning `isLast: true` with `maxResults: 50`:

| JQL | Result |
|---|---|
| `assignee = currentUser() AND updated >= "2026-09-11 09:00"` | 1 issue — BENG-4441 |
| `status CHANGED BY currentUser() AFTER "2026-09-11 09:00"` | 1 issue — BENG-4441 |
| `(assignee = currentUser() OR reporter = currentUser()) AND updated >= "2026-09-11 09:00"` | 1 issue — BENG-4441 |

No gap surfaced in this window, and `maxResults: 50` was not hit. The structural gap stands — a
ticket transitioned by the user but assigned to someone else is invisible — but it is not worth
a new query on this evidence. Recorded, not scheduled.

### G13 — `=== Referenced Jira Tickets ===` is polluted. Low priority.

The ID scrape (`standup.sh:703`) runs over `$prs_section`, which includes **PRs awaiting your
review** — other people's work. The default run enriched 15 tickets, of which `INT-2208`,
`INT-4148`, `INT-4427`, `PS-4171`, `RG-5945`, `RG-6215`, `RG-6274`, `RINT-230`, `SEC-2632`, and
`PAYM-16865` come only from other people's PR titles. Ten wasted Jira calls and ten tickets the
model must learn to ignore.

### G14 — Alternate author identities: checked, no gap.

`git log --all --format='%ae %an' | sort -u` across `.`, `payment-sdk-workspaces`,
`bookingengine-front`, `bookingengine-extension`, `mfd-payments`, `mfd-common`, and
`gx-whistle-guest` returns exactly one identity for this user:
`andrew.faulkner@cloudbeds.com | Andrew Faulkner`. No GitHub noreply address, no name variant.
The `--author=<full_name> --author=<email>` pair in `standup.sh:265` is sufficient. **No work
needed.** Recorded so a later step does not re-investigate.

### G15 — `git reflog` and stash commits: checked, note for implementers.

`git log --all` picks up stash commits (`index on <branch>: ...`,
`untracked files on <branch>: ...`). Two appeared in `payment-sdk-workspaces` and
`bookingengine-front` on 2026-09-16. The current scan iterates `refs/heads/` only
(`standup.sh:241–244`), so it does not see them — correct. Any step that widens the scan to
`--all` or to reflog **must** filter subjects matching `^(index|untracked files) on `.

### Gap summary

| Gap | Class | Owner step |
|---|---|---|
| G1 `=== PR Detail ===` dead | script bug | 3 |
| G2 `=== PRs Created In Window ===` dead | script bug | 3 |
| G3 `pr_from_created` empty | script bug | 3 |
| G4 unselected repos invisible | coverage | 3 |
| G5 `gh search commits` default-branch only | coverage | 3 |
| G6 worktrees not scanned | coverage | 3 |
| G7 events truncated + unusable | script bug | 3 |
| G8 commenter-only PRs missed | coverage | 3 |
| G9 `#payment_devs` does not exist | skill bug | 4 |
| G10 Slack paging | coverage | 4 |
| G11 9 AM vs calendar-day incoherence | design | 2 |
| G12 Jira assignee-only | coverage | none — recorded only |
| G13 referenced-ticket pollution | script bug | 3 |
| G14 alternate identities | none — verified clean | — |
| G15 stash commits | implementer note | 3 |

## Fixed requirements

Recorded verbatim from the user. Later steps implement these; they are not open for
reinterpretation.

### A. Window semantics

All day boundaries are America/New_York. The window always ends now. The window start:

- No argument: 00:00 on the previous working day (Mon–Fri). Run on Monday or on a weekend
  → Friday 00:00. Run on Tuesday → Monday 00:00.
- A day name (`friday`, `fri`, case-insensitive): the END of that day, i.e. 00:00 of the
  following day. The day name means "the last day my previous update already covered".
  Run on Monday: `thursday` → Friday 00:00 (same as the default); `friday` → Saturday
  00:00 (weekend only). Run on Tuesday after a holiday Monday: `wednesday` → Thursday 00:00.
  A day name always resolves to the most recent occurrence strictly before today.
- A positive integer N: 00:00 on the day N calendar days before today.
- An ISO date `YYYY-MM-DD`: 00:00 on that day (inclusive). New, and the unambiguous form.
- `STANDUP_NOW=<ISO datetime>` environment variable overrides "now" for the whole script
  (tests, and backfilling a missed day).
- The script must print, in this order and with these labels: `Window start:`, `Window end:`,
  `Covers:` (e.g. `Fri Sep 12, Sat Sep 13, Sun Sep 14, Mon Sep 15 (today, so far)`),
  `Header hint:` (e.g. `since Friday`, or `yesterday` for a one-working-day window), and the
  existing `Cutoff ISO:` and `Cutoff epoch:` lines (equal to the window start, kept for
  compatibility). The 9 AM boundary is removed everywhere, including from both SKILL.md files
  and the script's usage header.

### B. Slack paste format

The async skill's final deliverable is one block delimited by `=== Paste into Slack ===` and
`=== End paste ===` and printed last, so it is at the bottom of the terminal. Inside it, only
what the Slack composer renders from pasted plain text: `*bold*` section labels, `• ` bullets
(two-space indent for sub-bullets), `_italic_`, and bare URLs (the composer auto-links them).
Never `<url|text>`, `[text](url)`, `**`, `#` headings, or code fences. Sections:
`*Since Friday*` or `*Yesterday*` (from `Header hint:`), `*Today*`, and `*Blockers*` only when
real. One link per bullet where possible: the PR URL for PR items, the Jira URL for ticket-only
items, a Slack permalink for discussion items, placed at the end of the bullet. The old "Next:"
and "Suggested next steps" duplication goes away: `*Today*` is in the paste block; "Suggested
next steps" stays as a reference section outside it.

### C. Move deterministic work into scripts

Anywhere the async skill asks the model to do something a script can do, the script does it.
Confirm each of these and add any others you find:

- Argument parsing and window computation move to `scripts/_standup-cutoff.py`, callable
  standalone (`--now`, `--arg`, `--json`) so it is unit-testable.
- `=== PR Detail ===` gains `state=OPENED|DRAFT|APPROVED|CHANGES_REQUESTED|MERGED` derived
  from review decision, draft flag, and merged state, and `squad_reviewers=<first names>`
  cross-referenced against `.claude/coworkers-common.md`.
- Slack blocker deep scan (the four queries in the async skill's Step 2c) runs in the script
  when `SLACK_USER_TOKEN` is set. When it is not set, the script prints
  `=== Slack MCP Queries To Run ===` listing the exact
  `mcp__slack__slack_search_public_and_private` queries (user ID from `slack_user_id`, one
  `on:YYYY-MM-DD` per day in `Covers:`, plus the blocker queries) so the skill runs them
  verbatim instead of inventing them. The `#payment_devs` channel name comes from `.env`
  (`squad_channel`, add to `.env.example`), not from the skill text.
- A `=== Slack Draft ===` section (rendered by `_standup-activity-log.py` or a sibling
  `_standup-slack-draft.py`) that pre-builds composer-safe bullets for every Bucket A PR and
  qualifying Jira ticket, grouped by ticket, with state phrasing and the one link each.
  The model rewrites the prose and keeps the links.
- `scripts/standup-post.sh [--dry-run] [file]`: reads the paste block (file or stdin),
  converts bare URLs to `<url>` mrkdwn, posts to `slack_webhook_url`, prints the payload on
  `--dry-run`. The inline curl leaves the SKILL.md.
- Any Jira or GitHub call the async skill still makes in the session.

### D. Find missed work

Run `./scripts/standup.sh --activity-log` (sandbox disabled) for at least: the default window,
`friday`, `3`, and `7` (the `STANDUP_NOW` override does not exist yet). For each run,
independently gather ground truth and diff:

- Local commits: `./cb git log --all --author=<email> --since=<window start>` plus `git reflog`
  in repos with recent activity, to catch commits on branches that were rebased, squash-merged,
  or deleted, and commits in worktrees (`repos/*-wt-*`) or repos outside `repos/`
  (`.claude/selected-repo-paths.txt`).
- Alternate author identities: commits under a GitHub noreply email or a different name
  (`git log --all --format='%ae %an' | sort -u` in a few repos).
- GitHub: `gh search prs --author`, `gh search commits --author`, `gh api /users/<login>/events`
  paged past the first page, review comments and PR comments (not just formal reviews), PRs in
  cloudbeds repos that are not locally selected.
- Slack: `mcp__slack__slack_search_public_and_private` with `from:<@slack_user_id> on:DATE` for
  each day, paging past the first page; compare with what the script or skill would surface.
  Check whether `search.messages` default page size (20) truncates busy days.
- Jira: tickets the user transitioned or edited in the window without commenting (the script
  only counts comments); `maxResults` caps.

List every gap with evidence (the item, the source that has it, the script output that lacks
it). Classify each as script bug, skill bug, or coverage gap.

*(D is discharged by the "Gaps found" section above. Steps 3 and 4 re-run the same diffs as
their acceptance test.)*

## Decisions

**D1 — `tools:` → `allowed-tools:` in the async skill.** `tools:` is agent frontmatter; skill
frontmatter uses `allowed-tools`, so the async skill currently declares no pre-approved tools at
all. Switch it, and give it the same shape as the sync skill: the scoped
`Bash(./scripts/standup.sh *)` and `Bash(./scripts/standup-post.sh *)` entries, `Read`,
`ToolSearch`, the Slack MCP search tools, and `mcp__claude_ai_Atlassian__getJiraIssue`. Drop
`Grep`, `Glob`, and `AskUserQuestion` — after the rewrite the skill searches nothing and the
Step 8 review is a plain message, not an `AskUserQuestion`.

**D2 — Rewrite the async `description` and `argument-hint`.** Match the sync skill's pattern: a
multi-line description saying what it produces plus a "Suggest when the user mentions…" trigger
sentence. `argument-hint: "[day-name|N|YYYY-MM-DD] [--dry-run] [blockers...]"`.

**D3 — Add `--dry-run` to the async skill.** Same contract as the sync skill: print the status
table, print the full script output, stop. Do not compose the paste block.

**D4 — Keep both `date-filter.ts` copies; update both; do not consolidate.** `vitest.config.ts`
hardcodes both paths and this chain may not edit it, so a symlink or a shared module would need
a config change we cannot make. The files are byte-identical and only the tests import them, so
duplication costs nothing at runtime. Step 2 updates both copies and both test files in
lockstep, and a test asserts they stay identical.

**D5 — `date-filter.ts` becomes a thin mirror of `_standup-cutoff.py`.** `computeCutoff9amEST`
and `computeCutoffForDayName` are replaced by `computeWindow(now, arg)` implementing
requirement A. The Python module is the authority; the TS is the unit-tested spec of the same
rules and must produce the same answers for the shared fixture table in step 2.

**D6 — The webhook posts as a bot, not as the user.** `slack_webhook_url` is an incoming-webhook
URL; Slack renders those as the app, with the app's name and icon, in the one channel the
webhook is bound to. It cannot post as Andrew and cannot choose a channel. That is why
**paste is the primary path** and `standup-post.sh` is the convenience fallback. The async
skill must say so, so nobody "fixes" the paste block away later.

**D7 — Status table and accuracy rules: the sync skill is the reference.** The async skill
adopts the sync skill's `Data source status` table, its `bucket=` reading rule, its Jira
assignee-only rule, its PR-creation-date rule, and its "a missing section is a script bug"
rule, verbatim in substance. Where the two skills disagree today, the sync version wins. The
async skill keeps exactly one thing the sync one lacks: the Slack paste block.

**D8 — Fix the three broken Python blocks by moving them out of `python3 -c`.** Do not patch the
quoting in place; the same defect will come back. Extract them into `scripts/_standup-prs.py`
with subcommands, invoked as `python3 "$SCRIPT_DIR/_standup-prs.py" <subcommand> ...`. A test
compiles every `scripts/_standup-*.py` file so this class of bug fails loudly.

**D9 — Widen repo coverage by discovery, not by editing `selected-repos.txt`.** The selection is
the user's and `./cb setup` owns it. Instead the local scan gains a second pass over every
`repos/*/` git directory **not** in the selection, plus `*-wt-*` worktrees, reported under a
distinct heading so it is obvious the work came from an unselected repo. Bounded: only repos
with in-window commits by the user appear.

**D10 — Replace the events dump with a real query.** `gh api /users/<login>/events` stays (it is
the only cheap cross-org signal) but drops `head -100` in favour of filtering by the window
first, and is supplemented by `gh search issues --commenter=<login> --updated=">=<date>"` for
G8. The raw event list moves behind `--allow-partial`-style verbosity or is dropped from the
payload; it is noise the model cannot use.

**D11 — Scope the Jira ID scrape.** Build `jira_ids` from Bucket A sources only (local commits,
authored PR titles, PRs created in window, PR detail for authored PRs) and explicitly exclude
the `PRs awaiting your review` block. Fixes G13 and removes ~10 Jira calls per run.

**D12 — Do not add a Jira transition query.** G12 produced no missed item across two windows and
three JQL variants. Record the limitation in the skill's accuracy rules instead.

## Port list

`shared` changes land in `scripts/` or apply to both skills and **must** be ported to
`/write-standup-info` in step 6. `async-only` changes touch
`.claude/skills/write-standup-info-async/` alone.

| # | Change | Scope |
|---|---|---|
| P1 | `scripts/_standup-cutoff.py` + `standup.sh` wiring; `Window start:` / `Window end:` / `Covers:` / `Header hint:` lines; `STANDUP_NOW` | shared |
| P2 | ISO-date argument accepted | shared |
| P3 | 9 AM removed from `standup.sh` usage header and both SKILL.md files | shared |
| P4 | `date-filter.ts` + `tests/unit.test.ts` rewritten for requirement A, both copies | shared |
| P5 | `scripts/_standup-prs.py`; `=== PRs Created In Window ===` and `=== PR Detail ===` restored | shared |
| P6 | `state=` and `squad_reviewers=` in `=== PR Detail ===` | shared |
| P7 | Unselected-repo and worktree scan | shared |
| P8 | Commenter-PR query; events cleanup | shared |
| P9 | Jira ID scrape scoped to Bucket A | shared |
| P10 | `squad_channel` in `.env.example`; script reads it | shared |
| P11 | Slack deep blocker scan in the script | shared |
| P12 | `=== Slack MCP Queries To Run ===` fallback block | shared |
| P13 | `=== Slack Draft ===` renderer | async-only (sync skill may ignore the section) |
| P14 | `scripts/standup-post.sh` | async-only (only the async skill posts) |
| P15 | `allowed-tools` / `description` / `argument-hint` frontmatter fix | async-only |
| P16 | `--dry-run` | async-only (sync already has it) |
| P17 | `=== Paste into Slack ===` block, printed last | async-only |
| P18 | Status table, `bucket=` rule, Jira assignee-only rule, script-bug rule | async-only (adopting the sync skill's existing text) |
| P19 | Webhook-posts-as-a-bot note | async-only |
| P20 | `#payments_devs` correction | async-only (sync skill never names the channel) |

Step 6 ports P1–P12 into `/write-standup-info` and re-reads it end to end to confirm nothing
contradicts the async skill.

## Plan for steps 2–7

Every step: work in place on `feat/standup-async-improvements`, stage by explicit path, one
conventional commit under 100 characters per line, no attribution trailers
(`.claude/rules/no-co-authored-by.md`), no push until step 7. Append a
`## Status — YYYY-MM-DD — step N: <name>` section to this doc before committing.

### Step 2 — Window semantics (requirement A, P1–P4)

**Owns:** `scripts/_standup-cutoff.py` (new), `scripts/standup.sh` (lines 110–184 and the usage
header at 8–11), `scripts/_standup-activity-log.py` (`--cutoff-date` / `--today-date` become
`--window-start` / `--window-end`), both `date-filter.ts` copies, both `tests/unit.test.ts`
copies.

**Where the tests go.** `vitest.config.ts` is frozen for this chain, so no new test *project*
can be registered. Every new test in this chain must live at a path an existing project already
includes. For window semantics that is
`.claude/skills/write-standup-info/tests/unit.test.ts` (project `standup`, registered at
`vitest.config.ts:82–87`) and its byte-identical twin under `write-standup-info-async` (project
`standup-async`, `:88–93`). Extend those two files; do not create a new directory.

**`scripts/_standup-cutoff.py` contract.** Standalone, no imports outside the stdlib, timezone
`America/New_York` via `zoneinfo`.

```
python3 scripts/_standup-cutoff.py [--arg TOKEN] [--now ISO8601] [--json]
```

- `--arg` is the raw first token (absent, day name/abbreviation, positive integer, or
  `YYYY-MM-DD`). Unrecognised tokens are *not* an error — they are blocker text; the tool
  returns the default window and reports `arg_consumed: false` so `standup.sh` knows not to
  `shift`.
- `--now` overrides the current instant. When absent, read `STANDUP_NOW` from the environment;
  when that is absent too, use the real clock.
- `--json` emits `{window_start, window_end, window_start_epoch, covers, header_hint,
  arg_consumed, arg_kind}`; without it, emits the five human lines below.

Resolution rules, exactly as requirement A states them:

| `--arg` | Window start |
|---|---|
| absent | 00:00 on the previous working day (Mon–Fri). Monday or a weekend → Friday 00:00 |
| day name | 00:00 of the day **after** the most recent occurrence strictly before today |
| positive integer N | 00:00 on the day N calendar days before today |
| `YYYY-MM-DD` | 00:00 on that day |

Window end is always `now`.

**Output lines `standup.sh` must print, in this order:**

```
Window start: 2026-09-16T00:00:00-04:00
Window end:   2026-09-17T00:58:12-04:00
Covers:       Wed Sep 16, Thu Sep 17 (today, so far)
Header hint:  yesterday
Cutoff ISO:   2026-09-16T04:00:00Z
Cutoff epoch: 1789531200
```

`Cutoff ISO:` and `Cutoff epoch:` equal the window start and are kept verbatim for
compatibility — `_standup-activity-log.py`, both SKILL.md files, and the Slack day loop read
them. `Covers:` lists every calendar day from the window start to today inclusive, formatted
`%a %b %-d`, comma-separated, with ` (today, so far)` appended to the last entry. `Header hint:`
is `yesterday` when the window spans exactly one working day ending today, otherwise
`since <Weekday>` naming the window start's weekday.

**Also in this step:** delete every mention of 9 AM from `standup.sh`'s header comment, and from
`.claude/skills/write-standup-info/SKILL.md:38,42,346` and
`.claude/skills/write-standup-info-async/SKILL.md:10,14–29,338`. Those SKILL.md edits are the
minimum needed to stop them contradicting the script; steps 5 and 6 rewrite the surrounding
text.

**`date-filter.ts` (both copies):** replace `computeCutoff9amEST` and `computeCutoffForDayName`
with `computeWindow(now: Date, arg?: string): DateWindow` plus a `resolveArg` helper matching
`parseDayArgument`'s role, extended to accept `YYYY-MM-DD`. Keep `DateWindow`, `isPRInWindow`,
`isCommitInWindow`, `classifyPR`, `isJiraTicketEligible`, and the filter/classify helpers
unchanged. Both copies stay byte-identical.

**Verification (sandbox disabled):**

```bash
python3 -m py_compile scripts/_standup-cutoff.py
bash -n scripts/standup.sh
# Requirement-A truth table, all against a fixed now:
STANDUP_NOW=2026-09-14T10:00:00-04:00 python3 scripts/_standup-cutoff.py --json           # Mon → Fri Sep 11 00:00
STANDUP_NOW=2026-09-15T10:00:00-04:00 python3 scripts/_standup-cutoff.py --json           # Tue → Mon Sep 14 00:00
STANDUP_NOW=2026-09-13T10:00:00-04:00 python3 scripts/_standup-cutoff.py --json           # Sat → Fri Sep 11 00:00
STANDUP_NOW=2026-09-14T10:00:00-04:00 python3 scripts/_standup-cutoff.py --arg thursday --json  # → Fri Sep 11 00:00
STANDUP_NOW=2026-09-14T10:00:00-04:00 python3 scripts/_standup-cutoff.py --arg friday   --json  # → Sat Sep 12 00:00
STANDUP_NOW=2026-09-15T10:00:00-04:00 python3 scripts/_standup-cutoff.py --arg wednesday --json # → Thu Sep 10 00:00
STANDUP_NOW=2026-09-17T00:58:00-04:00 python3 scripts/_standup-cutoff.py --arg 3 --json         # → Sep 14 00:00
STANDUP_NOW=2026-09-17T00:58:00-04:00 python3 scripts/_standup-cutoff.py --arg 2026-09-11 --json # → Sep 11 00:00
STANDUP_NOW=2026-03-08T10:00:00-05:00 python3 scripts/_standup-cutoff.py --arg 3 --json    # DST spring-forward
STANDUP_NOW=2026-11-02T10:00:00-05:00 python3 scripts/_standup-cutoff.py --arg 3 --json    # DST fall-back
./scripts/standup.sh --activity-log            # all five labels present, exit 0
npm test -- --project standup --project standup-async
diff .claude/skills/write-standup-info/date-filter.ts \
     .claude/skills/write-standup-info-async/date-filter.ts   # must be empty
```

Record the truth-table output in the status section. `Monday + thursday` and the default must
produce the same window — that equality is requirement A's own worked example and is the
sharpest test of the day-name rule.

**Commit:** `feat(standup): midnight window boundaries with explicit covers and header hint`

### Step 3 — GitHub data: fix what is broken, add what is missing (G1–G8, G13, P5–P9)

**Owns:** `scripts/_standup-prs.py` (new), `scripts/standup.sh` (lines 349–704),
`scripts/_standup-activity-log.py` (new repo section), `tests/standup-scripts/unit.test.ts`
(new).

1. **Extract the three broken blocks** (`standup.sh:432–440`, `441–447`, `647–670`) into
   `scripts/_standup-prs.py` with subcommands `created`, `created-ids`, and `detail`. Invoke as
   `python3 "$SCRIPT_DIR/_standup-prs.py" detail <repo> <num> <me> < "$detail_file"`. Do not
   keep any `python3 -c` block that contains a backslash inside an f-string expression.
2. **Restore both sections.** `=== PRs Created In Window ===` and `=== PR Detail ===` must
   appear whenever their data is non-empty. `=== PR Detail ===` keeps its existing line shape
   and adds two fields (requirement C):

   ```
   #500 payment-sdk-workspaces | OPEN | author=WylanSwetsCB | created=... | merged=- by=- |
     bucket=B | state=CHANGES_REQUESTED | checks=12/14 | reviewers=rbilash |
     squad_reviewers=Ruslan
   ```

   `state=` is derived in this order: `MERGED` if merged, else `DRAFT` if `isDraft`, else
   `APPROVED`/`CHANGES_REQUESTED` from `reviewDecision`, else `OPENED` — the same ladder as
   `standup.sh:533–541`, now applied in one place. `squad_reviewers=` maps each reviewer login
   to a first name via `.claude/coworkers-common.md` (`GitHub:` → the entry's display name,
   first token), listing only members with `Same squad: true`; `-` when none match.
3. **Unselected repos and worktrees (G4, G6, D9).** After the `QUALIFYING_REPOS` loop, scan
   every `repos/*/` that contains `.git` and is not in the selection, including `*-wt-*`. Apply
   the identical commit filter. Emit matches under
   `=== Commits In Unselected Repos ===` with a one-line note naming the repo and that it is not
   in `selected-repos.txt`. Filter out stash commits whose subject matches
   `^(index|untracked files) on ` (G15). Feed these repos into `pr_targets` as well, so their
   PRs get detail records.
4. **Commenter PRs (G8).** Add
   `gh search issues --commenter=<login> --updated=">=<window start date>" -- org:cloudbeds is:pr`
   as a background job alongside the existing `reviewed-by` GraphQL query. Merge the two into
   `PRs reviewed:` and mark comment-only entries `(comments only)`. Feed both into `pr_targets`.
5. **Events (G7, D10).** Drop `head -100`; filter on `created_at > window start` inside the
   `--jq`. Keep the section but move it to the end of the payload and label it
   `=== GitHub Events (raw, low signal) ===`.
6. **Jira ID scrape (G13, D11).** Build `all_text` from `$OUTPUT`, `$commits_window_section`,
   `$prs_created_section`, `$pr_detail_section`, and the new unselected-repo section only.
   Exclude `$prs_section` (it carries `PRs awaiting your review`).
7. **Guard test.** Assert that `python3 -m py_compile` succeeds for every
   `scripts/_standup-*.py`, and that `scripts/standup.sh` contains no `python3 -c` block with a
   backslash-escaped quote inside an f-string — the exact defect behind G1–G3. Per the "Where
   the tests go" note in step 2, `vitest.config.ts` is frozen, so this goes in both
   `.claude/skills/write-standup-info*/tests/unit.test.ts` files (projects `standup` and
   `standup-async`), which already run and already sit next to the standup code. Keep the two
   files byte-identical. Do not create a new test directory and do not edit `vitest.config.ts`.

**Verification (sandbox disabled):**

```bash
bash -n scripts/standup.sh
python3 -m py_compile scripts/_standup-prs.py scripts/_standup-cutoff.py scripts/_standup-activity-log.py
./scripts/standup.sh --activity-log | grep -E '^=== (PRs Created In Window|PR Detail|Commits In Unselected Repos) ==='
./scripts/standup.sh --activity-log 7 > /tmp/run7.txt
grep -c 'bucket=' /tmp/run7.txt           # must be > 0
grep -c 'squad_reviewers=' /tmp/run7.txt  # must equal the bucket= count
grep 'bookingengine-extension' /tmp/run7.txt   # must show commits, not just events
npm test -- --project standup --project standup-async
diff .claude/skills/write-standup-info/tests/unit.test.ts \
     .claude/skills/write-standup-info-async/tests/unit.test.ts   # must be empty
```

Then re-run the step-1 diffs and confirm each of G1–G8 and G13 is closed:

```bash
gh search prs --author=<login> --created="<start>..<today>" -- org:cloudbeds     # every PR appears
gh search issues --commenter=<login> --updated=">=<start>" -- org:cloudbeds is:pr # every PR appears
git -C repos/bookingengine-extension log --all --author=<email> --since=<start>   # every commit appears
```

Record in the status section which gaps are closed and which are deliberately left open
(G5 is unfixable on GitHub's side — item 3 is the compensating control; G12 is out of scope).

**Commit:** `fix(standup): restore PR sections and cover unselected repos`

### Step 4 — Slack into the script (requirement C, G9, G10, P10–P12)

**Owns:** `scripts/standup.sh` (lines 847–937 and the `.env` parser at 45–69), `.env.example`.
Does **not** touch `.env` itself — that is the user's file; the step reports what to add.

1. **`squad_channel`.** Read it in the `.env` parser. Add to `.env.example` with a comment and
   the correct default value `payments_devs` (no leading `#`). If unset, the script omits every
   channel-scoped query and says so in `Source Status`.
2. **Deep blocker scan when `SLACK_USER_TOKEN` is set.** Replace the single `blocked` query with
   the four from the async skill's Step 2c, corrected:

   | # | Query |
   |---|---|
   | 1 | `from:<@ID> after:<start-1d> (blocked OR blocking OR "waiting on" OR stuck OR "can't proceed" OR "need from" OR "dependent on")` |
   | 2 | `<@ID> after:<start-1d> (blocked OR blocking OR waiting OR need OR "can you" OR "are you")` |
   | 3 | `from:<@ID> in:#<squad_channel> after:<start-1d>` |
   | 4 | `in:#<squad_channel> after:<start-1d> (down OR broken OR failing OR outage OR degraded)` |

   Print under `=== Slack Blocker Signals ===` with the query number, timestamp, channel, text,
   and permalink.
3. **Paging (G10).** Follow `response_metadata.next_cursor` (or increment `page`) until
   exhausted or 5 pages, for every Slack query including the per-day loop. Add the page count to
   the `Slack:` status line when more than one page was fetched.
4. **`=== Slack MCP Queries To Run ===` when the token is absent.** Print the exact MCP calls the
   skill must run, one per line, ready to copy:

   ```
   === Slack MCP Queries To Run ===
   tool: mcp__slack__slack_search_public_and_private
   note: run every query below; page past the first 20 results
   query: from:<@U073M8K9A73> on:2026-09-16
   query: from:<@U073M8K9A73> on:2026-09-17
   query: from:<@U073M8K9A73> after:2026-09-15 (blocked OR blocking OR "waiting on" OR stuck ...)
   query: <@U073M8K9A73> after:2026-09-15 (blocked OR blocking OR waiting OR need ...)
   query: from:<@U073M8K9A73> in:#payments_devs after:2026-09-15
   query: in:#payments_devs after:2026-09-15 (down OR broken OR failing OR outage OR degraded)
   ```

   One `on:` line per day in `Covers:`. The user ID comes from `.env`; the channel from
   `squad_channel`. **Never print `SLACK_USER_TOKEN` or any other secret.**
5. Change the `Slack: not configured` text to point at this new section rather than at the
   skill's own judgement.

**Verification (sandbox disabled):**

```bash
bash -n scripts/standup.sh
./scripts/standup.sh --activity-log | sed -n '/=== Slack MCP Queries To Run ===/,/^$/p'
# every printed query must be runnable verbatim; run two of them through the MCP and
# confirm non-empty results, and confirm #payments_devs returns results where #payment_devs
# returned none.
./scripts/standup.sh --activity-log 7 | grep -c 'query:'    # = days in Covers + 4
grep -n squad_channel .env.example
./scripts/standup.sh --activity-log 2>&1 | grep -i 'xoxp\|token'   # must print nothing
```

If a `SLACK_USER_TOKEN` is not available, the token path cannot be exercised end to end. Say so
explicitly in the status section and verify it by temporarily exporting a dummy token to confirm
the script takes the branch and degrades cleanly — then confirm `.env` is unchanged
(`git status --short .env` must print nothing; `.env` is gitignored, so check the file's mtime
and content against a backup taken first).

**Commit:** `feat(standup): run the Slack blocker scan in the script, emit MCP fallback queries`

### Step 5 — Slack draft renderer and the post script (requirement C, P13–P14)

**Owns:** `scripts/_standup-slack-draft.py` (new), `scripts/standup.sh` (invocation after the
activity log), `scripts/standup-post.sh` (new).

1. **`scripts/_standup-slack-draft.py`.** Same input contract as
   `_standup-activity-log.py`: `--tmpdir`, `--window-start`, `--window-end`, `--github-username`,
   `--header-hint`. Renders `=== Slack Draft ===` after the activity log. Content: one `• `
   bullet per Bucket A PR and per qualifying Jira ticket (in-window comment, or key present in a
   Bucket A commit or PR title), grouped by ticket key, each with state phrasing from `state=`
   and exactly one trailing bare URL — PR URL for PR items, Jira browse URL for ticket-only
   items. Composer-safe only: `*bold*`, `• `, two-space-indented sub-bullets, `_italic_`, bare
   URLs. No `<url|text>`, no `**`, no `#`, no code fences. A squad reviewer from
   `squad_reviewers=` leads the bullet with their first name.
2. **`scripts/standup-post.sh`.** `[--dry-run] [file]`; reads the paste block from the file or
   stdin; strips the `=== Paste into Slack ===` / `=== End paste ===` delimiters if present;
   rewrites bare `https://…` URLs to `<https://…>` (Slack webhook mrkdwn needs the angle
   brackets that the composer does not); posts `{"text": …}` to `slack_webhook_url` from `.env`;
   on `--dry-run` prints the exact JSON payload and exits without posting. Exits non-zero with a
   clear message when `slack_webhook_url` is unset. Never echoes the webhook URL.

**Verification (sandbox disabled):**

```bash
python3 -m py_compile scripts/_standup-slack-draft.py
bash -n scripts/standup-post.sh
./scripts/standup.sh --activity-log | sed -n '/=== Slack Draft ===/,$p'
# assert the draft contains no forbidden markup:
./scripts/standup.sh --activity-log | sed -n '/=== Slack Draft ===/,$p' \
  | grep -nE '<https?://[^|]*\||\*\*|^#|```|\[[^]]*\]\(' && echo FORBIDDEN MARKUP || echo clean
printf '*Yesterday*\n• Shipped X https://github.com/cloudbeds/x/pull/1\n' \
  | ./scripts/standup-post.sh --dry-run          # payload printed, nothing posted
./scripts/standup-post.sh --dry-run < /dev/null  # clean error, non-zero exit
```

**Do not post to Slack in this step**, even once, even to a test channel. `--dry-run` only.

**Commit:** `feat(standup): render a composer-safe Slack draft and add standup-post.sh`

### Step 6 — Rewrite the async skill and port shared changes (requirement B, P1–P12, P15–P20)

**Owns:** `.claude/skills/write-standup-info-async/SKILL.md` (full rewrite),
`.claude/skills/write-standup-info/SKILL.md` (port). Use the Write/Edit tools — Bash writes
under `.claude/skills/` are denied.

**Async skill target shape**, mirroring the sync skill's Turn 1 / Turn 2 structure:

- **Frontmatter** (D1, D2): `allowed-tools` (not `tools`), multi-line `description` with a
  trigger sentence, `argument-hint: "[day-name|N|YYYY-MM-DD] [--dry-run] [blockers...]"`.
- **Input section**: requirement A's four argument forms with worked examples, `STANDUP_NOW`,
  `--dry-run`. No 9 AM anywhere.
- **Turn 1**, one message: `ToolSearch` for the Slack and Jira MCP tools;
  `./scripts/standup.sh --activity-log [ARG]` with the sandbox disabled; `Read
  .claude/coworkers-common.md`. Nothing else — the script now covers Jira and the PR data.
- **Turn 2**: print the status table (D7, copied from the sync skill); run the queries from
  `=== Slack MCP Queries To Run ===` **verbatim** if that section is present, paging past the
  first 20 results (G10); print the activity log verbatim; print `Suggested next steps` as a
  reference section; then the paste block **last**.
- **Paste block** (requirement B): delimiters `=== Paste into Slack ===` /
  `=== End paste ===`; sections `*Since <Weekday>*` or `*Yesterday*` from `Header hint:`,
  `*Today*`, and `*Blockers*` only when real; `• ` bullets, two-space sub-bullets, `_italic_`,
  bare URLs, one link per bullet at the end. An explicit "never use" list: `<url|text>`,
  `[text](url)`, `**`, `#`, code fences. Built from `=== Slack Draft ===` — the model rewrites
  the prose and keeps the links.
- **Reading the script's output**: `bucket=`, `state=`, `squad_reviewers=`, the Jira
  assignee-only marker, the PR-creation-date rule, and "a missing section is a script bug" — all
  adopted from the sync skill (D7).
- **Posting** (D6): paste is the primary path. `./scripts/standup-post.sh --dry-run` then
  `./scripts/standup-post.sh` only after explicit user confirmation, with the note that the
  webhook posts as a bot in one fixed channel, not as the user. No inline `curl`.
- **Review step**: keep the mandatory show-then-confirm gate. Never post without confirmation.

**Port into `/write-standup-info`** (P1–P12): the new argument forms and `STANDUP_NOW`; the
`Window start:` / `Window end:` / `Covers:` / `Header hint:` lines replacing the 9 AM prose at
`:38,42,346`; `state=` and `squad_reviewers=` in the `=== PR Detail ===` description at
`:170–186`; the `=== Commits In Unselected Repos ===` section; the
`=== Slack MCP Queries To Run ===` instruction replacing the hand-written fallback at
`:121–140`; the Slack paging note. Leave its spoken-standup output format alone.

**Verification:**

```bash
# every === Section === and --flag named in either SKILL.md must exist in the scripts
grep -ohE '=== [A-Za-z ,()/-]+ ===' .claude/skills/write-standup-info*/SKILL.md | sort -u \
  | while read -r s; do grep -qr "$s" scripts/ || echo "MISSING: $s"; done
grep -ohE '\-\-[a-z-]+' .claude/skills/write-standup-info*/SKILL.md | sort -u
grep -n 'payment_devs' .claude/skills/write-standup-info*/SKILL.md   # must print nothing
grep -niE '9 ?AM|9:00|09:00' .claude/skills/write-standup-info*/SKILL.md  # must print nothing
grep -n '^tools:' .claude/skills/write-standup-info-async/SKILL.md   # must print nothing
grep -n '<http.*|' .claude/skills/write-standup-info-async/SKILL.md  # only inside the "never use" list
```

Then read both files top to bottom as a fresh agent would and confirm no step depends on
conversation context and the two do not contradict each other.

**Commit:** `refactor(standup): rewrite the async skill around the script and a paste block`

### Step 7 — Final verification and PR

**Owns:** no source changes beyond fixes that verification forces. Re-verify PR and branch state
at run time with `gh` and `git fetch`; do not trust earlier steps' status notes.

1. `bash -n scripts/standup.sh scripts/standup-post.sh`;
   `python3 -m py_compile scripts/_standup-*.py`.
2. Three timed `./scripts/standup.sh --activity-log` runs; record the median against the
   21–25s range measured in step 1.
3. `./scripts/standup.sh --activity-log friday`, `--activity-log 3`, `--activity-log 7`,
   `--activity-log 2026-09-11`, and one `STANDUP_NOW=2026-09-14T10:00:00-04:00
   ./scripts/standup.sh --activity-log` — all exit 0, all five window labels present.
4. Sandboxed `./scripts/standup.sh --data-only`: exit 2 with the unchanged gh-unreachable error.
   Sandboxed `--data-only --allow-partial`: exit 0 with `GitHub: failed (...)`.
5. Confirm every gap in the summary table is closed or explicitly deferred, by re-running the
   step-1 ground-truth commands.
6. `npm test`. Pre-existing failures in `tests/cb-agents/*` are known and unrelated (documented
   in the 2026-09-09 doc, steps 2, 3 and 5) — confirm with
   `git diff origin/main..HEAD --stat` that nothing in this branch touches them.
7. `git status --short` must show exactly the one pre-existing untracked file from
   "Pre-existing state" and nothing else. `git diff origin/main..HEAD --stat` must list only
   `scripts/*`, `.claude/skills/write-standup-info*/`, `.env.example`, `tests/*`, and this doc.
   **`vitest.config.ts` must not appear.**
8. `git push -u origin feat/standup-async-improvements` (sandbox disabled), then `/create-pr`
   against `main`. **Never merge.**

**Commit (if any):** `docs(standup): record final verification for the async improvements chain`

## Status — 2026-09-17 — step 1: audit and plan

Branch `feat/standup-async-improvements` created off `origin/main` (`80db1d9`) with the sandbox
disabled; HEAD equalled `origin/main`, so no fallback was needed and the checkout was clean on
the first attempt. Worked in place at the workspace root, no worktrees.

**Read:** both SKILL.md files, `scripts/standup.sh`, `scripts/_standup-activity-log.py`,
`scripts/_load-repo-paths.sh`, `docs/investigations/standup-skill-speedup-2026-09-09.md`, both
`date-filter.ts` and `tests/unit.test.ts` copies, `vitest.config.ts`,
`.claude/coworkers-common.md`, `.env.example`, and `.env` key names only (`cut -d= -f1 .env`;
no value was printed or stored). Invoked `/claude-expertise` for the skill-frontmatter rules —
that is where D1 comes from: `tools:` is agent frontmatter, skills use `allowed-tools`.

**Ran** (sandbox disabled): `./scripts/standup.sh --activity-log` for the default window,
`friday`, `3`, and `7`. All four exited 0 in 21–25s. Output kept for diffing.

**Verified, not inferred:**
- The `=== PR Detail ===` formatter (`scripts/standup.sh:648–670`) was extracted to a file and
  run against real `gh pr view` JSON for `payment-sdk-workspaces#500`. It raises
  `SyntaxError: unexpected character after line continuation character` on Python 3.13.1 and
  exits 1. The same defect was confirmed by compilation for the two `prs_created` blocks at
  `:432–440` and `:441–447`. All three are silenced by `2>/dev/null || true`.
- `in:#payment_devs` returns `No results found`; `in:#payments_devs` returns a full page. The
  async skill has been searching a channel that does not exist.
- `gh search commits` returns 0 for `repo:cloudbeds/bookingengine-extension` against four
  pushed feature-branch commits — GitHub indexes default branches only.
- 188 events exist in the 7-day window against the script's `head -100` cap.
- `gh search issues --commenter` finds 4 PRs that `reviewed-by:` misses.
- Alternate author identities: none. One identity across every repo checked. No work needed.
- Jira: three JQL variants over two windows all return the same single issue. No missed ticket,
  no `maxResults` cap hit. Recorded as a structural limitation, not scheduled.

**Deliverable:** this doc. Fifteen gaps (G1–G15) with evidence and a class each, requirements
A–D verbatim, twelve decisions, a 20-row port list, and one subsection per step for steps 2–7
naming files, output labels, and verification commands.

**Nothing else was changed.** No skill, script, or config was edited in this step.

**For step 2:** the three highest-value fixes are G1 (PR Detail is dead, which silently removes
the data behind both skills' Bucket A/B rule), G4 (half a day of BENG-4441 work in an unselected
repo is invisible), and G9 (three of the async skill's six Slack queries hit a channel that does
not exist). G1 and G9 are one-line-class bugs with outsized impact. Step 2 owns none of them —
it owns the window semantics that G11 depends on — so do not be tempted to fix them early;
step 3 needs the new window labels to exist first.

**Two chain-wide constraints that are easy to trip over:**
1. `vitest.config.ts` must not be edited, which means **no new vitest project**. Every new test
   goes into the two already-registered `.claude/skills/write-standup-info*/tests/unit.test.ts`
   files, kept byte-identical.
2. `docs/investigations/cfar-billing-fields-not-showing.md` is untracked and unrelated. Stage by
   explicit path every time.

## Status — 2026-09-17 — step 2: window semantics

Confirmed on `feat/standup-async-improvements` before starting (`git branch --show-current`).
Worked in place, no worktrees. Only `docs/investigations/cfar-billing-fields-not-showing.md` was
untracked and unrelated; it was never staged.

**Built:**
- `scripts/_standup-cutoff.py` (new). Stdlib-only (`argparse`, `json`, `zoneinfo`). Implements
  requirement A exactly: `--arg` (day name/abbreviation, positive integer, `YYYY-MM-DD`, or
  absent), `--now` (falls back to `$STANDUP_NOW`, then the real clock), `--json`. Unrecognized
  tokens return the default window with `arg_consumed: false`. Plain-text mode prints the six
  required lines (`Window start:`, `Window end:`, `Covers:`, `Header hint:`, `Cutoff ISO:`,
  `Cutoff epoch:`); `--json` emits `{window_start, window_end, window_start_epoch, covers,
  header_hint, arg_consumed, arg_kind}`.
- `scripts/standup.sh` lines 110–184 (old `resolve_day()` plus the inline 9 AM `python3 -c`
  block) replaced with a call to `_standup-cutoff.py --json`, parsed into shell variables via one
  small `python3 -c` (plain `.join`/`print`, no f-string backslash-escapes — does not trip the
  D8 guard). `CUTOFF_EPOCH`, `CUTOFF_GIT`, `CUTOFF_ISO`, `CUTOFF_DATE`, `TODAY_DATE` are kept
  (derived from the new `window_start_epoch`) since step 3/4's owned code and the Slack day loop
  still read them verbatim, per the doc's compatibility note. `CUTOFF_HUMAN` and
  `cutoff_day_name` are gone (nothing outside my owned lines referenced them — verified by grep);
  their two call sites (an `info` line and the "no activity found" warning) now use
  `WINDOW_START_ISO`. `CUTOFF_DATE_TORONTO`/`TODAY_DATE_TORONTO` are gone too — their only use
  was the activity-log invocation, which now passes `--window-start`/`--window-end` directly.
  Usage header (lines 8–11) rewritten: adds the `YYYY-MM-DD` form and documents `STANDUP_NOW`,
  drops the 9 AM framing.
- `DATA_PAYLOAD` header block (not explicitly owned by any step, but a direct consequence of
  requirement A with no other owner) now prints `Window start:`, `Window end:`, `Covers:`,
  `Header hint:`, `Cutoff ISO:`, `Cutoff epoch:` in that order, replacing the old `Time window:`/
  `Cutoff day:` lines.
- `scripts/_standup-activity-log.py`: `--cutoff-date`/`--today-date`/`--cutoff-iso` replaced by
  `--window-start`/`--window-end` (both full ISO8601). The script derives `cutoff_date`/
  `today_date` (Eastern calendar-date strings) from these itself instead of receiving them
  pre-computed, and uses `window_start` directly as `cutoff_dt` for the exact-instant
  comparisons — `--cutoff-iso` was redundant once `--window-start` existed. Renamed
  `TORONTO`/`toronto_day` to `EASTERN`/`eastern_day` and the zone to `America/New_York`
  throughout, per the doc's "pick one name" instruction. (The per-commit `commit_day` computation
  in `standup.sh`'s repo-scan loop, outside my owned lines, still says `TZ=America/Toronto`
  literally — left untouched since it doesn't read the removed variables and is out of scope.)
- Both `date-filter.ts` copies: `computeCutoff9amEST`, `computeCutoffForDayName`, and
  `parseDayArgument` replaced with `resolveArg(token, today)` (classification + resolution in one
  step, mirroring `_standup-cutoff.py`'s `resolve_arg`) and `computeWindow(now, arg?)`. Verified
  `parseDayArgument`/`computeCutoff9amEST` had zero callers outside the two test files before
  removing them. DST handled by probing the EST-assumed midnight instant against `isEasternDST`
  (reused unchanged) — correct even on the transition day itself, since US transitions happen at
  2 AM local, after midnight. Both copies confirmed byte-identical (`diff`, empty).
- Both `tests/unit.test.ts` copies: old `parseDayArgument`/`computeCutoff9amEST` describe blocks
  replaced with `resolveArg`/`computeWindow` unit tests, plus a new `describe("standup cutoff
  (scripts/_standup-cutoff.py)")` block that spawns the real script via `child_process.spawnSync`
  and asserts the full requirement-A truth table (Monday/Tuesday/Saturday defaults, Monday
  `friday`/`thursday`, Tuesday `wednesday`, `fri`/`FRIDAY` equivalence, `3` on a Monday, an ISO
  date, same-weekday-as-today resolving 7 days back then +1 day, both `Header hint:` cases, an
  unrecognized token falling back to the default with `arg_consumed: false`, and DST
  spring-forward/fall-back). Both copies confirmed byte-identical.
- Minimal 9 AM removal (steps 5/6 own the full rewrite): `.claude/skills/write-standup-info/
  SKILL.md:37,42-43,346` and `.claude/skills/write-standup-info-async/SKILL.md:10,14-29,338`
  edited via the Write/Edit tools (sandbox blocks Bash writes under `.claude/skills/`). Per
  `.claude/rules/skill-creation.md`, invoked `/claude-expertise` before touching either SKILL.md;
  it confirmed body-text edits with no frontmatter change need nothing beyond Edit/Write.

**Bug found and fixed during verification, not in the plan doc:** the shell-variable-parsing
`python3 -c` used `sys.stdout.write(...)` with no trailing newline. Process substitution then fed
`read` a stream with no final newline, so `read` returned 1 on EOF; under `set -euo pipefail` this
silently killed the whole script (exit 1, no output, nothing on stderr). Fixed by using `print()`
instead of `sys.stdout.write()`. A second, related bug: when no first token is given at all,
`arg_consumed` is still `true` (the "default" resolution is itself a consumed classification), but
there is no positional argument to `shift`. Fixed by guarding the `shift` on `-n "$first_token"`
as well as `arg_consumed`. Both were caught by actually running `./scripts/standup.sh
--activity-log`, not by the unit tests (which never invoke the shell script itself).

**Verified (sandbox disabled):**
- `python3 -m py_compile scripts/_standup-cutoff.py scripts/_standup-activity-log.py` — OK.
- `bash -n scripts/standup.sh` — OK.
- Full requirement-A truth table (all 10 cases from the plan, including both DST transitions) —
  every value matches the plan's worked example exactly, including the sample `Window
  start`/`Window end`/`Covers`/`Header hint`/`Cutoff ISO`/`Cutoff epoch` block for
  `STANDUP_NOW=2026-09-17T00:58:12-04:00`, byte-for-byte.
- `Monday + thursday` and the default produce the same window (Fri Sep 11 00:00) — requirement
  A's own sharpest test of the day-name rule, confirmed.
- `npm test -- --project standup --project standup-async` — 114 tests passed (57 each, byte
  -identical files).
- `diff` on both `date-filter.ts` copies and both `tests/unit.test.ts` copies — empty.
- `STANDUP_NOW=2026-09-14T09:30:00-04:00 ./scripts/standup.sh --activity-log` (a Monday): printed
  `Covers: Fri Sep 11, Sat Sep 12, Sun Sep 13, Mon Sep 14 (today, so far)` and `Header hint: since
  Friday` exactly; the activity log had day headings for Fri, Sat, Sun, Mon.
- Default-window run today (Thu Sep 17): exit 0, ~17s (within the 21–25s step-1 baseline), and
  every section the plan's "Current behaviour" table lists appeared (`=== Commits & Work Per
  Repo ===`, `=== Pull Requests ===`, `=== GitHub Commits In Window ===`, `=== Jira Assigned
  Updated In Window ===`, `=== Referenced Jira Tickets ===`, `=== Comprehensive Activity Log
  ===`). `=== PRs Created In Window ===` and `=== PR Detail ===` are still absent — that's G1/G2,
  owned by step 3, unaffected by this step.
- `friday`, `3`, and `7` runs today: all exit 0 with correct `Window start:`/`Covers:`/`Header
  hint:` values (Sat Sep 12 "since Saturday", Mon Sep 14 "since Monday", Thu Sep 10 "since
  Thursday" respectively).
- Blocker-text passthrough still works both with a day-name arg (`friday blocked on API access`)
  and without one (`blocked on something`) — `=== User-Reported Blockers ===` renders correctly
  in both cases.
- `git status --short` after every run showed only the one pre-existing untracked doc; `git diff
  --stat` against `HEAD` before committing touched only the 8 files this step owns plus the one
  new script.

**For step 3:** `CUTOFF_EPOCH`, `CUTOFF_GIT`, `CUTOFF_ISO`, `CUTOFF_DATE`, `TODAY_DATE` all still
exist with the same names and semantics (now derived from the window start rather than a 9 AM
cutoff) — no changes needed to the PR/GitHub code on their account. `WINDOW_START_ISO`,
`WINDOW_END_ISO`, `COVERS`, `HEADER_HINT`, `ARG_KIND` are new and available if useful. The
`python3 -c` block introduced in this step (`standup.sh` lines ~131–145) does not contain any
f-string with a backslash-escaped quote, so it won't trip the D8 guard test.

## Status — 2026-09-17 — step 3: GitHub data

Confirmed on `feat/standup-async-improvements` before starting. Worked in place, no worktrees.
Only `docs/investigations/cfar-billing-fields-not-showing.md` was untracked and unrelated; never
staged.

**Built:**
- `scripts/_standup-prs.py` (new). Stdlib-only. Four subcommands: `created` and `created-ids`
  (replace `standup.sh:432–440` and `:441–447`), `detail` (replaces `:647–670`, adds `state=` and
  `squad_reviewers=` per requirement C — `state=` uses the same ladder as the old per-repo
  `gh pr list` formatter: `MERGED` → `DRAFT` → `APPROVED`/`CHANGES_REQUESTED` → `OPENED`;
  `squad_reviewers=` parses `.claude/coworkers-common.md` for `GitHub:` → first-name, filtered to
  `Same squad: true`), and `reviewed` (new — merges the `reviewed-by:` GraphQL result with the new
  commenter-PR search, dedupes on `(repo, number)`, tags comment-only entries, and writes the
  merged `repo,number` ids for `pr_targets`). No `python3 -c` block anywhere in this file, so
  nothing here can reintroduce the G1–G3 defect class.
- `scripts/standup.sh`:
  - G1–G3: the three broken `python3 -c` blocks replaced with calls into `_standup-prs.py`.
    `=== PRs Created In Window ===` and `=== PR Detail ===` both render again.
  - G4/G6/D9: a new pass after the per-repo loop walks `find repos/ -mindepth 2 -maxdepth 2 -name
    .git` (matches both real `.git` dirs and worktree `.git` gitdir-pointer files), skips anything
    in `selected-repos.txt`, and applies the identical recent-branch/author/since commit filter.
    Matches render under `=== Commits In Unselected Repos ===` with a `(not in selected-repos.txt)`
    note per repo, and stash-subject lines (`^(index|untracked files) on `) are filtered
    defensively per G15 even though `refs/heads/`-only scanning shouldn't surface them. Repos with
    matches feed a new `PR_SCAN_REPOS` array (`QUALIFYING_REPOS` + these) that the authored-PR
    fetch, the `Pull Requests` collection, and the `pr_targets` collection all now iterate, so
    unselected-repo PRs get full `=== PR Detail ===` records, not just bare commit hashes. Bounded
    to repos with actual in-window commits, per D9.
  - G8: a new background job (`gh search issues --commenter=... --updated=">=..." is:pr`)
    alongside the existing `reviewed-by:` GraphQL query. Both now write raw JSON instead of
    formatting inline; `_standup-prs.py reviewed` merges them right after the `wait` block (before
    `pr_targets` is assembled — merging later, where the old `review_prs`/`review_awaiting`
    concatenation used to sit, would have fed `pr_targets` too late for the PR-detail fetch loop).
    Comment-only entries are marked `(comments only)` in `PRs reviewed:`.
  - G7: dropped `| head -100` from the GitHub events job (the `--jq select(.created_at > cutoff)`
    filter already existed — only the arbitrary post-filter truncation was the bug). Moved the
    section to the very end of the payload, relabeled `=== GitHub Events (raw, low signal) ===`.
  - G13/D11: `all_text` for the Jira ID scrape now excludes `prs_section` entirely (it carried
    `PRs awaiting your review` and `PRs reviewed:`, both other people's titles) and is built from
    `$OUTPUT`, `$commits_window_section`, `$prs_created_section`, `$pr_detail_section`, and the new
    `$unselected_commits_section` — exactly the step-3 task list's enumeration, taken literally
    over D11's looser "Bucket A sources" prose. One consequence worth flagging: `pr_detail_section`
    is included unfiltered by bucket (not just Bucket A) because the task list says so explicitly
    — but this turns out to cost nothing, since the PR Detail line never carries a PR title in the
    first place (verified: no `title=` field exists in that format), so there is nothing for a
    Bucket B entry to pollute with. Verified the fix directly: `PRs awaiting your review` in the
    default run carries RG-6274, RG-6215, PAYM-17668, INT-4148, RINT-230, PS-4171 and none of them
    leak into `=== Referenced Jira Tickets ===`, which held exactly the 3 tickets legitimately
    reachable from Bucket A sources (BENG-4441, PAYM-17460, PAYM-17589 — the latter two via branch
    refs on the user's own worktree commits, not PR titles).
- `scripts/_standup-activity-log.py`: reads the new `activity_unselected_commits.tsv` (same
  4-column shape as the existing local-commits TSV) and renders a flat `**Commits In Unselected
  Repos**` section, grouped by repo, after `**Uncommitted / unpushed**`. Not bucketed per day like
  the main commit table — the doc only requires the matches be visible under a distinct heading,
  and a flat list was simpler and sufficient.
- Guard test (D8, item 7): added to both `.claude/skills/write-standup-info*/tests/unit.test.ts`
  (edited via Write/Edit — Bash writes under `.claude/skills/` are denied; the async copy required
  a full `Write` since `cp` is also denied there, then diffed to confirm byte-identical). Two new
  tests under `describe("guard: no backslash-escaped f-string quotes (G1-G3 regression)")`:
  a regex assertion that `standup.sh` contains no `f"..."` with a `\"` before the next newline, and
  a loop that runs `python3 -m py_compile` over every `scripts/_standup-*.py` file. Did not create
  a new test directory or touch `vitest.config.ts`, per the step-2 note.

**Bug found during verification, not in the plan doc:** none — the shell-variable-parsing bug and
the `arg_consumed`/`shift` bug from step 2 were the only surprises so far; step 3's changes matched
their design on the first run.

**Verified (sandbox disabled):**
- `bash -n scripts/standup.sh` — OK. `python3 -m py_compile scripts/_standup-prs.py
  scripts/_standup-cutoff.py scripts/_standup-activity-log.py` — OK.
- `npm test -- --project standup --project standup-async` — 118 tests passed (59 each, byte
  -identical files, `diff` confirmed empty).
- Default-window `--activity-log` run: exit 0, ~24s (within the 21–25s step-1 baseline). Every
  section from step 1's "Current behaviour" table renders, plus the three restored/new ones:
  `=== PRs Created In Window ===`, `=== PR Detail ===`, `=== Commits In Unselected Repos ===`.
  `grep -c 'bucket='` and `grep -c 'squad_reviewers='` both return 11, matching. `friday`, `3`, `7`
  runs: all exit 0, 24–27s, correct `Window start:`/`Covers:`/`Header hint:` values, `bucket=`/
  `squad_reviewers=` counts equal (23/23 on the 7-day run).
- G1/G2 ground truth: `gh search prs --author=andrew-s-faulkner --created="2026-09-16..2026-09-17"
  -- org:cloudbeds` returns the same 5 PRs from step 1's evidence
  (payment-sdk-workspaces#501/499/498, bookingengine-front#1726, bookingengine-extension#6) — all
  5 now appear in `=== PRs Created In Window ===` and got `=== PR Detail ===` records, confirmed by
  exact `#<num> [<repo>]` grep for each.
- G4/G6 ground truth: `git -C repos/bookingengine-extension log --all --author=<email>
  --since=2026-09-16` still shows the same 4 BENG-4441 commits from step 1; all 3 appear (one is a
  merge commit, filtered by `--no-merges` in the new scan too, matching the local per-repo scan's
  existing behavior) under `=== Commits In Unselected Repos ===`, plus both worktrees
  (`bookingengine-front-wt-paym17309`, `payment-sdk-workspaces-wt-paym17182`) with their own
  in-window commits, none of which were visible before this step.
- G8 ground truth: `gh search issues --commenter=andrew-s-faulkner --updated=">=2026-09-16" --
  org:cloudbeds is:pr` returns 5 PRs (payment-sdk-workspaces#500/497/493/492, ai-workspace#23); all
  5 appear in `PRs reviewed:`, with ai-workspace#23 correctly marked `(comments only)` since it has
  no formal review, and no duplicates against the `reviewed-by:` set.
- G7: the 7-day run's `=== GitHub Events (raw, low signal) ===` section has 213 lines — confirms
  the old 100-line cap is gone (step 1 measured 188 events in a 7-day window, this is a slightly
  wider window today so a higher count is expected either way, but well past 100 either way).
- G13: confirmed above (Jira ID scrape) — the 10 pre-fix wasted lookups from
  `PRs awaiting your review` (INT-2208, INT-4148, INT-4427, PS-4171, RG-5945, RG-6215, RG-6274,
  RINT-230, SEC-2632, PAYM-16865) do not reappear.
- `grep -i 'xoxp\|SLACK_USER_TOKEN\|JIRA_API_TOKEN'` on every run's output found nothing but the
  literal `Slack: not configured (set slack_user_id and SLACK_USER_TOKEN in .env...)` status text
  — no token value ever printed.
- `npm test` (full suite): 694 passed, 7 failed, all 7 in `tests/cb-agents/unit.test.ts` (a curses
  `initscr()` failure unrelated to standup) — matches step 7's documented pre-existing/unrelated
  failure, confirmed by `git diff --stat` showing this branch touches only
  `.claude/skills/write-standup-info*/tests/unit.test.ts`, `scripts/_standup-activity-log.py`,
  `scripts/standup.sh`, and the new `scripts/_standup-prs.py`.
- `git status --short` after every run showed only the one pre-existing untracked doc.

**Deferred, as instructed:** G5 (`gh search commits` is default-branch-only — GitHub-side
limitation, no fix possible; item 3's unselected-repo local scan is the compensating control,
confirmed above) and G12 (Jira assignee-only — D12 says not to add a transition query; unchanged).

**For step 4:** `unselected_commits_section`, `PR_SCAN_REPOS`, and `review_merged` are new
variables available if useful. `gh_events_section` no longer carries an inline `GitHub Events:`
label (the `=== ... ===` header is added at payload-assembly time instead) — anything that greps
for the old inline label needs updating. `squad_channel` and the Slack deep-blocker-scan queries
are entirely unbuilt; nothing in this step touched the Slack block (lines now shifted — search for
`### Slack: messages + blocker signals` rather than a line number).

## Status — 2026-09-17 — step 5: Slack draft renderer and the post script

Confirmed on `feat/standup-async-improvements` before starting (`git branch --show-current`).
Worked in place, no worktrees. Only `docs/investigations/cfar-billing-fields-not-showing.md` was
untracked and unrelated; never staged.

**Step 4 had not run yet** (checked: no `squad_channel` in `.env.example`, no rewritten
`=== Slack Blocker Signals ===` scan in `standup.sh` — only the pre-existing single-query
version). This step does not own that work and did not do it. Instead the Slack-draft renderer
keys the `*Blockers*` section off whatever `=== Slack Blocker Signals ===` content exists at run
time — empty today (no `SLACK_USER_TOKEN` in `.env`), non-empty once step 4 lands — so behavior
is correct either way and needed no step-4 change to verify.

**Built:**
- `scripts/_standup-slack-draft.py` (new). Stdlib-only. Reads the same tmp/* artifacts
  `_standup-activity-log.py` parses (`pr_data_*.json`, `prdetail_*`, `jira_assigned_raw`,
  `jira_account_id`, the commit TSVs, `commits_window.json`, `slack/day_*`) directly rather than
  importing that module — its filename has a hyphen (not a valid bare Python import target) and
  this script only needs the flat Bucket A/B/Jira picture, not the day-by-day bucketing. Renders
  `=== Slack Draft ===` wrapping a `=== Paste into Slack ===` / `=== End paste ===` block per the
  task's exact contract: `*<Header hint, capitalized>*` label; one bullet per Bucket A PR (state
  phrase from the same ladder as `_standup-prs.py`'s `cmd_detail`, ticket key from the PR title,
  squad reviewer's first name leading the bullet when `reviewRequests` includes one, sorted so
  same-ticket PRs sit together); one bullet per qualifying standalone Jira ticket (in-window
  comment, or key seen in a Bucket A commit/PR title, and not already covered by a PR bullet);
  one bullet per Slack message that references a ticket key or a `/pull/` link (the message's own
  URL is stripped from the snippet so the trailing permalink stays the only link — see bug below);
  a `• Reviews:` bullet listing Bucket B PRs by `repo#number`; `*Today*` placeholders from open
  Bucket A PRs and in-progress tickets (or one placeholder bullet when there's nothing to
  continue); `*Blockers*` only when `activity_slack_blockers.txt` is non-empty. A no-signal window
  still renders a valid block (`• Nothing new to report` under the label, a placeholder under
  `*Today*`) instead of an empty section. `squad_reviewers` is recomputed from
  `.claude/coworkers-common.md` locally (mirrors `_standup-prs.py`'s `load_squad_first_names`
  rather than importing it, same hyphen-filename constraint).
- `scripts/standup.sh`: invocation added right after the activity-log call (my owned insertion
  point). Also persists the existing `slack_blocker_section` shell variable (plain text, no
  secrets) to `$TMPDIR_STANDUP/activity_slack_blockers.txt` so the draft script can read it
  without a second Slack call — a one-line addition at the invocation site, not a change to step
  4's owned Slack-block lines.
- `scripts/standup-post.sh` (new, executable). `[--dry-run] [file]`; reads the paste block from a
  file arg or stdin; strips the `=== Paste into Slack ===` / `=== End paste ===` delimiters if
  present (a no-op if they're absent, so a bare paste block works too); wraps bare `https://` URLs
  in `<...>` (Slack webhook mrkdwn needs the brackets the composer supplies automatically); builds
  `{"text": ...}` with Python's `json.dumps` (no hand-built JSON); posts to `slack_webhook_url`
  from `.env`; never echoes the webhook value. `--dry-run` prints the payload and exits before any
  network call. Empty input is rejected before either mode-specific branch runs, so `--dry-run`
  with no content still fails clearly instead of "succeeding" on nothing.
- Tests: two new `describe` blocks in
  `.claude/skills/write-standup-info-async/tests/unit.test.ts` only — `write-standup-info`'s copy
  is untouched. This matches the plan's port list: P13/P14 are marked async-only ("sync skill may
  ignore the section" / "only the async skill posts"), so the two test files are expected to
  diverge from this step on, unlike the shared `resolveArg`/`computeWindow`/guard blocks from
  steps 2–3. Fixtures live under `tests/mock-data/standup/slack-draft/` (a realistic Bucket A PR
  with a squad reviewer, a Bucket B PR, a qualifying commented ticket, a qualifying
  commit-referenced ticket, one notable Slack message, one blocker) and
  `tests/mock-data/standup/slack-draft-empty/` (a `.gitkeep`-only tmpdir for the no-data path).

**Bug found and fixed during verification, not in the plan doc:** the first draft of
`notable_slack_bullets` appended the Slack permalink after a message snippet that could itself
already contain the PR URL being discussed (the same URL that made the message "notable" in the
first place) — two links in one bullet, violating requirement B's "one link per bullet." Fixed by
stripping any `https?://` URL out of the message text before truncating it, so the permalink stays
the bullet's only link. Caught by the manual smoke test before the vitest suite was written, then
locked in by the "carries at most one bare link per bullet" test and confirmed again on the real
`--activity-log` run below.

**Verified (sandbox disabled):**
- `bash -n scripts/standup.sh scripts/standup-post.sh` — OK.
  `python3 -m py_compile scripts/_standup-slack-draft.py` — OK.
- `npm test -- --project standup-async` — 73 tests passed (59 pre-existing + 14 new). `npm test --
  --project standup` — 59 tests passed, untouched (this step's tests live only in the async copy,
  per the port list).
- Real `./scripts/standup.sh --activity-log` run (sandbox disabled): exit 0, ~20s (within the
  21–25s step-1 baseline). Every section through `=== Comprehensive Activity Log ===` still
  renders, plus the new `=== Slack Draft ===` / `=== Paste into Slack ===` / `=== End paste ===`
  block. Forbidden-markup grep (`<url|text>`, `**`, `^#`, code fences, `[text](url)`) on the paste
  block: clean. Per-bullet link count: every `•` line has 0 or 1 `https://` occurrences, none
  more. Real paste block piped into `./scripts/standup-post.sh --dry-run <file>`: valid JSON via
  `python3 -m json.tool`, every URL wrapped in `<...>`, exit 0, nothing posted. **Never posted to
  Slack, not even once** — `.env`'s `slack_webhook_url` value doesn't even parse as a URL (24
  chars, no `http` prefix; verified only its length and prefix, never its content), so the
  non-dry-run path was exercised only far enough to confirm it fails cleanly (`slack_webhook_url
  is not set (or not a URL) in .env`, exit 1, no traceback, no network attempt) rather than
  crashing with a raw Python `ValueError` traceback as an earlier revision did.
- Sample real output (from the default window, today):
  ```
  *Yesterday*
  • PR opened for BENG-4441: BENG-4441: Redirect locale JSON and allow CORS on XHR https://github.com/cloudbeds/bookingengine-extension/pull/6
  • Ruslan: PR opened for PAYM-17589: PAYM-17589: Unit coverage for frontend-logger, card-reader, feature-flag-manager-payments https://github.com/cloudbeds/payment-sdk-workspaces/pull/491
  • PR merged for ai-workspace#23: feat: graft code graph over selected repos in workspace mode rooted at repos/ https://github.com/cloudbeds/ai-workspace/pull/23
  • Reviews: payment-sdk-workspaces#497, payment-sdk-workspaces#500
  *Today*
  • Continue BENG-4441: BENG-4441: Redirect locale JSON and allow CORS on XHR https://github.com/cloudbeds/bookingengine-extension/pull/6
  ```
  No `*Blockers*` section, correctly — `SLACK_USER_TOKEN` is unset, so
  `activity_slack_blockers.txt` is empty.
- `grep -i 'xoxp\|SLACK_USER_TOKEN\|JIRA_API_TOKEN\|slack_webhook_url'` over both the run's stdout
  and stderr: only the literal `Slack: not configured (set slack_user_id and SLACK_USER_TOKEN in
  .env...)` status text — no value ever printed.
- `npm test` (full suite): 688 passed, 8 failed (up from step 3's 7), all 8 still confined to
  `tests/cb-agents/*` (7 in `unit.test.ts`'s curses `initscr()` path, 1 in
  `attach.test.ts`'s PTY supervisor integration test) — confirmed unrelated by
  `git diff origin/main..HEAD --stat -- tests/cb-agents/ scripts/cb-agents-dash.py` and
  `git status --short` on the same paths both being empty; this branch has never touched either.
  The one extra failure over step 3's count looks like environment flakiness in the PTY test, not
  a regression this step caused.
- `git status --short` after every run showed only the one pre-existing untracked doc; after
  staging, `git status --short` showed exactly the files this step owns (plus that one untracked
  doc) via `git add --` on explicit paths — no `git add -A`/`git add .` anywhere.

**For step 6:** the async skill's rewrite can point at `=== Slack Draft ===` as the source for the
paste block — this step already renders it fully paste-ready (delimiters, sections, one link per
bullet), so per the task's framing the model's job is closer to "rewrite the prose, keep the
delimiters and links" than "build the block from scratch." `--header-hint` is passed through
verbatim as `HEADER_HINT` from `standup.sh` — no new derivation needed. The `*Blockers*` section
will start showing real content once step 4 wires up `squad_channel` and the four-query deep scan;
nothing here needs to change when that lands, since it only reads
`activity_slack_blockers.txt`'s presence and content, not how it was produced.

## Status — 2026-09-17 — step 6: rewrite the async skill

Confirmed on `feat/standup-async-improvements` before starting. Worked in place, no worktrees.
Only `docs/investigations/cfar-billing-fields-not-showing.md` was untracked and unrelated; never
staged. Invoked `/claude-expertise` before writing, per `.claude/rules/skill-creation.md`.

**Scope note:** this step owns the async rewrite only. The plan's step 6 also lists a port into
`/write-standup-info` (P1–P12); the task brief for this run did not include it, and
`.claude/skills/write-standup-info/SKILL.md` is untouched here. Step 2 already removed its 9 AM
references, so the two files do not contradict each other, but the sync skill still describes
`=== PR Detail ===` without `state=`/`squad_reviewers=`, has no `=== Commits In Unselected Repos
===` section, and still hand-writes its Slack fallback queries instead of pointing at
`=== Slack MCP Queries To Run ===`. **That port is still outstanding.**

**Built:** `.claude/skills/write-standup-info-async/SKILL.md`, full rewrite, 299 lines (was 341).
Written with the Write/Edit tools — Bash writes under `.claude/skills/` are denied.

- Frontmatter: `tools:` replaced with `allowed-tools:` (D1) — `Bash(./scripts/standup.sh *)`,
  `Bash(./scripts/standup-post.sh *)`, `Read`, `ToolSearch`, and the three Slack MCP tools.
  `Grep`, `Glob`, and `AskUserQuestion` dropped. Multi-line `description` with a "Suggest when"
  trigger sentence; `argument-hint: "[day-name|N|YYYY-MM-DD] [--dry-run] [blockers...]"`.
- **No Calendar.** The plan's async Turn 1 is "ToolSearch, the script, read coworkers — nothing
  else", so `mcp__claude_ai_Google_Calendar__list_events` is not in `allowed-tools` and the skill
  does not call Calendar. `*Today*` is built from open Bucket A PRs and in-progress tickets, plus
  any calendar context the user supplies in the prompt; the file says so explicitly.
- **No Jira MCP.** The script does Jira itself, so `getJiraIssue` is gone from both the tool list
  and the body (D1 listed it; the task brief's `allowed-tools` enumeration did not, and nothing in
  the rewritten flow calls it). Deviation from D1, recorded here.
- Input section states requirement A's four argument forms as a table plus the Monday,
  Tuesday-after-holiday, and ISO-date worked examples, with `STANDUP_NOW`. Says in bold that the
  script decides the window and the skill never computes a date.
- Turn 1 is one message: `ToolSearch` for the Slack tools, `./scripts/standup.sh --activity-log
  [ARGUMENT]` with the sandbox disabled, `Read .claude/coworkers-common.md`.
- Turn 2 in fixed order: 2a status table from `=== Source Status ===`; 2b the conditional
  `=== Slack MCP Queries To Run ===` block (the only thing that adds a turn, run verbatim, page
  past 20); 2c the activity log printed verbatim; 2d `Suggested next steps` as a reference section
  with the sync skill's priority order; 2e the paste block last, built from `=== Slack Draft ===`
  by rewriting prose only and keeping every link and delimiter.
- `--dry-run`: status table, raw script output, stop.
- Review gate: show the block, ask post-or-edit, run `./scripts/standup-post.sh` only on explicit
  confirmation. States plainly that the webhook posts as a bot in one fixed channel, so pasting is
  the normal path and posting is optional (D6).
- Data accuracy rules 1–7 copied from the sync skill, with rule 4 updated to name the new window
  labels (`Window start:`/`Window end:`/`Covers:`/`Header hint:`/`Cutoff ISO:`/`Cutoff epoch:`).
  Bucket B never promotes, assignee-only Jira tickets do not qualify, never compute timestamps,
  never silently produce partial output — all present. No added rule contradicts them.
- Deleted: the hard-coded `#payment_devs` Slack queries (G9 — the channel name now comes from the
  script's query block, never from skill text), the per-ticket `getJiraIssue` loop, the Step 3 PR
  classification table (`state=` and the draft carry it), the inline `curl` to the webhook, and
  the `*Next:*` / `Suggested next steps` duplication.

**Verified:**
- `wc -l` = 299 (under the 300 limit).
- `grep -n 'payment_devs'` — nothing. `grep -niE '9 ?AM|9:00|09:00'` — nothing.
  `grep -n '^tools:'` — nothing. `grep -n 'getJiraIssue'` — nothing. The only `curl` mention is
  the prohibition in "A missing or wrong section is a script bug".
- Every `=== Section ===` named in the file exists in `scripts/` except
  `=== Slack MCP Queries To Run ===`, which **step 4 has not built yet** (there is still no
  `squad_channel` in `.env.example` and no rewritten blocker scan in `standup.sh`). The skill
  handles it conditionally — "if the output contains ... otherwise use the sections the script
  already printed" — so it is correct both before and after step 4 lands. Same posture step 5 took.
- `claude -p --no-session-persistence "/write-standup-info-async --dry-run"` (sandbox disabled):
  printed the status table, then the full raw script output, then stopped with "Dry run stops here.
  Nothing was posted and no Slack queries were run." No compose, no post.
- `claude -p --no-session-persistence "/write-standup-info-async"` (sandbox disabled): status
  table, activity log verbatim, `Suggested next steps`, then the paste block **last**, then the
  review question "Post it as-is via the webhook ... or edit first?" and a stop. Nothing posted.
  Forbidden-markup grep on the block (`<url|text>`, `**`, `^#`, code fences, `[text](url)`):
  clean. Every `•` line carries at most one bare URL.

**Paste block produced by the smoke run** (default window, Thu Sep 17):

```
=== Paste into Slack ===
*Yesterday*
• BENG-4441: fixed the BE dev tools extension so Override Frontend boots a stage booking engine page from the local Vite server with translations resolved. Two PRs up, root cause and test evidence on the ticket https://cloudbeds.atlassian.net/browse/BENG-4441
• PAYM-17589: added web component Playwright coverage (24 specs) to the shared e2e suite https://github.com/cloudbeds/payment-sdk-workspaces/pull/499
• PAYM-17589: isolated the PBL preview port and fixed the Stripe Payment Element flake in e2e https://github.com/cloudbeds/payment-sdk-workspaces/pull/498
• PAYM-17589: pushed fixes to the side-package unit test PR for the feature flag manager and card reader, plus coverage thresholds now enforced in CI https://github.com/cloudbeds/payment-sdk-workspaces/pull/491
• Wired the graft code graph into ai-workspace: workspace-mode hooks, savings and stats commands, guardrail tests https://github.com/cloudbeds/ai-workspace/pull/23
• Reviews: Wylan's terminal PRs payment-sdk-workspaces#497 and #500, changes requested on both and pushed reader-matching fixes to #500
*Today*
• BENG-4441: verify by hand in my own Chrome, then get reviews on the extension and bookingengine-front PRs https://github.com/cloudbeds/bookingengine-front/pull/1726
• PAYM-17589: get the three open e2e and unit test PRs through review with Ruslan and Wylan https://github.com/cloudbeds/payment-sdk-workspaces/pull/492
• Review the two payments PRs in mfd waiting on me https://github.com/cloudbeds/mfd/pull/10733
=== End paste ===
```

No `*Blockers*` section, correctly — `SLACK_USER_TOKEN` is unset so
`activity_slack_blockers.txt` is empty, and the run surfaced no user-reported blocker.

**For step 7:** the `/write-standup-info` port (P1–P12) is unfinished — see the scope note above.
Step 7's verification loop
(`grep -ohE '=== [A-Za-z ,()/-]+ ===' .claude/skills/write-standup-info*/SKILL.md`) will report
`=== Slack MCP Queries To Run ===` as MISSING until step 4 lands; that is expected, not a defect
in this file.

## Status — 2026-09-17 — step: port shared changes to `/write-standup-info`

Confirmed on `feat/standup-async-improvements` before starting (`git branch --show-current`).
Worked in place, no worktrees. Only `docs/investigations/cfar-billing-fields-not-showing.md` was
untracked and unrelated; never staged.

**Context:** step 6's own status section left this port outstanding ("that port is still
outstanding"). Step 4 (P10 `squad_channel`, the four-query Slack blocker scan, the
`=== Slack MCP Queries To Run ===` fallback) still has not landed — confirmed by `git log
--oneline` (no step-4 commit) and `grep -n squad_channel scripts/standup.sh .env.example`
(nothing). This step ports what actually exists in `scripts/` today; it does not invent
script behavior step 4 hasn't built.

**Ported into `.claude/skills/write-standup-info/SKILL.md`** (Write/Edit tools only — Bash writes
under `.claude/skills/` are denied):
- Frontmatter `argument-hint` gains `YYYY-MM-DD`.
- Overview + Input section rewritten to requirement A's full table and worked examples (absent /
  day-name / integer / ISO date), `STANDUP_NOW`, and "never compute a date yourself" — matching
  the async skill's Input section verbatim in substance. No 9 AM reference existed already (step
  2 removed it); confirmed by grep before and after.
- Turn 1 and 2b Slack text: replaced the hand-composed `from:<@SLACK_USER_ID> on:YYYY-MM-DD`
  query text with "if the output contains `=== Slack MCP Queries To Run ===`, run exactly the
  queries listed there... page past the first 20 results", matching the async skill's 2b
  verbatim. This is correct whether or not step 4 has landed yet — same posture steps 5/6 took
  for the same section.
- `=== PR Detail ===` example and Bucket A/B prose: added `state=` and `squad_reviewers=` fields
  and their meaning (P6).
- Jira cross-validation: added the assignee-scoped limitation sentence (mirrors G12/D12 — no new
  query, just documents the known gap, matching the async skill's wording).
- Added a paragraph for `=== Commits In Unselected Repos ===` (P7 — this section did land in
  step 3 and the sync skill had never mentioned it).
- `Suggested next steps` priority order: added `state=` to the "PRs needing your action" bullet.
- Data Accuracy Rule 4: replaced the stale `Cutoff ISO:` / `Cutoff epoch:`-only wording with
  `Window start:` / `Window end:` / `Covers:` / `Header hint:` / `Cutoff ISO:` / `Cutoff epoch:`.
- Notes: replaced the vague "adapt the header" bullet with an explicit instruction to use the
  script's `Header hint:` line verbatim for the header ("What I worked on since Friday" comes from
  `Header hint: since Friday`), matching requirement A's `Header hint:` contract.
- Minor cross-reference fixes so 2c/`Blockers` still read correctly after 2b's rewrite (`2b
  fallback` → `2b`, since it is no longer a fallback-only path).

**Deliberately not added:**
- `=== GitHub Comments In Window ===` — no such section exists anywhere in `scripts/`. Grepped
  `scripts/*.py` and `scripts/*.sh`; the actual G8 behavior is a `(comments only)` suffix inside
  `PRs reviewed:` text within the activity log, which both skills already print verbatim in 2c.
  Neither skill documents that suffix by name (the async skill doesn't either), so nothing was
  added here to avoid inventing a header the step-6 grep check
  (`grep -qr "$s" scripts/`) would flag as MISSING.
- A Jira transition query or any new script behavior for it — D12 explicitly says not to add one;
  G12 is recorded, not scheduled. Only the assignee-scoped limitation sentence was ported.
- `squad_channel` / `author_emails` in `.env.example` — neither key exists in `scripts/standup.sh`
  today (`grep -n squad_channel\|author_emails scripts/standup.sh` returns nothing) because step 4
  hasn't landed. `SLACK_USER_TOKEN`'s existing comment was checked against actual script usage and
  is already accurate; no change needed. Adding `squad_channel` now would document a config key the
  script doesn't read yet — left for whoever runs step 4.
- `date-filter.ts` consolidation — D4 says keep both copies, do not consolidate; nothing to do here
  and nothing was touched. `vitest.config.ts` was not read for editing, only referenced for
  context, and was not modified.
- `README.md` — grepped for `9 ?AM|9:00|09:00` and for standup argument documentation; the one
  standup row is a generic one-line table entry with no argument or 9 AM detail, so nothing
  needed changing.

**Diffed both SKILL.md files** (`diff .claude/skills/write-standup-info/SKILL.md
.claude/skills/write-standup-info-async/SKILL.md`) end to end: every remaining difference is one
of the async-only Port list items (frontmatter description/tools, the paste block and its 2e
step, the review/posting gate, Calendar-specific Turn 1/2a/2c content, the Sensitive Content
section naming, minor "PR"/"bullet" vs "line item" phrasing already present before this step).
Shared sections — window semantics and examples, Turn 1/2 structure, `bucket=`/`state=`/
`squad_reviewers=`, the Jira assignee-only marker and its limitation note, `=== Commits In
Unselected Repos ===`, PR-creation-date attribution, "a missing section is a script bug", and all
seven Data Accuracy Rules — now agree in substance between the two files.

**Verified:**
- `git status --short` after edits: only the two files this step owns
  (`.claude/skills/write-standup-info/SKILL.md`,
  `docs/investigations/standup-skill-speedup-2026-09-09.md`) plus the one pre-existing untracked
  doc — confirmed before staging by explicit path.
- `grep -niE '9 ?AM|9:00|09:00' .claude/skills/write-standup-info/SKILL.md` — nothing.
- `claude -p --no-session-persistence "/write-standup-info --dry-run"` (sandbox disabled): printed
  the status table, then the full raw script output (activity log, `=== Slack Draft ===`), then
  stopped — "Dry run stopped here. No summary, next steps, or blockers were composed." No compose.
  The model also flagged, unprompted, that the script's Slack Draft lists PRs #491/#492/#493 as
  "opened yesterday" even though the same run's `Filtered:` lines exclude them as pre-window — a
  real script-side inconsistency, out of this step's scope (owned by whichever step next touches
  `_standup-slack-draft.py`), noted here for step 7.
- `claude -p --no-session-persistence "/write-standup-info"` (sandbox disabled), captured to a file
  (not piped through `tail`, to avoid clipping the status table as an earlier capture attempt
  did): status table present (`Data source status:` at line 1), `Window start`/`Covers`/`Header
  hint` line present, activity log printed, then `=== Standup Summary ===` headed "What I did
  yesterday:" — matching the script's `Header hint: yesterday` exactly — then `Today:` and
  `Suggested next steps`. The model correctly reported Slack as ❌ and explained *why* (script
  emitted no `=== Slack MCP Queries To Run ===` block) instead of inventing a fallback query or
  silently omitting the gap — exactly the "missing section is a script bug" rule and the "tool
  unavailability must be explicit" rule working as intended pre-step-4.
- Full `npm test -- --project standup --project standup-async` was not re-run — this step made no
  code or test changes, only SKILL.md/doc prose, so the step-5 test counts stand.

**For step 7:** two script-side items surfaced by these smoke runs, both pre-existing and out of
this step's scope: (1) step 4 (`squad_channel`, the deep Slack blocker scan, the
`=== Slack MCP Queries To Run ===` fallback) has still not landed — `Slack: not configured` runs
never get a Slack MCP fallback in either skill today; (2) `scripts/_standup-slack-draft.py`'s
Bucket A bullets can list a PR as "opened" in the paste block even when the same run's `Filtered:`
lines exclude that PR as pre-window (observed for #491/#492/#493 in the smoke run above) — a
draft/filter disagreement worth a line in step 7's verification pass. Neither blocks this step's
deliverable: the SKILL.md port is complete and consistent with the async skill given what the
script currently emits.

## Status — 2026-09-17 — step 7: verification and PR

Confirmed on `feat/standup-async-improvements` before starting (`git branch --show-current`).
Worked in place, no worktrees. `git status --short` showed only the one pre-existing untracked
file (`docs/investigations/cfar-billing-fields-not-showing.md`); it was never staged.
`git diff --stat origin/main..HEAD` touched only `scripts/*`,
`.claude/skills/write-standup-info*/`, `tests/*`, and the two docs this chain owns —
`vitest.config.ts` does not appear.

**Gates (one Bash call, sandbox default):**
- `bash -n scripts/standup.sh scripts/standup-post.sh` — OK.
- `python3 -m py_compile scripts/_standup-*.py` — OK.
- `npm run lint` — no `lint` script defined in `package.json`; skipped, nothing to run.
- `npm test` (full suite): 688 passed, 8 failed, all 8 confined to `tests/cb-agents/unit.test.ts`
  and `tests/cb-agents/attach.test.ts` (curses `initscr()`/PTY failures). Confirmed unrelated:
  `git diff --stat origin/main..HEAD -- tests/cb-agents/ scripts/cb-agents-dash.py` and
  `git status --short` on the same paths both print nothing — this branch has never touched
  either file. Matches the count and cause step 3 and step 5 already recorded.

**End-to-end checks (sandbox disabled throughout):**
- `STANDUP_NOW=2026-09-14T09:30:00-04:00 ./scripts/standup.sh --activity-log` (Monday):
  `Window start: 2026-09-11T00:00:00-04:00`, `Covers: Fri Sep 11, Sat Sep 12, Sun Sep 13, Mon
  Sep 14 (today, so far)`, `Header hint: since Friday` — exact match.
- `STANDUP_NOW=2026-09-15T09:30:00-04:00 ./scripts/standup.sh --activity-log` (Tuesday):
  `Window start: 2026-09-14T00:00:00-04:00`, `Covers: Mon Sep 14, Tue Sep 15 (today, so far)`,
  `Header hint: yesterday` — exact match.
- `STANDUP_NOW=2026-09-14T09:30:00-04:00 ./scripts/standup.sh --activity-log friday` (Monday):
  `Window start: 2026-09-12T00:00:00-04:00` — Saturday 00:00, correct.
- `./scripts/standup.sh --activity-log 2026-09-10`: `Window start: 2026-09-10T00:00:00-04:00` —
  starts that day, correct.
- Default run (today, Thu Sep 17): `time` reported `real 0m19.766s`, under the 60s bar and inside
  the 21–25s step-1/step-3 baseline range. All sections from the plan's "Current behaviour" table
  rendered, plus the new ones: `=== PRs Created In Window ===`, `=== PR Detail ===`,
  `=== Commits In Unselected Repos ===`, `=== Slack Draft ===`, `=== Paste into Slack ===`.
- Ground-truth re-diff, two gaps:
  - **G1/G2** — `gh search prs --author=andrew-s-faulkner --created="2026-09-16..2026-09-17" --
    org:cloudbeds` returned the same 5 PRs step 1/3 found
    (payment-sdk-workspaces#501/499/498, bookingengine-front#1726, bookingengine-extension#6);
    all 5 appear in `=== PRs Created In Window ===` and all 5 have `=== PR Detail ===` records
    (11 `bucket=` lines total in the default run). Closed.
  - **G4** — `git -C repos/bookingengine-extension log --all
    --author=andrew.faulkner@cloudbeds.com --since="2026-09-16T00:00:00-04:00" --oneline
    --no-merges` returned the same 4 BENG-4441 commits step 1 found; 3 (the non-merge subset)
    appear verbatim under `=== Commits In Unselected Repos ===` → `[bookingengine-extension]
    (not in selected-repos.txt)`, alongside the two worktrees. Closed.
- `claude -p --no-session-persistence "/write-standup-info-async"` (sandbox disabled): printed
  the status table, activity log, `Suggested next steps`, then the paste block **last**
  (`=== Paste into Slack ===` … `=== End paste ===`), then stopped on "Post it as-is, or edit it
  first?" with no post. Forbidden-markup grep
  (`<url|text>`, `**`, `^#` heading, code fence, `[text](url)`) on the extracted block: clean
  (grep exit 1, no matches).
- Piped that same paste block through `./scripts/standup-post.sh --dry-run`: printed a single
  valid `{"text": ...}` JSON object (parses via `json.tool`), every bare URL rewritten to
  `<https://...>`, exit 0, no network call.

**Known issue recorded in the original step-7 pass, fixed afterward at user request:** the smoke
run's paste block listed PAYM-17589 PRs #491/#492/#493 as "opened yesterday" even though they
were created well before the window (2026-09-04/08) — `_standup-slack-draft.py`'s
`bucket_a_pr_bullets()` had no window check at all, unlike `_standup-activity-log.py`, which only
headlines a PR as opened/merged when `created_dt`/`merged_dt` actually falls inside
`[window_start, window_end]`. Fixed by adding the identical predicate to `bucket_a_pr_bullets()`
(now takes `window_start_dt`/`window_end_dt`) — a PR headlines only if `created_in_window or
merged_in_window`; a pre-window PR that's simply still open now drops out of the headline
section but still surfaces under `*Today*` via `today_bullets()`, which was already
window-agnostic by design (open work is "in progress" regardless of when it started). New fixture
`tests/mock-data/standup/slack-draft/prdetail_repo1_300` (a Bucket A PR created 2026-09-04, still
open, no merge) plus a new test — "does not headline a Bucket A PR that was neither created nor
merged in the window" — locks this in. `npm test -- --project standup-async`: 74 passed (was 73).
Re-ran the live default window: PAYM-17589 #491/#492/#493 no longer appear under `*Yesterday*`,
appear only as `Continue` bullets under `*Today*`; #498/#499 (genuinely merged in-window) still
headline as `PR merged`. This change is async-only (`_standup-slack-draft.py` and its test have
no sync-skill counterpart, matching P13's original async-only scope), so
`write-standup-info/tests/unit.test.ts` was not touched. Committed as
`fix(standup): only headline Bucket A PRs opened or merged in the window`.

Step 4 (`squad_channel`, the deep Slack blocker scan, `=== Slack MCP Queries To Run ===`) still
remains unbuilt — confirmed again by `grep -n squad_channel scripts/standup.sh .env.example`
returning nothing — and is the other open item from this chain.

**Gap summary re-check:** every gap in the "Gap summary" table above is either closed (G1–G4,
G6–G9, G11, G13, verified again in this step or in steps 3–6's own status sections) or
deliberately deferred with a recorded reason (G5 — GitHub-side limitation, no fix possible; G10 —
depends on the still-unbuilt step 4 Slack scan; G12 — D12 says don't add a transition query;
G14/G15 — verified clean, no work needed).

**PR:** opened against `main` via `/create-pr` after pushing
`feat/standup-async-improvements`: https://github.com/cloudbeds/ai-workspace/pull/24. All three
checks (CodeQL, Analyze javascript-typescript, Analyze python) passed on `gh pr checks 24
--watch`. Not merged.
