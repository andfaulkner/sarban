# sb agents: keep-awake button

A small button left of the dashboard's top-right clock keeps the computer awake for a chosen time. Click it, or reach it with the arrow keys and press Enter, to pick 1, 2, 4, 8, 12, 24 or 48 hours, a custom time, or (while active) Turn off.

Chain: `docs/prompts/agents-awake-2026-11-27-prompt.md` (4 steps: backend, dash button + menu, UI tests + docs, verify).

## Existing tooling checked

- `grep -ri caffeinate scripts/ docs/` finds only this feature's chain file. No script, `./sb` command or skill keeps the machine awake today.
- The dash already has what the UI needs: the clock (`format_clock`, drawn on `TABS_TOP_Y`), click spans (`_tab_spans`), the tab-strip arrow-key focus (`_tab_focus`), modal menus (`_menu_frame` / `_menu_mouse`, `SB_AGENTS_MODAL_MENUS=0` for full screen), and one-line input (`_input_prompt`). The feature reuses these rather than adding new widgets.
- The OS tools do the real work (`caffeinate`, `systemd-inhibit`); the backend only launches and tracks them. No AI step.

## Design

### Where the button sits

- Row `TABS_TOP_Y` (row 0), immediately left of the clock, two space gap, padded chip: `… ☕ Stay Awake 3h12m 15:04:09`.
- The clock is drawn only when `clock_x > x + 2` (x = end of the tab tops). The button needs its own room too: draw it only when `button_x > x + 2`; when it does not fit, drop the button and keep the clock. Zombie mode (no tabs) skips it.
- Record the drawn span as `self._awake_span = (x0, x1)` (reset to `None` at the start of each `draw`), like `_tab_spans`.

### What it shows

- Idle: `☕ Stay Awake`, dim (`curses.color_pair(C_DIM) | curses.A_DIM`). ☕ (U+2615) is a plain wide char with no VS16, so `display_width` counts it as 2 cells.
- Active: `[awake 3h12m]`, bold green (`C_GREEN | A_BOLD`), text from `format_remaining(remaining)`: `45s`, `12m`, `3h12m`, `2d03h`. Partial minutes round up, so it never shows `0m` while on.
- Focused (arrow keys): `A_REVERSE | A_BOLD`, the same highlight the focused tab uses.

### Keyboard focus model

The button joins the existing tab-strip focus on row 0–1, so no new key is taken and other tabs' arrow keys are untouched:

1. ↑ from the top of a list already enters tab focus (`_tab_focus`). In tab focus, → on the last tab (Docker) moves focus to the awake button (`self._awake_focus = True`, `_tab_focus = None`). Today → there is a no-op (clamped), so nothing breaks.
2. On the button: Enter / Space opens the menu; ← goes back to the last tab; ↓ / `j` leaves focus the same way ↓ from the tab strip does; Esc or `q` clears focus; any other key clears focus and falls through, as tab focus does.
3. Number keys `1`–`4`, `[` / `]` clear it along with the other focus flags.
4. Editors and modals never see it: they run their own key loops.

### Mouse

A left click (the `tab_click_mask` bits) on row `TABS_TOP_Y` inside `_awake_span` opens the menu. Checked in `_on_mouse` before the `_tab_spans` loop (the spans do not overlap; order is for clarity).

### Menu

A modal over the live dash (`_menu_frame` / `_menu_mouse`, so `SB_AGENTS_MODAL_MENUS=0` gives the full-screen form like every other menu). Title shows the state: `Keep awake (off)` or `Keep awake — 3h12m left (caffeinate)`.

Entries, from `MENU_DURATIONS` in the backend, then two extras:

```
1 hour
2 hours
4 hours
8 hours
12 hours
24 hours
48 hours
Custom…
Turn off        (only while active)
```

↑/↓ and Enter, number keys `1`–`7` as shortcuts, a click picks a row, Esc closes. Picking a duration calls `start(seconds)` (replacing any running one) and closes; errors go to `flash_msg`.

### Custom duration

`_input_prompt("Keep awake for (e.g. 90m, 3h, 1.5h, 2h30m)")`, parsed by `parse_duration`:

- Units `d`, `h`, `m`, `s`, combined in any order once each: `90m`, `3h`, `1.5h`, `2h30m`, `1h 30m`, `45s`, `2d`. Case and spaces ignored.
- A bare number means hours: `4`, `0.5`.
- Limits: at least 1 minute, at most 7 days (`MIN_SECONDS` / `MAX_SECONDS`).
- Bad input re-prompts with the `ValueError` message shown inline (`Not a duration: 'abc' (try 90m, 3h, 1.5h, 2h30m)`, `Too long: maximum is 7d00h`). Esc cancels.

### First run

The first time a dash starts on a machine (state file has no `install_checked`), a daemon thread calls `first_run_check()`. It never installs:

- Tool present: it records `install_checked`; nothing is shown.
- Tool missing and installable (Linux with a known package manager): the next idle tick shows a y/n modal, `Install systemd for keep-awake? (sudo apt-get install -y systemd)`. Yes → `install_tool()` in a thread, result in `flash_msg`. No → `mark_install_checked()`.
- Tool missing and not installable (macOS without caffeinate, no package manager): show `plan.hint` once and `mark_install_checked()`.

`install_tool()` always records `install_checked`, so the offer appears at most once per machine. Opening the menu with no tool shows `install_hint()` in the title instead of failing silently.

### Polling

The dash keeps `(status_dict, fetched_at)` and calls `status()` at most once a second from the draw path; `status()` reads one small JSON file and, while active, checks one pid (plus a `ps` call on macOS). The countdown changes once a minute, so the existing tick redraws it without extra refreshes.

## Tools per platform

| Platform | Tool | Command | Why |
|---|---|---|---|
| macOS | `caffeinate` | `caffeinate -dimsu -t N` | Ships with macOS. `-d` display, `-i` idle, `-m` disk, `-s` system sleep on AC, `-u` user active. Cannot be installed; if missing the hint says so. |
| Linux (systemd) | `systemd-inhibit` | `systemd-inhibit --what=idle:sleep --who="sb agents" --why=… --mode=block sleep N` | Part of systemd, so present on nearly every distro. Takes a logind inhibitor lock, which desktops and logind honour for idle and suspend. |
| Linux (no systemd) | `elogind-inhibit` | same flags | Same CLI from elogind (Alpine, Devuan, Gentoo/OpenRC). |
| Linux (GNOME only) | `gnome-session-inhibit` | `--inhibit idle:suspend --reason … sleep N` | Last resort when neither logind tool exists but a GNOME session does. |

Not used: `caffeine` (a tray app, needs a GUI session and is not packaged everywhere) and `xdg-screensaver suspend` (needs an X window id and only stops the screensaver, not sleep).

Known limit: a logind `idle` lock stops the idle action (suspend / lock) but some desktops still blank the screen; `caffeinate -d` on macOS keeps the display on.

Install when missing (Linux only), first manager found wins:

| Manager | Command |
|---|---|
| apt-get | `apt-get install -y systemd` |
| dnf | `dnf install -y systemd` |
| pacman | `pacman -S --noconfirm systemd` |
| zypper | `zypper --non-interactive install systemd` |
| apk | `apk add elogind` |

Prefixed with `sudo` when not root. The backend runs it only when `sudo -n true` succeeds (passwordless sudo); otherwise it returns the exact command for the user.

## Backend API — `scripts/sb-agents-awake.py`

Curses-free; load with importlib like `sb-agents-jira.py`.

| Name | What it does |
|---|---|
| `MENU_DURATIONS` | `(("1 hour", 3600), …, ("48 hours", 172800))` |
| `MIN_SECONDS`, `MAX_SECONDS` | 60 and 7 days |
| `state_path()` | State file, `SB_AGENTS_AWAKE_STATE` or `~/.claude/aiw-agents-awake.json` |
| `find_tool(platform=None, which=None)` | `Tool(name, path, kind)` or `None`. `SB_AGENTS_AWAKE_BIN` wins |
| `tool_argv(tool, seconds)` | argv per `kind` (`caffeinate`, `inhibit`, `gnome`, `generic` = `<bin> <seconds>`) |
| `install_plan(...)` / `install_hint(...)` | `InstallPlan(installable, command, hint)` without running anything / its one-line hint |
| `install_tool(...)` | Installs via `sudo -n` when possible; returns `{ok, ran, message, command}`; always records `install_checked` |
| `first_run_check(...)` | `{needed, tool, plan}`; records `install_checked` when the tool is present; never installs |
| `mark_install_checked()` | Records `install_checked` (user said no, or nothing to install) |
| `start(seconds)` | Validates range, stops any running one, launches the tool detached (`start_new_session=True`), records it, returns `status()`. Raises `AwakeError` |
| `status(now=None)` | `{"active": False}` or `{active, remaining, ends_at, started_at, seconds, pid, tool}`; clears stale state |
| `stop()` | SIGTERMs the tool's process group (an inhibitor's `sleep` child too); `True` if one was running |
| `parse_duration(text)` | Seconds, or `ValueError` with a UI-ready message |
| `format_remaining(seconds)` | `45s` / `12m` / `3h12m` / `2d03h` |

