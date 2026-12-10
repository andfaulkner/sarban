# Saved views in `./sb agents`

## Goal

Let the user save the Jobs tab's view settings under a name and load them again later. Two new buttons, Save and Load, sit in the view block (the row with the `sort:`, `group:` and `active` boxes). Save lists the saved views, and picking one overwrites it after a warning. Load applies a saved view.

## Scope

In:
- A curses-free data layer for saved views (a JSON file, load / save / delete, validation).
- `Dashboard` methods to snapshot the current view and apply a saved one.
- Save and Load buttons in the view block (mouse click and keyboard focus both work).
- The Save picker, the overwrite warning, the Load picker.
- Tests, Help text, `docs/reference/sb-agents-code-map.md`.

Out: saved views for the PRs, Jira or Docker tabs, hotkeys for save / load, deleting or renaming views from the UI, sharing views between machines.

## Assumptions

- The user wrote `./cb agents`; this means `./sb agents`.
- "All view settings" means the settings that shape the Jobs tab list. A view stores:
  - `hidden_columns`: the hidden-column ids (dash pref `hidden_columns`, Settings › Hide/show columns)
  - `sort_mode`: dash pref `sort_mode` (one of `SORT_MODES`)
  - `group_mode`: dash pref `group_mode` (one of `GROUP_MODES`)
  - `hide_done`: the "active" button (dash pref `hide_done`)
  - `flat_view` and `group_clustering`: they change how grouping is drawn, so a view that omitted them would not reproduce the list.
  Not stored: `job_scope`, `name_display`, `prioritize`, pinned modes, panel prefs. They are settings, not view modes.
- Views are stored in `~/.claude/aiw-agents-views.json` (override: `SB_AGENTS_VIEWS`), as `{"version": 1, "views": [{"name": ..., "saved_at": ISO, "settings": {...}}]}`, oldest first. Names are unique, compared case-insensitively, trimmed, 1 to 40 characters.
- The Save list shows a first row `＋ New view…` followed by the saved views (newest saved first). `＋ New view…` asks for a name with `_input_prompt`. Typing a name that already exists is treated like picking that view (same overwrite warning).
- The overwrite warning is `Dashboard._confirm`, titled `Overwrite view "<name>"?`, listing the saved time and what will be replaced. The default is No; Esc cancels and nothing is written.
- Load applies the view at once and flashes `Loaded view "<name>"`. Stale values in a saved view (a mode that no longer exists, an unknown column id) are dropped or replaced by the default; a `sort_mode` of `group` when no Group column would be drawn falls back to `SORT_MODES[0]`, the way `_load_view_mode` does.
- When no views are saved, Load flashes `No saved views yet (use Save)` and opens nothing.
- Button labels are `save` and `load` drawn like the other view-block boxes (`╭─╮` / `│ save │`), placed after `active`.

## Repos and branches

Only the Sarban workspace repo. Work in place on the current branch (`main`). No worktree. Do not push.

## Commit format

`type(scope): description`, lines under 100 characters, no trailers. Scope `agents`, e.g. `feat(agents): add saved views data layer`. Commit your own files by name (`git add -- <file>…`, `git commit -m "…" -- <file>…`); never `-A`, `.` or `-a`.

## Design

Existing code to reuse (`scripts/sb-agents-dash.py` unless noted; line numbers drift, grep for the names):
- Prefs: `_load_dash_prefs` / `_save_dash_prefs`, `_load_view_mode`, `_save_view_mode`, `_load_hide_done` / `_save_hide_done`, `_load_flat_view`, `_load_group_clustering`, `HIDEABLE_COLUMNS`, `SORT_MODES`, `GROUP_MODES`, `group_column_shown`.
- Live state on `Dashboard`: `sort_idx`, `group_idx`, `hidden_columns` (a set), `hide_done`, `flat_view`, `group_clustering`; `_persist_view_mode()`, `_rebuild_rows()`, `_show_group_column()`, `_set_group_mode`, `_toggle_flat_view`, `_action_toggle_hide_done`, `_settings_columns` (shows how hidden columns are written to prefs and how a hidden Group column resets a group sort).
- View block: `_draw_view_block` builds `self._view_items` as `(x0, x1, action)`; the mouse path (`for x0, x1, action in self._view_items`) and keyboard focus (`_view_focus`, ←/→/Enter) are generic over that tuple, so adding items there gives click and keyboard for free. The `active` box is drawn specially (lit while on); save / load are plain boxes. `rule` is limited to `min(w, 84)` columns, so check the row still fits at 80 columns and that a box that does not fit is skipped, not drawn half.
- Pickers and prompts: `_fuzzy_pick(title, items, label, haystack, ...)` returns the chosen entry or None; `_input_prompt(title, initial=...)` for the name; `_confirm(title, items)` for the warning.
- Loading a sibling data-layer module: see how `sb-agents-chains.py` is loaded as `_chains` and how `tests/sb-agents/test_chains.py` is registered in `tests/sb-agents/unit.test.ts`.

