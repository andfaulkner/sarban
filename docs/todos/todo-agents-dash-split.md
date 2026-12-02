# Split `scripts/sb-agents-dash.py` into files of at most 1000 lines

Plan for the chain `docs/prompts/agents-dash-split-2026-12-02-prompt.md`. Each chain step is a fresh agent that knows only this doc and its own prompt.

## Goal

`scripts/sb-agents-dash.py` is 29,662 lines: about 10,000 lines of module-level code and one `Dashboard` class of 18,953 lines (705 methods). Break it into a set of files of at most 1000 lines each, so people and agents can read and edit one area without loading the whole dashboard. The dashboard must run exactly as it did before, and the work ends with extensive checks that prove it.

## Scope

In:

- Move the code of `scripts/sb-agents-dash.py` into part files under `scripts/sb-agents-dash/`. `scripts/sb-agents-dash.py` stays as the entry file every caller already uses.
- The few places that must know about the new files: the "new code: restart" check (`CODE_FILES`), the `sbagents` bundle (`scripts/sbagents-install.py`), three tests that pin the old layout, and the docs.
- A permanent test that keeps every part at or under 1000 lines.
- A before/after comparison of the old and new code: source, loaded namespace, tests, plain renders, the real TUI, the side panel host, the bundle.

Out:

- Any change to what the code does. No renames, no reordering, no clean-up, no "while I'm here" fixes inside moved code.
- Other long files (`scripts/sb-agents-helper.py` is 5,671 lines). Not asked for.
- Turning the parts into independent modules with their own imports (see Assumptions).
- Pushing or opening a PR.

## Assumptions

Choices made without asking:

1. **The parts share one namespace.** They are not modules that import each other. `sb-agents-dash.py` runs each part in its own globals, in order, so the loaded module holds the same names as today. Reason: 91 test files load the dashboard by path and patch its globals (`mock.patch.object(dash, "open_urls")`, `dash.DASH_PREFS_FILE = …`, 64 different names). A patch on `dash.X` only reaches code that looks `X` up in that same namespace. With real modules those patches would silently stop applying and most tests would need rewriting, which would also weaken them as proof that nothing changed.
2. **`Dashboard` becomes one class built from mixins.** Each class part defines a mixin holding a run of the original methods, text unchanged. `class Dashboard(<mixins>)` joins them. The class has no duplicate method names, no `super()`, no name-mangled attributes, no class docstring, and no class-level statement that reads a name from another part (checked on the base file), so method lookup gives the same result.
3. **Parts are contiguous slices in the original order.** Nothing is regrouped. This lets a script rebuild the original file from the parts and compare.
4. **Parts live in `scripts/sb-agents-dash/`**, a folder next to the entry file, like `scripts/docker-monitor/`. Not flat in `scripts/` (52 more files there would bury the rest).
5. **Target size is under about 950 lines** so a part can grow a little before it hits the limit. The largest is `vim_editor.py` (946 lines of code: one class). No part needs the 1500 allowance.
6. **A part is compiled with plain `compile()` at start-up**, no bytecode cache. Compiling all 29,662 lines takes 0.12 s, and the script run as `__main__` was already compiled on every start.
7. Tests are not changed, except the three listed under Design that pin the old file layout. If any other test fails, the split is wrong, not the test.
8. The one-off comparison tools and their output stay under `tmp/dash-split/` (gitignored, not committed). Their results go in this doc's Status.

## Repos and branches

Only the Sarban workspace repo (this one). Work in place on the current branch, `refactor-sb-agents-dash`. No worktree (workspace rule). No push, no PR.

## Commit format

```
type(scope): description
```

Lines under 100 characters. No `Co-Authored-By` or other attribution trailers. Scope `agents`, as in recent history (`fix(agents): …`, `test(agents): …`, `refactor(agents): …`). Name the files on both commands: `git add -- <file>…` then `git commit -m "…" -- <file>…`. Never `git add -A`, `git add .`, `git commit -a` or a bare `git commit`: other jobs share this working tree. Never `--no-verify`.

## Rules for every step

- **The working tree is live.** The user's open dashboards relaunch from these files every time a job is opened full screen. Never leave `scripts/sb-agents-dash.py` or a part unloadable, not even for a minute. Build and check in a staging folder under `tmp/dash-split/`, put the parts folder in place first, and swap the entry file last with one rename (`os.replace`).
- **Never run the real install.** `./sb agents-install` only with `--build-only --output <temp>` or `--bin-dir <temp>`.
- **Never start a dashboard on the real jobs.** Every TUI run uses a temp root: temp `HOME`, `--jobs-dir`, `--sidecar`, `--archive-dir`, `--archive-log`, `SB_AGENTS_DASH_PREFS`, `SB_AGENTS_USAGE_POLL_SECS=0`, and a private tmux socket when the panel host is used. `tests/sb-agents/ht_frames.py` (`FrameEnv`) and the `Dash` class in `tests/sb-agents/integration_saved_views.py` already do this: reuse them.
- **Sandbox.** `ht`, tmux, `npx vitest` (PTY tests, `nohup`) and `claude` need the Bash sandbox disabled. In a sandboxed Bash call `$CLAUDE_JOB_DIR/tmp` is not writable: use `tmp/dash-split/` in the repo or `$TMPDIR`.
- **Long commands.** A foreground Bash call is cut off after 10 minutes. Run the test suites with `run_in_background: true` and wait for them.
- **Other jobs.** Another job may commit to these files while the chain runs. Before editing, run `git status --short` and `git log --oneline <BASE>..HEAD -- scripts/sb-agents-dash.py scripts/sb-agents-dash`. Do not edit or commit a file that holds someone else's uncommitted changes; say so instead.
- If the plan is unclear, choose the most reasonable reading, record the assumption in your status section, and carry on.

## Design

### Base

The **base** is the dashboard before the split. Its blob is `git rev-parse HEAD:scripts/sb-agents-dash.py` at the commit that added this plan (the file at commit `3cc6f36a`). Step 1 records the base commit in `tmp/dash-split/BASE` and unpacks a full copy of the code at that commit:

```bash
mkdir -p tmp/dash-split/base && git archive "$(cat tmp/dash-split/BASE)" scripts | tar -x -C tmp/dash-split/base
```

`tmp/dash-split/base/scripts/sb-agents-dash.py` is then a runnable old dashboard (it finds its helper files beside it). Every comparison runs this copy and the working tree under the same environment.

All line numbers in this doc are lines of the base file.

### Files

```
scripts/sb-agents-dash.py        entry file: docstring, imports, helper loading, PARTS,
                                 the "code on disk" section, the part loader, main guard
scripts/sb-agents-dash/*.py      52 parts: 18 module-level, 33 Dashboard mixins,
                                 dashboard.py (the class statement), cli.py
```

### Entry file

Keep base lines 1-197 (docstring, imports, the seven `importlib` helper loads, the "Code on disk newer than the code running" section with `CODE_FILES`, `RESTART_LABEL`, `code_stamp`, `stale_code_files`, `code_edit_in_progress`, `broken_code_files`). `RESTART_LABEL` must stay in the entry file: `tests/sb-agents/integration_saved_views.py` edits that line in `sb-agents-dash.py` to test the restart.

Changes to it:

1. After the helper loads and before the "Code on disk" section, add the part list:

   ```python
   # ── Parts ──────────────────────────────────────────────────────────────────
   # The dashboard's code lives in scripts/sb-agents-dash/, at most 1000 lines a
   # file. A part is not a module: it runs in this file's namespace, in this
   # order, so a name from an earlier part (or an import above) is in scope and
   # tests can still patch any of them on the loaded module.
   PARTS_DIR = SCRIPT_DIR / "sb-agents-dash"
   PARTS = (
       "constants.py",
       …  # load order, the table below
       "dashboard.py",
       "cli.py",
   )
   PART_FILES = tuple((PARTS_DIR / name).resolve() for name in PARTS)
   ```

