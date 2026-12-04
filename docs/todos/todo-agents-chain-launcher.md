# Chain launcher in `./sb agents`

## Goal

A chain launcher in the Jobs tab of `./sb agents`. It lists every chain file that can be run, says whether each has run (with the date), and shows "running" while one is running. Chains that have run or are running expand to show their jobs. It replaces the plain `H` "Run a chain file" picker, which shows no status.

## Scope

In:
- A curses-free data layer that joins chain files to their run state and jobs.
- A launcher modal in the dashboard (list, expand, launch, open a job).
- Entry points: hotkey `H`, a button on the Models row, an item in the `.` menu, an item in the global menu (the `≡` button menu and the right-click on empty Jobs-tab space share one function, `global_action_entries`).
- Tests, Help text, `docs/reference/sb-agents-code-map.md`, `CHANGELOG.md` if the repo keeps entries for dashboard features (check recent commits).

Out: editing or creating chain files, stopping a chain, changes to `scripts/claude-chain` or `scripts/chain-watch.py`.

## Assumptions

- The hotkey is `H`. It is already "Run a chain file", so the launcher takes it over; no new key is used up. The existing launch flow (confirm, "already running" check, detached `claude-chain --stop-on-fail`, log in `tmp/chain-runs/logs/`) is kept and called from the launcher.
- A chain file is a `docs/prompts/**/*-prompt.md`, as `list_chain_files` in `scripts/sb-agents-dash.py` already finds them (project root = `os.getcwd()`, as `_action_run_chain` does today).
- A job belongs to a chain file when its name matches `[C] <title> [n/N] <step>` (`_helper.match_chain`, with the leading category tag stripped) and `<title>` equals the file's first `# ` heading (what `list_chain_files` calls `title`). Two files with the same title share their jobs; accept that.
- "Has it run" comes from jobs, not from `tmp/chain-runs/*.state`: the state file is deleted when every step is done, so it cannot tell "ran" from "never ran". Sources, in order: matching jobs (Claude `state.json` / sidecar, Devin sessions as `_helper` already lists them), then `tmp/chain-runs/<slug>-<hash>.run.json` (`started_at`) when no job is left (jobs can be archived).
- "Running" = the chain's runner is alive (`run.json` pid alive, or `.state` file exists with a pending step) or any matching job is non-terminal (`TERMINAL_STATES` in the dash). Pick one rule, put it in one function, test it.
- "Run date" = the newest run's start: the creation time of its step 1 job, else `run.json` `started_at`. Show it as `YYYY-MM-DD HH:MM`.
- A rerun gives a second set of jobs with the same title. Show the latest run's jobs only; the date is that run's. Detect a new run when step numbers repeat or restart (a job whose `[n/N]` has n <= the previous max starts a new run when sorted by creation time).
- Enter on an unrun chain launches it; on a run chain it expands/collapses; `r` runs it again (same confirm); Enter on a job row jumps to that job in the Jobs tab (close the modal, move the cursor to it, or open it if the dash has an open-job helper for a given id; reuse what `_jump_*` actions do).

## Repos and branches

Only the Sarban workspace repo. Work in place on the current branch (`main`). No worktree. Do not push.

## Commit format

`type(scope): description`, lines under 100 characters, no trailers. Scope `agents`, e.g. `feat(agents): add chain launcher data layer`. Commit your own files by name (`git add -- <file>…`, `git commit -m "…" -- <file>…`); never `-A`, `.` or `-a`.

## Design