New file `scripts/sb-agents-views.py` (curses-free):
- `views_path()` (env override, default `~/.claude/aiw-agents-views.json`).
- `load_views(path=None)` returns the list of valid views; a missing, unreadable or malformed file gives `[]`, and a bad entry is skipped.
- `save_view(name, settings, path=None, now=None)` adds or replaces by name (case-insensitive; keeps the stored spelling of the new name), writes atomically (temp file in the same directory, then `os.replace`), returns the saved entry.
- `find_view(views, name)`, `clean_name(name)` (trim, collapse spaces, reject empty and over 40 characters), `delete_view(name, path=None)` (used by tests and future work).
- `snapshot_settings(prefs)` builds the `settings` dict from a prefs dict; `sanitize_settings(settings, hideable_ids, sort_modes, group_modes)` returns settings with every field valid and defaulted.
- A `python3 scripts/sb-agents-views.py` plain listing for debugging.

Dashboard side:
- `_current_view_settings()` reads the live attributes, not the prefs file.
- `_apply_view_settings(settings)` sets the attributes, writes the same prefs the existing setters write (`hidden_columns`, `sort_mode`, `group_mode`, `hide_done`, `flat_view`, `group_clustering`) in one `_save_dash_prefs` call, clears `self.selected`, rebuilds rows, and keeps the cursor on the same row if it can (`_cursor_row_id` / `_select_by_id`, as `_action_toggle_hide_done` does).
- `_action_save_view()` and `_action_load_view()` as described in Assumptions. Both are added to `_draw_view_block`'s item list after `active`.

## Steps

1. **Data layer.** Create `scripts/sb-agents-views.py` and load it in the dash as `_views` (the way `_chains` is loaded; do not call it yet). Add `tests/sb-agents/test_views.py`: empty / missing / corrupt file, save then load, overwrite keeps one entry, case-insensitive match, name rules, sanitize drops unknown columns and modes, atomic write leaves no temp file, and `SB_AGENTS_VIEWS` override. Register it in `tests/sb-agents/unit.test.ts` like its neighbours. Checks: `python3 tests/sb-agents/test_views.py`, `npx vitest run --project sb-agents`. Leave committed: the module, the test, the dash loader line, the vitest registration.
2. **Dashboard buttons and pickers.** Add `_current_view_settings`, `_apply_view_settings`, `_action_save_view`, `_action_load_view` and the two view-block boxes to `scripts/sb-agents-dash.py`. Add `tests/sb-agents/test_dash_saved_views.py` (follow `test_dash_hide_done.py` and `test_dash_chain_launcher.py` for the fake screen and prefs patching): the snapshot reads live state; applying a view sets sort, group, columns, active, flat and clustering and writes prefs; a stale view is repaired; Save with `＋ New view…` writes a view; Save on an existing view asks for confirmation, and No leaves the file unchanged while Yes replaces it; typing an existing name takes the same path; Load with no views flashes the hint; Load applies the chosen view; `_draw_view_block` lists the two new items, a click inside each box calls its action, and ←/→ focus reaches them. Include a 80-column draw. Checks: both new test files, the neighbouring `test_dash_hide_done.py`, `test_dash_group_picker.py`, `test_dash_settings.py`, `python3 -m py_compile scripts/sb-agents-dash.py`. Leave committed: dash changes and tests.
3. **Docs and final check.** Add a Help text row if the Help screen lists the view-block boxes. Update `docs/reference/sb-agents-code-map.md` (new file row, runtime-state entry for `aiw-agents-views.json` and `SB_AGENTS_VIEWS`, the buttons). Run the whole `sb-agents` project (`npx vitest run --project sb-agents`), then `./sb agents --render --tab jobs` to confirm nothing crashes, and drive the dash once with `tests/sb-agents/ht_frames.py` if that is practical (save a view, change sort, load it back). Compare with this plan and append a final status saying what works and what does not. Leave committed: docs and any fixes.