2. `CODE_FILES = (Path(__file__).resolve(),) + PART_FILES + tuple(<the seven helper modules, as now>)`.
3. `stale_code_files` and `broken_code_files` return a part's name as its path below `SCRIPT_DIR` (`sb-agents-dash/prefs.py`), and a file directly in `SCRIPT_DIR` or outside it by its bare name, as now. One small helper, for example `_code_name(path)` (`Path(path).relative_to(SCRIPT_DIR).as_posix()`, bare name on `ValueError`). Reason: `code_edit_in_progress(names)` runs `git diff --quiet HEAD -- SCRIPT_DIR/<name>`; with a bare part name the path would not exist, git would report no difference, and the restart notice would show while a job is still half way through an edit. The existing tests of these functions must pass unchanged.
4. After the "Code on disk" section, load the parts, then the main guard that was the last two lines of the base file:

   ```python
   def _load_part(path):
       """Run one part in this module's namespace (see PARTS)."""
       exec(compile(path.read_bytes(), str(path), "exec"), globals())


   for _part in PART_FILES:
       _load_part(_part)
   del _part


   if __name__ == "__main__":
       main()
   ```

   `compile` is given the part's own path, so tracebacks and `inspect.getsource` (four tests use it on `Dashboard` methods) point at the part.

### Part files

Every part starts with this header, then one blank line:

```python
# Part of scripts/sb-agents-dash.py: <what is in here, one line>.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.
```

- A **module-level part** then holds its slice of the base file, unchanged.
- A **Dashboard part** then has `class <Mixin>:` and its slice of the class body, unchanged (still indented four spaces). Mixin name: `Dash` + the file stem after `dash_` in CamelCase + `Mixin` (`dash_jira_board.py` → `DashJiraBoardMixin`).
- `dashboard.py` holds only the class statement, bases in part order, with a comment (not a docstring: the base class has none, and `Dashboard.__doc__` must stay `None`):

  ```python
  # The dashboard class. Its methods live in the dash_*.py parts, in this order.
  class Dashboard(
      DashInitMixin,
      DashReloadMixin,
      …
  ):
      pass
  ```

- `cli.py` holds base lines 29254-29658 (`_build_args` … `main`). The `if __name__ == "__main__":` guard moves to the entry file.
- Mode 644, no shebang. A slice starts at the first non-blank line after the previous statement ends (so a banner or comment block travels with the code below it) and ends where the next slice starts; trailing blank lines are dropped and each file ends with one newline.

Nothing inside a slice changes: no edits, no re-indenting, no reordering.

### Layout

Start lines were checked against the base file's syntax tree: each is the first line of a top-level statement (or class-level statement) and its leading comments. All sizes are under 950. If the base blob differs from the one named above, find each start again by its first symbol.

Module-level parts (base lines 199-10296), in load order:

| Part | Starts at | First line | Lines | Holds |
|------|-----------|-----------|-------|-------|
| `constants.py` | 199 | `# ── Constants` | 466 | constants, state ranks, refresh intervals, icons and palette, pins readers |
| `job_columns.py` | 667 | `# ── Job-table columns` | 392 | `Col`, `JOB_COLUMNS`, row cells, queue header row |
| `editor_text.py` | 1061 | `# ── Text-editor cursor movement` | 575 | cursor movement, cell widths, wrapping, vim motions and text objects |
| `vim_editor.py` | 1638 | `class VimEditor:` | 946 | `VimEditor` |
| `skills_search.py` | 2586 | `# ── Slash-command (skill) autocompletion` | 410 | skill discovery, fuzzy match, search and filter queries, action sorting |
| `job_rows.py` | 2998 | `def format_mem_short` | 814 | mem / live maps, `enrich_job`, `prepare_rows`, PR and queued rows, tiers, sorting |
| `job_grouping.py` | 3814 | `def _cluster_chains` | 755 | chain and job-group rows, nested chains, transcripts, section and PR-group rows |
| `prompt_attachments.py` | 4571 | `# ── Image attachments` | 351 | pasted images, notifications, job names, plain rows |
| `prefs.py` | 4924 | `# ── Curses TUI` | 838 | dash prefs, prompt history and templates, view-mode loaders, colours |
| `models_limits.py` | 5764 | `# ── System RAM` | 791 | RAM, rate limits, effort, model resolution, processes, clipboard, hand-off |
| `prs_fetch.py` | 6557 | `# ── PRs tab` | 467 | clock, `TableLayout`, PR checks, `fetch_prs`, review channels, Slack token, review store |
| `slack_reviews.py` | 7026 | `def slack_api_get` | 689 | Slack API, channel list, threads, review sync, GraphQL PR state |
| `pr_rows.py` | 7717 | `def fetch_all_prs` | 591 | PR cache and pins, PR rows, chain tree, queued row cells |
| `pr_review.py` | 8310 | `# ── PR diff & review threads` | 416 | diff parsing, review threads, approve / reply / resolve |
| `pr_links.py` | 8728 | `# ── PR ↔ job links` | 710 | PR ↔ job links, repo labels, opening URLs, review / fix prompts, chain launch command |
| `chain_launcher_rows.py` | 9440 | `# ── Chain launcher rows (H)` | 322 | chain launcher rows, `job_action_entries` |
| `side_panel.py` | 9764 | `# ── Side panel` | 380 | panel helpers, global / docker / PR / Jira action entries |
| `undo.py` | 10146 | `# ── Undo / redo on the Jobs tab` | 151 | undo helpers, `_undoable` |

Dashboard parts (base lines 10300-29251; line 10299 is `class Dashboard:`), in order:

| Part | Starts at | First line | Lines | Holds |
|------|-----------|-----------|-------|-------|
| `dash_init.py` | 10300 | `# Exit code that signals…` / `EXIT_HANDOFF = 42` | 456 | class defaults, `__init__`, terminal modes, pins writers |
| `dash_reload.py` | 10757 | `def reload` | 476 | reload, pending launches, PR link scan, mem map, chain / queue sync, `_switch_tab` |
| `dash_docker.py` | 11234 | `# ── Docker tab` | 498 | Docker tab |
| `dash_jira_board.py` | 11733 | `# ── Jira tab` | 598 | Jira sync, drawing, cursor, pins |
| `dash_jira_actions.py` | 12332 | `def _commit_jira_groups` | 620 | Jira groups, sort, presets, open, implement, links, description |
| `dash_jira_edit.py` | 12953 | `def _action_jira_status` | 613 | Jira status, assign, watch, hide, comments |
| `dash_jira_modal.py` | 13567 | `def _action_jira_modal` | 759 | Jira ticket modal, `_confirm_quit`, Jira keys and mouse |
| `dash_rows_views.py` | 14327 | `def _prs_fetch_in_flight` | 575 | PR fetch, `_rebuild_rows`, scope and filters, restart, saved views |
| `dash_legend_scroll.py` | 14903 | `# ── Icon legend` | 429 | legend, queue view state, cursor settle, name geometry, scrolling |
| `dash_input.py` | 15333 | `def run` | 606 | `run`, `_getch`, SGR mouse, key decoding, tooltip, focus stops |
| `dash_keys_mouse.py` | 15940 | `def _handle_prs_key` | 846 | `_handle_prs_key`, `_handle_key`, mouse, right-click and global menus, search key |
| `dash_expand.py` | 16787 | `def _layout` | 397 | cursor moves, selection, expand / collapse |
| `dash_queue_open.py` | 17185 | `def _enter_job` | 763 | queue rows and editor, peek, thread view, opening a job |
| `dash_panel.py` | 17949 | `# ── Side panel` | 467 | side panel |
| `dash_draw.py` | 18417 | `# ── Drawing` | 554 | view block, `draw` |
| `dash_draw_rows.py` | 18972 | `def _underline_queue_end` | 562 | footer, row drawing, modal frame, confirm and input prompts |
| `dash_awake.py` | 19535 | `# ── Keep-awake button` | 199 | keep-awake |
| `dash_editor.py` | 19735 | `# Visible height cap…` / `MAX_EDIT_LINES = 8` | 777 | prompt editor |
| `dash_actions_launch.py` | 20513 | `# ── Actions` | 766 | action ids and menu, chain launcher, Devin launch, queue-after |
| `dash_park_launch.py` | 21280 | `# ── Q: park one job or many` | 681 | park in a queue, duplicate, `_launch_job`, current / active, copy |
| `dash_groups_pickers.py` | 21962 | `def _group_id_at_cursor` | 768 | group helpers, `_pick_group`, `_fuzzy_pick`, new / nest group |
| `dash_pin_move_archive.py` | 22731 | `@_undoable` / `def _action_pin_jobs` | 552 | pin, done, tier, move, archive, unpin |
| `dash_undo.py` | 23284 | `# ── Undo / redo` | 421 | undo / redo, sidecar and groups writers |
| `dash_rename_stop.py` | 23706 | `@_undoable` / `def _action_rename` | 391 | rename, pause, stop, kill |
| `dash_help_prompts.py` | 24098 | `# ── Help overlay` | 797 | help tables, prompt view, prompt history, text modal |
| `dash_help_memory.py` | 24896 | `def _show_help` | 522 | `_show_help`, `_show_top_memory` |
| `dash_settings_models.py` | 25419 | `# ── Settings menu` | 699 | Settings menu, mode pickers, model and effort pickers |
| `dash_settings_tags_slack.py` | 26119 | `def _settings_tag_colours` | 692 | tag colours and icons, review channels, Slack sign-in |
| `dash_settings_more.py` | 26811 | `PR_CONFIDENCE_HELP = {` | 691 | PR confidence, templates, repo labels, columns, cycles, Jira numbers, username, toggles |
| `dash_settings_values.py` | 27503 | `# ── Model settings handlers` | 282 | settings value handlers, Jira columns, auto refresh, PR targets |
| `dash_pr_actions.py` | 27786 | `# ── PR ↔ job links` | 667 | PR links, expand, pins, tiers, open, Slack thread modal |
| `dash_pr_diff.py` | 28454 | `PR_DIFF_FOOTER = (` | 519 | PR diff modal |
| `dash_pr_review_zombie.py` | 28974 | `def _action_pr_open_all_review` | 278 | review, fix, fix loop, copy, zombies |

Then `dashboard.py` and `cli.py` (base 29254-29658, 405 lines).

### How the split is made

By a script, not by hand: `tmp/dash-split/tools/split.py` reads the base file and the layout above and writes the entry file and the parts into a staging folder, `tmp/dash-split/stage/scripts/`. It must be re-runnable. The 29,662 lines must not be retyped or pasted through an agent: only the script moves text.

### Other files that change

| File | Change |
|------|--------|
| `tests/sb-agents/test_dash_restart.py` | `test_code_files_are_the_dash_and_the_modules_it_loads` pins the exact name set. Keep the eight top-level names and add: every `scripts/sb-agents-dash/*.py` is in `CODE_FILES`. Add tests for the relative names (`stale_code_files` gives `sb-agents-dash/<part>` for a changed part; `code_edit_in_progress` is handed a path that exists). |
| `tests/sb-agents/integration_saved_views.py` | `own_code=True` copies `scripts/sb-agents*` files only: also copy the `sb-agents-dash/` folder. Add to `scenario_restart_into_new_code` (or a second scenario) that a changed **part** also brings up the notice. |
| `tests/sb-agents/unit.test.ts` | Register the new `test_dash_parts.py` the way the other `test_dash_*.py` files are. |
| `tests/sb-agents/test_dash_parts.py` (new) | The structure guard, below. |
| `scripts/sbagents-install.py` | Add `"scripts/sb-agents-dash/*.py"` to the payload globs (after `scripts/sb-agents-*.py`). |
| `tests/sbagents/sbagents.test.ts` | The fake checkout needs a part file (every glob must match); assert a part is in the manifest and the zip. |
| `docs/reference/sb-agents-code-map.md` | Rewrite the `sb-agents-dash.py` row: entry file plus parts, how loading works, how to add code (pick the part by the table, keep it under 1000 lines, a new part goes in `PARTS`), and the part table. Fix the `CODE_FILES` text in the "New code: restart" row and the bundle payload list in the `sbagents-install.py` row. |
| `CLAUDE.md` | "Where the `./sb agents` code lives" and the directory tree: name `scripts/sb-agents-dash/`. Keep it short. |
| `.devin/skills/curses-tui/SKILL.md` | One line saying the dashboard's code is in `scripts/sb-agents-dash/` (`.claude/skills/curses-tui` is a symlink to it). Skip it and say so if the edit is refused. |

No other test file changes. `sb`, `scripts/sb-agents`, `scripts/sbagents.py` and `scripts/what-next.py` name only the entry file and need no change (check that they still work).

### Structure guard: `tests/sb-agents/test_dash_parts.py`

Plain `unittest`, loads the dashboard the way the other tests do. It checks:

- `PARTS` and the `*.py` files in `scripts/sb-agents-dash/` are the same set, no duplicates.
- The entry file and every part are at most 1000 lines (one constant; the message names the file and its length).
- `CODE_FILES` holds the entry file, every part and the seven helper modules.
- `dash.broken_code_files() == []`.
- `Dashboard`'s bases are the mixins in `PARTS` order, and no attribute is defined by two mixins.
- `Dashboard.__doc__ is None` and `Dashboard.__dict__` defines no methods of its own.
- `inspect.getsource(dash.Dashboard._handle_key)` works and its file is a part.

## Steps

### Step 1: Baseline and comparison tools

Changes no code. Delivers under `tmp/dash-split/`:

- `BASE` (the commit) and `base/scripts/` (the unpacked old code), as under Design › Base. Check `git rev-parse $(cat tmp/dash-split/BASE):scripts/sb-agents-dash.py` equals `git rev-parse 3cc6f36a:scripts/sb-agents-dash.py`; if it does not, say so in Status (step 2 must then find the layout starts again).
- `tools/run_tests.sh <out-dir>`: runs every `tests/sb-agents/test_*.py` directly (`python3 <file>`, as `unit.test.ts` does; seven of them are in no `*.test.ts`) and records per file the exit code and the `Ran N tests` line; then `npx vitest run --project sb-agents --project sbagents --project what-next --project claude-chain --project chain-watch --project hooks --project statusline --reporter=json --outputFile=<out-dir>/vitest.json`. Run it on the unchanged tree into `baseline/tests/`. Record tests that already fail or skip: they are the baseline, not something to fix.
- `tools/fingerprint.py <path to sb-agents-dash.py> <out.json>`: loads that file as a module in a fresh process (temp `HOME`, `SB_AGENTS_DASH_PREFS` at a temp file) and writes a fingerprint of everything in it. For each global: its kind; for a function, a hash of its code that ignores file names and line numbers (`co_code`, `co_consts` with nested code objects done the same way, `co_names`, `co_varnames`, `co_freevars`, `co_cellvars`, argument counts, `repr` of defaults); for a class, the same for every attribute `dir()` finds that `object` does not have, taken with `inspect.getattr_static` so staticmethods, classmethods and plain values are told apart; for plain values, `repr` with memory addresses masked. `co_qualname`, `__qualname__`, `co_filename` and line tables are left out on purpose. Run it on the base copy into `baseline/fingerprint.json`.
- `tools/renders.sh <scripts-dir> <out-dir>`: builds one fixed fixture root (jobs in several states, a chain, a job group, a queue, a Devin session if the fixtures allow, cached PRs and a cached Jira board; reuse `tests/sb-agents/fixtures`, `jira_seed.py`, `ht_frames.py`) and writes the output of `--render` and `--render-json` for a matrix: every `--sort` and `--group` choice, `--filter`, `--expand-chains`, `--expand-groups`, `--expand-job-prs`, `--tab prs --prs-from-cache [--expand-prs]`, `--tab jira --jira-from-cache` (with `--width`, `--color always`, `--hyperlinks always`), `--tab docker` with a fake docker (`SB_AGENTS_DOCKER_BIN`), `--render-transcript`, and `--help`. At least 40 outputs. Run it on the base copy into `baseline/renders/`.
- `tools/tui_tour.py <scripts-dir> <out-dir>`: drives the real curses UI of that copy under `ht` (`/opt/homebrew/bin/ht`) on the same kind of temp root, panel off (`SB_AGENTS_PANEL=0`), size 170x40, and saves a text frame after each step of a fixed tour. The tour covers at least: the four tabs (`1`-`4`), cursor moves, expand / collapse of a chain, a group and a section, sort and group pickers, search (`/`), the `.` Actions menu, the `≡` menu, help (`?`, with a search), Settings and two of its submenus, the new-job editor (`n`: type text, a slash-command completion, Esc), the chain launcher (`H`), the queue editor (`C`), save / load view (Ctrl-S / Ctrl-L), pin (`p`), done (`D`), undo (`u`), the legend, the prompt view (`i`), the Jira ticket modal, the PR diff modal if the fixtures allow, an SGR mouse click on a column header, a resize, and the quit confirm. At least 60 frames. Special keys need angle brackets in `ht send` (`<Down>`, `<Enter>`, `<Home>`): a bare `Down` types the letters. `ht run` needs `--env TERM=xterm-256color` and the full path of the Python in use. Mask what the clock changes (the top-right clock, ages, run times) so two runs of the same code give the same frames. Run it on the base copy into `baseline/tui/`.
- Each tool is proven stable: run renders and the tour twice on the base copy and diff the two runs. Fix the masking until they match; list what is masked in Status.
- Start-up time of the base: `--help` and one `--render`, 10 runs each, median, in `baseline/timing.txt`.

Checks: the files above exist; base-versus-base runs of `renders.sh` and `tui_tour.py` differ in nothing; `baseline/tests/` lists every test file with its result.

Leaves committed: this doc's status section only (`tmp/` is gitignored).

### Step 2: Split the file

1. Check the base: `git status --short` clean for `scripts/sb-agents-dash.py`, and its blob equals the base blob. If another job changed it since step 1, re-run step 1's tools on the new base first.
2. Write `tmp/dash-split/tools/split.py` and run it into `tmp/dash-split/stage/scripts/` (copy the other `scripts/sb-agents*` files beside the staged entry file so the staged dashboard runs).
3. Write `tmp/dash-split/tools/check_split.py <scripts-dir>`, independent of `split.py` (it reads only the files on disk), and run it on the stage:
   - **Rebuild**: strip each part's header (and the `class …Mixin:` line of a Dashboard part), join the entry file's base region, the module parts, `class Dashboard:`, the Dashboard parts and `cli.py`, and add the main guard. The result, with blank lines removed, must equal the base file with blank lines removed, apart from the entry-file edits listed under Design. Print that diff: it must show only the `PARTS` block, the `CODE_FILES` line, the name helper and the loader.
   - **Syntax tree**: every function and class in the base has a twin in the parts with an equal `ast.dump` (the `Dashboard` body compared as the mixin bodies joined).
   - **Sizes**: every file at most 1000 lines.
4. Run step 1's `fingerprint.py` on the staged entry file and compare with `baseline/fingerprint.json`. Allowed differences, and no others: `CODE_FILES`, `CODE_STAMP_AT_START`, the new names (`PARTS_DIR`, `PARTS`, `PART_FILES`, `_load_part`, the name helper, the 33 mixin classes), the changed bodies of `stale_code_files` / `broken_code_files`, and `Dashboard`'s own `__dict__` / bases. Every attribute reachable on `Dashboard` must fingerprint the same as before.
5. Run the staged dashboard: `--help`, `--render`, `--render-json` on a temp root.
6. Put it in place: copy the parts folder to `scripts/sb-agents-dash/`, then replace `scripts/sb-agents-dash.py` with one `os.replace`. Run `check_split.py scripts` again on the real tree.
7. Update `test_dash_restart.py` and `integration_saved_views.py` as under Design, add `test_dash_parts.py`, register it in `unit.test.ts`.
8. Run `tools/run_tests.sh tmp/dash-split/after-step2/tests` and compare with the baseline, test by test.

Checks: `check_split.py scripts` passes; the fingerprint differs only as allowed; every test that passed in the baseline passes, with the same `Ran N tests` count per file (plus the new and changed tests); `wc -l scripts/sb-agents-dash.py scripts/sb-agents-dash/*.py` shows nothing over 1000.

Leaves committed: `scripts/sb-agents-dash.py`, `scripts/sb-agents-dash/*.py`, the three test files and the new test. Suggested commits: `refactor(agents): split the dashboard into parts of at most 1000 lines` (entry file and parts together, so no commit has a broken dashboard), then `test(agents): guard the dashboard part layout`.

### Step 3: Bundle, callers and docs

1. `scripts/sbagents-install.py` payload glob and `tests/sbagents/sbagents.test.ts`. Run `npx vitest run --project sbagents`.
2. Real bundle, in temp dirs only: `./sb agents-install --build-only --output tmp/dash-split/bundle/sbagents`; list the zip and check every part is in it under `payload/scripts/sb-agents-dash/`; run it with `SBAGENTS_SOURCE=bundle`, a temp `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR` and `HOME`: `--version`, `--where`, `prs`, `jira`, and `cli list`; check the unpacked `v-*/scripts/sb-agents-dash/` holds every part and that the dashboard code it runs is the unpacked copy.
3. Callers that name the entry file still work: `./sb prs`, `./sb jira` (both read caches), `python3 scripts/what-next.py --offline --json` (or its tests: `npx vitest run --project what-next`), `bash scripts/sb-agents dash --render` if the wrapper passes plain modes through.
4. Docs: the code map, `CLAUDE.md`, the curses-tui skill line, as under Design. Search for anything else that would now mislead: `grep -rn "sb-agents-dash" --include=*.md --include=*.sh --include=*.py --include=*.ts . ` outside `docs/todos/`, `node_modules/`, `tmp/` and `repos/`. `docs/todos/*.md` are work history: leave them.

Checks: the `sbagents` and `what-next` projects pass; the bundle runs from its own unpacked copy; `grep -c` of the part folder name in the code map and `CLAUDE.md` is above zero.

Leaves committed: the installer, its test, the docs. Suggested commits: `build(agents): ship the dashboard parts in the sbagents bundle`, `docs(agents): map the dashboard parts`.

### Step 4: Full check, old against new

Runs every comparison on the committed tree and writes the final status. Fix a small fault (a few lines, checks rerun) and commit it; otherwise record it as not passing.

