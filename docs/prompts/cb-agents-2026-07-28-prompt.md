# CB Agents Organizer

category: CLAUDE
permissions: acceptEdits

## 1 — Phase 0 verification

permissions: bypassPermissions

You are step 1 of a chain implementing the approved plan at
`docs/investigations/claude-agents-cleanup-organization-plan.md` (read it fully first).
Your job is Phase 0 ONLY: verify the plan's assumptions and write findings. Do not build
the tool, do not sweep the backlog, do not delete anything.

Verify, in order:

1. **Archive round-trip.** Pick ONE job from `~/.claude/jobs/` whose `state.json` has
   `state: "done"` and `updatedAt` older than 14 days. Record its id and full `state.json`.
   `mv ~/.claude/jobs/<id> ~/.claude/jobs-archive-test/<id>` (create the dir), then confirm
   the id is absent from `claude agents --json --all`. Move it back, confirm it reappears
   with identical name/state. If the move works but the job does NOT disappear from the
   JSON list, or does not reappear, restore everything and mark this FAILED.
2. **Terminal-job rename.** On the same done job, edit `name` in its `state.json`
   (append ` [RENAME-TEST]`), confirm the new name shows in `claude agents --json --all`,
   then revert and confirm the revert. Mark PASS/FAIL.
3. **Hook rename.** Check the official hooks docs (code.claude.com/docs) for every hook
   event and whether any hook output can set or change a session name. Expected answer: no.
   Record the full current hook event list.
4. **Changelog.** Fetch https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md
   (raw). Local version is 2.1.198 — list any newer or recent entries touching the agent
   view, background jobs, session naming, tagging, archiving, or retention. If Claude Code
   has since shipped native archiving/tags, say so prominently.

Write all findings to `docs/investigations/claude-agents-phase0-findings.md` with a clear
PASS/FAIL per item and a top-line verdict: `PROCEED` (items 1–2 pass) or `BLOCKED` (either
fails) with what broke. Later steps read this file first and stop if it says BLOCKED.
Safety: the only files you may modify under `~/.claude/` are the single test job's dir and
`state.json`, and you must leave them byte-identical to how you found them. Work in the
main checkout (no worktrees — top-level repo rule). Commit the findings doc:
message under 100 chars, `Co-Authored-By: Claude <noreply@anthropic.com>` as a second
`-m` paragraph.

-----[NEXT_PROMPT]-----

## 2 — Core CLI and data layer

Read `docs/investigations/claude-agents-phase0-findings.md` FIRST. If its verdict is
BLOCKED, write a short explanation to
`docs/investigations/claude-agents-implementation-handoff.md` and stop without building.

Otherwise implement Phase 1 of `docs/investigations/claude-agents-cleanup-organization-plan.md`
(read it fully — it is the spec; follow its Design Principles and section C exactly):

- Create `scripts/cb-agents` (bash, or bash dispatching to a python3 helper in `scripts/`
  if JSON handling demands it — follow the conventions of existing scripts like
  `scripts/cb-git` and `scripts/claude-chain`: POSIX-safe, `set -euo pipefail`, no
  `grep -P`).
- Wire it into `./cb` as `./cb agents <sub>` following how existing subcommands register
  (read `./cb` to learn the pattern), and add it to the CLAUDE.md command table.
- Subcommands: `list`, `tag` (incl. `--auto`, 100% deterministic regex — NO Claude calls),
  `archive`, `restore`, `zombies` (list + confirm-only removal, never unattended),
  `pins`, `doctor`. Sidecar at `~/.claude/aiw-agents-meta.json`; archive dir
  `~/.claude/jobs-archive/`; archive log `~/.claude/aiw-agents-archive.log`.
- Archive rename format: `[YYYY-MM-DD] [CAT] Title` (date from `createdAt`); store
  `originalName` in the sidecar; `restore` reinstates it.
- Category registry `.claude/agent-categories.txt` seeded with: AIW, CLAUDE, WCAG, PR,
  REVIEW, INSIGHTS, CHAIN, PSW, SLACK, JIRA. Jira keys (`[A-Z]+-[0-9]+`) auto-detected.
- Chain clustering per the plan's regex (`^(.*) Chain \[(\d+)/(\d+)\]` or `template=bg`).
- `--dry-run` is the default for bulk archive; `--yes` executes.

