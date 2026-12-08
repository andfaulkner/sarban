# sb agents: open jobs in a side panel

Opening a job in `./sb agents` shows it in a panel on the right, next to the dashboard, instead of taking over the whole screen. The panel can be resized, made full screen, and switched to and from with the keyboard or a click.

Chain: `docs/prompts/agents-job-panel-2026-11-27-prompt.md` (5 steps: panel host and backend, dashboard behaviour, visual design, design review and docs, verify).

## Goal

A job opened from the dashboard (Enter, →, a click, a new job with "open new jobs" on, a notification click) appears in a right-hand panel while the job list stays live on the left. The user can hop between the two, drag the divider, go full screen and back, and close the panel with ← to land on the job they just left. The panel width is remembered between runs.

## Scope

In:

- Side panel as the default way to open a Claude job or a Devin session.
- Full screen as a hotkey, a menu entry and a setting.
- Resize by dragging the divider or from the keyboard; the width is saved.
- ← in the job closes the panel and returns to the dashboard with that job selected.
- Shift-Tab, Ctrl-Shift-← and Ctrl-Shift-→ switch the active panel; a click activates a panel.
- A clear "which panel is active" cue, and a marker on the open job's row that cannot be lost by scrolling.
- The extras listed under "Extras" below.
- Tests, help text, docs.

Out:

- More than one job panel, or a top / bottom split.
- Showing PR diffs, Jira tickets or Docker logs in the panel.
- Remembering which job was open across a restart of `./sb agents`.
- A terminal emulator inside curses (see "Why tmux").
- Any change to how jobs run, or to `claude attach` / Devin themselves.

## Existing tooling checked

- `scripts/sb-agents-attach.py` already runs a job's view (`claude attach <id>`, or Devin in tmux) and exits when the user presses ← at an empty prompt. The panel runs this same supervisor in a pane, so "← closes the panel" needs no new detection code.
- tmux is already used to host Devin sessions (socket `sb-agents`, `scripts/sb-agents-tmux.conf`). tmux does the hard parts of this feature by itself: real terminal emulation for the job, a mouse-draggable divider, click-to-focus, per-pane focus events, pane zoom (full screen) and border styling.
- The dashboard already has prefs (`_load_dash_prefs` / `_save_dash_prefs`, `~/.claude/aiw-dash-prefs.json`), modal menus, Settings rows, help sections and `_select_by_id`. The feature reuses them.
- No `./sb` command, script or skill gives a split view today. Nothing to extend besides the above.
- All of it is deterministic code (tmux commands, curses drawing). No AI step at run time.

## Why tmux

A job's view is a full terminal program (`claude attach`). The only ways to confine it to part of the screen are a terminal emulator inside the curses app, or a multiplexer. Writing an emulator good enough for Claude Code's renderer is a large, fragile job; polling `tmux capture-pane` into curses would make typing lag. So tmux hosts both: the dashboard runs in the left pane and the job in the right pane of one tmux window. Without tmux the dashboard behaves exactly as it does today.

These tmux behaviours were checked on tmux 3.8 with a real attached client before writing this plan:

- `split-window -h -l N` gives the right pane N columns; the dashboard pane gets `SIGWINCH` (curses `KEY_RESIZE`) when the panel opens, closes or is resized.
- With `focus-events on` and the app asking for focus reports (`ESC[?1004h`), the dashboard pane receives `ESC[O` when the other pane becomes active and `ESC[I` when it becomes active again. It also receives `ESC[O` when the whole terminal window loses focus, so the dashboard must ask tmux (`#{pane_active}`) rather than trust the event alone.
- Root-table bindings guarded by `if -F '#{!=:#{window_panes},1}'` switch panes only while a panel is open and pass the key through to the dashboard otherwise.
- `resize-pane -Z` zooms the job pane to the full window and back; `select-pane` to the other pane leaves zoom.
- `bind -n MouseDown1Pane if -F -t = '#{pane_active}' { send-keys -M -t = } { select-pane -t = }` makes a click on the inactive pane activate it without passing the press to the app. The app still receives the button release, which it must ignore.
- `tmux send-keys` does not go through key bindings. Tests of the bindings must type into a real client on a PTY (see `PtyClient` in `tests/sb-agents/integration_attach.py`).

## Assumptions

Choices made without asking. A step that finds one of them wrong records what it did instead.

1. "Full screen" inside the host means the job pane zoomed to the whole window. The old exit-and-relaunch path stays as the fallback when tmux is missing or the panel is switched off.
2. ← closes the panel only where it leaves a job today: at an empty prompt. With text in the prompt it moves the cursor, as now.
3. Shift-Tab is taken by the panel switch while a panel is open, so it no longer reaches Claude Code in the panel (where it cycles the permission mode) or the Jira tab (previous group). The user first asked for Shift-Tab, then (2026-12-08) reversed it: it now passes through by default, and the Settings toggle (`panel_shift_tab`) turns the switch on. The Ctrl-Shift-arrow keys always switch.
4. A click that activates the dashboard panel only activates it. It does not also open the row under the pointer; the next click does.
5. Opening a second job while one is open replaces the panel's job in place. For a Devin session this detaches the tmux client; the session keeps running, as a mid-turn ← does today.
6. The saved width is the panel's width in columns plus the window width it was measured at. In a window of a different width the panel is scaled by the same ratio, then clamped.
7. Below 121 columns the window is too narrow for two useful panels, so a job opens full screen.
8. The feature ships switched off until the last chain step has checked it, then that step turns it on (see "Rollout").

## Repos and branches

Workspace repo only (`/Users/andfaulkner/projects/ai-tools/sarban`), on the current branch (`main`). No child repo changes. No worktree. No push, no PR.

## Design

### Layout

Product shape: full-screen session, persistent two-panel layout with a single-pane fallback.

```
Wide (>= 121 cols), panel open, job active:

 ○ Dashboard ──────────────────────┬ ● fix login race · working ── ← close · ⇧Tab switch · ^⇧↑ full ─
 Jobs  PRs  Jira  Docker           │
 sort: date   group: chain         │   (claude attach thread view)
 ✅    state    age  name          │
       working   2m  fix login r… ▶│
       done      1h  add export    │
 ▏     idle      3h  jira sync     │
 ⇧Tab=panel  O=full  o=open job …  │ > _

Full screen (zoomed), or any window narrower than 121 cols:

 ● fix login race · working ── ← close · ^⇧↓ back to panel ───────────────────────────────────────
   (claude attach thread view, whole window)

No panel open: the dashboard exactly as today. No title row, no divider.
```

Floor: at 80×24 and in a 60-column split there is one pane at a time. Enter opens the job full screen and flashes why. If the window shrinks below 121 columns while split, the job pane is zoomed. The dashboard's own "terminal too small" line (below 40 columns) is unchanged.

### Files

| Path | Change |
|------|--------|
| `scripts/sb-agents-panel.py` | New. Curses-free backend and CLI for the tmux host and the panel. |
| `scripts/sb-agents-panel.conf` | New. tmux config for the host server. |
| `scripts/sb-agents` | `dash` branch: start the dashboard inside the host when the backend says so. |
| `scripts/sb-agents-dash.py` | Open / close / switch / resize logic, key handling, drawing, menus, Settings, help. |
| `scripts/sb-agents-attach.py` | Only if needed (for example wheel scrolling in the panel). |
| `tests/sb-agents/test_panel.py` | New. Backend unit tests with a fake tmux runner. |
| `tests/sb-agents/integration_panel.py` | New. Real tmux on a private socket with a PTY client; skipped without tmux. |
| `tests/sb-agents/test_dash_panel.py` | New. `Dashboard.__new__` tests. |
| `tests/sb-agents/unit.test.ts` (or a new `panel.test.ts`) | Register the Python suites, following the existing pattern. |
| `docs/reference/sb-agents-code-map.md`, `README.md`, `CHANGELOG.md`, `docs/todos/todo-agents-dashboard.md` | Docs. |

### The host — `scripts/sb-agents-panel.py` and `scripts/sb-agents-panel.conf`

The host is a tmux server on its own socket, `sb-agents-ui` (`SB_AGENTS_PANEL_SOCKET` overrides it; tests always set a private one). It must differ from the Devin socket `sb-agents`, because a Devin job in the panel is a tmux client of that server nested in a pane of this one. Each `./sb agents` run gets its own session, `dash-<pid>`, so several terminal tabs can each run a dashboard.

`scripts/sb-agents dash` asks the backend whether to host. It hosts when all of these hold: stdin and stdout are terminals; the arguments are not a plain mode (`--render`, `--render-json`); `tmux` is on `PATH` and is version 3.2 or newer; `SB_AGENTS_PANEL_HOST` is not already set (no nesting); and the feature is on (`SB_AGENTS_PANEL=1`, or unset with `PANEL_DEFAULT_ON` true; `SB_AGENTS_PANEL=0` always wins). When it hosts, it `exec`s tmux with the same `sb-agents dash …` command as the pane's program and these variables set in the pane: `SB_AGENTS_PANEL_HOST=1`, `SB_AGENTS_PANEL_SOCKET=<socket>`. tmux sets `TMUX_PANE`, which is the dashboard's pane id. The inner run keeps the existing wrapper loop, so a legacy hand-off (exit code 42) still works inside the pane. On exit the inner wrapper kills its own session, so a panel left open does not keep the window alive. At most one extra process start is added to launch.

Conf (`sb-agents-panel.conf`), sourced on every start because a running server does not re-read it:

- `prefix None`, `status off`, `escape-time 0`, `mouse on`, `focus-events on`, `set-clipboard on`, `allow-passthrough on`, `history-limit 50000`, `exit-empty on`, `destroy-unattached on`, `default-terminal tmux-256color` (fall back to `screen-256color` when `infocmp tmux-256color` fails), RGB override, and the same `extended-keys always` / `extended-keys-format csi-u` pair the Devin conf uses so Shift-Enter still reaches the prompt editor and Claude.
- Panel keys, each guarded so it passes through when there is one pane:
  - `BTab`, `C-S-Left`, `C-S-Right`: `select-pane -t :.+` (two panes, so every one of them just switches sides).
  - `C-S-Up`: zoom the job pane (full screen). `C-S-Down`: leave zoom.
  - `M-S-Left` / `M-S-Right`: move the divider 4 columns.
- Mouse: the focus-only click binding above; `MouseDrag1Border` stays tmux's default (`resize-pane -M`); `DoubleClick1Border` resets the panel to the default width; in copy-mode a finished drag pipes the selection to the system clipboard (`pbcopy`, `wl-copy` or `xclip`, picked at start) because tmux now owns the mouse where the terminal used to.
- Look: `pane-border-style` dim, `pane-active-border-style` accent and bold, `window-style fg=colour245`, `window-active-style fg=default`, and a `pane-border-format` that draws the title chips described under "Which panel is active". `pane-border-status` is `off` by default; the dashboard turns it to `top` while a panel is open.

Backend API (module-level functions; every function that calls tmux takes a `runner=subprocess.run` argument so tests can pass a fake; every tmux call has a short timeout and returns a neutral value on failure, never raises into the dashboard):

- `should_host(argv, env) -> bool`, `in_host(env) -> bool`, `host_argv(dash_cmd, env) -> list`.
- Width maths, pure: `MIN_DASH_COLS = 60`, `MIN_PANEL_COLS = 60`, `DEFAULT_PANEL_FRACTION = 0.6`; `can_split(window_cols)`; `default_width(window_cols)`; `clamp_width(cols, window_cols)`; `restore_width(pref, window_cols)` where `pref` is `{"cols": N, "of": W}` or missing; `width_pref(panel_cols, window_cols)`.
- `state() -> PanelState` from one `list-panes` call: window width, dashboard pane width, whether the dashboard pane is active, the panel pane id (found by the pane option `@sb_panel_job`), its job id and width, and the zoom flag. `None` when not in the host.
- `open_panel(cmd, cwd, job_id, title, width, full=False) -> pane_id`: `split-window -h -l <width>` beside the dashboard pane, or `respawn-pane -k` on the existing panel pane so a second open swaps the job in place and keeps the width. Sets `@sb_panel_job` and `@sb_panel_title` on the pane, turns `pane-border-status` on, focuses the panel, and zooms it when `full`.
- `close_panel()`, `focus(which)` (`"dash"` / `"panel"` / `"other"`), `zoom(mode)` (`"on"` / `"off"` / `"toggle"`), `resize(delta_cols)`, `reset_width()`, `set_title(text)`, `set_shift_tab(enabled)`.
- CLI for the wrapper and for tests: `sb-agents-panel.py host -- <cmd…>`, `state --json`, and thin wrappers over the functions above.

Titles use the pane option `@sb_panel_title`, not `#{pane_title}`: Claude Code sets the terminal title, which would overwrite it.

### Dashboard — `scripts/sb-agents-dash.py`

Load the backend with `importlib`, as the other `sb-agents-*.py` modules are loaded. All panel code paths are skipped when `in_host()` is false, so the legacy behaviour and every existing test stay as they are.

State on `Dashboard`: `panel_hosted`, `panel_job` (id or the `devin:latest…` token), `panel_pane`, `panel_active` (the job pane is the active one), `panel_zoomed`, `_panel_dirty` (re-query needed) and `_panel_width_due` (debounce time for saving the width).

Opening:

- Every way of opening a job already goes through `_open_in_claude` (Claude and existing Devin sessions) or `_handoff_or_run` (a new Devin session with "open new jobs" on), plus the `--open <id>` early exit in `main`. In the host these call `_open_in_panel(cmd, job_id, title, full)` instead of writing the resume file. `--open` starts the dashboard normally and opens the job in the panel after the first draw.
- Mode: `open_mode` pref (`"panel"` default, or `"full"`). Enter / → / click use it. `O` always opens full screen. If the window cannot split (`can_split` false), open full screen and flash `Window too narrow for the side panel (needs 121 columns) — opened full screen`.
- Width: `restore_width(prefs.get("panel_width"), window_cols)`.
- Enter / → on the row of the job that is already open only moves focus to the panel. On another job it swaps the panel to that job.
- A paused job is resumed first, as today.

Knowing what happened, without polling tmux every tick:

- Ask the terminal for focus reports on start (`ESC[?1004h`), turn them off in the run loop's `finally` and around `_terminal_released`, like bracketed paste. Decode `ESC[I` / `ESC[O` in the escape reader (`_read_escape_seq` and the key path in `_handle_key`, the search handler, menus and editors: a focus report must never be treated as a lone Esc or typed into a field).
- On a focus report or `KEY_RESIZE`, set `_panel_dirty`. On the next idle tick (`_getch() == -1`) call `state()` once and apply it. Also re-check every 2 seconds while a panel is open, as a safety net. No tmux call on ticks where nothing happened.
- Applying a state:
  - Panel pane gone and `panel_job` set: the job was closed. `reload(force_devin=True)`, `_select_by_id(panel_job)` (this already resolves the `devin:latest` token), clear the panel fields, turn `pane-border-status` off.
  - Width changed, not zoomed: set `_panel_width_due = now + 0.4`. When it passes, save `panel_width = width_pref(panel_cols, window_cols)` to the prefs if it differs. Never save while zoomed or when the panel is gone.
  - Window now too narrow to split: zoom the job pane.
  - `panel_active` and `panel_zoomed` follow the state. Redraw when either changes.
- Keep the panel title current: when the open job's name or state changes after a reload, call `set_title`.

Keys in the dashboard (Jobs tab unless noted; all of them also appear in the `.` menu or the ☰ / right-click menu):

| Key | Does |
|-----|------|
| Enter / → / click | Open in the default mode; on the open job's row, focus the panel |
| `O` | Open the job under the cursor full screen; on the open job's row, toggle full screen |
| `o` | Move the cursor to the open job's row, expanding a collapsed chain / group / section that hides it; flash a message when a filter hides it |
| ← on the open job's row | Close the panel (a second ← does what ← did before) |
| Shift-Tab, Ctrl-Shift-←, Ctrl-Shift-→ | Switch the active panel (tmux; any tab) |
| Ctrl-Alt-← / Ctrl-Alt-→ | Move to the pane on the left / right, wrapping at the window edge (tmux `select-pane -L` / `-R`; any tab; added 2026-12-08) |
| Ctrl-Shift-↑ / Ctrl-Shift-↓ | Full screen / back to the side panel (tmux; any tab) |
| Alt-Shift-← / Alt-Shift-→ | Move the divider (tmux; any tab) |

`o` and `O` are free on the Jobs tab today (they are used on the PRs tab only). Ctrl-Shift-↑/↓ are an alias of the Shift-↑/↓ jump in the dashboard; while a panel is open the alias is taken by the panel keys and Shift-↑/↓ still jump.

Menus: the job Actions menu (`.`) gains "Open in side panel" and "Open full screen" (`O`). The global menu (`global_action_entries`) gains, while a panel is open: "Switch panel", "Full screen / back to side panel", "Find the open job" (`o`), "Close panel", "Panel wider", "Panel narrower", "Reset panel width".

Settings › General: "Open jobs in" (side panel / full screen, pref `open_mode`) and "Shift-Tab switches panels" (pref `panel_shift_tab`, default off since 2026-12-08; applied with `set_shift_tab` at start and on change). Both rows are hidden when not hosted.

Quit: the confirm prompt says the open panel closes too; on yes, `close_panel()` first.

Mouse: ignore a button release that has no matching press (the release that follows a focus-only click).

### Which panel is active

Three cues, one per channel, so it reads in monochrome and is not repeated five ways:

1. Shape and weight — a title chip per pane on the tmux border row, shown only while a panel is open. Active: `● <title>` in reverse bold, followed by dim key hints. Inactive: `○ <title>` dim, no hints. The dashboard's title is `Dashboard`; the panel's is `<job name> · <state>`.
2. Colour — the active pane's border takes the accent colour; the inactive pane's default-colour text fades (`window-style`).
3. Position — the selector. The dashboard draws its cursor row in reverse video only while it is the active pane. While the job pane is active, the cursor row is a hollow marker (a `▏` in the left margin, no reverse). tmux shows the terminal cursor only in the active pane.

Clutter audit: no border is added around either pane (one divider, one title row, zero nesting); border arrows (`pane-border-indicators arrows`) are left out because the chip and colour already say it; the title row disappears when no panel is open.

### The open job's row

- Marker: the row of the open job is underlined and ends in an accent `▶` at the right edge, next to the divider, so the row visibly points at the panel. One attribute plus one glyph; it combines with the cursor's reverse video and with the Space selection mark. Chain steps, group members and Devin rows get it the same way.
- Pinned: when the open job's row is not on screen on the Jobs tab (scrolled away, inside a collapsed chain / group / section, or hidden by a filter), the last table row above the footer becomes a sticky line: `▶ open: <state> <name>   o = go to it`, styled like the marker. A click on it does what `o` does. It is not drawn when the row is visible, so the fact is never shown twice.
- On the other tabs there is no sticky line; the panel's title chip already names the job.
- A brand-new Devin session opened in the panel has no row id until it appears in the list; it gets the marker once the dashboard can resolve it. Until then only the title chip names it.