## Risks

- `sb-agents-dash.py` is 27k lines and other jobs may edit it at the same time. Re-read a region right before editing it and commit only your own files. If the dash file holds another job's uncommitted changes when you want to commit, leave it uncommitted and say so.
- The view block is narrow. With five boxes the row may not fit a small terminal; skip boxes that do not fit and never draw outside the rule.
- Applying a view can leave an invalid combination (sort by `group` with no Group column, a hidden column that auto-hide also drops). Reuse the repair rules in `_load_view_mode` and `_settings_columns`; do not invent new ones.
- Prefs writes race with other dashes. Write all fields in one `_save_dash_prefs` call, and write the views file atomically.

## Status

(Steps append here as they finish.)

## Status — 2026-11-29 — step 1: Data layer

Done. Added `scripts/sb-agents-views.py` (path / load / save / delete / find, `clean_name`,
`snapshot_settings`, `sanitize_settings`, plain listing), loaded in the dash as `_views` (unused),
`tests/sb-agents/test_views.py` (21 tests) and its registration in `unit.test.ts`.

- `python3 tests/sb-agents/test_views.py`: OK. `py_compile` of the dash: OK.
- `npx vitest run --project sb-agents` outside the sandbox: the new test passes. 8 failures remain
  and are not from this step: 4 Jira tab tests, cursor navigation, and three `dash mouse and new
  actions` tests. One cause seen: `test_dash_jira.py` expects 2 view-block items but the block now
  has 3 (`active`), so the test is stale. Step 2 adds two more items; update that assertion there.
- Assumption: `sanitize_settings` takes an extra optional `group_column_modes` (default `("state",)`)
  so it can apply the `_load_view_mode` repair for sort `group` without importing the dash. It also
  treats a hidden `group` column as "no Group column". Step 2 should pass `GROUP_COLUMN_MODES`.
- `save_view` keeps a replaced view's place in the file (oldest first) and takes the new spelling
  of the name; the Save picker sorts newest-saved first itself.

## Status — 2026-11-29 — step 2: Dashboard buttons and pickers

Done. `scripts/sb-agents-dash.py` has `_current_view_settings`, `_apply_view_settings`,
`_action_save_view`, `_action_load_view` (plus `_pick_saved_view`, module helpers
`VIEW_NEW_ENTRY`, `view_saved_when`, `view_settings_summary`) and `save` / `load` boxes after
`active` in `_draw_view_block`. New `tests/sb-agents/test_dash_saved_views.py` (24 tests),
registered in `unit.test.ts`.

- Checks: `test_dash_saved_views.py`, `test_views.py`, `test_dash_hide_done.py`,
  `test_dash_group_picker.py`, `test_dash_settings.py`, `test_dash_view_focus.py`: OK.
  `py_compile` of the dash: OK.
- `npx vitest run --project sb-agents` (outside the sandbox; inside it the PTY tests fail with
  `out of pty devices`): 224 passed, 8 failed, the same 8 as step 1. The Jira ones are Settings
  menu tests (`test_settings_menu_lists_jira_columns`, `..._reaches_rich_warning_item`,
  `..._reaches_both_items`, `..._reaches_new_items`), which fail at HEAD before this step too.
- Fixed the stale `test_dash_jira.py` view-block assertion (now lists all five actions).
- `_draw_view_block` now skips a box that does not fit inside the rule (`min(w, 84)`) instead of
  drawing it past the edge, and moves `_view_focus` back onto the last drawn box. At 80 columns
  all five boxes fit even with the widest names (`category` / `category`: ends at column 72).