Process identity: `status()` trusts the recorded pid only if it is alive (zombies of our own children are reaped first) and its command line contains the tool name (`/proc/<pid>/cmdline` on Linux, `ps -o stat=,command=` on macOS). If the command line cannot be read at all (for example `ps` blocked by a sandbox), a live pid is trusted. A dead pid, an unrelated process on a reused pid, or a passed `ends_at` clears `active`.

## State file

`~/.claude/aiw-agents-awake.json` (`SB_AGENTS_AWAKE_STATE`), written atomically (temp file in the same dir, then `os.replace`):

```json
{
  "install_checked": true,
  "install_checked_at": 1795000000.0,
  "active": {
    "pid": 12345,
    "started_at": 1795000000.0,
    "ends_at": 1795003600.0,
    "seconds": 3600,
    "tool": "caffeinate"
  }
}
```

`active` is absent when nothing is running. The tool runs in its own session, so it outlives the dash; any dash (or a later one) reads the same file and shows the countdown or turns it off.

## Test plan

Backend (`tests/sb-agents/test_awake.py`, step 1, registered in `unit.test.ts`):

- `parse_duration`: every accepted form, junk (`abc`, `1h1h`, `-2h`, `two hours`, …), the 1-minute and 7-day limits.
- `format_remaining` boundaries and `MENU_DURATIONS`.
- Tool choice with a fake `which` and patched `sys.platform`: macOS, systemd, elogind, GNOME, none, `SB_AGENTS_AWAKE_BIN`.
- Install command per package manager, root vs. sudo, no manager, macOS. `install_tool` with a fake `run`: no passwordless sudo runs only `sudo -n true`; with it runs `sudo -n <cmd>`; failures report the last stderr line; `install_checked` is recorded.
- `first_run_check` marks only when the tool is present.
- State file: missing / corrupt / non-dict, atomic round trip, stale pid cleared, reused pid rejected, unreadable command line trusted.
- `start` / `status` / `stop` / replace / expiry with a fake tool script via `SB_AGENTS_AWAKE_BIN`. Never the real caffeinate, sudo or a package manager; the real state file is checked untouched.

Dash (`tests/sb-agents/test_dash_awake.py`, step 3): button left of the clock with a gap, hidden when narrow, active label, click opens the menu, → from the last tab then Enter opens it, menu entries (Turn off only when active), entries call `start` with the right seconds (mocked), custom input accepts `90m` / `2h30m` and rejects junk, Esc closes, first-run prompt only when the tool is missing and only once. Frame check at 80 and 120 columns.

## Status — 2026-11-27 — step 1: design and awake backend

Done:

- Wrote this plan doc.
- Added `scripts/sb-agents-awake.py` with the API above.
- Added `tests/sb-agents/test_awake.py` (36 tests) and registered it in `tests/sb-agents/unit.test.ts`, plus a `py_compile` check for the new script.

Verified:

- `python3 -W error::ResourceWarning tests/sb-agents/test_awake.py`: 36 tests OK, 1 skipped (`_process_args` against a live pid skips when `ps` cannot run, as in the Bash sandbox).
- `npx vitest run --project sb-agents -t awake`: 2 passed.
- No test touched `~/.claude/aiw-agents-awake.json`.

For step 2:

- Load the backend in the dash next to `_jira` / `_docker`: `_awake_spec = importlib.util.spec_from_file_location("awake", SCRIPT_DIR / "sb-agents-awake.py")`.
- `_process_args` runs `ps` on macOS, so cache `status()` for about a second as planned; never call it per frame.
- `start()` registers the launched `Popen` in `_CHILDREN` so the dash reaps it; no extra handling needed.
- In the Bash sandbox `ps` is blocked; `pid_matches` then trusts a live pid, so tests still work there.