Existing code to reuse (all in `scripts/sb-agents-dash.py` unless noted):
- `list_chain_files(repo_root)`, `chain_launch_cmd`, `chain_launch_log` (~line 8643).
- `Dashboard._action_run_chain` (~18806): confirm, `pgrep` duplicate check, detached `Popen`. Split the launch part into `_launch_chain_file(item)` so both the launcher and any other caller use it.
- `job_action_entries` (~8700-8890): four `("Run a chain file…", "H", "_action_run_chain", ())` entries: no row, group header with PR, group header, and a job row. `global_action_entries` / `_global_tab_entries` build the global menu from `job_action_entries(None, 0)`, so changing the no-row entry changes the `≡` menu and the empty-space right-click menu together.
- Key dispatch: `elif ch == ord("H"): self._action_run_chain()` (~14723). (The `ord("H")` at ~13172 belongs to the Jira tab; leave it.)
- Models row buttons (~16960-17010): `≡` (`MENU_LABEL`), prioritize, flat view. Each is a class label constant, a `_xxx_span`, and a `topbar.append((x0, x1, "method"))` entry; chain them left of the flat-view button the same way. Commits `54bca58` and `91a3be7` show every place such a button touches (label constants, span attributes in `__init__`/reset, the click path through `_topbar_items`).
- Help text rows (~21656, the `("H", "Run a chain file: …")` row).
- Modal drawing: `_menu_frame`, `_menu_mouse`, `_fuzzy_pick` (~17510-20100). The launcher needs expandable rows, so it is its own small loop built on `_menu_frame` / `_menu_mouse`, not `_fuzzy_pick`. Read `/curses-tui` and `/tui-design:tui-design` before writing it. Keep `SB_AGENTS_MODAL_MENUS=0` working if the neighbouring menus do.
- Chain job naming: `scripts/claude-chain` names jobs `[C] <H1 title> [n/N] <step>`; `_helper.match_chain` in `scripts/sb-agents-helper.py` parses it. Run record and state paths: `scripts/chain-watch.py` `chain_paths()` (`tmp/chain-runs/<slug>-<sha256(abs path)[:8]>.{state,run.json}`).

New file `scripts/sb-agents-chains.py` (curses-free, loaded in the dash like `sb-agents-docker.py` at ~line 94): 
- `collect_chains(repo_root, jobs, now=None)` returns a list of dicts: `{path, rel, title, date, steps, status, last_run, jobs}`. `status` is one of `never`, `running`, `done`, `failed`, `partial`. `jobs` is the latest run's job list in step order, each `{id, step, total, name, state, backend}`.
- Small helpers for the run-boundary rule, the running rule, and the date text.
- A `--render` / `python3 scripts/sb-agents-chains.py` plain print for tests and debugging.

Dashboard side:
- `Dashboard._action_chain_launcher` opens the modal: one row per chain (`▸`/`▾`, status glyph, title, `N steps`, status text, last-run date); expanded rows list their jobs (state glyph, `n/N`, step name, state). Keys: ↑/↓ move, Enter (launch or expand, per the Assumptions), `e` / → / ← expand and collapse, `r` run again, `o` open the file path in the cursor (copy to flash), `/` filter by title, Esc closes. Mouse: click selects, double click acts, wheel scrolls. The list refreshes on the dash's poll while open so "running" updates.
- Label constants `CHAINS_LABEL` (a short glyph + word such as ` ⛓ Chains `), `_chains_span`, wired as a top-bar item calling `_action_chain_launcher`.
- Menu entries become `("Chain launcher…", "H", "_action_chain_launcher", ())` in all four places. Keep `_action_run_chain` as a thin alias that opens the launcher so old callers and tests keep working, or update those tests.

## Steps

