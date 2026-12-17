# Branch block and branch modal in `./sb agents`

Plan for the chain `docs/prompts/agents-branch-modal-2026-12-17-prompt.md`.
Each chain step is a fresh agent: this doc and the step's own prompt are all it knows.

## Goal

On the Jobs tab of `./sb agents`, the title line shows `📂 <folder> ─ 🌿 <branch>`.
The folder name is already a focus stop. This feature makes the branch name one too:
→ from the folder name focuses it, and Enter, Space or a click opens a modal.
The modal lists the repo's branches (three sort orders, remote branches on a hotkey),
switches branch, merges the current branch into another and checks that one out,
and has a second tab that lists tags and marks the latest tag in the history of `HEAD`.

## Scope

In:

- The branch name as a focus stop on the Jobs title line: drawn, focused, clicked, arrow keys, Esc, tooltip.
- A modal with two tabs, **Branches** and **Tags**.
- Branches: every branch, no cap, scrollable, filter, three sorts (`last opened` default, `date created`, `alphabetical`), a hotkey to show remote branches, Enter to switch.
- A hotkey to merge the current branch into a target branch, then leave the target checked out. The target defaults to `main` when the current branch is not `main`.
- Tags: every tag, with the latest tag reachable from `HEAD` marked and named in a header line.
- A curses-free data layer with its own tests, dashboard unit tests, one end-to-end test under `ht`.
- Help table, guide page and code map updated.

Out:

- Fetch, pull, push. The modal shows what is in the local repo. Nothing is pushed.
- Creating, renaming or deleting branches or tags. Checking out a tag.
- `git stash`. A switch or merge never stashes.
- Other tabs (PRs, Jira, Docker), the zombie view, the "all projects" scope (the branch is not drawn there today).
- A new entry in the `.` or `≡` menus, and a new top-level hotkey.

## Assumptions

Choices made without asking the user:

1. **Focusing does not open the modal.** → from the folder name only moves the focus to the branch name. Enter, Space or a click opens the modal. This matches the folder name, the stuck chip and RAM.
2. **"Last opened"** is, per branch, the newest of: the last time it was checked out here (from the `HEAD` reflog) and the date of its last commit. The user's example (`git for-each-ref --sort=committerdate`) is the commit date alone; the reflog is added so a branch that was opened but not committed to still counts as opened. Newest first. The current branch is always first.
3. **"Date created"** is the time of the oldest entry in the branch's own reflog file. Git keeps no creation date, and old reflog entries expire, so a branch with no reflog falls back to the date of its last commit. Newest first.
4. **"main"** means the default branch: `main` if that local branch exists, else the local branch `origin/HEAD` points at, else `master` if it exists, else none.
5. **Merge target default**: `main` (as in 4) when the current branch is not it. When the current branch is `main`, the branch under the cursor if it is a local branch other than the current one, else the first local branch in the list's order.
6. **Merge order**: git can only merge into the checked-out branch. So "merge current into X, then check X out" runs `git switch X` then `git merge --no-edit <current>`. The end state is what was asked: X checked out, with the old current branch merged in.
7. **Merge needs a clean tree.** If tracked files have uncommitted changes, the merge is refused with a message. Untracked files do not block it. Reason: other background jobs share this working tree, and an abort after a conflict cannot be trusted with a dirty tree.
8. **A merge conflict asks what to do**: abort and go back to the branch you were on (default), or leave the merge in progress on the target to resolve by hand.
9. **A switch asks first only when there is a reason**: tracked files have uncommitted changes, or jobs in this folder are `working`. Otherwise Enter switches at once. Git itself refuses a switch that would overwrite changes; its message is shown.
10. **Remote branches are merge sources never, merge targets never.** The merge target picker lists local branches only. Enter on a remote branch switches to the local branch of the same short name if there is one, else creates it with `git switch --track`.
11. **Tags tab is read-only.** `c` copies the tag name. Its sorts are `newest` (default) and `alphabetical`.
12. **Hotkeys in the modal**: `s` sort, `r` remotes, `m` merge, `Tab` / `Shift-Tab` switch tab, `/` filter, `c` copy name, `Enter` switch, `Esc` / `q` close.
13. The sort and the remote toggle are remembered in the dash prefs. The modal always opens on Branches.
14. A detached `HEAD` shows as `🌿 HEAD` today. The modal still opens; merge is refused there ("not on a branch").

## Repos and branches

Only the Sarban workspace repo (`/Users/andfaulkner/projects/ai-tools/sarban`), worked **in place on its current branch `sarban-setup`**. No worktree, no new branch, no push, no PR.

**Never switch branch, merge, or create a branch or tag in this workspace repo**, in a test or by hand. Other jobs share its working tree. Every test and every manual check of switch / merge / tags runs in a temp git repo made with `git init` under `$TMPDIR`.

## Commit format

`type(scope): description`, lines under 100 characters, no trailers of any kind (no Co-Authored-By, no "Generated by"). Scope is `agents`. Examples:

```
feat(agents): add the branch data layer for the dash branch modal
test(agents): cover the branch data layer
docs(agents): describe the branch modal in the code map
```

Name the files on both commands: `git add -- <file>…` then `git commit -m "…" -- <file>…`. Never `git add -A`, `git add .`, `git commit -a` or a bare `git commit`. One commit per logical change. The chain file (`docs/prompts/…`) and anything under `tmp/` stay uncommitted.

## Design

Read first: `docs/reference/sb-agents-code-map.md` (the "Dealing with a stuck job (W)" row describes the tabs-row focus stops and the folder name; "Dashboard parts" says how to add a part) and the `/curses-tui` skill before touching curses code.

### What exists today