Testing: exercise read-only paths against the real `~/.claude/jobs/` (162 jobs of fixture
data exist); for mutating paths (`archive`/`restore`/`tag`), add a `--jobs-dir`/env
override so they can be tested against a fixture dir under `tests/` — add Vitest or bash
tests following whatever `./cb test` already runs (read `tests/` first). Do NOT archive or
mutate any real job in this step.

Work in place (no worktrees). Commit in logical chunks; messages under 100 chars with the
`Co-Authored-By: Claude <noreply@anthropic.com>` trailer as a second `-m` paragraph.

-----[NEXT_PROMPT]-----

## 3 — Interactive dashboard

Read `docs/investigations/claude-agents-cleanup-organization-plan.md` (section C, `dash`)
and `docs/investigations/claude-agents-phase0-findings.md` (stop if BLOCKED). Step 2 built
`scripts/cb-agents` with `list/tag/archive/restore/zombies/pins/doctor` — read it before
writing anything.

Implement `./cb agents dash`: an interactive TUI over the same data layer. Requirements
from the plan: live table (date, state, category, chain cluster, pin, name), fuzzy text
filter, sort toggles (date/name/category/state), group toggles (category/chain/date/state),
chain groups collapse into one row with per-step state counts, bulk-select then
archive / tag / unpin / rm-zombie — every mutating action behind an explicit confirm
prompt, zombie removal always itemized.