### Narrow dashboard

With a panel open the dashboard pane is often 60–100 columns. Add a pure `auto_hidden_columns(width, hidden, show_group)` that drops columns in this order until the name has at least 24 cells: id, mem, datetime, run, group, category, prs, pin, age. The done cell, icon, state and name always stay. Use one helper for the effective hidden set everywhere the set is read for drawing or for mapping a click to a column (`job_row_parts`, `visible_segments`, `_x_in_prs_cell`, header clicks). The user's own `hidden_columns` pref is not changed. Hidden fields stay reachable through `i`, `w` and the panel itself.

The footer leads with the panel hints while a panel is open, since the right end is clipped first.

### Extras

Found with `/tui-design:tui-design` (floor test, keyboard reachability, discoverability, focus rules). All are in scope:

1. Narrow-window fallback to full screen, and auto-zoom when a split window shrinks.
2. Full screen ↔ side panel toggle for a job that is already open.
3. Keyboard resize, and double-click on the divider to reset the width, so the mouse is never the only way.
4. Opening another job swaps the panel in place; Enter on the open job focuses the panel.
5. `o` and the sticky line to find the open job.
6. ← on the open job's row closes the panel from the dashboard side.
7. Live job name and state in the panel's title.
8. Settings for the default open mode and for Shift-Tab.
9. Notification clicks (`--open`) and "open new jobs" use the panel.
10. Drag-select copies to the system clipboard inside the host.
11. Panel-aware footer hints and a "Side panel" help section; the quit prompt mentions the open panel.
12. Automatic column hiding in a narrow dashboard.

### Rollout

`PANEL_DEFAULT_ON = False` in `scripts/sb-agents-panel.py` through steps 1–4. The user's own `./sb agents` keeps working as today while the chain edits the code; steps test with `SB_AGENTS_PANEL=1`. Step 5 sets it to `True` only if its checks pass. `SB_AGENTS_PANEL=0` stays as the permanent off switch.

## Steps

Every step: read this doc first; invoke the `curses-tui` skill before touching `sb-agents-dash.py`; keep `scripts/sb-agents-dash.py` importable at every commit; append a `## Status — <date> — step N: <title>` section to this doc; commit its own files by name.

Tests and manual runs must not touch the user's live state:

- tmux: always a private socket (`SB_AGENTS_PANEL_SOCKET=sb-panel-test-<pid>`, and `SB_AGENTS_TMUX_SOCKET` likewise for Devin). Never the live `sb-agents` or `sb-agents-ui` sockets. Kill only servers the step started.
- Jobs and prefs: point `SB_AGENTS_JOBS_DIR`, `SB_AGENTS_SIDECAR`, `SB_AGENTS_ARCHIVE_DIR` at temp dirs or fixtures. The dash prefs path (`DASH_PREFS_FILE`) has no env override today; step 1 adds `SB_AGENTS_DASH_PREFS` and every test sets it.
- Claude: use `tests/sb-agents/fake-claude.py` (see `tests/sb-agents/shims/`) as the `claude` binary in automated tests. Never stop, delete, archive, rename or type into a real job.

### Step 1 — Panel host and backend

Delivers: `scripts/sb-agents-panel.py`, `scripts/sb-agents-panel.conf`, the `scripts/sb-agents` change, `tests/sb-agents/test_panel.py`, `tests/sb-agents/integration_panel.py`, both registered in Vitest. With `SB_AGENTS_PANEL=1` the dashboard runs inside the host and behaves as before (jobs still open the old way, inside the pane). With it unset nothing changes.

Also: drive the hosted dashboard on a private socket against a fixture jobs dir and check the things tmux can change — arrow, Shift-arrow, Alt-arrow and Ctrl-Alt keys, Shift-Enter in the prompt editor, bracketed paste, mouse click and wheel, drag-select copy in the editor, and a clean terminal after quit. Fix what breaks, in the conf where possible.

Checks:

```bash
python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py
bash -n scripts/sb-agents
python3 tests/sb-agents/test_panel.py
python3 tests/sb-agents/integration_panel.py
npx vitest run --project sb-agents
```

Commits: the new files, `scripts/sb-agents`, the test registration, this doc.

### Step 2 — Dashboard behaviour

Delivers: opening in the panel (all entry points), swap in place, focus-only click, close detection and reselect, `O`, `o`, ← on the open row, full screen and the narrow fallback, width restore and debounced save, focus-report decoding, title updates, the menu entries, the two Settings rows, the quit prompt, `tests/sb-agents/test_dash_panel.py`, and integration cases for open → switch → resize → close → reopen at the saved width, including across a restart of the dashboard. No new visuals yet beyond what tmux draws.

Checks: the step 1 commands plus `python3 tests/sb-agents/test_dash_panel.py`.

Commits: `scripts/sb-agents-dash.py`, backend or conf fixes, tests, this doc.

### Step 3 — Visual design

Invoke `/tui-design:tui-design` first. Delivers: the title chips and border / fade styling, the hollow selector, the open-row marker and the sticky line, `auto_hidden_columns` and its use, the panel-aware footer, the "Side panel" help section and the changed "Open a job" help rows. Render the hosted dashboard at 200×50, 140×40, 120×40 and 80×24 with a panel open (dashboard active, job active, full screen) and with none, and fix what the frames show. Check `NO_COLOR` / monochrome still tells the active panel and the open row apart.

Checks: the step 2 commands; frame captures saved under `tmp/agents-job-panel/` (not committed) and described in the status section.

Commits: `scripts/sb-agents-dash.py`, `scripts/sb-agents-panel.conf`, tests, this doc.

### Step 4 — Design review, extras and docs

Invoke `/tui-design:tui-design` and review the feature as built: clutter audit with counts, the floor test, keyboard reachability of every mouse action, help and footer accuracy, exit paths that could leave focus reports, the mouse or the tmux session behind. Fix what it finds. Confirm each item under "Extras" exists and works; build any that are missing. Add a further improvement only when it is small, fits this scope and the review gives a concrete user-visible reason; list the rest under "Ideas not built". Then the docs: `docs/reference/sb-agents-code-map.md` (new files, prefs, env overrides, socket), `README.md`, `CHANGELOG.md`, `docs/todos/todo-agents-dashboard.md`, and the dashboard's module docstring.

Checks: the step 3 commands.

Commits: code fixes, docs, this doc.

### Step 5 — Verify

Run every check. Walk the user's list item by item against the running feature and record pass or fail for each. Try one real job end to end in the hosted dashboard on a private socket (open in the panel, switch, resize, full screen, ← to close, reopen at the saved width); if a real job cannot be opened, say so and say what was checked instead. If everything passes, set `PANEL_DEFAULT_ON = True`, rerun the checks and commit. If not, leave it off and say what fails. Write the final status.

Checks: all of the above, plus `./sb test` if it runs in reasonable time.

Commits: the default flip (when earned), this doc.

## Risks

- **Keys change inside tmux.** Modified keys, Shift-Enter and Esc timing can differ. Step 1 checks them and fixes them in the conf; if one cannot be fixed, record it and keep `SB_AGENTS_PANEL=0` as the way out.
- **tmux owns the mouse.** Drag-select no longer belongs to the terminal. The copy-mode binding covers it; the terminal's own bypass (Option-drag in iTerm2) still works.
- **Wheel scrolling in the job pane** may differ from today. Step 2 checks it with a real or fake job and reuses the Devin conf's wheel bindings if needed.
- **Nested tmux for Devin.** The panel must use a different socket from the Devin server. If a Devin session will not attach in a pane, open Devin sessions full screen through the legacy path and record it.
- **Stray focus reports or mouse releases** read as Esc or a click. Decode them wherever keys are read; tests cover the editor, search and menus.
- **tmux older than 3.2 or missing.** `should_host` returns false and the dashboard behaves as today.
- **The Bash sandbox blocks tmux's socket** (`error creating … Operation not permitted`). Rerun that command with the sandbox disabled; do not point tmux at the user's live sockets.
- **The user's running dashboard** reads these files on every relaunch. Keep them importable at every commit and keep the feature off by default until step 5.
- **Another job is editing the same file.** Do not commit a file that holds someone else's uncommitted changes; say so in the status.
- **A check cannot pass as written.** Do the nearest check that can, record exactly what ran, and do not claim the original passed.

## Ideas not built

Found in the step 4 review, left out because each is outside this plan's scope, rare, or not small:

- End the host session when the bash wrapper itself is killed (not the dashboard): the job pane stays up alone until ← closes it. Needs a `pane-exited` hook whose semantics were not checked; rare (`kill -9` of the wrapper).
- A key for "Reset panel width". Double-click on the divider and the ☰ menu already do it; no free key that reads well.
- `?=help` is the last hint in every footer, so any pane under about 200 columns clips it. True of every narrow terminal today, not only the panel; fixing it means reordering every tab's footer.
- Each backend call re-reads `state()` (two tmux calls per action). About 5 ms each and only on an action, so not worth a new API.
- The dashboard's own chip has no key hints (step 3, assumption 1). The footer carries them; adding them would say the same thing twice.
- Shift-Tab no longer reaches Claude Code in the panel (permission-mode cycling). The Settings toggle covers it; a different default key would break the user's ask.
- Update the published `./sb agents` field guide (`docs/reference/sb-agents-guide.html`) for the panel. Republishing is outward-facing; better done once step 5 has turned the feature on.

## Status

## Status — 2026-11-27 — step 1: Panel host and backend

Built:

- `scripts/sb-agents-panel.py`: the curses-free backend and CLI. It has everything the Design section names: `should_host`, `in_host`, `host_argv`, the pure width functions, `state`, `open_panel`, `close_panel`, `focus`, `zoom`, `resize`, `reset_width`, `set_title`, `set_shift_tab`, and the CLI (`host -- <cmd…>`, `state --json`, thin wrappers). It ships with `PANEL_DEFAULT_ON = False`. Every tmux call takes `runner=` / `env=`, has a 2 s timeout and returns `None` / `False` on failure. Every subcommand except `host` takes `--pane <id>` so tmux bindings can call it.
- `scripts/sb-agents-panel.conf`: the conf from the plan, safe to source twice. The hop, zoom and resize keys only act with two panes and pass the key through otherwise. Clicking an inactive pane only focuses it. Double-clicking the divider resets the width through `run-shell` and the backend. A finished copy-mode drag goes to `copy-command`. It also has a basic `pane-border-format` chip and the fade styles (step 3 refines them).
- `scripts/sb-agents` (`dash` branch): with `SB_AGENTS_PANEL=1` and a tty, it runs `sb-agents-panel.py host -- sb-agents dash …`. With the panel off it only runs one `grep` of `PANEL_DEFAULT_ON`. When the inner wrapper exits it kills its own session.
- `SB_AGENTS_DASH_PREFS`: overrides `DASH_PREFS_FILE` in `sb-agents-dash.py` and in `sb-agents-helper.py` (the helper reads the same file).
- `SB_AGENTS_KEYLOG` now also logs each escape sequence the dashboard reads (`esc: '[1;2A'`) in `_read_escape_seq`. It does nothing when the variable is unset.
- Tests: `tests/sb-agents/test_panel.py` (55 unit tests, fake tmux runner) and `tests/sb-agents/integration_panel.py` (real tmux on private sockets, keys typed into a PTY client, panes run a byte recorder; it prints SKIP without tmux 3.2+). Both are registered in Vitest in a new `tests/sb-agents/panel.test.ts`, the same way `attach.test.ts` registers its suites.

Where the plan did not match the code:

1. **Modified arrows under tmux.** `python3` here links macOS's system ncurses 5.4. Its `tmux-256color` entry has no `kri`, `kRIT3`, `kUP5` and so on, so Shift-, Alt- and Ctrl-arrows reached the dashboard as raw escapes (`ESC[1;2A`) instead of the key codes it gets today (337, 545, 568 …). Fix: `terminal_types()` probes the entry. When those caps are missing, the dashboard pane runs under `/usr/bin/env TERM=xterm-256color`, which matches the xterm-style keys tmux sends. Job panes keep `tmux-256color`. The conf could not fix this, because the gap is in the terminfo the dashboard reads.
2. **Terminal not restored after quit.** When the session ended while tmux still had the dashboard's last frame queued, tmux dropped the queue, including the codes that leave the alternate screen and turn off mouse, focus reports and paste. This failed 1 to 2 times in 3 runs. Fix: the wrapper waits 0.2 s before `kill-session`. A regression test (`wrapper on #1-3`) fails without the pause and passes with it.
3. **The pane environment.** The session gets the launching shell's whole environment through `new-session -e`, minus `TMUX*`, `TERM*`, `COLUMNS` and `LINES`. Without that, a second dashboard on an already-running `sb-agents-ui` server would inherit the first one's environment.
4. **`tmux -V` is cached** in `$TMPDIR/sb-agents-panel-tmux-<uid>.json`, keyed by the binary's path, size and mtime. This keeps launch to one extra process (the backend, which then execs tmux).
5. **Host exit codes.** `host` exits 3 for "not hosting". It also exits 3 on any error, so the dashboard always starts. When tmux exits 0 the wrapper exits too; any other tmux exit code prints one line and runs the dashboard without the panel.
6. **The title row.** A `window-layout-changed` hook in the conf turns `pane-border-status` off when the window is back to one pane, however the panel went away. Step 2 still clears the panel fields on close, but it does not need to turn the border off.
7. **`parse_state` bug.** It took the job pane for the dashboard when a binding passed `#{pane_id}` of the job pane. Fixed and covered.

Checks (run with the sandbox off where tmux sockets are needed):

- `python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py`: ok.
- `bash -n scripts/sb-agents`: ok.
- `python3 tests/sb-agents/test_panel.py`: 55 tests, OK.
- `python3 tests/sb-agents/integration_panel.py`: ALL PASS (78 checks). Covered: the host starts and the pane program runs, with `SB_AGENTS_PANEL_HOST=1` and a TERM that knows Shift-↑; `open_panel` splits at the asked width, swaps the job in place keeping the width, and opens full screen; BTab, Ctrl-Shift-← and Ctrl-Shift-→ switch panes and are not passed on; Shift-Tab off passes through while Ctrl-Shift-← still switches; Ctrl-Shift-↑/↓ zoom and unzoom; Alt-Shift-←/→ move the divider 4 columns; all seven keys reach the dashboard with one pane; a click on the inactive pane only activates it (no press passed on), and a click on the active pane reaches it; double-clicking the divider resets the width; `state()` reports widths, active pane and zoom; when the panel's program exits, the dashboard is back to full width, active, with the title row off; ending the session exits the client, restores the terminal and stops the server; the real wrapper with a stand-in dashboard hosts, quits cleanly and runs the dashboard once (3 times); `SB_AGENTS_PANEL=0` and unset start no tmux.
- `npx vitest run --project sb-agents`: 221 passed, 1 failed. The failure was there before this step: `test_dash_nav.py` `test_left_right_are_not_decoded` expects `decode_csi_arrow("[1;2C")` to be `None`, but commit 045d1a9 (Shift-←/→ jump) made it decode on purpose. The test fails the same way against `git archive HEAD scripts`. I left it alone because it is not this step's code. In an earlier Vitest run, `test_dash_sgr_mouse.py` `test_sgr_click_switches_tabs` failed once on an `ht send` timeout. It passes on its own both at HEAD and with this step's changes, and passed in the last full run, so it is load-related.

Real dashboard in the host: I ran `SB_AGENTS_PANEL=1 scripts/sb-agents dash` (160×40 PTY client, private sockets, temp `HOME`, fixture jobs dir with 3 jobs, all `SB_AGENTS_*` state paths in temp, shim `pbcopy` / `claude` / `devin`) and compared its `SB_AGENTS_KEYLOG` with the same key script run plain (`SB_AGENTS_PANEL=0`). Driver: `tmp/agents-job-panel/drive_dash.py` (not committed).

| Check | Result |
|-------|--------|
| ↑ / ↓ | pass (258 / 259) |
| Shift-arrows | pass after fix 1 (336 / 337 / 402 / 393, same as plain) |
| Alt-arrows | pass after fix 1 (545 / 560, same as plain) |
| Ctrl-arrows | pass after fix 1 (527 / 568, same as plain) |
| Ctrl-Alt-N | pass (`ESC ^N`, same as plain; `extended-keys always` does not re-encode it) |
| Shift-Enter in the prompt editor | pass. `CSI 13;2u` arrives as is. `CSI 27;2;13~` arrives re-encoded as `CSI 13;2u`, which the editor also handles; the screen showed both newlines. |
| Bracketed paste | pass (`pasted é text` inserted whole, UTF-8 intact) |
| Mouse click and wheel | pass (same `mouse:` events and cursor moves as plain) |
| Drag-select copy in the editor | pass (tmux copy-mode; the `pbcopy` shim received `bpasted é text`) |
| Clean terminal after quit | pass after fix 2 (5 of 5 runs end with `?1000l ?1006l ?2004l ?1004l ?1049l`, and the server exits) |
| `SB_AGENTS_PANEL` unset | pass (no tmux server; keylog identical to the plain run) |

For step 2:

- Jobs still open the old way (exit 42, run inside the dashboard pane). Nothing in `sb-agents-dash.py` calls the backend yet.
- Load the backend with `importlib` from `scripts/sb-agents-panel.py`. `in_host()` needs `SB_AGENTS_PANEL_HOST=1` and `TMUX_PANE`, both set in the pane. `SB_AGENTS_PANEL_SOCKET` and `SB_AGENTS_PANEL_SESSION` are in the pane's environment too.
- `open_panel(cmd, cwd, job_id, title, width, full)` takes `cmd` as an argv list. A second open swaps in place and unzooms unless `full`. The panel is the pane with `@sb_panel_job` set; the dashboard's own title (`@sb_panel_title` = `Dashboard`) is set at host start.
- Focus reports reach the dashboard pane once it sends `ESC[?1004h` (the recorder saw `ESC[O` when the panel opened). The dashboard does not decode them yet.
- Inside the host the dashboard pane's TERM can be `xterm-256color` while `TMUX` is set. Do not use TERM to detect the host; use `in_host()`.
- Ctrl-Shift-↑/↓ are taken only while two panes exist. With one pane they still reach the dashboard as `ESC[1;6A` / `ESC[1;6B`.
- Tests must set `SB_AGENTS_DASH_PREFS`. `SizedPty` and `Host` in `integration_panel.py` can be reused for the open → switch → resize → close cases.

## Status — 2026-11-27 — step 2: Dashboard behaviour

Built, all in `scripts/sb-agents-dash.py` unless named, all skipped outside the host (`panel_hosted` is False, set from `_panel.in_host()` in `_init_panel`):