- `scripts/sb-agents-dash/dash_draw.py`, `draw()`: builds `counts = " {vis}/{total} jobs ─ 📂 {scope} ─ 🌿 {branch}"` and draws it on `TABS_BASE_Y`. It then re-draws the folder label underlined and sets `self._scope_span`. `self._branch_span` is reset to `None` at the top of `draw()` and declared in `dash_init.py`, but nothing sets or reads it yet.
- `scripts/sb-agents-dash/dash_rows_views.py`: `_git_branch()` (`git rev-parse --abbrev-ref HEAD` in `_project_dir()`, cached in `self._branch_cache` for `_GIT_BRANCH_TTL` seconds), `_scope_label()`, `_all_projects()`.
- `scripts/sb-agents-dash/dash_input.py`: `TABS_ROW_BUTTONS` (flag, span, action, right-edge), `_tabs_row_buttons`, `_tabs_row_at`, `_tabs_row_set`, `_tabs_row_step`, `ABOVE_SCOPE`, `_above_scope_stops`, `_scope_up_target`, `_scope_up`, `_scope_right`, `_down_to_scope`, `_tooltip_text`, `_tooltip_anchor`.
- `scripts/sb-agents-dash/dash_keys_mouse.py`: `_handle_key` has one block for a focused tabs-row button (it special-cases `_scope_focus`); the click handler tests `_scope_span` on `TABS_BASE_Y`; `_clear_button_focus` and Esc loop over `TABS_ROW_BUTTONS`.
- `scripts/sb-agents-dash/dash_awake.py`: `_show_project_path`, the folder name's modal.
- Modal building blocks: `_menu_frame`, `_menu_mouse`, `_confirm`, `_input_prompt` (`dash_draw_rows.py`), `_fuzzy_pick` (`dash_groups_pickers.py`, has `start=`), `_choice_dialog` (`dash_setup.py`), `_show_text_modal` (`dash_help_prompts.py`), `fit_hint` and `mem_mode_segments` (`mem_apps.py`), `_copy_to_clipboard` (`models_limits.py`), `_load_dash_prefs` / `_save_dash_prefs` (`prefs.py`).
- The two-list switch to copy: `_show_top_memory` in `dash_help_memory.py` (Tab / Shift-Tab, clickable switch in the title row, `mode_spans`, footer from `fit_hint`).
- Tests: `FolderKeys` and `Keys` in `tests/sb-agents/test_stuck_answers.py` (the focus stops), `tests/sb-agents/test_dash_memory_modal.py` (a modal driven by fed keys). Python tests are registered in `tests/sb-agents/unit.test.ts`; PTY tests have their own `*.test.ts` (see `stuck.test.ts`).

### New: `scripts/sb-agents-branches.py` (data layer, no curses)

Follows `scripts/sb-agents-views.py` and `scripts/sb-agents-chains.py`: stdlib only, never raises to the caller, importable by path. The name avoids `sb-git`, which is the multi-repo git tool. It matches the bundle's payload glob `scripts/sb-agents-*.py`, so no installer change is needed.

Every git call goes through one runner, `git(cwd, *args, timeout=…)` → `(returncode, stdout, stderr)`, with `GIT_TERMINAL_PROMPT=0`; read-only calls also pass `--no-optional-locks`. A timeout or a missing `git` gives a non-zero code and a message, not an exception.

Constants: `SORT_OPENED = "opened"`, `SORT_CREATED = "created"`, `SORT_NAME = "name"`, `SORT_MODES` (in that order, `opened` first), `SORT_LABELS` (`last opened`, `date created`, `alphabetical`), `TAG_SORT_MODES = ("newest", "name")`, `TAG_SORT_LABELS`.

Read functions:

| Function | Gives |
|----------|-------|
| `is_repo(cwd)` | True inside a git work tree |
| `current_branch(cwd)` | Branch name, `""` when detached or not a repo (`git symbolic-ref --short -q HEAD`) |
| `list_branches(cwd, remotes=False)` | Every local branch, plus every remote branch when `remotes` (never `<remote>/HEAD`). One `git for-each-ref` call with a NUL / unit-separator format, no `--count`. Each is a dict: `name` (`main`, `origin/main`), `short` (name without the remote), `remote` (bool), `current` (bool), `sha`, `commit_at` (unix int), `author`, `subject`, `upstream`, `opened_at`, `created_at` |
| `checkout_times(cwd)` | `{branch: unix}` from `git reflog show HEAD --date=unix --format=…`: for each `checkout: moving from A to B` at time t, both A and B were open at t; keep the newest per branch |
| `created_times(cwd, branches)` | `{name: unix}` from the first line of `<git common dir>/logs/refs/heads/<name>` (`refs/remotes/…` for a remote branch); a missing file gives no entry |
| `sort_branches(branches, mode)` | New list. `opened`: current first, then by `max(opened_at or 0, commit_at)` newest first. `created`: by `created_at or commit_at` newest first. `name`: case-insensitive name. Ties by name. Local branches before remote ones in `name` mode only |
| `default_branch(cwd, branches=None)` | Assumption 4 |
| `merge_target_default(current, branches, default, cursor=None)` | Assumption 5; `""` when there is no other local branch |
| `list_tags(cwd)` | Every tag: `name`, `at` (`creatordate`, unix), `sha`, `subject`, `annotated` |
| `latest_tag(cwd)` | `{"name", "distance"}` for `git describe --tags --abbrev=0 HEAD` and `git rev-list --count <tag>..HEAD`; `None` when no tag is in the history |
| `sort_tags(tags, mode)` | `newest`: by `at` newest first; `name`: case-insensitive |
| `dirty_files(cwd)` | Paths of tracked files with uncommitted changes (`git status --porcelain --untracked-files=no`) |
| `merge_in_progress(cwd)` | True when `MERGE_HEAD` exists |

Write functions (each returns a dict, never raises):