Choose the implementation: prefer fzf-based (matching the picker pattern already in
`scripts/claude-chain` — read its picker code) if it can express bulk-select + confirms
cleanly; otherwise a python3 curses/Textual script invoked from `cb-agents` (no new
package.json deps; if Textual isn't available, use stdlib curses). State your choice and
why in the commit message body.

Test what's testable non-interactively (rendering/data functions with a fixture jobs dir);
manually drive the TUI once against real data in read-only mode. Do not mutate real jobs.
Work in place, commit with the Co-Authored-By trailer, lines under 100 chars.

-----[NEXT_PROMPT]-----

## 4 — Launch-point integration

Read the plan (`docs/investigations/claude-agents-cleanup-organization-plan.md`, section D)
and `scripts/cb-agents` from steps 2–3. Stop if the Phase 0 findings say BLOCKED.

Implement Phase 3:

1. **`cb bg` wrapper** — `./cb bg [CAT] "<name>" <prompt…>` → validates CAT against
   `.claude/agent-categories.txt`, launches `claude --bg --name "[CAT] <name>"`, captures
   the new job id from `claude agents --json` (newest matching name), and tags it in the
   sidecar immediately. Live names get NO date prefix (dates are display-only; they are
   added only at archive time).
2. **claude-chain category support** — add optional `category:` to the chain-level
   metadata block in `scripts/claude-chain` (between H1 and first H2, alongside
   model/effort/permissions). When present, prepend `[CAT] ` to each step's `--name`.
   Keep the existing `<Chain> [n/m] <step>` structure so clustering still matches.
   Careful: the file has `set -euo pipefail` — test the parsing change against an existing
   chain file in `docs/prompts/` with `--dry-run` before committing.
3. Register `bg` in `./cb` help and the CLAUDE.md command table.

Test: `--dry-run` runs of claude-chain against at least two existing chain files (one with
`category:`, one without) must produce correct names; `cb bg` tested with a trivial
short-lived prompt is acceptable, or unit-test its name/tag logic with the fixture dir.
Work in place; commit with the Co-Authored-By trailer.

-----[NEXT_PROMPT]-----

## 5 — Automation artifacts (generate, do not install)

Read the plan (section F and Hooks section E) and the Phase 0 findings (stop if BLOCKED).

Two deliverables, and two hard boundaries: you must NOT write anything under `~/Library/`
(filesystem rule) and must NOT edit any `settings.json` or `.claude/hooks` (protected
paths). Generate artifacts in-repo and give Andrew exact install commands instead.

1. **launchd retention job.** Create `scripts/automation/com.aiw.agents-archive.plist`
   running `cb agents archive --older-than 30d --yes` + `cb agents tag --auto` daily
   (pick a quiet time, e.g. 08:00), logging to `~/.claude/aiw-agents-archive.log`. Use
   absolute paths (launchd has no PATH). Add `./cb agents install-automation` which
   copies the plist to `~/Library/LaunchAgents/` and runs `launchctl load` — the
   *command* may do this when ANDREW runs it; this chain step must only create the files
   and never execute the install itself.
2. **SessionEnd bookkeeping hook.** Create `scripts/automation/agents-sessionend-hook.sh`
   appending `{id, name, cwd, endedAt}` JSON lines to the sidecar area (per plan section E),
   reading the hook's stdin JSON. Then write the exact `hooks.SessionEnd` snippet Andrew
   must paste into `~/.claude/settings.json` into the handoff notes — do not apply it.

Document both install steps (one command each) in
`docs/investigations/claude-agents-implementation-handoff.md` (create or append a
"Manual installs" section). Validate the plist with `plutil -lint` and the hook script
with `bash -n` plus a piped sample-stdin test. Work in place; commit with the
Co-Authored-By trailer.

-----[NEXT_PROMPT]-----

## 6 — One-time backlog sweep

permissions: bypassPermissions

Read `docs/investigations/claude-agents-cleanup-organization-plan.md` and the Phase 0
findings (stop if BLOCKED). The tool from steps 2–3 is built; this step uses it on the
real backlog (~162 jobs, ~149 finished). Everything you do must be reversible or logged;
`claude rm` is FORBIDDEN in this step (zombie removal requires Andrew's interactive
confirmation — decision #4).

1. Back up first: copy `~/.claude/jobs/pins.json` and the sidecar (if present) to
   `~/.claude/aiw-agents-backup-$(date +%F)/`.
2. `./cb agents doctor` — abort this step if the schema check fails.
3. `./cb agents tag --auto` over all jobs.
4. `./cb agents archive --dry-run` for ALL finished jobs (state done/failed/stopped,
   regardless of age — this one-time sweep clears the whole backlog, unlike the 30-day
   scheduled policy). Review the dry-run output for anomalies (pinned or keep-tagged jobs
   listed = bug, abort). Then run it with `--yes`. Pinned and `keep`-tagged jobs must
   survive untouched.
5. Prune orphaned `pins.json` entries (ids with no job dir) via `./cb agents pins`;
   leave pins of live jobs alone.
6. Zombies: run `./cb agents zombies` in LIST mode only and record the table.
7. Verify: `claude agents --json --all` afterwards should contain roughly only unfinished
   + pinned jobs; spot-check 3 archived jobs' `state.json` names carry the
   `[YYYY-MM-DD] [CAT]` prefix and the sidecar holds their `originalName`; restore ONE
   archived job with `./cb agents restore <id>`, confirm it reappears in
   `claude agents --json --all` under its original name, then re-archive it.

Append a "Backlog sweep results" section to
`docs/investigations/claude-agents-implementation-handoff.md`: counts before/after, backup
location, the zombie list awaiting Andrew's confirmation, and the restore-test evidence.
Commit the doc (Co-Authored-By trailer, <100-char lines).

-----[NEXT_PROMPT]-----

## 7 — Verification and handoff

Final step. Read `docs/investigations/claude-agents-cleanup-organization-plan.md`,
`docs/investigations/claude-agents-phase0-findings.md`, and
`docs/investigations/claude-agents-implementation-handoff.md`, then verify the whole
delivery end-to-end (evidence before assertions — run everything, paste real output):

1. `./cb test` (or the workspace test runner steps 2–3 used) passes.
2. `./cb agents list`, `list --archived`, `list --tag WCAG --sort date`,
   `list --group chain` all produce sane output against real data.
3. `./cb agents doctor` passes; `zombies` lists without prompting for removal.
4. `claude-chain --dry-run` still works on an existing chain file AND one with
   `category:` (regression check for the step 4 parser change).
5. `plutil -lint` on the plist; `bash -n` on the hook script.
6. `git status` across the repo is clean — everything committed (verify actual commits
   exist, not just staged), nothing sensitive staged (`.secrets`, `.env`).

Then finalize `docs/investigations/claude-agents-implementation-handoff.md` into a
complete handoff: what was built (files + commands), sweep results, the zombie list
awaiting Andrew's confirm, the two manual installs (launchd load command, settings.json
SessionEnd snippet), Phase 0 findings summary, and any deviations from the plan with
reasons. Update the plan doc's Status line to reflect implementation state. Commit
(Co-Authored-By trailer). Fix anything broken you find before writing the handoff — the
handoff describes a working system, not aspirations.