- Opening: `_open_in_claude(row, full=None)` and `_handoff_or_run` call `_panel_open(cmd, job_id, cwd, title, full)`, which runs the same supervisor command the wrapper would (`/bin/sh -c "exec <cmd>"`) in the panel. `--open <id>` in the host no longer exits 42: `main` passes it to `Dashboard(open_id=…)` and `run` opens it after the first draw. If tmux refuses, the open falls back to the legacy hand-off with a flash. A paused job is resumed first, as before. Mode comes from the `open_mode` pref; `O` opens full screen; below 121 columns it opens full screen and flashes `PANEL_NARROW_MSG`.
- Swap and focus: a second job swaps in place (the backend respawns the pane, keeping its width). Enter / → / `l` on the open job's row only focuses the panel (`O` there toggles full screen).
- Focus reports: `ESC[?1004h` on start and after `_terminal_released`; off in the run loop's `finally` and before a hand-off. Decoded in `_getch` by the pure `split_focus_reports`. Every key reader in the file goes through `_getch` (a unit test fails if anything else calls `scr.getch()`), so the main loop, search, menus, the confirm prompt and the editors never see a report. A lone Esc or keys that arrive in the same burst as a report survive (keys are pushed back with `curses.ungetch`). Paste content is left alone.
- Refresh: a focus report, `KEY_RESIZE` (also set in `_getch`) or a panel action sets `_panel_dirty`. `_poll_panel` runs on the `-1` tick. It calls `state()` only when dirty, or every 2 s (`PANEL_POLL_SECS`) while a panel is open. Quiet ticks make no tmux call.
- Close: `_apply_panel_state` sees the panel pane gone and calls `_on_panel_closed`: `reload(force_devin=True)`, `_select_by_id(job)` on the Jobs tab, clear the panel fields. ← on the open job's row and the "Close panel" entry call `close_panel()` and then do the same. The quit prompt reads "Quit the dashboard? The side panel closes too." and closes the panel on yes.
- Width: restored with `restore_width(prefs["panel_width"], window)` on a fresh split. A changed width (not zoomed) arms `_panel_width_due = now + 0.4`. When the timer passes, `_save_panel_width` writes `width_pref(...)` if it differs, keeping the other prefs. It never saves while zoomed or once the panel is gone.
- Narrow window: when a split window drops below 121 columns, `zoom_active()` (new in the backend) zooms whichever pane is active, so one pane shows at a time and Shift-Tab flips between them. If the dashboard did the zoom, it unzooms when the window is wide again.
- Keys: `o` finds the open job (`_reveal_job` + the pure `reveal_ancestors` expand the chain, group and section that hide it; a flash says when a filter or the project scope hides it). ← on the open row closes the panel. `o` / `O` / that ← act only in the host, so outside it the Jobs tab keys are unchanged. A bare button-1 release is ignored in `_handle_mouse` (`_is_bare_release`). SGR releases were already ignored.
- Menus: in the host, a job row's `.` menu has "Open in side panel" (Enter) and "Open full screen" (O) in place of "Open in Claude" / "Resume Devin session". On the open job it has "Go to the side panel", "Full screen / back to side panel" and "Close the side panel". While a panel is open the global menu (☰ / right-click) gains, before Settings, on every tab: "Switch panel", "Full screen / back to side panel", "Find the open job", "Close panel", "Panel wider", "Panel narrower" and "Reset panel width".
- Settings › General (host only): "Open jobs in: side panel / full screen" (`open_mode`) and "Shift-Tab switches panels" (`panel_shift_tab`, applied with `set_shift_tab` at start and on change).
- Title: after each reload `_panel_sync_job` sets `<name> · <state>` with `set_title` when it changed. A new Devin session opened as `devin:latest…` gets its real id once a Devin job that was not listed at open time appears.
- In the host, a `KEY_RESIZE` no longer clears the flash message, because every split, zoom and divider move is one. Without that, the narrow-window message vanished at once.

Backend and conf (`scripts/sb-agents-panel.py`, `scripts/sb-agents-panel.conf`):

- `zoom_active()` (and `zoom active` in the CLI). `zoom("off")` no longer selects the panel first, so leaving zoom keeps the focus where it is.
- Wheel: real `claude attach` runs on the alternate screen with mouse reporting on (`?1000h ?1002h ?1003h ?1006h ?1049h` in every capture under `tmp/attach-debug/`). So tmux hands it the wheel, as a plain terminal does today, and Claude scrolls itself. The conf keeps that and adds, for a pane on the normal screen without the mouse, copy-mode that scrolls on the first notch, with ← leaving copy-mode (like `sb-agents-tmux.conf`).
- Found by the integration test: tmux's default `MouseDown1Border` is `select-pane`, so grabbing the divider moved the focus, and the next click on the dashboard opened a row. It is unbound now (dragging still resizes). `DoubleClick1Pane` / `TripleClick1Pane` keep tmux's default but only act on the active pane, so a press tmux pairs with an earlier one elsewhere still only focuses.

Tests:

- `tests/sb-agents/test_dash_panel.py` (new, 79 tests, fake backend patched onto `dash._panel`): routing hosted / not hosted for Claude, Devin and new Devin sessions; tmux refusal falls back; `open_mode`; narrow fallback; width restore, debounce, save, kept prefs, never while zoomed or after close, restore on the next open, auto-zoom and un-zoom; swap; Enter / → focus only; `O`; `o` (move, unfold, filter message, tab switch); ← closes, the second ← collapses; quit prompt; poll cadence; adopting a panel left open; title updates; Devin token resolution; `--open` pending; focus reports in `_getch`, the main key path, the run loop and search, `_confirm`, `_fuzzy_pick` and `_edit_text`; bare release; Settings rows. Each focus-report reader test was checked to fail with the decoding taken out (9 failures).
- `tests/sb-agents/test_panel.py`: +2 (`zoom_active`, zoom off keeps the focus).
- `tests/sb-agents/integration_panel.py`: new scenarios on the real dashboard (`scripts/sb-agents dash`, `SB_AGENTS_PANEL=1`, private sockets, fixture jobs, `fake-claude.py` as `claude`, temp prefs and state). They cover: open in the panel; focus reports decoded with no stray quit; Shift-Tab; Enter on the open row only focuses; swap in place; Alt-Shift-→ resize saved; dragging the divider resizes, keeps the focus and is saved; a click on the inactive dashboard only focuses it; ← in the job closes the panel and lands on the open job even with the cursor moved away; reopen at the saved width; ← on the open row closes; the quit prompt; clean exit. Then the same width after restarting the dashboard, the width scaled in a 200-column window, `--open` in the host, the narrow window (zoomed open, Shift-Tab shows the dashboard alone, the message shows), wheel in the job pane, and a Devin session nested in the panel (`--devin-tmux` around `fake-devin.py` on its own private socket: it runs, ← detaches and closes the panel, the session keeps running).
- `tests/sb-agents/panel.test.ts` registers `test_dash_panel.py`. The integration timeout went up to 300 s because the suite now takes about 75 s on its own.

Assumptions:

1. In the host the job menu replaces "Open in Claude" / "Resume Devin session" with the panel pair rather than adding to it, since both open the same job.
2. Closing reselects the job only when the Jobs tab is showing, because other tabs have their own rows. The panel state is cleared either way.
3. With `open_mode` full, Enter on the open job zooms it rather than only focusing it.
4. In a too-narrow window the active pane is zoomed (dashboard or job), not always the job, so the dashboard stays reachable.
5. A divider drag past the 60-column minimum is saved as dragged. `restore_width` clamps it on the next open.

What step 3 needs to know:

- State to draw from: `panel_hosted`, `panel_job` (a `devin:latest…` token until resolved), `panel_active` (the job pane is active), `panel_zoomed`, `_panel_title`. `_panel_row_is_open(row)` says whether a row is the open job.
- The footer, help text, title chips, hollow selector, open-row marker, sticky line and column hiding are not built.
- Ctrl-Shift-↑/↓, Alt-Shift-←/→ and Shift-Tab need no dashboard code: tmux handles them.

Checks (sandbox off for tmux):

- `python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py`: ok.
- `bash -n scripts/sb-agents`: ok.
- `python3 tests/sb-agents/test_panel.py`: 57 tests, OK.
- `python3 tests/sb-agents/integration_panel.py`: ALL PASS (115 checks, about 75 s). No test tmux server was left running.
- `python3 tests/sb-agents/test_dash_panel.py`: 79 tests, OK.
- `npx vitest run --project sb-agents`: 222 passed, 1 failed. The failure is the one step 1 recorded: `test_dash_nav.py` `test_left_right_are_not_decoded`, from commit 045d1a9. I checked again that it fails the same way on a `git archive HEAD` copy, without this step's changes. The first Vitest run also failed 4 more tests (`test_dash_pause.py` and 3 inline cases in `unit.test.ts`). Their fakes are plain classes or `SimpleNamespace`s that borrow single Dashboard methods, so they had no `panel_hosted`. Fixed: every panel touchpoint on a legacy path now reads the panel fields with `getattr` and calls helpers unbound. The rerun passed them.

`PANEL_DEFAULT_ON` is still `False`. With `SB_AGENTS_PANEL` unset, nothing in this step runs: `panel_hosted` is False, `o` / `O` / ← fall through to today's handling, no focus reports are requested, the menus and Settings are unchanged, and `--open` still hands off before drawing.

## Status — 2026-11-27 — step 3: Visual design

Built (`scripts/sb-agents-dash.py` unless named; every change is inert outside the host, so `./sb agents` with `SB_AGENTS_PANEL` unset draws as before):