1. `git status --short` is clean for the dashboard files; `check_split.py scripts` passes; sizes.
2. Fingerprint of `scripts/sb-agents-dash.py` against the baseline: only the allowed differences.
3. `tools/run_tests.sh tmp/dash-split/final/tests`: compare with `baseline/tests/` test by test (file results, `Ran N` counts, each vitest test's status). Nothing that passed may fail or go missing. The integration tests registered in `panel.test.ts`, `saved-views.test.ts`, `queue-park.test.ts`, `attach.test.ts` and `dash-jira-frames.test.ts` run the real dashboard in the side panel host and under `ht`; make sure they ran (not skipped for a missing `ht` or tmux) and passed.
4. `tools/renders.sh scripts tmp/dash-split/final/renders` and `diff -r` against `baseline/renders/`: no difference.
5. `tools/tui_tour.py scripts tmp/dash-split/final/tui` and `diff -r` against `baseline/tui/`: no difference in any frame. Read a few frames by eye to confirm the tour really reached each screen (a tour that shows the same frame 60 times proves nothing).
6. Panel host by hand, with the `Dash` class from `integration_saved_views.py` (private socket, temp `HOME`, `own_code=True`): start the dashboard through `scripts/sb-agents dash`, check it draws, open a job in the side panel and close it, edit a part file in the private copy and check the `⟳ new code: restart` chip appears and a click restarts into the new code.
7. A crash shows the part: in a private copy of the code, add `raise RuntimeError("probe")` to a function in one part, run `--render`, and check the traceback names `sb-agents-dash/<part>.py` and the right line.
8. Real data, read-only paths only: `--render`, `--render-json`, `--tab prs --prs-from-cache --expand-prs` and `--tab jira --jira-from-cache` from the base copy and from `scripts/`, run back to back, diffed. A difference in a clock-derived field (age, run time) that goes away on a rerun is not a fault.
9. Start-up time against `baseline/timing.txt`. Report both. Look into it if the new code is slower by more than 0.15 s.
10. Compare the result with this plan: every part in the layout exists, the docs match, nothing over 1000 lines, no test changed beyond the three named.
11. Remove `tmp/dash-split/stage` and `tmp/dash-split/bundle`. Keep `base/`, `baseline/`, `final/` and `tools/` for the user to rerun.

Final status: what was checked, the numbers (tests run and passed before and after, renders compared, frames compared, largest file), and anything that did not pass.

Leaves committed: this doc's final status, plus any small fix.

## Risks

- **Another job edits the dashboard mid-chain.** Before the split: re-take the base (step 1's tools are re-runnable) and split the new file. After the split: a job that still has the old file in its head may write old-style edits to `scripts/sb-agents-dash.py`. Do not merge by hand. Record what happened and stop with a clear `result:` line if the dashboard files hold someone else's uncommitted changes.
- **A part fails to load after the swap.** The user's dashboards would crash on their next relaunch. That is why the stage is checked before the swap. If the real tree is ever broken, restore at once (`git checkout HEAD -- scripts/sb-agents-dash.py` and remove an uncommitted `scripts/sb-agents-dash/`), then find out why.
- **A class-level name read across parts.** A statement in the class body that reads a class-level name defined in another part would raise `NameError` at load, or, worse, pick up a module global of the same name. The base file has neither (checked), and the fingerprint comparison would show it.
- **Frames differ for reasons that are not the split** (clock, run time, a race in a background poll). Step 1 must make base-versus-base stable first. If a frame still flaps, rerun that part of the tour on both; only a difference that repeats is real.
- **`ht` or tmux missing, or the sandbox on.** The PTY checks print SKIP or fail to start. A skipped check is not a passed check: say so in Status and run it with the sandbox off.
- **The 1000-line limit is tight for `vim_editor.py`** (946 lines of code plus the header). It is one class. If it lands over 1000, keep it whole (the user allows up to 1500 where needed) and say so in Status; do not rewrite the class.
- **Open dashboards** will show `⟳ new code: restart` once the split is committed. That is expected and is the user's to click.

## Status

## Status — 2026-12-02 — step 1: Baseline and comparison tools

No code changed. Everything below is under `tmp/dash-split/` (gitignored).

**Base commit:** `f2d978ea931e5f8499b3c49de4a4a581a7eee206`. Its `sb-agents-dash.py` is the same blob as in `3cc6f36a` (`a4ac0f52`), so the planned layout still holds.

**The base commit is in `tmp/dash-split/BASE_COMMIT`, not `BASE`.** This disk ignores case, so a `BASE` file clashes with the `base/` folder. Read `$(cat tmp/dash-split/BASE_COMMIT)` where the plan says `BASE`.

### Test baseline (`baseline/tests/`, second run in `baseline/tests-run2/`)

108 test files: 91 Python and 17 Vitest.

| Suite | Tests | Passed | Failed | Skipped |
|---|---|---|---|---|
| Python, run directly | 4215 | 4198 | 17 (11 failures, 6 errors) | 0 |
| Vitest, first run | 375 | 361 | 14 | 0 |
| Vitest, second run | 375 | 360 | 15 | 0 |

- Python files that fail (11): `test_dash_chain_entry`, `test_dash_hide_done`, `test_dash_jira`, `test_dash_jira_board`, `test_dash_jira_change`, `test_dash_jira_edit`, `test_dash_nav`, `test_dash_queue_hold`, `test_dash_queue_pin`, `test_dash_sort_picker`, `test_dash_tooltip`.
- `test_notification_open.py` prints `ALL PASS` with no test count, so it is not in the 4215.
- Vitest failures (14): 12 wrappers in `unit.test.ts`, 1 in `queue-layout.test.ts`, and the installer test in `sbagents.test.ts`. Names are in `baseline/tests/summary.txt`.
- **Flaky:** `unit.test.ts` "dash SGR mouse decoding" passed once and failed once (an `ht send` in `test_dash_sgr_mouse.py`).
- None of these were investigated or fixed.

### Comparison outputs from the base

- `baseline/fingerprint.json`: 863 globals, 507 functions, 9 own classes, 891 attributes on `Dashboard`. Two runs were identical.
- `baseline/renders/`: 87 renders. Two runs were identical.
- `baseline/tui/`: 179 frames, each as `.txt` and `.ansi` (colours). Two runs were identical.
- `baseline/timing.txt`: median of 10 runs, `--help` 0.224 s, `--render` 0.220 s.

The working tree, which still has no code changes, gives the same renders and frames as the base. Its only fingerprint difference is `CODE_STAMP_AT_START` (file times). Expect that one every time.

### What is masked

- Frames: the age in "synced / fetched / cached N ago", the seconds in "tickets… Ns" and "retry in Ns", and the fake Jira port.
- Renders: the fake Jira port only.
- Fingerprint: temp paths and memory addresses.
- The clock is not masked. `tools/frozen.py` freezes it at 2026-12-01 12:00 UTC, and cans RAM and `ps` figures. So ages, run times and the top-right clock are fixed.

### Commands (from the repo root)

```bash
D=tmp/dash-split
$D/tools/run_tests.sh $D/after/tests                       # sandbox off, run in background
$D/tools/fingerprint.py scripts/sb-agents-dash.py $D/after/fingerprint.json
$D/tools/fingerprint.py --compare $D/baseline/fingerprint.json $D/after/fingerprint.json
$D/tools/renders.sh scripts $D/after/renders               # sandbox off
diff -r $D/baseline/renders $D/after/renders
$D/tools/tui_tour.py scripts $D/after/tui                  # sandbox off, about 3 minutes
diff -r $D/baseline/tui $D/after/tui
$D/tools/timing.py scripts $D/after/timing.txt             # sandbox off
```

For the base copy, pass `$D/base/scripts` instead of `scripts` (`$D/base/scripts/sb-agents-dash.py` for the fingerprint). `run_tests.sh` always tests the working tree.

### Notes for later steps

- `tui_tour.py` exits 1 if a step does not reach its screen. The steps are in `tools/tour_steps.py`.
- `renders.sh`, `tui_tour.py` and `timing.py` share one fixture root, `/private/tmp/claude/sbdash-fx`, built by `tools/fixture.py`. A lock makes them run one at a time. They need the sandbox off because the fake Jira server opens a local port.
- The fixture copies every `scripts/sb-agents*` file and folder, `claude-chain` and `chain-watch.py`, so a new parts folder is picked up.
- The fixture also uses `jira_seed.py`, `fake_jira.py`, `fixtures/` and `shims/` from `tests/sb-agents/`. If a later step changes any of these, rerun the base copy before comparing.
- After `Dashboard` is split into mixins, expect the fingerprint to report new classes and changed `Dashboard` bases, MRO and own names. Changed or removed attributes are real differences.
- The Docker info screen in the tour shows "docker inspect failed", because the fake `docker` has no `inspect`.

### Assumptions

- `run_tests.sh` uses a fresh temp `HOME` that trusts only this repo, so results do not depend on the real `~/.claude`. With the real `HOME`, a few more tests failed.
- The tour is a list of steps that each wait for named text, then save the screen.

## Status — 2026-12-02 — step 2: Split the file

The dashboard is split and committed. Every check passes except two tests that read the old file's text. The plan did not list them and this step was not allowed to change them (see "Not passing" below).

Commits on `refactor-sb-agents-dash`:

- `1f4d0b00 refactor(agents): split the dashboard into parts of at most 1000 lines`: the entry file and all 53 parts.
- `560d7956 test(agents): guard the dashboard part layout`: `test_dash_parts.py` (new), `test_dash_restart.py`, `integration_saved_views.py`, `unit.test.ts` (registration only).

Tools (in `tmp/dash-split/tools/`, not committed): `split.py <base> <out-scripts>` writes the stage and checks every start line against the base syntax tree first. `check_split.py <scripts-dir>` reads only the files on disk and the base. `compare_tests.py <before> <after>` compares two `run_tests.sh` outputs.

### Sizes (`wc -l`)

```
     284 scripts/sb-agents-dash.py
     950 scripts/sb-agents-dash/vim_editor.py
     851 scripts/sb-agents-dash/dash_keys_mouse.py
     842 scripts/sb-agents-dash/prefs.py
     818 scripts/sb-agents-dash/job_rows.py
     802 scripts/sb-agents-dash/dash_help_prompts.py
```

54 files, none over 1000 lines.

### `check_split.py scripts` (on the stage, then on the real tree)

All checks pass:

- `PARTS` is the 53 files on disk, with no duplicates.
- Headers, modes (644) and file endings are right.
- `dashboard.py` has 33 bases, in `PARTS` order.
- The rebuild equals the base with blank lines removed. Only 3 base lines change and 79 lines are added, all in the entry file.
- The `Dashboard` body is 892 statements, equal and in order across the mixins.
- All 1312 functions and classes have a twin with an equal `ast.dump`. New: `_code_name` and `_load_part`. Changed: `stale_code_files` and `broken_code_files`.
- The 867 top-level statements match in order.

Fed a copy with one tampered part, it fails 4 checks, as it should.

### Entry file against base lines 1-197

The diff has four hunks and nothing else:

1. Before "Code on disk": the `# ── Parts` comment, `PARTS_DIR`, `PARTS` (53 names) and `PART_FILES`.
2. `CODE_FILES = (Path(__file__).resolve(),) + PART_FILES + tuple(`.
3. A new `_code_name(path)`: the path below `SCRIPT_DIR`, or the bare name on `ValueError`. `stale_code_files` and `broken_code_files` now return `_code_name(...)` instead of `Path(...).name`.
4. After `broken_code_files`: `_load_part`, the `for _part in PART_FILES` loop, `del _part`, and the main guard.

The entry file keeps mode 644, as in git. The plan gave no mode for it.

### Fingerprint

The plain `fingerprint.py --compare` shows 306 differences. Besides the allowed ones, 261 functions and `Dashboard` attributes "changed". All 261 come from one CPython 3.15 compile choice, not from the split's text:

- When a name is bound by a module-level `import` in the same compile unit, a call `name.attr(...)` compiles to `LOAD_ATTR attr` + `PUSH_NULL`.
- Without that import, the same call compiles to the method form, `LOAD_ATTR attr + NULL|self`.
- The parts are compiled without the entry file's imports, so they get the method form.

The two forms behave the same at run time. A three-line `compile()` test shows the effect.

To check that this is the only change, `fingerprint.py` has a new opt-in `--normalize` mode (the default output is unchanged: base against `baseline/fingerprint.json` gives 0 differences). In that mode, both call forms are written as `LOAD_ATTR attr`, `EXTENDED_ARG` is dropped (the shorter code needs fewer on its jumps), and jumps and the exception table use instruction indexes. Normalized base: `baseline/fingerprint-normalized.json`. Normalized real tree against it, after the swap: **45 differences, all allowed**:

- `CODE_FILES` and `CODE_STAMP_AT_START`.
- New: `PARTS`, `PARTS_DIR`, `PART_FILES`, `_code_name`, `_load_part` and the 33 `Dash…Mixin` classes.
- Changed bodies: `stale_code_files` and `broken_code_files`.
- `Dashboard.<bases>`, `<mro>` and `<own>`.

All 891 attributes on `Dashboard` fingerprint the same as before. Step 4 should compare with `--normalize` against `baseline/fingerprint-normalized.json`. Files: `after-step2/fingerprint*.json` and `after-step2/fingerprint-raw-compare.txt`.

### Staged run

`renders.sh` on the stage gave 87 renders (`--help`, `--render`, `--render-json`, PRs, Jira, Docker, transcript), all identical to `baseline/renders/`. Then the parts folder went in place and the entry file was swapped with one `os.replace`. `check_split.py scripts` and `--help` were run on the real tree. The real tree was never broken.

### Tests (`after-step2/tests/` against `baseline/tests/`)

| | Before | After |
|---|---|---|
| Python files | 91 | 92 (+ `test_dash_parts.py`) |
| Python tests run | 4215 | 4228 (+8 new guard, +5 in `test_dash_restart.py`) |
| Python files failing | 11 | 13 |
| Vitest tests | 375: 361 passed, 14 failed | 376: 359 passed, 17 failed |

Every other file has the same exit code and the same `Ran N` count. What changed:

- `test_dash_parts.py`: new, 8 tests, OK. Its vitest registration passes.
- `test_dash_restart.py`: 22 → 27 tests, OK.
- `integration_saved_views.py`: the new `restart_after_a_part_changes` scenario and the old restart scenario both pass in the panel host (run by hand, `ALL PASS`).
- `test_dash_sgr_mouse.py`: one `ht send` exited 3. This is the flake the step 1 baseline already recorded. It passed on both reruns.
- **`sbagents.test.ts` "renders and lists the repo's job from the bundle copy"** now fails. The bundle has no parts yet, because the installer's payload glob and the fake checkout are step 3's work. Expected until step 3 is done.
- **`test_dash_panel.py` `test_main_writes_it_only_in_the_host`** and **`unit.test.ts` "Ctrl-C: raw ETX raises KeyboardInterrupt…"** fail. See below.

### Not passing: tests that read the old file's text

These tests read `scripts/sb-agents-dash.py` as text:

- `test_dash_panel.py:1377` looks for `def main():`, which is now in `cli.py`.
- `unit.test.ts:1965` counts `ch = self._getch()` (needs at least 4) and `ch = self.scr.getch()` (needs exactly 1).

The code they look for is unchanged, but it now lives in the parts. The entry file plus its parts, joined in `PARTS` order, give the same results as the base: the main check is true, and the counts are 38 and 1.

`test_dash_panel.py:869` (`test_every_key_reader_goes_through_getch`) reads the same text. It still passes, but only because the entry file has no key readers left, so it no longer checks anything.

No split that follows the Design can pass these tests unchanged, so they are layout pins the plan missed, not a fault in the split. This step was allowed to change only the three named test files. An attempt to edit `test_dash_panel.py` was refused, so none of these were changed. Suggested fix, for whoever is allowed to change them: read the entry file plus `dash.PART_FILES` instead of the entry file alone. In `test_dash_panel.py` that means a small `dash_source()` helper used at lines 869 and 1377. In `unit.test.ts:1965`: `cls_src = ''.join(open(p).read() for p in ('${SB_AGENTS_DASH}', *mod.PART_FILES))`.

### Assumptions

- The plan says "52 parts", but its tables list 18 + 33 + `dashboard.py` + `cli.py` = 53. All 53 were made.
- Part headers use the "Holds" text from the layout tables, without backticks, with `<->` for `↔`. The `dashboard.py` header line is 97 characters long.
- `_code_name` is placed just before `stale_code_files`.

## Status — 2026-12-02 — step 3: Bundle, callers and docs

Done and committed. No dashboard code changed. One check does not fully hold: the `sbagents` project still has one failure that was already in the baseline.

Commits on `refactor-sb-agents-dash`:

- `0257a264 build(agents): ship the dashboard parts in the sbagents bundle`: the payload glob, and in the test a fake checkout with the parts plus asserts that `constants.py` and `cli.py` are in the manifest and the zip.
- `e4bb43bb docs(agents): map the dashboard parts`: the code map, `CLAUDE.md`, the curses-tui skill line.

### Tests

- `sbagents`: 17 of 18 pass. "renders and lists the repo's job from the bundle copy" (broken after step 2) passes again. Still failing: "installer installs, reports status, notices a change and uninstalls". It is in `baseline/tests/summary.txt` too: it expects only `sbagents` in the bin dir, but the installer also makes a `sarban` link. Not changed.
- `what-next`: 23 of 23 pass.

### Real bundle (temp dirs under `tmp/dash-split/bundle/`)

- Version `b9f47ebdd8bc1ba2`, built from `0257a264`: 71 payload files (73 zip entries). All 53 parts are under `payload/scripts/sb-agents-dash/`.
- Unpacked to `tmp/dash-split/bundle/cache/v-b9f47ebdd8bc1ba2/`. Its `scripts/sb-agents-dash/` holds all 53 parts, identical to the tree.
- `--version`, `--where`, `prs`, `jira`, `cli list` ran with `SBAGENTS_SOURCE=bundle` and a temp `HOME`, cache and config dir. `prs` and `jira` reported no cache; `cli list` found no jobs.
- Proof it runs the unpacked parts: a `raise` added to the unpacked `cli.py` gave a traceback naming the cache path. The file was then restored.

`--where` from the bundle (`<repo>` = this checkout):

```
launcher:  <repo>/tmp/dash-split/bundle/sbagents
kind:      bundle
runs:      <repo>/tmp/dash-split/bundle/cache/v-b9f47ebdd8bc1ba2
because:   bundle copy (SBAGENTS_SOURCE=bundle)

code_root:       <repo>/tmp/dash-split/bundle/cache/v-b9f47ebdd8bc1ba2
mode:            bundle
bundle_version:  b9f47ebdd8bc1ba2
source_root:     <repo>
env_file:        <repo>/.env
categories_file: <repo>/tmp/dash-split/bundle/cache/v-b9f47ebdd8bc1ba2/.claude/agent-categories.txt
project:         <a temp folder under $TMPDIR>
project_tmp_dir: <that folder>/.sarban
config_dir:      <repo>/tmp/dash-split/bundle/config
```

`env_file` is the checkout's `.env` because the source checkout still exists. That is unchanged behaviour.

### Callers

- `./sb prs` (10 lines) and `./sb jira` (94 lines): exit 0, nothing on stderr.
- `what-next.py --offline --json`: exit 0. Offline does not load the dashboard, so its refresh path was checked by loading the file the same way: `fetch_all_prs` and `save_prs_cache` are there.
- `bash scripts/sb-agents dash --render` on a temp job store: prints the job.

### For step 4

Nothing wrong was found in a part. Still open:

- The two text-reading tests from step 2 (`test_dash_panel.py` `test_main_writes_it_only_in_the_host`, `unit.test.ts` "Ctrl-C: raw ETX…"), and `test_every_key_reader_goes_through_getch`, which now checks nothing.
- Some pointers still say a name is in `sb-agents-dash.py` when it is now in a part: comments in `sb-agents-chains.py` (`TERMINAL_STATES` is in `constants.py`, `list_chain_files` in `pr_links.py`, the sort mode mirror) and `sb-agents-helper.py` (`CATEGORY_COLORS` is in `prefs.py`), and `.claude/skills/rename-job/bulk-rename.md` (`CATEGORY_COLORS`). Left alone: the plan lists none of these files.
- `tmp/dash-split/bundle/` is left for step 4 to remove.

### Assumptions

- "Passes" for the `sbagents` project means no failure beyond the baseline.
- The part table's "Holds" column is each part's header line without the final full stop. The table sits at the end of the code map so it does not split the notes below the main table.

## Status — 2026-12-02 — step 4: final check

All eleven checks were run on the committed tree (`2f2b8b20`), comparing the old code (`tmp/dash-split/base/scripts`) with the new (`scripts`). Every comparison of behaviour matched: fingerprint, renders, TUI frames, real-data renders, panel host, crash traceback and start-up time. Check 3 does not fully pass. Two tests that read `sb-agents-dash.py` as text fail because that code now lives in the parts. This step was not allowed to change tests, so the dashboard is not reported as "runs as before" without that caveat. No code was changed in this step.

### Checks

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Clean tree, `check_split.py scripts`, sizes | pass | No uncommitted changes. All checks pass: 53 parts = `PARTS`, 1312 functions and classes have equal twins, 892 `Dashboard` statements in order. 54 files; the largest is `vim_editor.py` at 950 lines, the entry file 284. |
| 2 | Fingerprint against the baseline | pass | `--normalize`: 45 differences, all on the allowed list (as in step 2). Raw: 306 differences. Besides the allowed ones, 261 functions show the call-form bytecode change step 2 found. A separate check (`tools/bytecode_cmp.py`) dropped only `PUSH_NULL` / `NULL\|self` and jump labels, and found 261 of 261 equal. The base, rerun now, equals `baseline/fingerprint-normalized.json` (0 differences). |
| 3 | Tests, file by file and test by test | **fail (2 tests)** | Python: 4215 tests in 91 files → 4228 in 92 (+8 `test_dash_parts.py`, +5 `test_dash_restart.py`). Failing files: 11 → 12 (`test_dash_panel.py`); the other 11 fail the same tests as in the baseline. Vitest: 375 (361 passed, 14 failed) → 376 (359 passed, 17 failed). The 3 new failures are below. Nothing that passed went missing. |
| 4 | `renders.sh` against `baseline/renders/` | pass | 87 of 87 identical. The base rerun now is identical to the baseline too. |
| 5 | `tui_tour.py` against `baseline/tui/` | pass | 179 of 179 frames identical, text (`.txt`) and colours (`.ansi`). 116 distinct frames. Read by eye: slash completion, PR diff, Jira modal, tag colours, 80x24 resize, chain launcher, queue editor and quit confirm all show their screens. The base tour rerun now is identical as well. |
| 6 | Panel host by hand (`tools/panel_check.py`) | pass | Old and new: the dashboard draws through `scripts/sb-agents dash`. Enter opens the job in the side panel (`THREAD VIEW` in pane `%1`) and ← closes it. A change to `sb-agents-dash/prefs.py` brings up `⟳ new code: restart`. A click restarts into a new process, which wrote the probe file the changed part adds, and no chip shows after. |
| 7 | A crash names the part | pass | `raise RuntimeError("probe")` in `prepare_rows` gives a traceback through `sb-agents-dash.py:284` → `sb-agents-dash/cli.py:299` → `sb-agents-dash/job_rows.py:223`, the probe line (`final/crash-probe.txt`). |
| 8 | Real data, read-only | pass | `--render` (183 lines), `--render-json` (7425), `--tab prs --prs-from-cache --expand-prs` (10) and `--tab jira --jira-from-cache` (94), old and new back to back: identical stdout and stderr, all exit 0. |
| 9 | Start-up time | pass | Median of 10 runs, two rounds each. Old: `--help` 0.228 / 0.229 s, `--render` 0.228 / 0.229 s. New: `--help` 0.212 / 0.214 s, `--render` 0.207 / 0.210 s. The new code is about 0.02 s faster. Step 1 baseline: 0.224 / 0.220 s. |
| 10 | Result against the plan | pass | The 53 parts on disk are the layout's 53, in the same order as `PARTS`. Code map lists every part and the new `CODE_FILES` and payload text, `CLAUDE.md` and the curses-tui skill name `scripts/sb-agents-dash/`. Test files changed since the base: the three named, the new `test_dash_parts.py`, and `tests/sbagents/sbagents.test.ts` (named in the plan's "Other files" table). No other test changed. |
| 11 | Clean up | done | Removed `tmp/dash-split/stage` and `tmp/dash-split/bundle`. Kept `base/`, `baseline/`, `final/`, `tools/`, and step 2's `after-step2/` (not on either list). |

### What does not pass

1. **`test_dash_panel.py` `test_main_writes_it_only_in_the_host`** (and its wrapper, `panel.test.ts` "dashboard panel behaviour unit tests pass"). It searches the entry file's text for `def main():`, which is now in `cli.py`.
2. **`unit.test.ts` "Ctrl-C: raw ETX raises KeyboardInterrupt; main reinstalls SIGINT and exits 130"**. It counts `ch = self._getch()` and `ch = self.scr.getch()` in the entry file's text only.
3. `test_dash_panel.py` `test_every_key_reader_goes_through_getch` passes, but it checks nothing now: it too reads only the entry file, which has no key readers.

These three tests pin the old file's text, not its behaviour. Run on the entry file plus the parts in `PARTS` order, their logic gives the same answers as on the base (`final/text-pin-substitute.txt`): `main` has the host check, 38 `_getch` loops, 1 direct `scr.getch()`, 3 `scr.getch()` sites and no offenders. No code-side change can make them pass without going against the Design. The fix belongs in the tests: read `sb-agents-dash.py` plus `dash.PART_FILES` instead of the entry file alone. In `test_dash_panel.py` that means a `dash_source()` helper used at lines 869 and 1377. In `unit.test.ts:1965`, `''.join(open(p).read() for p in ('${SB_AGENTS_DASH}', *mod.PART_FILES))`.

Not caused by the split:

- `unit.test.ts` "dash SGR mouse decoding" failed in this run and in a direct run of `test_dash_sgr_mouse.py`. `ht send` exited 3, the flake step 1 recorded. Its end-to-end test was run 8 times on old and new code in mirrored trees, alternating: 1 failure in 8 on each side, both on the first, cold run (`final/sgr-mirror/results.tsv`).
- `sbagents.test.ts` "installer installs…" and the 11 Python files and 12 `unit.test.ts` / `queue-layout.test.ts` entries listed in step 1 fail as they did in the baseline.
- The PTY and tmux suites whose wrappers also accept `SKIP` were run directly (`tools/run_integration.sh`). `integration_panel.py`, `integration_saved_views.py`, `integration_queue_park.py` and `integration_attach.py` print ALL PASS, `test_dash_jira_frames.py` prints OK, and none printed SKIP.
- Still open from step 3: comments in `sb-agents-chains.py`, `sb-agents-helper.py` and `.claude/skills/rename-job/bulk-rename.md` say a name is "in `sb-agents-dash.py`". It is still on the loaded module, so they are not wrong, only less precise. Left alone: not in the plan.

### Rerun the checks (from the repo root; sandbox off for all but the first three)

```bash
D=tmp/dash-split
python3 $D/tools/check_split.py scripts                                        # 1
$D/tools/fingerprint.py --normalize scripts/sb-agents-dash.py $D/final/fingerprint-normalized.json
$D/tools/fingerprint.py --compare $D/baseline/fingerprint-normalized.json $D/final/fingerprint-normalized.json   # 2
$D/tools/run_tests.sh $D/final/tests                                           # 3, ~4 min, background
python3 $D/tools/compare_tests.py $D/baseline/tests $D/final/tests
$D/tools/run_integration.sh $D/final/integration                               # 3, PTY suites run directly
$D/tools/renders.sh scripts $D/final/renders && diff -r $D/baseline/renders $D/final/renders     # 4
python3 $D/tools/tui_tour.py scripts $D/final/tui && diff -r $D/baseline/tui $D/final/tui       # 5, ~3 min
python3 $D/tools/panel_check.py            # 6 (add --base to run the old code)
python3 $D/tools/timing.py scripts $D/final/timing.txt                         # 9
```

For check 2's raw differences: `python3 $D/tools/bytecode_cmp.py $D/base/scripts/sb-agents-dash.py scripts/sb-agents-dash.py <names from final/fp-compare-raw.txt>`. Checks 7 and 8 are short shell runs. Copy `scripts/` to a temp folder and add a `raise` to a part (7). Run the four read-only commands with each copy's `sb-agents-dash.py` and diff the output (8).

## Status — 2026-12-02 — after the chain: the text-reading tests

The three tests that read `sb-agents-dash.py` as text were layout pins this plan missed. They are fixed in `23167a53 test(agents): read the dashboard's parts in the tests that scan its source`:

- `tests/sb-agents/test_dash_panel.py`: a `dash_source()` helper (the entry file, then `dash.PART_FILES` in load order) feeds `test_every_key_reader_goes_through_getch` and `test_main_writes_it_only_in_the_host`. The first now also asserts that the scan found the three allowed readers, so it can no longer pass on a source with no readers in it.
- `tests/sb-agents/unit.test.ts` "Ctrl-C: raw ETX…": counts the `_getch` loops over the entry file plus the parts.

Rechecked after that commit:

- `check_split.py scripts`: all checks pass. Largest file `vim_editor.py`, 950 lines.
- Fingerprint (`--normalize`) against the baseline: the same 45 allowed differences.
- `run_tests.sh tmp/dash-split/final2/tests` against `baseline/tests/`: Python 4215 tests in 91 files → 4228 in 92, 11 failing files before and after (the same ones). Vitest 375 (361 passed, 14 failed) → 376 (362 passed, 14 failed). The only differences are the new tests. Nothing that passed before the split fails now.