- `_apply_view_settings` runs `sanitize_settings` with `GROUP_COLUMN_MODES`, then the dash's own
  rule (`_show_group_column()`, so zombie mode and the panel's auto-hidden columns count) for a
  group sort, writes all six prefs in one `_save_dash_prefs`, clears the selection, rebuilds rows
  and keeps the cursor on its row.
- Save: picker title `Save view`, `＋ New view…` first, then views newest saved first, each with
  its saved time and a summary. Overwrite warning lists saved time, the old settings and the new
  ones; No / Esc writes nothing and flashes `View "<name>" left as it was`. A typed name that
  exists takes the same warning and, on Yes, keeps one entry with the typed spelling.
- For step 3: the Help screen and the code map are not updated yet. Not driven in a real
  terminal yet.

## Status — 2026-11-29 — step 3: Docs and final check

Done. Help (Jobs tab, "Find a job") has a `click save / load` row. The code map has a row for
`scripts/sb-agents-views.py` and a runtime-state entry for `aiw-agents-views.json` / `SB_AGENTS_VIEWS`.

- `npx vitest run --project sb-agents` (outside the sandbox): 224 passed, 8 failed. They are the same
  8 as steps 1 and 2 (4 Jira Settings-menu tests, cursor navigation, three `dash mouse and new
  actions` tests, and one more from the same group); none touch saved views.
- `./sb agents --render --tab jobs`: runs, no crash (the render has no view block, so no boxes show).
- Drove the dash in an isolated `ht` session (100x30, temp HOME, `SB_AGENTS_VIEWS`): the view row
  draws `sort`, `group`, `active`, `save`, `load`, and Tab on the sort box opens the picker. I did not
  drive a full save-then-load in the terminal; that path is covered by `test_dash_saved_views.py`
  (24 tests).
- Works: data layer, buttons, Save picker with overwrite warning, Load picker, repair of stale views,
  80-column fit. Not done (out of scope): delete / rename from the UI, hotkeys, other tabs.
- Does not work / open: the 8 pre-existing failing tests above.

## Status — 2026-12-01 — a typed name now saves a new view

Report: only one view shows in the Save menu after more were created. The views file held one
view, so the others were never written. `＋ New view…` saved every time under `ht` (keyboard and
mouse). The one path that lost a view: typing the new name into the picker's filter line and
pressing Enter. Nothing matched, so the box closed with no message and nothing was saved.

- The Save picker now adds a `＋ Save as new view "<name>"` row for the typed text, after the
  matching views (`view_typed_entry`; `_fuzzy_pick` gained `synthetic_last`). A matching view stays
  first, so Enter on a filter still overwrites after the warning. A name over 40 characters shows
  a `Name too long` row and Enter flashes the usual message. The Load picker is unchanged.
- Tests: `TypedNameTests` in `test_dash_saved_views.py` drive the real picker with keys. Checked in
  `ht` too: one view, type `By state`, Enter, and the file and both pickers list two.

## Status — 2026-12-01 — second report: the typed name is now the first row

Report, about 11 hours after the fix above: Save still shows one view after several saves, and
Load lists one. The views file still held one view, last written at 00:03, before that fix.

- Cause: all four open dashboards were started before the fix was committed (03:16; the newest
  at 03:04), and a running dashboard keeps the code it started with. The code from before the
  fix, run under `ht`, saves nothing for a typed name; the current code saves each one. So the
  fix works but had not reached any open dashboard. Quit and reopen `./sb agents` to get it.
- One gap was left in the fix and is now closed: the typed name's row came after the matching
  views, so a new name whose letters also matched a view (`open` against `Last opened`, or
  `view` against `＋ New view…`) put Enter on the old view. The typed name is now the first row.
  A name that is exactly a saved view's name puts that view first (`_fuzzy_pick` moves a
  synthetic entry that is one of the items to the top instead of listing it twice), so Enter
  never lands on a newer view that only contains the name. `synthetic_last` is gone.
- Tests: four more in `TypedNameTests`. Checked in `ht`: with `Last opened` saved, typing `open`
  and Enter saves a second view, and both pickers list every view.
- Not done: nothing tells an open dashboard that its code is out of date.