- Which panel is active, three cues:
  1. Title chips (`scripts/sb-agents-panel.conf`, `pane-border-format`): the active pane is `● <title>` in reverse bold, the other `○ <title>` dim. Only the job pane's chip has hints: `← close · ⇧Tab switch · ^⇧↑ full`, `· ^⇧↓ side panel` while zoomed, `^⇧→` instead of `⇧Tab` with the Shift-Tab setting off, and no zoom hint at all in a window too narrow to split.
  2. Colour: accent border on the active pane, faded inactive pane (from step 1). Under `NO_COLOR` the backend (`no_color_styles()` in `host_argv`) sets the border to plain / bold and drops the fade, so the chips and the selector carry it.
  3. Selector: `_cursor_attr` / `_hollow_cursor`. The cursor row is reversed only while the dashboard is the active pane. While the job pane is active it is drawn plain with a bold `▏` (`HOLLOW_CURSOR_GLYPH`) at `hollow_cursor_x(row, hidden)`, a cell that is blank on that row kind (the gap before Sel on job / chain / group rows, inside the blank run on queued and linked-PR rows, the selection cell on PRs, Jira and Docker rows). Applies on all four tabs.
- The open job's row: underlined, with a cyan bold ` ▶` (`OPEN_ROW_GLYPH`) in the last 2 cells. `_row_width` gives that row 2 fewer cells, so the name, the `[+]` button and its click target move left and never collide. When the row is not on screen on the Jobs tab (scrolled away, folded, filtered, other project), the last table line is `▶ open: <state> <name>   o = go to it` (`sticky_open_text`, `_draw_sticky_open`). A click on it runs `o`. It is never drawn when the row is visible. `_clamp_scroll` keeps the cursor off that line. Not drawn off the Jobs tab, in zombie view, or for an unresolved `devin:latest…` token.
- Narrow dashboard: `auto_hidden_columns(width, hidden, show_group)` drops `id, mem, datetime, run, group, category, prs, pin, age` in that order until Name has 24 cells (`NAME_MIN_CELLS`). `Dashboard._hidden_cols()` is the one helper for the effective set: the header, `job_row_parts` (through `_draw_row_body` and `_name_geometry`), `sort_key_at_x` for header clicks, `_x_in_prs_cell` and `_show_group_column` all read it. It returns the user's own `hidden_columns` outside the host, and never writes the pref.
- Footer: while a panel is open, `panel_footer_hints` leads it: ` ⇧Tab=panel  o=open job  O=full  ⌥⇧←/→=size  │` on the Jobs tab, `^⇧↑=full` instead of `o` / `O` on the others. While zoomed (the dashboard only shows zoomed in a window too narrow to split) the full-screen and size hints are left out. Not shown while typing a filter.
- Help: `HELP_PANEL_SECTION` ("Side panel": Enter / → / click, `O`, `o` and the sticky line, ← on the open row, Shift-Tab / Ctrl-Shift-← →, Ctrl-Shift-↑ ↓, Alt-Shift-← →, the divider, focus-only clicks, what each cue means, the narrow fallback, the column hiding, the ☰ menu) sits right after "Open a job" in `HELP_JOBS_SECTIONS`, and `_help_sections` appends it to the PRs, Jira and Docker help. "Open a job" now says Enter opens in the side panel inside the host, and has an `O / o` row.

Found in the frames and fixed:

1. At 80 and 120 columns, Ctrl-Shift-↓ un-zoomed a narrow window into a 60 | 19 split. The dashboard only re-zoomed on its 2 s safety poll, since the dashboard pane gets no resize or focus report then. The conf's `C-S-Down` now does nothing below `@sb_panel_split_cols` (121, set by `host_argv` from the backend's own minimums), and the chip and footer no longer offer it there.
2. The chip's hint spacing left a double space when the zoom hint was empty.

Frames: `tmp/agents-job-panel/render_frames.py` (not committed) runs `scripts/sb-agents dash` with `SB_AGENTS_PANEL=1` inside an outer tmux server, both on private `sb-panel-test-*` sockets, with a 45-job fixture, temp `HOME` and state, and `fake-claude.py` as `claude`, and saves `capture-pane -e` / `-p` of the whole window for: no panel, job active, dashboard active, dashboard active scrolled to the end (sticky), job active scrolled (sticky), full screen, back. Saved under `tmp/agents-job-panel/frames/`.

- 200×50: dashboard pane 79, panel 120. ID and Mem auto-hidden. Chips read `○ Dashboard ─┬─ ● <job> · done  ← close · ⇧Tab switch · ^⇧↑ full`, flipping with Shift-Tab. Open row underlined with `▶` beside the divider; `▏` on the cursor row while the job is active, reverse when the dashboard is. Scrolled to the end, the sticky line sits above the footer and the row marker is gone. Ctrl-Shift-↑ zooms (`^⇧↓ side panel` in the chip); Ctrl-Shift-↓ restores the split.
- 140×40: dashboard pane 60, panel 79. Columns down to ✓, I, Sel, State, Age, Pin, Name (Name 30 cells). `[+]` and `▶` sit side by side without overlap. The footer's panel hints show in full; the rest is clipped on the right, as any 60-column footer is today.
- 120×40 and 80×24: too narrow, so Enter opens the job zoomed and flashes `Window too narrow for the side panel (needs 121 columns) — opened full screen`. Shift-Tab shows the dashboard alone (full width: at 120 nothing is hidden; at 80 ID, Date/Time, Run and Mem are) with its open-row `▶` and, when scrolled, the sticky line. Only the active pane's chip shows (tmux draws one pane), without a zoom hint. After fix 1, Ctrl-Shift-↓ leaves it zoomed.
- `NO_COLOR` at 140×40: no colour codes on the borders or the panes. Active / inactive still differ by reverse `●` vs dim `○` and a bold vs plain border, the cursor by reverse vs `▏`, the open row by underline plus bold `▶`.
- No wide-glyph drift: the 🎫 / 🔀 / 📊 / ✅ rows line up with the rest in every frame.
- Not this step's, left alone: in a 60-column dashboard pane the clock covers the end of the RAM line and the ☕ Stay Awake button is hidden. The dashboard does the same in any 60-column terminal.

Clutter audit (panel open, 200×50): no border added around either pane (one divider, one title row, which goes away with the panel). "Active pane" is said 3 times, once per channel (shape, colour, position), 2 times under `NO_COLOR`. "Open job" is said by one row marker (underline + `▶`) or the sticky line, never both, plus the job's own chip. Nothing is added to every row: `▏` and `▶` each mark one row. Added chrome: the title row (1 line) and about 45 footer cells. Floor: at 80×24 and in a 60-column split one pane shows at a time, columns drop before names truncate, and the dashboard's own "too small" line (below 40 columns) is unchanged.

Assumptions:

1. The dashboard's chip has no key hints, unlike the plan's "followed by dim key hints". The dashboard's footer already leads with them; repeating them on the border row would say it twice.
2. The column hiding applies only inside the host, also with no panel open, so a plain `./sb agents` keeps today's columns at every width.
3. The "Side panel" help section shows in every run, hosted or not, because the help tests count `HELP_SECTIONS` lines and the feature goes on by default in step 5. Its first line says it applies inside the host.
4. On the PRs, Jira and Docker tabs the hollow marker uses the selection cell. A selected cursor row there keeps its `●` and shows no `▏` while the job pane is active.
5. The open row's underline covers the whole row, including the blank done / icon cells.
6. `▶`, `▏`, `●` and `○` are one-cell, text-presentation characters (east-asian width A, like `●` and `─` already in the dashboard).

Tests:

- `tests/sb-agents/test_dash_panel.py`: +30 (109 total). Pure: `auto_hidden_columns` (order, group before category, done / icon / state kept, the user's set untouched), `sticky_open_needed`, `sticky_open_text`, `panel_footer_hints`, `hollow_cursor_x` lands on a blank cell (with done, Devin, indent and hidden columns). Drawing, through `Dashboard.__new__` with a mocked screen whose `addnstr` fills a cell grid: header / rows / header-click / PRs-cell hit-test share the effective set and only in the host; reverse cursor vs `▏` (exactly one) vs no panel; open-row underline and `▶`, `[+]` beside it and clickable where drawn, combined with the cursor, none outside the host; sticky line when scrolled away and when filtered out, none off the Jobs tab or for a `devin:latest` token, the cursor scrolled clear of it, a click on it runs `o`; footer lead on and off; help section position, keys and the other tabs.
- `tests/sb-agents/test_panel.py`: +1 (58): `NO_COLOR` styles in `host_argv`.
- `tests/sb-agents/integration_panel.py`: +2 checks in the narrow scenario (Ctrl-Shift-↓ keeps one pane; the chip has no "side panel" hint).

- `tests/sb-agents/fixtures/jira-frames/board__80x24__cl2__07-help-p1.txt`: regenerated with `UPDATE_GOLDEN=1`. Its only change is the help line count (`1-20/183` → `1-20/218`), from the Side panel section on the Jira help.

Checks (sandbox off for tmux and `ht`):

- `python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py`: ok.
- `bash -n scripts/sb-agents`: ok.
- `python3 tests/sb-agents/test_panel.py`: 58 tests, OK.
- `python3 tests/sb-agents/integration_panel.py`: ALL PASS (117 checks). The first run failed `narrow: quit still works` and then hung: my new checks left the job pane active, so `q` went to the job. The test now switches back first; I stopped the hung run and the tmux servers on its own `sb-panel-test-<pid>` sockets.
- `python3 tests/sb-agents/test_dash_panel.py`: 109 tests, OK.
- `npx vitest run --project sb-agents`: 222 passed, 1 failed: `test_dash_nav.py` `test_left_right_are_not_decoded`, the failure from commit 045d1a9 that steps 1 and 2 recorded. The first Vitest run also failed 4 tests whose fakes borrow single `Dashboard` methods (`test_dash_devin.py`, `test_dash_group_picker.py`, an inline `_on_mouse` case in `unit.test.ts`) and the Jira help golden. Fixed by calling the new helpers unbound (`Dashboard._hidden_cols(self)` and the like) and regenerating the golden. `test_dash_sgr_mouse.py` `test_sgr_click_switches_tabs` failed once on an `ht send` timeout; it fails the same way on a `git archive HEAD` copy and passed in the working tree and in the final full run, so it is the load-related flake step 1 noted.

`PANEL_DEFAULT_ON` is still `False`. Outside the host `_hidden_cols()` returns the user's own set, `_cursor_attr` always reverses, no marker, sticky line or footer lead is drawn, and the tmux conf is not used.

For step 4:

- The chip format, `no_color_styles()` and `@sb_panel_split_cols` are the places to change the tmux-side look.
- The dashboard's chip hints were left out on purpose (assumption 1); the review may want to revisit that.
- O on the open row toggles zoom even in a narrow window, where the dashboard's auto-zoom puts it straight back. Harmless, but the review could make it a no-op there.

## Status — 2026-11-27 — step 4: Design review, extras and docs

Review (tui-design order), run on the hosted dashboard (`SB_AGENTS_PANEL=1`, private `sb-panel-test-*` sockets, 45-job fixture, temp `HOME` and prefs, `fake-claude.py`) with `tmp/agents-job-panel/render_frames.py` at 140×40, 120×30, 100×24, 80×24, 70×24, 62×24 and 60×24. Frames are in `tmp/agents-job-panel/frames4` … `frames6` (not committed).

1. Exit paths. Quit, Ctrl-C and a legacy hand-off turn focus reports, paste and the mouse off (`run`'s `finally`, `_terminal_released`), and the wrapper ends the session (step 1's checks). **Found:** a crash inside the host printed its traceback into a pane that closed 0.2 s later, so the user got their shell back with no error at all. **Fixed:** the outer `scripts/sb-agents` passes a temp file as `SB_AGENTS_PANEL_NOTE`; `main()` writes the traceback there (`write_panel_note`) when hosted, the inner wrapper writes `exited with code N` for other failures, and the outer wrapper prints it after tmux restores the terminal and exits 1. A clean quit prints nothing and leaves no file. Not fixed (listed above): killing the bash wrapper itself leaves the job pane up alone.
2. Blocking calls. Every tmux call in the dashboard comes from a key, a menu entry, a focus report or resize (`_panel_dirty`, read on the next idle tick), or the 2 s safety net while a panel is open. Each has the backend's 2 s timeout. None runs on a quiet tick or in `draw`.
3. **Found:** at 60 columns, after a job opened full screen, the dashboard showed stray `─` cells on the sort-box rule and in the header's first cell (`─  I` instead of `✓  I`). The dashboard pane is 58 columns while split and 60 once zoomed, and ncurses' model of the new cells was stale. Only widths under 62 showed it. **Fixed:** inside the host a `KEY_RESIZE` calls `clearok(True)`, so the next refresh repaints the pane. tmux only sends the real terminal the cells that changed, so this does not flicker. The 60×24 frames are clean after it.
4. Clutter audit (140×40, panel open). Borders between the edge and content: 0 added (one divider, one title row that goes with the panel). Active-pane signals: 5 (chip `●`/`○`, chip reverse, accent border, faded text, reverse vs `▏` selector) over 3 channels; under `NO_COLOR` 4. None removed: the two chip signals are one element, and each channel alone tells it. Markers on every row: 0. Chrome: 1 title line of 40. **Found:** the footer's panel lead took 45 of the dashboard pane's 60 cells, leaving `1/2=tabs  .=a`. **Fixed:** the resize hint left the footer (it is in help, the ☰ menu and on the divider), so the lead is 37 cells: ` ⇧Tab=panel  o=find open job  O=full  │`. `o=open job` was renamed `o=find open job`: next to `O=full` it read as "o opens a job".
5. Floor. 80×24 and 60×24: one pane at a time, the job opens zoomed, Shift-Tab shows the dashboard alone with its `▶` and sticky line, columns drop before names truncate. **Found:** the narrow message was cut at 60 columns before its point (`… (needs 121 columns)  —`). **Fixed:** it now leads with the outcome: `Opened full screen: the side panel needs 121 columns` (52 cells). **Found (step 3's note):** `O` on the open row in a narrow window toggled the zoom, split the window into a 58 | 1 sliver, and the auto-zoom put it back. **Fixed:** there `O` just moves to the job.
6. Keyboard reachability of mouse actions: click to focus → Shift-Tab / Ctrl-Shift-← →; drag the divider → Alt-Shift-← →, ☰ Panel wider / narrower; double-click the divider → ☰ Reset panel width; click the sticky line → `o`; click a row → Enter. All reachable.
7. Footer and help against the real keys: the help's "Side panel" section, the `.` and ☰ menu entries and the footer lead name the keys the conf and `_handle_key` bind. The help no longer disagrees with the footer after the rename (the help already said "Go to the open job's row").

Extras: all 12 exist and work (checked against code, tests and the frames): 1 narrow fallback and auto-zoom; 2 full screen toggle; 3 keyboard resize and double-click reset; 4 swap in place and Enter focuses; 5 `o` and the sticky line; 6 ← on the open row; 7 live title; 8 the two Settings rows; 9 `--open` and "open new jobs" (Claude through `_open_in_claude`, Devin through `_handoff_or_run`); 10 drag-select copy; 11 footer, help section and quit prompt; 12 column hiding. None was missing. No further improvement was added beyond the fixes above; the rest is under "Ideas not built".

Docs: `docs/reference/sb-agents-code-map.md` (rows for `sb-agents-panel.py` / `.conf`, the panel tests, and a "Side panel" paragraph: socket `sb-agents-ui` and why it is not `sb-agents`, `SB_AGENTS_PANEL`, `SB_AGENTS_PANEL_SOCKET`, `_HOST`, `_SESSION`, `_TMUX`, `_NOTE`, `SB_AGENTS_DASH_PREFS`, the prefs `open_mode`, `panel_width`, `panel_shift_tab`, the `tmux -V` cache); `README.md` (Agent Dashboard: how opening works, and the panel behind `SB_AGENTS_PANEL=1`); `CHANGELOG.md` (new `Unreleased` › Features entry); `docs/todos/todo-agents-dashboard.md` (an open item pointing here); the module docstring of `scripts/sb-agents-dash.py`. Each says the panel is off unless `SB_AGENTS_PANEL=1` until the last step turns it on.

Tests added:

- `tests/sb-agents/test_dash_panel.py` (114, +5): `clearok` on resize in the host only; `O` on the open row in a narrow window focuses the job; the footer lead fits in 40 cells; `write_panel_note` writes the traceback, does nothing without a path, and `main()` calls it only when hosted.
- `tests/sb-agents/integration_panel.py` (122 checks, +5): `scenario_wrapper_crash` runs the real wrapper with a stand-in dashboard that writes a traceback and exits 1 (traceback printed after the terminal is restored, wrapper exits 1, session gone), one that exits 5 with no note (`exited with code 5`), and a clean quit (nothing printed, no note file left). The narrow scenario checks the new message text.

Checks (sandbox off for tmux):

- `python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py`: ok.
- `bash -n scripts/sb-agents`: ok.
- `python3 tests/sb-agents/test_panel.py`: 58 tests, OK.
- `python3 tests/sb-agents/integration_panel.py`: ALL PASS (122 checks). No test tmux server left running.
- `python3 tests/sb-agents/test_dash_panel.py`: 114 tests, OK.
- `npx vitest run --project sb-agents`: 222 passed, 1 failed: `test_dash_nav.py` `test_left_right_are_not_decoded`, the failure from commit 045d1a9 that steps 1–3 recorded. Not this feature's code; left alone.

Assumptions:

1. The CHANGELOG had no `Unreleased` section; I added one above `v0.1.0`, using the file's `### Features` / `- **scope**: …` format.
2. In the todo-agents-dashboard list the panel is an open `[ ]` item until step 5 turns it on.
3. The field guide artifact is not updated (see "Ideas not built").

For step 5:

- `PANEL_DEFAULT_ON` is still `False`. If you flip it, fix the "off unless `SB_AGENTS_PANEL=1`" wording in `README.md`, `CHANGELOG.md`, `docs/reference/sb-agents-code-map.md`, `docs/todos/todo-agents-dashboard.md`, the module docstring of `scripts/sb-agents-dash.py`, and the first line of the help's "Side panel" section (`HELP_PANEL_SECTION`).
- The integration suite takes about 90 s; the crash scenario adds about 10 s.
- `.claude/statusline.sh` still has someone else's uncommitted change; it was not touched.

## Status — 2026-11-27 — step 5: Verify

Result: the feature works and is **on by default**. `PANEL_DEFAULT_ON = True` in `scripts/sb-agents-panel.py`; `SB_AGENTS_PANEL=0` turns it off; without tmux 3.2+ the dashboard behaves as before. Step 5 found two real bugs and fixed both (below). One limit is left (see "Does not work").

### Checks (sandbox off for tmux, `ht` and the sockets)

Final run on the committed tree:

- `python3 -m py_compile scripts/sb-agents-panel.py scripts/sb-agents-dash.py`: ok. `bash -n scripts/sb-agents`: ok.
- `python3 tests/sb-agents/test_panel.py`: 58 tests, OK.
- `python3 tests/sb-agents/test_dash_panel.py`: 117 tests, OK.
- `python3 tests/sb-agents/integration_panel.py`: ALL PASS, 122 checks (real tmux, private sockets). The "unset" wrapper case now expects hosting; no test tmux server was left running.
- `npx vitest run --project sb-agents`: 222 passed, 1 failed. `./sb test`: 567 passed, 1 failed, 1 skipped. The one failure in both is `test_dash_nav.py` `test_left_right_are_not_decoded` (commit 045d1a9 made Shift-←/→ decode on purpose). It fails the same way on `git archive 08e158d` (the code from before this chain), so it is not this feature's. Left alone.
- Flakes seen on the way, both load-related: `test_dash_sgr_mouse.py` `test_sgr_click_switches_tabs` (an `ht send` 15 s timeout) failed in the first Vitest and `./sb test` runs and once standalone right after them. It then passed 15 of 15 standalone on the new tree and 23 of 23 on the baseline. The Jira frame goldens test timed out once under load (33 s) in the same runs and passed standalone. Neither failed in the last full run.
- One golden had to be regenerated twice (`board__80x24__cl2__07-help-p1.txt`): its only change is the help line count (218 → 221), from the Side panel section on the Jira help.

### The user's list, on the hosted dashboard (160×40, private sockets, 3-job fixture, `fake-claude.py`)

Drivers (not committed): `tmp/agents-job-panel/verify_list.py`, `verify_full.py`, `verify_real.py`, `verify_off.py`, `verify_unset.py`, `render_frames.py`.

| Item | Result | Evidence |
|------|--------|----------|
| Job opens in a panel on the right by default | PASS | Enter: `PanelState(window_cols=160, dash_cols=63, panel_cols=96, zoomed=False)`; also with `SB_AGENTS_PANEL` unset after the flip |
| Hotkey and menu entry open it full screen | PASS | `O` → `zoomed=True, panel_cols=160`; the job's `.` menu lists "Open in side panel" (Enter) and "Open full screen" (O); choosing it zooms |
| Resize by dragging the divider | PASS | SGR press, 4 drag events, release: panel 96 → 84; focus stays in the panel |
| Resize from the keyboard | PASS | Alt-Shift-← 96 → 100, Alt-Shift-→ back to 96. The ☰ menu has Panel wider / narrower / Reset |
| A dragged width is used for the next job, and after a restart | PASS | drag to 84, close, open a different job: 84; after the dashboard was started again: 84 (`integration_panel.py` "restart: width survives a restart", also scaled in a 200-column window) |
| ← in the open job closes the panel and returns to the dashboard | PASS | `gone.dash_cols == 160`, dashboard active |
| Shift-Tab, Ctrl-Shift-→, Ctrl-Shift-← each switch the panel | PASS | each flipped `dash_active` (with two panes every one of them goes to the other) |
| All three are in the help | PASS | on a real help screen: `Shift-Tab   Switch between the dashboard and…` and `Ctrl-Shift-← / →` both readable. **Bug found and fixed**, see below |
| Active panel marked, also without colour | PASS | chips `● Dashboard` (reverse bold) / `○ <job> · done` (dim) and the reverse; at 140×40 with `NO_COLOR` the frame has 0 colour codes and the chips, the reverse-vs-`▏` cursor and the underline + bold `▶` still tell them apart |
| A click activates a panel | PASS | click on the job pane activated it; click on the dashboard pane activated it and opened no row |
| After closing, the cursor is on the job that was open | PASS after a fix | reopening with Enter gives the same job. **Bug found and fixed**, see below |
| Open row marked, findable when scrolled away or filtered out | PASS | row ends in `▶`; scrolled to the end and with a filter that hides it, the line `▶ open: done alpha job   o = go to it` shows; `o` finds it (flash when a filter hides it) |
| Extras 1–12 | PASS | 1 narrow fallback (integration "narrow"); 2 `O` / Ctrl-Shift-↑ ↓ toggles; 3 keys and double-click reset (integration "double-clicking the divider resets the width"); 4 swap in place, Enter focuses; 5 `o` and the sticky line; 6 ← on the open row; 7 title `<name> · <state>` (the chip above); 8 the two Settings rows and 9 the `--open` case: unit tests (`test_dash_panel.py` Settings and `--open` tests) and the `--open` integration check, not a live menu walk (see below); 10 drag-select copy (step 1); 11 footer, help, quit prompt ("side panel closes too"); 12 column hiding (frames) |

Two live checks were not clean and are only covered by tests: my typed-into-the-menu attempts at the ☰ entries and the Settings rows were unreliable (typed text went to the wrong filter), so I did not count them. The ☰ entries and both Settings rows are pinned by `test_dash_panel.py` (`Panel wider`, `Reset panel width`, `Open jobs in`, `Shift-Tab switches panels`).

### One real job, end to end (read-only)

`SB_AGENTS_PANEL=1 scripts/sb-agents dash --open 02c4f520` on a private socket, the real jobs dir, the real `claude`, prefs / sidecar / caches in a temp dir, a `done` Sarban job. Every check passed: it opened in the panel; the panel showed its own thread view (the job's last message); Shift-Tab and Ctrl-Shift-→ switched; Alt-Shift-→ narrowed it 96 → 92; Ctrl-Shift-↑ went full screen and Ctrl-Shift-↓ came back at 92; ← at the job's empty prompt closed the panel; Enter reopened the same job at 92; quit ended the session. I typed nothing into the job and stopped, deleted, archived and renamed nothing. Attaching bumped that job's `updatedAt` (state is still `done`); `claude attach` does that for any user. This run is what found bug 2.

### Without the panel

With `SB_AGENTS_PANEL=0`, and with tmux off `PATH` (and `SB_AGENTS_PANEL=1`): the dashboard starts, no tmux server exists, Enter opens the fake job full screen the old way, ← returns to the dashboard, quit exits 0. All six checks pass in both modes.

### Fixed in this step

1. Help keys were cut off. The help draws a key in a 22-cell field and the text at column 26, so the 25- to 31-cell keys in the Side panel section were overwritten: `Shift-Tab / Ctrl-Shift` was all a user saw. Split into `Shift-Tab`, `Ctrl-Shift-← / →`, `← on the open row`, `drag the divider` and `double-click divider`. A test now asserts every key in the section fits in 22 cells.
2. After ← the cursor stayed on row 0 when the open job sat in a collapsed chain, so Enter opened another job. `_on_panel_closed` now unfolds the job as `o` does when the cursor did not land on it. Two tests.
3. Tests: the "ships off" test became "ships on", and the integration "unset" case now expects hosting.

### Does not work / limits

- A divider dragged so that the dashboard keeps fewer than 60 columns is saved as dragged but restored clamped to 60 (step 2, assumption 5). At 160 columns the default panel (96) is within 3 columns of that limit, so only narrowing it is remembered exactly; a very wide panel comes back as 99. The user's request is met inside the limit.
- Killing the bash wrapper itself leaves the job pane up alone (see "Ideas not built").
- Shift-Tab no longer reaches Claude Code in the panel; Settings › "Shift-Tab switches panels" turns it off.
- `test_dash_nav.py` `test_left_right_are_not_decoded` fails; it failed before this chain.
- My driver scripts hung in teardown after a menu or help was left open (so I closed them with a timeout). The hang is in the harness (`DashHost.close`), not seen in the shipped suite, which quits through the dashboard.

### Assumptions in step 5

1. "Hotkey" is `O` and the "menu entry" is the job's `.` menu entry "Open full screen".
2. A drag within the dashboard's 60-column minimum is the case the "dragged width is used again" item covers.
3. For the real-job run I used `--open <id>` rather than finding the row, because the job sits in a collapsed chain.
4. The Settings rows and ☰ entries are counted as verified by their unit tests, not a live walk.
5. The field guide (`docs/reference/sb-agents-guide.html`) is still not updated: republishing is outward-facing, so left for the user.

### How to turn it on or off

- On by default (needs tmux 3.2+ on `PATH` and a terminal). `SB_AGENTS_PANEL=1` forces it on.
- Off for one run: `SB_AGENTS_PANEL=0 ./sb agents`. Off for good: export it in your shell profile, or set `PANEL_DEFAULT_ON = False` in `scripts/sb-agents-panel.py`.
- Jobs open full screen instead of in the panel: Settings › General "Open jobs in: full screen" (pref `open_mode`).
- Shift-Tab left to the job: Settings › General "Shift-Tab switches panels" off.

### Commits of the whole chain

```
08e158d docs(agents): add the plan for opening jobs in a side panel
181568e feat(agents): SB_AGENTS_DASH_PREFS overrides the dash prefs file; keylog escapes
da1875a feat(agents): add the side panel tmux host and backend, off by default
8cd0c1d test(agents): cover the side panel host with unit and real-tmux tests
3273ebc docs(agents): record step 1 of the job panel plan
fc026d5 feat(agents): panel backend zoom_active; conf keeps focus on divider grab, wheel parity
15ac308 feat(agents): open jobs in the side panel inside the host, off by default
5321630 test(agents): cover the dashboard side of the side panel, unit and real tmux
2a210f6 docs(agents): record step 2 of the job panel plan
46551f9 feat(agents): side panel visuals: active-pane cues, open-row marker, sticky line
c337b15 test(agents): cover the side panel visuals, unit, drawing and real tmux
4d21a8d docs(agents): record step 3 of the job panel plan
cb0c1b5 feat(agents): side panel review fixes: crash note, repaint on resize, narrow O
fc680c6 test(agents): cover the side panel review fixes, unit and real tmux
fb499f9 docs(agents): document the side panel and record step 4 of the plan
5f52a52 fix(agents): side panel help keys fit their column; closing unfolds a hidden job
4f5d4a0 feat(agents): turn the side panel on by default; SB_AGENTS_PANEL=0 turns it off
```

plus the step 5 docs commit that holds this section.

`.claude/statusline.sh` still has someone else's uncommitted change; it was not touched or committed.