| Function | Does |
|----------|------|
| `switch_branch(cwd, branch)` | `branch` is a dict from `list_branches` or a local name. Local: `git switch <name>`. Remote: `git switch <short>` when that local branch exists, else `git switch --track <name>`. Returns `{"ok", "branch", "message"}`; on failure `message` is git's stderr, trimmed |
| `merge_into(cwd, target)` | Refuses (`stage: "refused"`) when not on a branch, when `target` is the current branch or not a local branch, when a merge is already in progress, or when `dirty_files` is not empty. Else `git switch <target>` (failure: `stage: "switch"`, still on the source), then `git merge --no-edit <source>`. Success: `stage: "done"`, with `fast_forward` / `already` flags read from git's output. Conflict (`MERGE_HEAD` exists after a failed merge): `stage: "conflict"`, nothing undone. Any other merge failure: switch back to the source and return `stage: "merge"`. Always returns `ok`, `stage`, `source`, `target`, `message` |
| `abort_merge(cwd, back_to)` | `git merge --abort`, then `git switch <back_to>`. `{"ok", "message"}` |

CLI for a quick look: `python3 scripts/sb-agents-branches.py [--dir D] [--sort MODE] [--remotes] [--tags]` prints the listing as plain rows.

The dash entry file `scripts/sb-agents-dash.py` loads it as `_branches` the way it loads `_views`, and adds it to the `CODE_FILES` tuple.

### Changed: the branch name as a focus stop

- `dash_draw.py`: after the folder label, draw the branch name the same way (found in `counts_text` after the `🌿 ` marker): dim + underline, cyan + underline + bold when `self._branch_focus`; set `self._branch_span = (x0, x1)` only when it fits. Drop `_branch_focus` when the span is not drawn. No change to the text of the line, so the plain frames stay the same.
- `dash_init.py`: `_branch_focus = False`.
- `dash_input.py`:
  - `TABS_ROW_BUTTONS` gets `("_branch_focus", "_branch_span", "_action_branch_modal", False)` right after the `_scope_focus` line.
  - The folder name and the branch name are both on the title line (`TABS_BASE_Y`), under the stuck chip and RAM. Make the folder-only helpers work for both: a `TITLE_LINE_STOPS = ("_scope_focus", "_branch_focus")` table, with the "up", "right" and "down to" helpers taking the stop they act on. Keep the existing method names working (`_scope_up`, `_scope_right`, `_down_to_scope`) or update their callers and tests together.
  - Arrow rules:
    - → from the folder name: the branch name when it is drawn; else as today.
    - → from the branch name: the next stop that is not on the line above (Stay Awake, …), as → from the folder does today.
    - ← from the branch name: the folder name. ← from the folder name: unchanged (the last tab).
    - ↑ from either: the stuck chip or RAM above it, the one it overlaps most; else the current tab.
    - ↓ from the stuck chip or RAM: the title-line stop it overlaps most (folder or branch); when it overlaps neither, as today (the Models row).
  - `_tooltip_text`: "Git branch — Enter to switch branch, merge or see tags". `_tooltip_anchor`: the branch span on `TABS_BASE_Y`.
- `dash_keys_mouse.py`: the focused-button block uses the generalised helpers for both title-line stops; a click inside `_branch_span` on `TABS_BASE_Y` runs `_action_branch_modal`. This file has 897 lines and the limit is 1000: keep additions small, put logic in `dash_input.py` or the new part.
- With no branch drawn (not a git repo, "all projects" scope, narrow screen) everything behaves exactly as before. The existing `FolderKeys` tests must pass unchanged in meaning.

### New part: `scripts/sb-agents-dash/dash_branch.py`

`class DashBranchMixin` with the modal. Add the file to `PARTS` in `scripts/sb-agents-dash.py` (after `dash_stuck.py`) and the mixin to the bases in `dashboard.py` in the same position. Same header as the other parts. At most 1000 lines; if it grows past about 800, put pure helpers (row text, column widths) in a second part `branch_rows.py` loaded before the `dash_*` parts.

`_action_branch_modal()`:

- Not a git repo → flash "Not a git repository" and return.
- A box over the live dashboard via `_menu_frame`, as wide and tall as it allows. Title row: ` Git` then the tab switch (`[Branches]  Tags `, same bracket style as `mem_mode_segments`, clickable), then on the Branches tab `sort: <label>` and `remotes: on|off` (both clickable).
- **Branches tab**: one row per branch: `●` on the current branch, the name (remote branches dim), the age of the date the sort uses (`2h`, `3d`; for `alphabetical` the last commit), the author, the last commit's subject cut to fit. Use `display_width` for every width. A count beside the filter line (`12 branches`, `3 of 12`). The cursor opens on the current branch. All rows are reachable: ↑ / ↓ / `j` / `k`, PgUp / PgDn, Home / End, the wheel; a click moves the cursor, a double click or Enter switches.
- `s` cycles `SORT_MODES` and saves the dash pref `branch_sort`. `r` toggles remote branches and saves `branch_show_remotes`. The cursor stays on its branch across a re-sort or a toggle when that branch is still listed.
- `/` starts a filter (typed text narrows the list by fuzzy match on the name, using the matcher in `skills_search.py`; Esc clears the filter first, then closes).
- `c` copies the name under the cursor. `Tab` / `Shift-Tab` flip the tab. `Esc` / `q` close.
- **Enter (switch)**: on the current branch, flash "Already on <name>". Else, when `dirty_files` is not empty or jobs in this folder are `working`, ask with `_choice_dialog` (the lines name both counts; choices Switch / Cancel, Cancel is the default when jobs are working). Then draw a "Switching…" line, call `_branches.switch_branch`, and on success close the modal, reset `self._branch_cache` and flash `Switched to <name>`. On failure stay in the modal and show git's message with `_show_text_modal` (or a dialog).
- **`m` (merge)**: on any row. Detached `HEAD` or dirty tracked files → a dialog that says why, nothing else happens. Else pick the target with `_fuzzy_pick` (title `Merge <current> into…`, the local branches except the current one, in the list's order, `start=` the default from `merge_target_default`). Then confirm with `_choice_dialog`: `Merge <current> into <target>?`, lines "Then <target> is checked out. Nothing is pushed." plus the working-jobs warning when there are any; choices Merge / Cancel. Then `merge_into`:
  - `done` → close, reset the branch cache, flash `Merged <current> into <target>; now on <target>` (say "fast-forward" or "already up to date" when so).
  - `conflict` → `_choice_dialog`: "Abort the merge and go back to <current>" (default, runs `abort_merge`) or "Leave it: resolve the conflicts by hand (now on <target>, merge in progress)". Either way reset the branch cache and say what state the repo is in.
  - `refused`, `switch`, `merge` → show the message; the repo is on the source branch.
- **Tags tab**: a header line `Latest tag in history: <name> (<N> commits before HEAD)` (or `at HEAD` for 0, or `No tag in the history of HEAD`), then one row per tag: `◆` on that latest tag, name, age, subject. The cursor opens on the latest tag. `s` cycles `TAG_SORT_MODES` (pref `branch_tag_sort`), `/` filters, `c` copies. No tags → one dim line `No tags`.
- Footer from `fit_hint`, most important first: `Enter=switch  m=merge into…  s=sort  r=remotes  Tab=tags  /=filter  c=copy  Esc=close` (Tags tab: `s=sort  Tab=branches  /=filter  c=copy  Esc=close`).
- The list is read when the modal opens and after `r`. It is not polled.

"Jobs in this folder that are working": count rows of `self._scoped_jobs()` whose shown state is `working` (find the field the Jobs table uses for the State column; record which in the status section).

### Docs

- `scripts/sb-agents-dash/dash_help_prompts.py`, `HELP_JOBS_SECTIONS`: in the last section (Dashboard), rows for the branch name and the modal's keys. Key labels must parse (`test_every_real_label_parses_to_named_keys` in `tests/sb-agents/test_dash_help_search.py`) and fit 21 cells.
- `docs/reference/sb-agents-guide.html`: the same keys under the matching section of "Keys on the Jobs tab".
- `docs/reference/sb-agents-code-map.md`: a row for `scripts/sb-agents-branches.py`, a row "Branch name and branch modal" (focus stop, arrow rules, the modal, prefs, tests), `dash_branch.py` in the parts table, and the part count in the `scripts/sb-agents-dash/*.py` row.

### Tests

- `tests/sb-agents/test_branches.py`: the data layer against real temp repos. Each test makes its repo under a temp dir with `git init -b main`, and runs git with `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL` / `GIT_COMMITTER_NAME` / `GIT_COMMITTER_EMAIL` and fixed `GIT_AUTHOR_DATE` / `GIT_COMMITTER_DATE` so dates are known. A bare second repo as `origin` covers remote branches. Covers: every read function, the three sorts, more than 100 branches all returned, `default_branch` / `merge_target_default` cases, switch (local, remote with and without a local twin, refusal), merge (fast-forward, true merge, already up to date, dirty refusal, conflict then abort, conflict left in place), tags and `latest_tag`, a folder that is not a repo.
- `tests/sb-agents/test_dash_branch_modal.py`: the focus stop (arrows in every direction, click, Esc, tooltip, no branch drawn) and the modal (fed keys with `_branches` functions patched or a temp repo: sort cycle and pref, remote toggle, filter, switch with and without the question, merge target default, each merge outcome, tags tab and its header).
- Both registered in `tests/sb-agents/unit.test.ts` like their neighbours.
- `tests/sb-agents/integration_branch_modal.py` + `tests/sb-agents/branch-modal.test.ts`: the real dashboard under `ht`, started in a temp git repo with `main`, a feature branch, a remote branch and two tags, on a temp root so no real `~/.claude` file is touched (copy the env setup from `integration_stuck.py`). Drives: focus the folder, →, Enter, `s`, `r`, Tab to tags and back, Enter to switch, `m` to merge into `main`; then checks the repo with `git`. Prints `ALL PASS`, or `SKIP` without `ht`. Needs a PTY, so it runs with the Bash sandbox disabled.

## Steps

One chain step each. Every step: read this doc, check what is already done (`git log`, the files) and carry on from there, append its status section, commit.

1. **Data layer.** `scripts/sb-agents-branches.py`, loaded as `_branches` in `scripts/sb-agents-dash.py` and added to `CODE_FILES`; `tests/sb-agents/test_branches.py` registered in `unit.test.ts`.
   Checks: `python3 tests/sb-agents/test_branches.py`; `python3 -m py_compile scripts/sb-agents-branches.py scripts/sb-agents-dash.py`; `python3 scripts/sb-agents-branches.py` and `--tags` print this repo's listing (read-only); `python3 tests/sb-agents/test_dash_restart.py`.
   Leaves committed: the module, the entry-file change, the test and its registration.

2. **Focus stop and the Branches tab.** The branch name as a focus stop (draw, arrows, click, Esc, tooltip); `dash_branch.py` with `_action_branch_modal`: the frame, the tab switch (the Tags tab may show a placeholder line), the branch list, sort, remotes, filter, copy, switch. `tests/sb-agents/test_dash_branch_modal.py` for all of that, registered.
   Checks: `python3 tests/sb-agents/test_dash_branch_modal.py`; `python3 tests/sb-agents/test_stuck_answers.py`; `python3 tests/sb-agents/test_dash_parts.py` (see Risks: one known failure); `python3 tests/sb-agents/test_dash_setup.py`; `python3 -m py_compile` on every changed file; `python3 scripts/sb-agents-dash.py --render | head -5` still prints the Jobs tab.
   Leaves committed: the part, the edits to `dash_draw.py`, `dash_init.py`, `dash_input.py`, `dash_keys_mouse.py`, `dashboard.py`, `sb-agents-dash.py`, the test and its registration.

3. **Merge and the Tags tab.** `m` with the target picker, the confirm and every outcome; the Tags tab with its header, sort, filter, copy. Tests added to `test_dash_branch_modal.py`.
   Checks: `python3 tests/sb-agents/test_dash_branch_modal.py`; `python3 tests/sb-agents/test_branches.py`; `python3 tests/sb-agents/test_dash_parts.py`; `python3 -m py_compile` on every changed file.
   Leaves committed: the code and the tests.

4. **End-to-end test and docs.** `integration_branch_modal.py` and `branch-modal.test.ts`; the help rows, the guide page, the code map. Fix any bug the end-to-end run finds (and add a unit test for it).
   Checks: `python3 tests/sb-agents/integration_branch_modal.py` prints `ALL PASS` (sandbox disabled); `python3 tests/sb-agents/test_dash_help_search.py`; `python3 tests/sb-agents/verify_tui.py` (sandbox disabled): if it reports changes only in the help frames this step caused, update those goldens with `--update` in a commit of their own; any other change is a bug to fix.
   Leaves committed: the test files, the docs, any fixes, any golden update.

5. **Check the whole feature.** No new features. Run every check below, read the diff of the chain's commits against this plan, fix small gaps (with tests), and write a final status section: what works, what does not, what was not checked and why.
   Checks (sandbox disabled for the Vitest and PTY runs): `npx vitest run --project sb-agents`; `npx vitest run --project sbagents`; `python3 tests/sb-agents/integration_branch_modal.py`; `python3 tests/sb-agents/verify_tui.py`; `python3 -m py_compile` on every file the chain changed; `git status --short` shows nothing of the chain's left uncommitted.
   Also drive the real dashboard once under `ht` in a temp git repo at 80 and 200 columns and read the screen: the branch name takes the focus from the folder name with →, the modal fits and its footer drops hints instead of overflowing.

## Risks

- **Shared working tree.** Other jobs work in this repo at the same time. Commit only your own files, by name. If a file you need also holds someone else's uncommitted changes, leave it uncommitted and say so. Never `git stash`.
- **Never run switch or merge on the workspace repo.** A test that forgets its `cwd` would switch the branch under every running job. Each write function takes `cwd` with no default; tests assert they are in their temp repo before any write.
- **Known failing test at the start**: `tests/sb-agents/test_dash_parts.py::test_no_file_is_over_the_limit` fails on `dash_help_memory.py` (1138 lines) at commit `53505a70`, before this chain. Do not fix it here; do not add a second file over the limit. In `npx vitest run --project sb-agents` that one failure is expected; any other is not.
- **File size limits.** `dash_keys_mouse.py` (897) and `dash_help_prompts.py` (911) are near 1000 lines. If an edit would push one over, move a helper into another part rather than squeezing code.
- **PTY tests in the sandbox.** `ht`, tmux and Vitest's PTY tests fail inside the Bash sandbox with "Operation not permitted" or hang. Run them with the sandbox disabled. Use `$TMPDIR` for temp files, not `$CLAUDE_JOB_DIR/tmp`.
- **Bound long commands.** Give every background or PTY command a time limit (`perl -e 'alarm N; exec @ARGV' -- <cmd>` on macOS), so a hung one cannot freeze the step.
- **Git differences.** `git switch` needs git 2.23+ (this machine has 2.56). The module does not need to support older git.
- **Reflog gaps.** A fresh clone has no checkout history and no branch reflogs; the sorts then fall back to commit dates. That is expected, and covered by a test.
- **If the plan is unclear**, pick the most reasonable reading, record it in your status section and carry on. A step cannot ask anyone.

## Status

## Status — 2026-12-17 — step 1: Data layer

Done:

- `scripts/sb-agents-branches.py`: the `git()` runner (codes 124 on timeout, 127 when git or the folder is missing; reads pass `--no-optional-locks`, writes pass `readonly=False`), the constants, every read and write function in the plan's two tables, and the CLI (`--dir`, `--sort`, `--remotes`, `--tags`). Also `age_text`, `render_branches` and `render_tags`, which the CLI uses and the modal can reuse. Public functions never raise (a `_safe` wrapper).
- `scripts/sb-agents-dash.py` loads it as `_branches` and lists it in `CODE_FILES`. Because of that, `tests/sb-agents/test_dash_restart.py` (exact file set, `12 + len(parts)`) and `tests/sb-agents/test_dash_parts.py` (`HELPERS`) now name it too.
- `tests/sb-agents/test_branches.py` (89 tests, real temp repos, fixed git env, write helpers refuse a folder outside the temp dir), registered in `tests/sb-agents/unit.test.ts`.

Checked:

- `python3 tests/sb-agents/test_branches.py`: 89 OK.
- `python3 -m py_compile scripts/sb-agents-branches.py scripts/sb-agents-dash.py`: OK.
- `python3 scripts/sb-agents-branches.py` and `--tags` print this repo's listing (read-only).
- `python3 tests/sb-agents/test_dash_restart.py`: 27 OK.
- `python3 tests/sb-agents/test_dash_parts.py`: only the known `dash_help_memory.py` size failure.
- No switch, merge or tag was run in this checkout.

For the next step:

- Assumptions: `opened_at` and `created_at` are `0` (not `None`) when git has no record. `default_branch` returns `""` for none. `merge_target_default`'s `cursor` is a branch dict or a name. A remote branch under the cursor is never the default target.
- `merge_into` reads `already` / `fast_forward` by comparing commit ids before and after the merge, not git's English output. A conflict result also has `conflicts` (the files). `abort_merge(cwd, back_to)` takes a name or a branch dict.
- `switch_branch` returns `branch` as the local name switched to (the short name for a remote branch).
- `list_branches` costs one `for-each-ref`, one `reflog show HEAD` and one small file read per branch: fine to call when the modal opens and after `r`, not per frame.
- The module's `dirty_files` reads `git status` with `-z`; a rename lists its new path once.
- An auto-commit already committed my module, test and entry-file edits in several small commits; this status section is the last commit of the step.

## Status — 2026-12-17 — step 2: Focus stop and the Branches tab

Done:

- Focus stop. `dash_draw.py` draws the branch name after `─ 🌿 ` (dim + underline, cyan + bold + underline when focused), sets `_branch_span` only when it fits, and drops `_branch_focus` when nothing is drawn. The line's text is unchanged. `dash_init.py`: `_branch_focus = False`.
- `dash_input.py`: the `TABS_ROW_BUTTONS` line after the folder; `TITLE_LINE_STOPS`; generalised helpers `_title_span`, `_title_up_target`, `_title_up(flag)`, `_title_right()`, `_down_to_title(flag)` (returns the flag of the title-line stop to land on) and `_most_overlap`. The old names still work: `_scope_up`, `_scope_up_target`, `_scope_right` (an alias of `_title_right`), `_down_to_scope`. Tooltip text and anchor for the branch.
- `dash_keys_mouse.py`: the focused-button block uses the helpers for both stops (↑, →, ↓ into whichever stop overlaps most); ← needs no special case (the generic step goes branch → folder → last tab). The click handler loops over the folder and branch spans. 902 lines now.
- New part `scripts/sb-agents-dash/dash_branch.py` (`DashBranchMixin`, 396 lines), in `PARTS` after `dash_stuck.py` and in the bases after `DashStuckMixin`. Module-level helpers: `branch_tab_segments`, `branch_prefs`, `branch_when`, `branch_filter`, `branch_columns`, `branch_row_cells`, `branch_count_text`, `branch_footer`. Methods: `_action_branch_modal`, `_branch_switch`, `_branch_working_jobs`, `_branch_save_pref`.
- The modal: `_menu_frame(rows=sh, cols=sw)`; title ` Git  [Branches]  Tags   sort: …  remotes: …` (the tab switch, sort and remotes are clickable); a count / filter / note line; the list; footer from `fit_hint`. ↑/↓/j/k, PgUp/PgDn, Home/End, wheel, click, double click. `s` (pref `branch_sort`), `r` (pref `branch_show_remotes`, re-reads the list), `/`, `c`, Enter, Tab / Shift-Tab (`KEY_BTAB` or `ESC [Z`), Esc, q. `m` shows "Merge is not built yet" on the count line. The Tags tab shows one dim line, `BRANCH_TAGS_PLACEHOLDER`.
- `tests/sb-agents/test_dash_branch_modal.py` (53 tests), registered in `tests/sb-agents/unit.test.ts`.

Choices made:

- "Jobs working": `_helper.effective_state(job, activity_map.get(id)) == "working"` over `self._scoped_jobs()`. That is what `enrich_job` puts in the row's `state`, which the State column shows.
- In filter typing mode, Enter ends typing and keeps the filter; a second Enter switches. Letters (including `j`, `k`, `s`, `q`) are text while typing; arrows still move. Esc clears the filter (and typing), a second Esc closes.
- Notes ("Already on main", "Copied …", "Switching to …", "Merge is not built yet") show on the right of the count line, not in `flash_msg`, so they are visible inside the modal. They clear on the next key.
- The switch question lists the dirty file count, the working job count and "Git refuses a switch that would overwrite changes."; default Cancel when jobs are working.
- A failed switch shows git's message with `_show_text_modal` (full screen) and stays in the modal.

Checked:

- `python3 tests/sb-agents/test_dash_branch_modal.py`: 53 OK (one test switches branch in a temp repo under `$TMPDIR`).
- `test_stuck_answers.py` 101 OK, `test_dash_setup.py` OK, `test_dash_memory_modal.py` OK, `test_dash_restart.py` OK, `test_branches.py` OK, `test_dash_full_name.py` OK, `test_dash_help_search.py` OK.
- `test_dash_parts.py`: only the known `dash_help_memory.py` (1138 lines) failure.
- `py_compile` on every changed file: OK. `python3 scripts/sb-agents-dash.py --render | head -5` prints the Jobs rows.
- Under `ht` at 120x30 in a temp repo (`main`, `feature/login`, `fix/typo`): ← from Settings reached the branch name, Enter opened the modal (layout as above, footer fits), `j` + Enter switched the temp repo to `feature/login` and the title line showed it. The workspace repo stayed on `sarban-setup`. `s` and `r` were not pressed there, so the real dash prefs were not written.
- A bug found by the tests and fixed: a double click switched to the branch the cursor was on before the click.

For the next step:

- `m` is the `elif ch == ord("m")` branch at the end of the key loop in `_action_branch_modal`; replace the note with the merge flow. `cur_branch()` is the row under the cursor; `every` is the full list, `listed` the sorted and filtered one.
- The Tags tab draws in the `if tab == BRANCH_TAB_TAGS:` block of `draw()`; keys on that tab are skipped by `if tab != BRANCH_TAB_BRANCHES: continue` near the end of the loop. `branch_footer("tags", …)` has only `Tab=branches  Esc=close` now; add `s`, `/`, `c` there.
- `Screen` in the test file records `put` calls per frame (`line`, `text`, `cursor_name`); `ModalBase` patches `_branches` and the prefs file.
- An auto-commit hook in this tree commits edits as they are made, so this step's work landed in several small commits.

## Status — 2026-12-17 — step 3: Merge and the Tags tab

Done:

- `m` in `dash_branch.py` (`_branch_merge`, `_branch_conflict`, `_branch_cannot_merge`). Detached `HEAD` or changed tracked files: a "Cannot merge" dialog, nothing else runs. No other local branch: a note on the count line. Else `_fuzzy_pick` titled `Merge <current> into…` over the local branches other than the current one, in the list's sort order (unfiltered), `start=` the dict named by `merge_target_default(current, every, default_branch(cwd, every), cursor=<row under the cursor>)`; the default branch has a dim `default` after its name. Then the confirm (`Then <target> is checked out. Nothing is pushed.` plus the working-jobs line; Cancel is the default when jobs are working), a `Merging…` note, `merge_into`.
- Outcomes: `done` closes, resets the branch cache, flashes `Merged A into B; now on B` with ` (fast-forward)` / ` (already up to date)`. `conflict` resets the cache, asks Abort (default) / Leave it, names up to 5 conflicted files, then closes with a flash saying the state. `refused`, `switch`, `merge` show git's message and `The repo is on <source>.` in `_show_text_modal` and stay in the modal; the branch list is read again.
- Tags tab: header ` Latest tag in history: <name> (N commit(s) before HEAD)` / `(at HEAD)` / `No tag in the history of HEAD` on row 2, count / filter line on row 3, rows from row 4 (`BRANCH_TAG_LIST_TOP`) with `◆` on the latest tag, name, age, subject. Cursor opens on the latest tag. `s` cycles `TAG_SORT_MODES` (pref `branch_tag_sort`), `/`, `c`, mouse, wheel, Home/End/PgUp/PgDn. `No tags` / `No tag matches`. Footer `s=sort  Tab=branches  /=filter  c=copy  Esc=close`. The title row shows `sort: <label>` on Tags too (clickable), without `remotes`.
- Filter text, cursor and scroll are now kept per tab (`st[tab]`). Tags are read on the first visit to the Tags tab, and again after a merge attempt.
- New module helpers: `branch_tag_pref`, `tag_row_cells`, `tag_header`, `branch_merge_done_text`, `_branch_fit_row`; `branch_count_text` takes a noun (`tag`). `dash_branch.py` is 589 lines.

Choices made:

- Esc in the conflict question aborts the merge (the default), so the repo is never left mid-merge by accident.
- The Tags header says `1 commit` in the singular (the data layer's CLI says `1 commits`).
- The merge picker lists targets in the Branches tab's current sort, ignoring the filter.

Checked:

- `python3 tests/sb-agents/test_dash_branch_modal.py`: 80 OK. New: `ModalMerge` (13, patched data layer), `ModalTags` (8), `RealMerge` (7, real temp repos: fast-forward, true merge, conflict aborted, conflict left, changed files refused, `git switch` refused by an untracked file = the `switch` outcome, Tags tab header / `◆` / cursor). The `refused` and `merge` outcomes are covered with the patched layer (and in `test_branches.py` against real repos).
- `test_branches.py` 89 OK; `test_stuck_answers.py` 101 OK; `test_dash_parts.py`: only the known `dash_help_memory.py` failure; `py_compile` OK on both changed files.
- Not driven under `ht` in this step; step 4's end-to-end test covers it. No switch, merge or tag ran in this checkout.

For the next step:

- The auto-commit hook committed this step's code and tests in several small commits (`9d6ac943` … `fee7bf94`).
- In the modal, `m` on the Tags tab and `r` there do nothing. The e2e test can find the merge picker by its title `Merge <current> into…` and the confirm by `Merge <current> into <target>?`.

## Status — 2026-12-17 — step 4: End-to-end test and docs

Done:

- `tests/sb-agents/integration_branch_modal.py` (32 checks) and `tests/sb-agents/branch-modal.test.ts`. The real dashboard runs under `ht` at 150x40 with a temp `HOME`, jobs dir and prefs, started in a temp git repo made with `git init`: `main` (two commits, tags `v1.0` annotated and `v1.1`), `feature/login` (one commit), a diverged commit on `main`, and `origin/release/2.0` on a bare `origin`. It drives: the folder name's own modal (Up×4, →×3, Enter), then → and Enter on the branch name; the modal's title, ● and footer; `s` three times (prefs `branch_sort` = created, name, opened); `r` twice (`branch_show_remotes`); Tab to Tags (header `Latest tag in history: v1.1 (1 commit before HEAD)`, `◆ v1.1`) and back; `/feat` and Esc; Down + Enter to switch; then `m`, the picker, the confirm, Enter to merge. After the switch and the merge it checks the repo with `git` (branch, a merge commit, both files, a clean tree, nothing pushed). It also checks the workspace repo stayed on `sarban-setup`, and that stderr is empty. Prints `ALL PASS`, or `SKIP` without `ht`.
- Bug found by the run and fixed: the merge target picker showed `_fuzzy_pick`'s default footer `Enter=toggle link`. It now passes `footer=" Type to filter  ↑/↓=move  Enter=merge into this one  Esc=cancel"` (`dash_branch.py`). Unit test: `test_the_picker_footer_names_the_merge_keys_not_the_default_link_hint` in `test_dash_branch_modal.py`; the e2e run checks it too.
- Docs: three rows in the Dashboard section of `HELP_JOBS_SECTIONS` (`dash_help_prompts.py`, 914 lines): the label `click branch name` plus two label-less rows for the modal keys and the Tags tab; three rows in "Dashboard" of `docs/reference/sb-agents-guide.html`; `docs/reference/sb-agents-code-map.md`: a `scripts/sb-agents-branches.py` row, a "Branch name and branch modal" row, `dash_branch.py` in the parts table, and the part count (57 → 59: the old count was one short before this chain, 58 files plus `dash_branch.py`).
- `verify_tui.py` was already failing before this chain (checked on an archive of the commit before the chain: 33 of 33 frames changed). Causes, none of them this chain: the keep-awake mask no longer matched the `⚙` button that now follows Stay Awake (fixed in `tests/sb-agents/ht_frames.py`: `AWAKE_RE`); the title row now reads `─ 📂 <scope>` instead of `· <scope>` (earlier commits `16830a2b`, `de68d45f`, `a5ac9ab5`); the help overlay got `Hotkeys` / `Buttons` tabs and a `Tab=Buttons` footer hint (another job). My three help rows are in the same help frames, so I could not split them out. After the mask fix, every non-help frame differed only by that title row (17 cells). I read the diff, then ran `--update --force` and committed the 26 goldens in a commit of their own (`93932d21`). A run with no `--expect` now prints `PASS`, 33 of 33 frames match.

Checked (sandbox disabled for the PTY runs):

- `python3 tests/sb-agents/integration_branch_modal.py`: `ALL PASS (32 checks)`; `npx vitest run --project sb-agents tests/sb-agents/branch-modal.test.ts`: 1 passed.
- `test_dash_help_search.py` 83 OK; `test_dash_branch_modal.py` 81 OK; `test_branches.py` 89 OK; `test_stuck_answers.py` 101 OK; `test_dash_restart.py` 27 OK.
- `test_dash_parts.py`: only the known `dash_help_memory.py` (1138 lines) failure.
- `verify_tui.py`: PASS.
- No switch, merge or tag ran in this checkout.

Not fixed (not from this chain):

- `tests/sb-agents/test_dash_jira_frames.py` fails on the golden `board__80x24__cl2__07-help-p1.txt`: the Jira help frame has the same new `Hotkeys` / `Buttons` tabs and `Tab=Buttons` hint. It needs its own golden update by whoever owns that help change. Step 5's `npx vitest run --project sb-agents` will show it next to the known size failure.

For the next step:

- The help overlay's golden frames changed twice in this step (mine and the other job's), so a rerun of `verify_tui.py` should match exactly.
- The e2e script keeps its temp root on failure and prints the path; a pass removes it.

## Status — 2026-12-17 — step 5: Check the whole feature

Done:

- Ran every check (sandbox off for Vitest and PTY runs), read the chain's work against the plan, and drove the real dashboard under `ht` at 80x24 and 200x50.
- One small gap fixed: the modal footer ranked `m=merge into…` as the first hint to drop (rank 6), though the plan lists it second. Ranks now follow the plan (Enter, Esc, m, s, r, Tab, /, c); at 80 columns the footer keeps `m=merge into…` and drops `/=filter` and `c=copy`. Test added in `test_dash_branch_modal.py`. The auto-commit hook committed it as `0be4a4ec`.

Checked:

- `python3 -m py_compile` on every `.py` file the chain changed: OK.
- `python3 tests/sb-agents/integration_branch_modal.py`: ALL PASS (32 checks). `python3 tests/sb-agents/verify_tui.py`: PASS, 33 of 33 frames.
- `npx vitest run --project sbagents`: 48 passed.
- `test_branches.py` OK, `test_dash_branch_modal.py` 81 OK, `test_stuck_answers.py` OK.
- `npx vitest run --project sb-agents`: **14 failed, 258 passed. This is not the "only the known failure" the plan expected.** I ran the same project on a `git archive` of `42567e6a` (the commit before the chain): 17 failed. Every one of the 14 also fails there. They are: Jira frame goldens, panel host, setup-integration, setup-state, and unit.test.ts groups (actions menu, part layout = the known `dash_help_memory.py` 1138-line failure, Jira, Jira bridge, job mode, PR diff review, run-chain, Ctrl-V, new job, help overlay scroll). The chain fixed three that failed at the base (`anywhere`, restart notice, `verify-tui`). I did not investigate the 14; they are not from this chain, and the setup and panel ones may need a real `~` or tmux.
- Driven under `ht` in temp repos under `/tmp` (41 branches, a remote, a tag, a long commit subject with `✓` and `ü`): at 80x24 and 200x50 the branch name is drawn on the title line, → from the folder name then Enter opens the modal; the list scrolls to the last branch (`End` as `ESC O F`; 45 Down presses reach `feature/branch-39`); `s` and `r` change the title row and list (`origin/main` appears); Tab shows the Tags tab with `Latest tag in history: v1.0 (at HEAD)` and `◆`; Tab returns; Esc closes. No row overflows the box, no character is cut in half, stderr is empty. The footer drops hints to fit (80 columns: `Enter=switch  m=merge into…  s=sort  r=remotes  Tab=tags  Esc=close`).
- Plan items present in the code: focus stop, tooltip, help rows, guide page, code map rows, `_branches` loader and `dash_branch.py` in `PARTS`. No file under `scripts/sb-agents-dash/` is over 1000 lines except the known `dash_help_memory.py`.
- Workspace repo: on `sarban-setup`, no `MERGE_HEAD`, `git status --short` is empty. No switch, merge or tag was made in it.

Not checked, or not working:

- Focus on the branch name is drawn as colour and underline only, so the text view of `ht` cannot show it; I confirmed it by the Enter opening the Git modal, not by reading the colour.
- A 100-plus-branch repo was not driven under `ht` (41 branches were); `test_branches.py` covers the no-cap rule.
- The `<End>` key name of `ht` has no effect in the dashboard (`ht` sends a sequence curses does not map); `ESC O F` works. Not a dashboard bug.
- The 14 failing sb-agents tests above stay red.

Commits of the chain: 51 commits from `42567e6a` to `0be4a4ec` (data layer, focus stop, modal, merge and tags, tests, docs, golden update, this fix).