## Status — 2026-11-27 — step 2: awake button and menu in the dash

Done (all in `scripts/sb-agents-dash.py`; logic stays in the backend):

- Loads `sb-agents-awake.py` as `_awake`. New method group after `_input_prompt`: `_awake_state` (status cached 1 s), `_awake_label`, `_draw_awake_button`, `_awake_start` / `_awake_stop` / `_awake_custom`, `_awake_menu`, `_start_awake_first_run`, `_poll_awake`.
- Button: padded chip, `☕ Stay Awake` (reverse+dim) or `☕ Stay Awake 3h12m` (reverse+bold green), reverse+bold+underline when focused. Drawn two spaces left of the clock on row 0; dropped when it does not fit (`bx <= tab end + 2`) and in zombie mode. Span in `_awake_span`, reset each `draw`.
- Keys: → on the last tab (Docker) moves focus to the button; Enter / Space opens the menu; ← goes back to the Docker tab; ↓ / `j` leaves like the tab strip; Esc / `q` clear; any other key clears and falls through; `1`–`4`, `[`, `]` clear it. All reads of the new attributes use `getattr`, because `unit.test.ts` calls `_handle_key` on a `SimpleNamespace`.
- Mouse: left click on the span (row 0) opens the menu, checked before the tab spans.
- Menu (`_menu_frame` / `_menu_mouse`): 1–48 hours, `Custom…`, `Turn off` while active. ↑/↓/`j`/`k`, Enter, `1`–`7`, click, Esc / `q`. Custom uses `_edit_text(..., hint=<error>)` and re-prompts with the `parse_duration` error shown next to the label; Esc returns to the menu. A missing tool shows the install hint under the title.
- First run: `__init__` starts a daemon thread running `first_run_check()`. On the idle tick `_poll_awake` shows a `_confirm` y/n modal when installable (install runs in a thread, result goes to `flash_msg`), or just flashes `plan.hint` when not. Never installs without a yes.

Verified:

- `test_dash_clock`, `test_dash_tab_focus`, `test_dash_editor_flicker`, `test_dash_docker`, `test_dash_jira`, `test_dash_prs`, `test_dash_groups`, `test_awake`: all OK.
- `npx vitest run --project sb-agents`: 212 passed, 6 failed. The 6 are the sandbox, not this change: tmux socket "Operation not permitted" (devin, attach), "out of pty devices" (editor copy), local port bind denied (Jira client, SGR mouse, Jira frames).
- A throwaway script checked: label idle / active / too narrow, → then Enter then ← then Esc focus flow, click hit and miss, menu pick by arrows, by `7`, `q`, and Custom with bad then good input.
- Not checked in a real terminal (no pty in the sandbox): glyph widths are plain ASCII, but the frame has not been looked at.

For step 3:

- Run the tests with `SB_AGENTS_AWAKE_STATE` pointing at a temp file: `Dashboard.__init__` starts the first-run thread, which can write `install_checked` to the real state file. Add that env line to `unit.test.ts` (it already sets other `SB_AGENTS_*` paths).
- Menu hooks to mock: `_awake.start`, `_awake.status`, `_awake.find_tool`, `d._menu_frame`, `d._getch`, `d._edit_text`. The frame is `rows=17, cols=58`.
- Not yet covered: `Turn off` entry, the first-run modal path (`_poll_awake` with `_awake_first` set), the help overlay and README key lists.

## Status — 2026-11-27 — step 3: UI tests, docs and frame check

Done:

- Added `tests/sb-agents/test_dash_awake.py` (32 tests) and registered it in `unit.test.ts`, which also sets `SB_AGENTS_AWAKE_STATE` to a temp file. The tests cover the button position, gap, label, hiding when narrow, click and arrow-key open, the menu entries and seconds, custom input, Esc, and the first-run prompt. The backend `start` / `stop` are mocked.
- `ht_frames.py` `normalize_frame` now strips `[awake…]` from row 0 next to the clock, so the Jira frame goldens stay unchanged.
- Docs: `docs/reference/sb-agents-code-map.md` (file row, state file, `SB_AGENTS_AWAKE_STATE` / `SB_AGENTS_AWAKE_BIN`) and a `docs/todos/todo-agents-dashboard.md` entry. README and CHANGELOG have no place for this (no feature list, no unreleased section).