1. **Data layer.** Create `scripts/sb-agents-chains.py` with `collect_chains` and helpers, load it in the dash. Add `tests/sb-agents/test_chains.py` (temp repo with a few `*-prompt.md` files, fake job dicts, fake `run.json`): never-run, running, done, failed, rerun (latest run only), archived jobs with `run.json` only, title shared by two files. Register the file in `tests/sb-agents/unit.test.ts` the way its neighbours are. Checks: `python3 tests/sb-agents/test_chains.py`, `npx vitest run --project sb-agents`. Leave committed: the module, the test, the vitest registration.
2. **Launcher modal.** Add `_launch_chain_file`, `_action_chain_launcher` and the modal loop to the dash, fed by `collect_chains` over `self.jobs` (unfiltered) and the project root. Add `tests/sb-agents/test_dash_chain_launcher.py` with a fake screen (follow how `test_dash_run_chain.py` and `test_dash_modal_menus.py` drive menus): rows render with status and date, Enter expands a run chain, Enter launches an unrun one after confirm, `r` reruns, filter, Esc. Update `test_dash_run_chain.py` for the split launch function. Checks: both test files, `python3 -m py_compile scripts/sb-agents-dash.py`. Leave committed: dash changes and tests.
3. **Entry points.** Switch `H` and the four menu entries to the launcher, add the Models-row button and its click path, update Help. Tests: key `H` opens the launcher; every menu from `job_action_entries(None, 0)`, `global_action_entries("jobs", …)` and a job row's `.` menu contains `Chain launcher…`; the button is in `_topbar_items` and a click on it opens the launcher; the `≡` menu and the empty-space right-click menu both list it. Checks: `npx vitest run --project sb-agents`. Leave committed: dash changes and tests.
4. **Docs and final check.** Update `docs/reference/sb-agents-code-map.md` (new file row, `H` description, button) and the `H` line in `CLAUDE.md` if it mentions the picker. Run the whole `sb-agents` project, `npm test` if quick, then `./sb agents --render --tab jobs` (or the repo's plain render mode) from the repo root to confirm nothing crashes, and drive the launcher once for real if a pty harness exists (`tests/sb-agents/ht_frames.py`). Compare to the plan, then write a final status listing what works and what does not. Leave committed: docs and any fixes.

## Risks

- `sb-agents-dash.py` is 27k lines; other jobs may edit it at the same time. Re-read a region right before editing it, and commit only your own files. If the dash file holds another job's uncommitted changes when you want to commit, leave it uncommitted and say so.
- Matching jobs by title can mis-assign when two chain files share a title, or when a title was edited after a run. This is accepted; do not invent a fuzzy match.
- `pgrep -f <path>` for the duplicate check can match the dash's own children; keep the existing behavior.
- Curses code is easy to break at small terminal sizes: clip every line with the width helpers the neighbouring menus use, and test a 40x10 screen.

## Status

(Steps append here as they finish.)

## Status — 2026-11-29 — step 1: Data layer

Delivered `scripts/sb-agents-chains.py` (curses-free; loaded in the dash as `_chains`, like `_docker`),
`tests/sb-agents/test_chains.py` (38 tests) and its registration in `tests/sb-agents/unit.test.ts`.
`collect_chains(repo_root, jobs, now=None)` returns `{path, rel, title, date, steps, status, last_run,
last_run_ts, jobs}`; each job is `{id, step, total, name, state, backend, created}`. `python3
scripts/sb-agents-chains.py` prints the listing.

Checks: `python3 tests/sb-agents/test_chains.py` OK. `npx vitest run --project sb-agents` (outside the
sandbox): the chains test passes; 8 other tests fail (Jira tab, cursor navigation, `_handle_key`,
`_action_new_job`). The same ones fail on a clean `HEAD` checkout, so they predate this step. Inside the
sandbox more fail (socket bind, no ptys).

Rules as built (step 2 should rely on these):
- Running = a latest-run job is not terminal, OR the run record's pid is alive with no exit file, OR the
  runner `.state` file has a pending step and was written in the last 300s (`STATE_FRESH_SECS`). One
  function: `is_running`.
- Status: `done` = all latest-run jobs done and the last step is the final one (a resumed run counts);
  `failed` = a job failed, or no jobs and the exit file says non-zero; `partial` = stopped, cut short, or
  a run record with no outcome; `never` = no jobs and no record.
- A run record newer than the matched jobs (first job created more than 5s before `started_at`) means the
  jobs are from an earlier run: `jobs` is empty, date is `started_at`.
- Job-name matching also strips a leading date and up to two `[tag]`s, so archived names still match.
- `list_chain_files` is duplicated in the module (it cannot import from the dash); step 2 may point the
  dash at the module's copy.

## Status — 2026-11-29 — step 2: Launcher modal

Delivered in `scripts/sb-agents-dash.py`:
- `_launch_chain_file(item)`: the old confirm, `pgrep` duplicate check and detached `claude-chain
  --stop-on-fail` launch, split out of `_action_run_chain`. Returns True when launched. The confirm adds
  a "Last run … (status)" line when the item has one.
- `_action_chain_launcher` and its loop (`_draw_chain_launcher`, `_chain_launcher_*` helpers), built on
  `_menu_frame` / `_menu_mouse`, fed by `_chains.collect_chains(os.getcwd(), self.jobs)`.
- Pure row helpers next to `chain_launch_log`: `chain_launcher_rows`, `chain_launcher_line`,
  `chain_can_expand`, plus glyph/text tables (`CHAIN_STATUS_*`, `CHAIN_JOB_GLYPHS`).
- `_action_run_chain` is now a thin alias that opens the launcher, so `H` and the four menu entries
  already open it. Step 3 still renames the menu labels, adds the button and switches `H` to
  `_action_chain_launcher` by name.

Behaviour: Enter runs an unrun chain, expands/collapses a run one, or jumps to a job (switches to the
Jobs tab and calls `_reveal_job`); `e` / → / ← expand and collapse; `r` runs again (also from a job
row); `o` copies the path (shown in the footer and the flash); `/` filters (letters are text while
typing, Enter keeps the filter, Esc clears it); `q` / Esc close. Click selects, double click acts,
wheel moves, a click outside the box closes. Each idle tick calls `_maybe_auto_refresh`; the chain list
is re-collected after a reload or every 3s (`CHAIN_LAUNCHER_REFRESH_SECS`), so "running" updates.

Assumptions:
- The launcher stays open after a launch (expands that chain, shows the flash in its footer) so the
  user sees it switch to running; Enter on a job closes it.
- The box height is sized for all chains plus the longest job list (capped by `MENU_MAX_ROWS`), so
  expanding a chain does not move the box.
- A run chain whose jobs are all archived expands to one note row ("no jobs listed for this run").
- The dash keeps its own `list_chain_files` (its tests cover it); not pointed at the module's copy.

Checks: `python3 tests/sb-agents/test_dash_chain_launcher.py` (28 tests) OK, `python3
tests/sb-agents/test_dash_run_chain.py` (17) OK, `test_dash_modal_menus.py` OK, `python3 -m py_compile
scripts/sb-agents-dash.py` OK. The new test is registered in `tests/sb-agents/unit.test.ts`. `npx vitest
run --project sb-agents` outside the sandbox: 221 pass, the same 8 pre-existing failures step 1 listed
(Jira tab, cursor navigation, `_handle_key`, `_action_new_job`). A 40x10 screen test checks every write
stays on screen.

## Status — 2026-11-29 — step 3: Entry points

Delivered in `scripts/sb-agents-dash.py`:
- `H` calls `_action_chain_launcher` directly (`_action_run_chain` stays as the alias).
- All four menu entries (no row, job row, group header, group header with PR) are now
  `("Chain launcher…", "H", "_action_chain_launcher", ())`. The `≡` menu and the empty-space
  right-click menu get it through `job_action_entries(None, 0)`.
- Models-row button ` ⛓ Chains ` (`CHAINS_LABEL`, `_chains_span`, reset in `draw`, topbar item
  `_action_chain_launcher`), left of the flat-view button. It is dropped when the row is too narrow,
  like its neighbours. Mouse click and keyboard focus + Enter both go through `_topbar_items`.
- Help `H` row describes the launcher and the button.

Tests: new `tests/sb-agents/test_dash_chain_entry.py` (19 tests: every menu, `≡` and right-click menus,
button in `_topbar_items`, drawn, click, keyboard, narrow row, other tabs, `H`, alias, Help), registered in
`unit.test.ts`. `test_dash_run_chain.py` and `test_dash_actions_menu.py` now expect `Chain launcher…`.

Checks: the four related Python test files pass; `python3 -m py_compile scripts/sb-agents-dash.py` OK.
`npx vitest run --project sb-agents` (outside the sandbox): 222 pass, 8 fail, the same pre-existing
failures as steps 1 and 2 (Jira tab x4, cursor navigation, `_handle_key` x2, `_action_new_job`). "SGR mouse
decoding" timed out once under load in the full run (32s) and passes alone.

Assumption: the Models-row button is a plain button (no on/off look), same dim reverse style as `≡`.

## Status — 2026-11-29 — step 4: Docs and final check

Docs: `docs/reference/sb-agents-code-map.md` has a row for `scripts/sb-agents-chains.py` and the `H`
description now covers the launcher (menus, `⛓ Chains` button, status rules, `_launch_chain_file`, the
alias). `CLAUDE.md` never mentioned the `H` picker, so it is unchanged. `CHANGELOG.md` has no entries for
dashboard features, so no entry was added.

Checks: the six related Python test files (chains, launcher, entry, run_chain, modal_menus,
actions_menu) pass; `py_compile` OK. `./sb agents --render --tab jobs` runs clean (exit 0). `npm test`:
586 pass, 8 fail, 1 skipped; `npx vitest run --project sb-agents`: 222 pass, 8 fail. The 8 failures are in
`unit.test.ts` (Jira tab x4, cursor navigation, `_handle_key` x2, `_action_new_job`; "SGR mouse decoding"
fails only under load and passes alone). Steps 1 to 3 recorded the same set on a clean `HEAD`, and none
touch the chain launcher.

Driven for real with `ht` in a pty (isolated jobs dir, this repo's chain files): `H` opens the launcher
with six chains, status and date; the `⛓ Chains` button shows on the Models row; `e` expands a run chain;
`/` filters; `o` copies the path. The scripted keys did not exercise arrows, Esc or Enter-to-launch (my
`ht` key names were not recognised); those are covered by the unit tests.

What works: everything in the plan's Goal and Scope: data layer, modal (list, expand, launch, rerun,
filter, open job, copy path, live "running" refresh), `H`, the Models-row button, the `.`, `≡` and
right-click menu entries, Help text, docs, tests.

What does not / limits:
- 8 unit tests fail, as above, not caused by this work.
- Chains that share a title share jobs (accepted in the plan).
- A run chain whose jobs were archived expands to one note row ("no jobs listed for this run").
- Not driven through a pty: launching a chain from the modal (confirm, detached run) and Enter on a job
  row. Both are unit-tested with a fake `Popen`.

## Status — 2026-12-04 — a chain as a queue step

`Q` in the launcher queues a chain behind a job (or at the end of a queue). The chain is a step of that
queue: it shows there as a chain, it runs when its turn comes, and what is queued behind it waits for the
whole chain.

How it shows (`scripts/sb-agents-dash/queue_chains.py`):
- Its row in the queue is a chain header at the queue's `↳`, not a job-like `↳ queued` row:
  `↳ ▸ ⛓ [C] Demo (3/3 steps: 3 queued)`. Enter / `e` / → unfold it, ← folds it.
- Unfolded, its steps are listed one level in. Before it starts: one `queued` line per step, named from
  the chain file (the entry records the step names and the category when it is queued). Once it runs: the
  jobs of its run, plus a `queued` line for each step not launched yet.
- While it runs, its jobs are only there (in the `none` and `chain` groupings, the same ones that nest a
  chain under the job that launched it). An earlier run of the same chain keeps its own accordion.
- When it ends it leaves the queue and is an ordinary chain.
- The row is still a `ROW_QUEUED` row, so remove (`x`), pause (`p`), move, queue-after (`A`) and the queue
  editor work on it. Nothing edits it: its name, prompt and model are its file's.

How it runs (`scripts/sb-agents-helper.py`, "Chains as queue steps"):
- No job monitors the chain. The queue watcher starts it with `chain-watch.py start`, which leaves a run
  record and the runner's exit code beside the runner's state file. The entry stays in the queue, in
  place, with `chain_started`.
- Each pass the watcher reads those files (`chain_entry_phase`). Finished (exit 0, every step done): the
  entry leaves the queue and the steps behind it are pointed at its last step's job, so they go on.
  Failed (a step failed or was stopped, the runner died): the entry gets an `error` naming the step and
  stays; the steps behind it wait and are not marked failed.
- "Start now" and "Start again" on the row go through the same `start_chain_entry`. A failed chain is
  resumed (`--resume`): the steps that completed are not run again.

Decisions:
- A monitoring job was considered (a Claude job that runs `chain-watch` and has the chain nested under
  it). It is not needed: the run record says when the chain ended and how, with no model in the loop, and
  the chain can be drawn in the queue itself.
- A failed chain blocks what is behind it. A job that fails to launch still fails what is behind it, as
  before: it can never become a parent, a failed chain can be started again.
- The first version followed the runner by its pid. Two faults came from that and are fixed: a runner the
  watcher started itself stayed a zombie when it ended, so the chain could show `running` for good, and
  "Launch now" started the steps behind the chain at once. Entries from that version (`chain_pid`) are
  still followed to their end.
- `chain-watch.py start` gave two starts within one second the same log and exit file, so the second run
  could be read as having the first one's exit code. Each start now gets its own files.

Tests: `test_chain_queue.py` (helper: entry, start, phases, settle, tick, the real `chain-watch.py` with
a stand-in runner), `test_dash_queued_chain.py` (rows, drawing, fold, start, remove, menus, launcher),
`integration_queue_chain.py` (registered in `queue-chain.test.ts`: the real dashboard under `ht`, the
real watcher, `chain-watch.py` and `scripts/claude-chain`, with a fake `claude`; needs a PTY).

Limits:
- A queued chain's steps do not join the job group of the job it waits behind.
- In the `category` / `date` / `state` / `pr` groupings a running chain's jobs stay in their sections; the
  row in the queue counts them and lists only the steps not launched yet.
- K and Z on the row act on the steps that are shown, as on any chain header: unfold it first.