## Status — 2026-12-02 — fourth report: the boxes disagreed about the count

Report: Save shows 1 view when 2 are saved, and Load says there is only 1. Three earlier fixes had
not changed what the user saw.

What was checked this time, and what it showed:

- The views file still held one view, last written 2026-12-01 00:03. Nothing had saved since.
- Not stale code this time: `tmux list-clients` showed the three pre-fix dashboards untouched
  since early on the 1st; the ones in use were started after both fixes.
- Not the environment: the live dashboards run with the real `HOME` and no `SB_AGENTS_VIEWS`.
- Saving works in the fixed code, in the side panel host (real tmux, which no earlier run had
  used: they all ran `ht` with `SB_AGENTS_PANEL=0`): `＋ New view…`, a typed name, mouse, fast
  clicks, a double click, keys encoded the iTerm2 way. It also works in a live dashboard: a probe
  view typed into an idle one with `tmux send-keys` landed in the file and both boxes listed two
  (the probe was deleted again).
- What was wrong is what the boxes said. With one view saved, Save read `2 match(es)` (it counted
  the `＋ New view…` row) and listed one view, and Load read `1 match(es)`. That is the report,
  word for word, and nothing on disk was ever wrong.
- One real silent loss was still there: Ctrl-S in the `New view name` prompt stashed the name
  (emptied the box), and the blank Enter after it closed the prompt with no message.

Changes:

- Both boxes count saved views beside the filter line (`1 saved view`, `2 saved views`,
  `1 of 2 saved views match`, `no saved views yet`). Other pickers keep `N match(es)`.
- A save reads the file back and says `Saved view "<name>" (N views saved)`, or `Updated view …`
  for an overwrite. A view that is not in the file after the write is reported as not saved.
- Every way out of Save that writes nothing says so: `Save cancelled: no view saved`,
  `No name given: view not saved`.
- Ctrl-S in the name prompt saves.
- A dashboard older than its code on disk shows `⟳ new code: restart` on the tabs row; a click
  (or the ≡ menu) restarts it in place. This closes the "nothing tells an open dashboard that its
  code is out of date" gap from the second report.
- Tests: `test_dash_saved_views.py` (52), `test_dash_restart.py` (19), and
  `integration_saved_views.py`, 82 checks on the real dashboard in the panel host. Run against the
  commit before this one, the end-to-end test fails on the counts (`2 match(es)` in Save,
  `1 match(es)` in Load, one view saved) and on the Ctrl-S loss.
- Not recoverable: a second view lost to the original typed-name bug on 2026-12-01 was never
  written, so it has to be saved again.

## Status — 2026-12-02 — pinned favourites in the load box

In the load box, Ctrl-P or a right click pins or unpins the highlighted view. Pinned views show ★
and are listed first, in pin order. Plain `p` still types into the filter. Pins are the dash pref
`pinned_views` (view names, matched case-insensitively), so they survive overwriting a view.
The save box is unchanged.

## Status — 2026-12-10 — default views

Six views are now built in: `Last opened`, `Last opened - prioritized`, `Job state`, `Memory`,
`Chains only` and `Queues only`. They are the six views that were saved on 2026-12-10, copied as
they were (all hide the age, category, id, prs and run columns and use the flat view).

- They are written in the code (`DEFAULT_VIEWS` in `scripts/sb-agents-views.py`), not in the views
  file, so they are there on a first run with no file.
- The Load box lists them first, in the order above, then the saved views, newest first. Pinned
  views still come ahead of both. A default says `default` where a saved view shows its date.
- They cannot be saved over. The Save box does not list them. A default's name typed there shows
  `"<name>" is a default view: save under another name`, and Enter writes nothing. The name
  prompt refuses the name too, and `save_view` raises as the last guard.
- A view in the file with a default's name (the six in the file these were copied from) is no
  longer shown. It stays on disk: saves and deletes rewrite the whole file and keep it.
- Counts: the Save box still counts saved views only. The Load box reads
  `6 default, 2 saved views`, or `6 default views, none saved yet`.
- `Load` no longer says `No saved views yet (use Save)`: there is always something to load.
- To change a default, load it, change the view, and save it under a new name.