Verified:

- Real dash under `ht` (outside the Bash sandbox, temp HOME, fake tool): row 0 reads `… 4:Docker │   [awake] 10:11:25` at 120 and 80 columns; ↑ ↑ ↑ → → → → then Enter opens the menu (1–48 hours, Custom…); Enter on 1 hour shows `[awake 1h00m]` at both widths.
- `npx vitest run --project sb-agents`: 219 passed (outside the sandbox).

For step 4:

- Not covered yet: the `Turn off` path in a real terminal, and the `?` help overlay and footer key lists do not mention the awake button.
- A fake tool that `exec`s `sleep` hides its own name, so `status()` drops it; use a plain `sleep` in fakes.

## Status — 2026-11-27 — step 4: review and verify

Done:

- Reviewed the three feature commits. Found one bug and fixed it: `_awake_focus` stayed set after the window narrowed and hid the button, so Enter opened the menu with no visible focus. `draw` now clears it when no button was drawn.
- Checked and found fine: arrow keys on other tabs (→ only moves to the button from the last tab, and only when the button is drawn), click hit test (`span[0] <= mx < span[1]`), nothing asks to install without a y/n, status is cached 1 s in the draw path, tests use temp state files and fakes.

Verified:

- `py_compile` of the awake, dash and helper scripts: OK.
- `test_dash_awake` (32), `test_awake` (36), `test_dash_clock`, `test_dash_tab_focus`: OK.
- `npx vitest run --project sb-agents` in the sandbox: 213 passed, 6 failed. Same 6 as step 2 (tmux socket, pty, local port bind denied by the sandbox; none touch this feature). Real `~/.claude/aiw-agents-awake.json` was not created.
- Real `caffeinate` smoke test (temp state, `MIN_SECONDS` lowered to 1 so a 5 s run is allowed): `start` → active, `status` → active, `stop` → True, then `status` → inactive and no `caffeinate -dimsu -t 5` process left.

Not verified:

- Linux paths (`systemd-inhibit`, `elogind-inhibit`, `gnome-session-inhibit`, package-manager installs): fake-tool tests only.
- `./sb test` not run.
- The `?` help overlay and footer still do not mention the awake button.

## Status — 2026-12-10 — clearer focus on the button

The focused button was hard to tell from the unfocused one: both were filled chips, white (`reverse+bold+underline`) against grey (`reverse+dim`).

Done:

- Focused, the chip is now filled in cyan (`C_CYAN | reverse | bold`), the focus colour of the tabs and the Models-row buttons, idle or on. The countdown stays in the label, so "on" is still readable.
- A pointer is drawn in the free cell on each side: `▸ ☕ Stay Awake ◂` (`AWAKE_FOCUS_MARKS`, cyan bold). This is what shows the focus under `NO_COLOR`, where the cyan fill is a plain fill.
- The pointers are outside the chip. `_awake_span`, the click target and the tooltip anchor are the same focused or not, and nothing moves when focus arrives.
- `ht_frames.py` `AWAKE_RE` also strips the pointers from row 0.

Verified:

- `test_dash_awake` (38, 4 new: focus colour idle and on, pointers and the gap before the clock, span unchanged by focus, no pointers when unfocused), `test_dash_view_focus`, `test_dash_tab_focus`, `test_dash_clock`: OK.
- Real dashboard under `ht` (130x16, temp root, fake tool): focused row 0 is `▸ ☕ Stay Awake ◂ 00:12:37` with the chip `bold reverse cyan` and both pointers `bold cyan`; unfocused it is the old `dim reverse` chip (`bold reverse green` while on) with blank cells there. With `NO_COLOR=1` the focused chip is `bold reverse` with both pointers.
- `npx vitest run --project sb-agents` in the sandbox: 244 passed, 10 failed, all from the sandbox (no pty devices, tmux socket, local port bind); none name this feature.
- `test_dash_jira_frames.py` outside the sandbox (it uses `AWAKE_RE`): 13 of 14 frames match. `board__80x24__cl2__07-help-p1` differs (`1-20/224` in the golden, `1-20/225` drawn) and fails the same way on a clean copy of `HEAD` (2fa8b397), so the golden was already stale.

Not verified:

- The glyphs in the tmux side panel host in iTerm2. `▸` and `◂` are already drawn elsewhere in the dash (job rows, settings), so the font has them.
