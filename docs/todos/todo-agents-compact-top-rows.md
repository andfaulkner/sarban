# Jobs tab: labels and icons that fold up on a narrow screen

Plan for a chain (`docs/prompts/agents-compact-top-rows-2026-12-17-prompt.md`).
Each chain step is a fresh agent that knows only this doc and its own prompt.

## Goal

The top rows of the `./sb agents` Jobs tab get clearer labels on a wide
screen and fold up on a narrow one (a small terminal, or the dashboard pane
of the tmux side panel). The cog gets the word "Settings", four view chips
get an emoji, and each of them drops its words when the row is too narrow.
The Devin entry of the Models row moves to a row of its own when the Models
row cannot hold it.

## What the user asked for (verbatim)

> In the `./sb agents` jobs tab, display the word "Settings" beside the
> settings cog on the top-right. If the screen/panel/tmux panel gets to small
> to render the entire row, remove the word "Settings" from beside the cog,
> and just show the cog. Do the same thing with `☕ Stay Awake` - remove "Stay
> Awake" if the panel gets too small to hold it.
>
> If the row containing the Claude, effort, mode, etc items gets too small to
> fit, move the Devin entry onto the next row.
>
> In the tab row:
> - Replace "prioritized" with "⭐ prioritized"
> - Replace "≣ flat" with "🫓 flat"
> - Replace "queues" with "📥 queues"
> - Replace "⛓ chains" with "⛓️ chains"
> - If the panel gets too small in the tab row:
>     - replace "⭐ prioritized" with "⭐"
>     - replace "🫓 flat" with "🫓"
>     - replace "📥 queues" with "📥"
>     - replace "⛓️ chainss with "⛓️"

"The tab row" here is the view block: the row of boxes above the Jobs table
(`sort`, `group`, `active`, `prioritized`, `chains`, `flat`, `queues`, `?`,
`save`, `load`).

## Scope

In:

- The cog and Stay Awake buttons on screen row 0 (`dash_awake.py`).
- The four view chips and their narrow form (`_draw_view_block` in
  `dash_draw.py`).
- The Devin entry of the Models row and the row shift it causes.
- Tests, the `?` help rows, `docs/reference/sb-agents-code-map.md`,
  `docs/reference/sb-agents-guide.html`, the `/verify-tui` golden frames.

Out:

- The `⛓ Chains` button on the Models row (`CHAINS_LABEL`), chain header
  rows, the Category column glyph, the legend: they keep the bare `⛓`.
- The other view chips (`sort`, `group`, `active`, `?`, `save`, `load`).
- Any key binding. No key changes.
- The PRs, Jira and Docker tabs, apart from the cog and Stay Awake buttons,
  which are drawn on every tab.
- New on-screen hints, notes or settings.

## Facts checked while planning (2026-12-17, this machine)

- Screen rows are constants in `scripts/sb-agents-dash/prs_fetch.py`:
  `TABS_TOP_Y=0`, `TABS_Y=1`, `TABS_BASE_Y=2`, `MODELS_Y=3`, `MSG_Y=4`,
  `VIEW_TOP_Y=5`, `VIEW_Y=6`, `TABLE_TOP_Y=7`, `HEADER_Y=8`, `SEP_Y=9`,
  `ROWS_Y=10`; `JOBS_LAYOUT = TableLayout(8, 9, 10)`,
  `PLAIN_LAYOUT = TableLayout(5, 6, 7)`. `_layout()` is in `dash_expand.py`.
- Row 0 is drawn in `draw()` (`dash_draw.py`, "Digital 24-hour clock"):
  the clock at the right edge, then `_draw_cog_button(clock_x, x)` and
  `_draw_awake_button(cog_edge, x)` from `dash_awake.py`. `x` is where the
  tabs end. Each button is dropped when it does not fit; the awake button is
  dropped first.
- The Models row is drawn in `draw()` under "Models row": `Claude`, the
  model, effort and mode chips, the rate limits, then `Devin <model>` (only
  when `devin_available()`), then the right-edge buttons `Setup`,
  `⛓ Chains`, `≡`. `_topbar_items` is a tuple of `(x0, x1, action)`.
- The view block is `_draw_view_block(w, sort_name, group_name)`. It sizes
  boxes with `len()`, which is wrong for an emoji (1 char, 2 cells).
- Cell widths, libc `wcwidth` (what ncurses uses) against tmux 3.8 (what the
  side panel host draws):

  | Glyph | libc | tmux | Python `east_asian_width` |
  |-------|------|------|---------------------------|
  | `⭐` U+2B50 | 2 | 2 | W |
  | `🫓` U+1FAD3 | 2 | 2 | W |
  | `📥` U+1F4E5 | 2 | 2 | W |
  | `☕` U+2615 | 2 | 2 | W |
  | `⚙` U+2699 | 1 | 1 | N |
  | `⛓` U+26D3 | 1 | 1 | A |
  | `⛓️` U+26D3 U+FE0F | 1 | **2** | (VS16 is width 0) |

  So `⭐`, `🫓` and `📥` are safe in a plain curses string. `⛓️` is not:
  ncurses counts 1 cell and tmux draws 2, so everything to its right on that
  row sits one cell off, and partial redraws land in the wrong cells. This
  is the known hazard written up in `constants.py` (`CHAIN_CATEGORY_GLYPH`,
  `icon_cell`) and in `.claude/skills/curses-tui/SKILL.md`.
- The Python tests are plain scripts: `python3 tests/sb-agents/test_x.py`.
  Each is registered in a `tests/sb-agents/*.test.ts` file (most in
  `unit.test.ts`); `npx vitest run --project sb-agents` runs them all.
  Tests that need a PTY (`integration_*.py`, `verify_tui.py`) do not run
  inside the Bash sandbox.

## Assumptions

Choices made without asking. A step that finds one of them wrong says so in
its status section and picks the nearest thing that works.

1. **Order on row 0.** As the row gets narrower, the first of these that
   fits between the tabs and the clock is drawn:
   1. `⚙ Settings` and `☕ Stay Awake` (with the countdown when it is on)
   2. `⚙` and `☕ Stay Awake` (with the countdown)
   3. `⚙` and `☕` (with the countdown when it is on)
   4. `⚙` and `☕`, no countdown (the green fill still says it is on)
   5. `⚙` alone
   6. neither

   "Settings" goes first because the cog says the same thing. Levels 5 and 6
   are today's behaviour.
2. **View chips fold together.** When every box of the view block (all eight
   left boxes and both right boxes) fits with full labels, the four chips
   show `⭐ prioritized`, `⛓️ chains`, `🫓 flat` / `🫓 grouped`, `📥 queues`.
   When they do not all fit, all four show only their emoji. After that the
   rules that exist today still apply (right boxes shrink, left boxes are
   dropped from the end).
3. **The flat chip.** Today it reads `≣ flat` when flat view is on and
   `≣ grouped` when it is off. Both get `🫓`. Folded, it is `🫓` either way;
   it is lit (reverse video) when flat view is on, as today.
4. **`⛓️` is drawn out of band.** See "The chain emoji" below. If that
   cannot be made to hold, the chip keeps the bare `⛓` and the step says so.
5. **When Devin moves down.** Devin stays on the Models row only when it
   fits whole and costs the row no right-edge button. Otherwise it is drawn
   on a new row right under the Models row, and everything below moves down
   one row. With Devin off or not installed nothing changes.
6. **Arrow keys.** Devin keeps its place in the Models row's ← / → order
   (after the mode chip, before the right-edge buttons) whichever row it is
   drawn on. ↑ / ↓ treat the Models row and the Devin row as one row.
7. **Help rows.** The `?` help names the chips `click ⭐ prioritized`,
   `click 🫓 grouped/flat`, `click 📥 queues` and `click ⛓ chains` (bare
   `⛓`: the help is a plain curses string, where `⛓️` would drift).

## Repos and branches

Only the Sarban workspace repo, on its current branch (`main`). No worktree.
No child repo under `repos/` changes. Do not push. No PR.

## Commit format

```
type(scope): description
```

For example `feat(sb-agents): fold the Settings and Stay Awake labels on a narrow row`.
Lines under 100 characters. No `Co-Authored-By` or other trailers. One
commit per logical change. Name the files on both commands:
`git add -- <files>` then `git commit -m "…" -- <files>`. Never
`git add -A`, `git add .`, `git commit -a` or a bare `git commit`: other
jobs share this working tree. If a file holds another job's uncommitted
changes as well as yours, leave it uncommitted and say so. Never squash and
never `git stash`.

## Design

Read `docs/reference/sb-agents-code-map.md` ("Dashboard parts" first) and
`.claude/skills/curses-tui/SKILL.md` before editing. A part file is not a
module, has no imports of its own, and must stay at most 1000 lines
(`tests/sb-agents/test_dash_parts.py`).

### 1. Row 0: `⚙ Settings` and `☕ Stay Awake` (`dash_awake.py`, `dash_draw.py`)

- Add a module-level pure function in `dash_awake.py`, for example
  `top_right_labels(room, awake_on, countdown)`, that returns the cog label
  and the awake label (or `None` for a button that is dropped) for the room
  between the tabs and the clock, by the six levels of Assumption 1. Use
  `display_width`, never `len`.
- Labels: cog ` ⚙ Settings ` / ` ⚙ `; awake ` ☕ Stay Awake ` /
  ` ☕ Stay Awake 3h12m ` / ` ☕ 3h12m ` / ` ☕ `. Keep `COG_LABEL` as the
  short form and add a name for the long one. The countdown text is
  `_awake.format_remaining(...)`, as today.
- Keep today's spacing: two blank cells between the tabs and the first
  button, between the buttons, and between the cog and the clock. The focus
  marks (`BUTTON_FOCUS_MARKS`) go in the blank cell on each side.
- `_draw_cog_button` and `_draw_awake_button` draw the labels the function
  picked. `_cog_span` / `_awake_span` cover the label that is drawn, so the
  click target and the focus follow it. Colours and attributes stay as they
  are.
- This row is drawn on every tab and in the zombie view, so it folds the
  same way everywhere.
- `tests/sb-agents/ht_frames.py` line 139 has a regex for this row
  (`☕ Stay Awake … ⚙`): update it for `⚙ Settings` and the folded forms.

### 2. View chips (`dash_draw.py`, `constants.py` or `editor_text.py`)

- In `_draw_view_block` replace every `len(prefix)` / `len(value)` used for
  layout with a cell count. Add one helper, for example `glyph_cells(s)`:
  `display_width(s)`, plus one for each N- or A-class character that is
  followed by VS16 (so `⛓️` counts 2).
- New chip definitions, in today's order:
  `active`, `⭐ prioritized`, `⛓️ chains`, `🫓 flat` / `🫓 grouped`,
  `📥 queues`, `?`. The emoji is the prefix and the word is the value.
- Build the row twice at most: first with full labels; if any left box or
  right box would be shrunk or dropped, build it again with the four chips
  as emoji only (prefix = the emoji, value empty, no trailing space inside
  the box beyond the usual one each side). Then apply today's rules.
- An unlit chip draws its prefix dim and its value plain; a lit chip is
  reverse and bold; a focused chip is cyan (reverse too when lit). Keep
  that. `_view_items` stays `(x0, x1, action)` in screen order.
- `FLAT_ON_LABEL` / `FLAT_OFF_LABEL` in `dash_init.py` are not drawn any
  more (`_flat_span` is always `None`). Leave them unless a test reads them.

#### The chain emoji

`⛓️` must never be passed to `addstr` (see the table above). Draw it like
this:

1. In ncurses the chip holds two blank cells where the emoji goes, with the
   chip's attribute. So ncurses' idea of the row and the real row agree.
2. After `self.scr.refresh()` at the end of `draw()` (only when `flush` is
   true), write the emoji straight to the terminal: save the cursor
   (`\x1b7`), move to the cell (`\x1b[<y+1>;<x+1>H`), set the attribute
   (reverse for a lit chip, the focus colour for a focused one), write
   `⛓️`, reset the attribute (`\x1b[0m`), restore the cursor (`\x1b8`).
   Write with `os.write(1, …)` or the stream the dashboard already uses for
   raw escapes (`_wheel_keys` in `dash_init.py` is the precedent); flush it.
3. Keep it small and general: `draw()` collects a list of
   `(y, x, text, attr)` overlays while it draws, and one method writes them
   after the refresh. Nothing else uses it yet.
4. Never write an overlay when the screen is not a terminal (`--render`,
   `--render-json`, the fake screens the unit tests use): guard it so those
   paths write nothing to fd 1. In a unit test, check the overlay list, not
   the bytes.
5. A modal box drawn over the dashboard calls `draw(flush=False)`, so no
   overlay is written while it is open. That is intended: the emoji must
   never be painted over a modal. When the modal closes, the next `draw()`
   puts it back.

Checks for this (the real panel host, see "Checking in a terminal"):
the emoji shows; the boxes right of it are not shifted (the `save` / `load`
boxes still end in the column where the `≡` button ends); moving the focus
along the row with ← / → and toggling each chip leaves no stray or doubled
characters; opening and closing the `?` legend and the Settings menu leaves
the emoji in place; resizing the pane redraws it.

**Fallback.** If the overlay cannot pass those checks after a real try, use
the bare `⛓` (one cell, plain curses) for the chains chip in both forms,
remove the overlay code, and write under Status what failed. Do not ship a
row that drifts.

### 3. Devin on its own row (`prs_fetch.py`, `dash_expand.py`, `dash_draw.py`, `dash_input.py`, `dash_keys_mouse.py`, `dash_setup.py`)

- Work out the Models row before drawing anything. Split the "Models row"
  block of `draw()` into (a) a method that gathers what the row holds (the
  Claude chips, the rate-limit segments, the Devin name and colour, which
  right-edge buttons are wanted) and (b) the drawing. The getters
  (`_get_model`, `_get_effort`, `_get_rate_limits`, `_get_devin_model`) are
  called once per `draw()`, as today.
- A module-level pure function decides the wrap, for example
  `devin_wraps(w, claude_end, devin_cells, right_buttons)`:
  - `claude_end` is the x after the rate limits; the Devin entry needs
    `3 + len("Devin ") + cells(name)` more.
  - `fit(rx)` is the set of right-edge buttons today's rules draw when the
    left content ends at `rx` (`≡` when `mx0 > rx + 2`, then `⛓ Chains`
    when `cx0 > rx + 2`, then Setup by `_draw_setup_button`'s rule).
  - Devin stays on the Models row when `claude_end + devin_cells <= w - 1`
    and `fit(claude_end + devin_cells) == fit(claude_end)`. Otherwise it
    wraps.
- `Dashboard` gets one number, for example `_models_extra` (0 or 1; class
  default 0), set at the top of `draw()` before `_layout()` is read, and 0
  whenever the Models row is not drawn (`self.tab != TAB_JOBS`) or Devin is
  not shown. Keys and clicks between two draws read the value the last draw
  set.
- Everything under the Models row moves down by `_models_extra`:
  - `_layout()` returns the layout shifted by it. Return the `JOBS_LAYOUT` /
    `PLAIN_LAYOUT` objects themselves when it is 0, so tests that compare
    them still pass. Replace the two `lay is JOBS_LAYOUT` checks
    (`dash_draw.py`, `dash_keys_mouse.py`) with a check that does not depend
    on identity (a small method such as `_has_view_block()`).
  - One helper, for example `_row_y(y)`, returns `y + _models_extra` for a
    row below `MODELS_Y`. Use it for `MSG_Y`, `VIEW_TOP_Y`, `VIEW_Y` and
    `TABLE_TOP_Y` in `draw()`, `_draw_view_block`, the view-block click test
    and the `my < MSG_Y` test in `dash_keys_mouse.py`, and the tooltip
    anchor in `dash_input.py`. `dash_jira_modal.py` uses `MSG_Y` on the Jira
    tab only, where the shift is always 0: leave it.
  - The "Terminal too small" check already uses `lay.rows_y`.
- The Devin row is `MODELS_Y + 1`: `Devin ` dim at x = 1, then the model
  name with today's colour, nothing else on the row.
- `_topbar_items` keeps its shape and order. Add a parallel record of the
  row each item is on (for example `_topbar_rows`, or one attribute
  `_devin_row`). Use it where the code assumes `MODELS_Y` for a topbar item:
  the focus highlight in `draw()` (`instr(MODELS_Y, …)`), the click loop in
  `dash_keys_mouse.py` (`my == MODELS_Y`), `_tooltip_text` and
  `_tooltip_anchor` in `dash_input.py`. A click on the Devin row outside the
  Devin entry does nothing.
- `_row_stops("topbar")` keeps returning every topbar item, so ↑ / ↓ and
  ← / → work without change (Assumption 6).
- Mouse: check `_right_click` and the wheel code in `dash_keys_mouse.py` for
  any other test on a fixed row number, and shift it the same way.

### 4. Words, docs and goldens

- `dash_help_prompts.py`: rename the four key labels as in Assumption 7 and
  fix the texts that name a chip. Keys stay at most 21 cells.
  `tests/sb-agents/test_dash_help_search.py` names these labels:
  update it. `test_every_real_label_parses_to_named_keys` must still pass.
- `docs/reference/sb-agents-code-map.md`: the rows that name `☕ Stay Awake`,
  the `≣ flat` chip, the `⛓ chains` chip and the `queues` chip; add the
  folding rules, the overlay and the Devin row in the rows they belong to
  (keep-awake, flat view, the runtime-state paragraph, "Devin on / off").
- `docs/reference/sb-agents-guide.html`: where it shows or names these
  buttons and chips.
- `.claude/skills/curses-tui/SKILL.md`: one or two lines on the overlay as
  the way to show an N-class glyph with VS16, next to the rule that forbids
  it in a curses string. (If the sandbox refuses the write to
  `.claude/skills`, run that one edit outside the sandbox.)
- Golden frames: `python3 tests/sb-agents/verify_tui.py` at 80, 120 and 200
  columns. Read every changed cell, confirm it is one of the changes in this
  plan, then update the goldens in a commit of their own
  (`.claude/skills/verify-tui/SKILL.md` says how).

## Checking in a terminal

Unit tests with a fake screen do not prove a curses change. Each step that
changes drawing also looks at the real dashboard:

- Headless, with `ht` (`/opt/homebrew/bin/ht`): drive the real curses UI,
  not `--render` (a different draw path). `tests/sb-agents/verify_tui.py`
  and `tests/sb-agents/ht_frames.py` show how to start it on a temp root so
  no real state is touched. Keys go as `<Down>`, `<Left>` and so on.
- The user's real setup is the tmux side panel host. Check there too, on a
  **private socket** (`SB_AGENTS_PANEL_SOCKET=sb-panel-test-<something>`),
  never on `sb-agents-ui` and never against the user's running dashboard.
  `tests/sb-agents/integration_saved_views.py` and `integration_panel.py`
  show how to start the dashboard in the host on a private socket, type
  keys into the tmux client and read the pane (`tmux capture-pane -p`).
  Use a temp `HOME`, `SB_AGENTS_DASH_PREFS` and a temp jobs root as those
  tests do. Kill the private tmux server when done.
- Widths to look at: 200, 120, 100, 80 and 60 columns, and a pane resized
  while the dashboard runs.
- These need a PTY and a tmux socket: run them with the Bash sandbox
  disabled. Bound every such command so a hang cannot freeze the step, for
  example `perl -e 'alarm 300; exec @ARGV' <command>`.
- Never run the real install (`./sb agents-install` without `--bin-dir`),
  never start a real job, never touch `~/.claude/jobs`.

## Steps

### Step 1: Row 0, `⚙ Settings` and `☕ Stay Awake`

Delivers Design 1.

Checks:

```bash
python3 tests/sb-agents/test_dash_awake.py
python3 tests/sb-agents/test_dash_tab_focus.py
python3 tests/sb-agents/test_dash_view_focus.py
python3 tests/sb-agents/test_stuck_answers.py
python3 tests/sb-agents/test_dash_branch_modal.py
python3 tests/sb-agents/test_dash_parts.py
```

New tests (in `test_dash_awake.py`): each of the six levels at a width that
gives it, with the awake button off and on; the spans match the drawn
labels; a click on the short cog opens Settings; the focus marks sit beside
the short forms. Then look at the real dashboard at 200, 120, 100, 80 and 60
columns ("Checking in a terminal").

Leaves committed: the code, the tests, the `ht_frames.py` regex.

### Step 2: View chips, emoji and folded form

Delivers Design 2, the chain emoji overlay included, and the help labels of
Design 4.

Checks:

```bash
python3 tests/sb-agents/test_dash_view_focus.py
python3 tests/sb-agents/test_dash_saved_views.py
python3 tests/sb-agents/test_dash_chain_entry.py
python3 tests/sb-agents/test_dash_groups.py
python3 tests/sb-agents/test_dash_group_picker.py
python3 tests/sb-agents/test_dash_hide_done.py
python3 tests/sb-agents/test_dash_help_search.py
python3 tests/sb-agents/test_dash_parts.py
```

New tests (a new `test_dash_view_chips.py`, registered in
`tests/sb-agents/unit.test.ts` the way its neighbours are, or added to
`test_dash_view_focus.py`): full labels at a width where everything fits;
emoji only at a width where it does not; boxes sized in cells (the box
right of an emoji chip starts 3 cells after that chip's box ends, as
between any two boxes); `_view_items` spans and click targets in both
forms; the lit and focused attributes; the overlay list holds the chain
emoji at the right cell and is empty when the chains chip is not drawn;
nothing is written to fd 1 on a fake screen. Then the terminal checks under
"The chain emoji", in the panel host on a private socket.

`tests/sb-agents/integration_saved_views.py` finds view chips by their text
at a fixed width: run it (sandbox disabled, bounded) and fix it if the new
labels or the folded form break it.

Leaves committed: the code, the tests, the help labels. Under Status, say
whether the overlay or the fallback shipped.

### Step 3: Devin on its own row

Delivers Design 3.

Checks:

```bash
python3 tests/sb-agents/test_dash_devin_off.py
python3 tests/sb-agents/test_dash_job_mode.py
python3 tests/sb-agents/test_dash_chain_entry.py
python3 tests/sb-agents/test_dash_setup.py
python3 tests/sb-agents/test_dash_actions_menu.py
python3 tests/sb-agents/test_dash_view_focus.py
python3 tests/sb-agents/test_dash_nav.py
python3 tests/sb-agents/test_dash_panel.py
python3 tests/sb-agents/test_dash_parts.py
```

New tests (a new `test_dash_devin_row.py`, registered in `unit.test.ts`, or
added to `test_dash_devin_off.py`): the pure wrap function at its edges;
wide screen, Devin on the Models row and every row where it is today; narrow
screen, Devin on `MODELS_Y + 1`, the view block, header and first job row
each one row lower, the right-edge buttons back on the Models row; Devin
off, no shift at any width; a click on the Devin entry on its own row opens
the Devin model picker; a click on a view chip and on a job row hits the
right thing when shifted; ← / → reach Devin; the tooltip anchor is on the
Devin row; the zombie view and the PRs tab are not shifted wrongly. Then
look at the real dashboard with Devin shown (`SB_DEVIN=1` if the `devin`
CLI is not installed; check how `devin_available()` reads it) at 200, 120,
100 and 80 columns, and resize across the point where Devin moves.

Leaves committed: the code and the tests.

### Step 4: Whole feature check, docs and goldens

1. Compare the code with every item of "What the user asked for" and with
   the Assumptions. Fix small gaps; write larger ones under Status.
2. Run everything:

   ```bash
   bash -n scripts/sb-agents
   python3 -m py_compile scripts/sb-agents-dash.py scripts/sb-agents-dash/*.py
   npx vitest run --project sb-agents
   ```

   Run the Vitest project with the Bash sandbox disabled (several suites
   need a PTY or tmux) and in the background with a bound, since it runs for
   many minutes. A failure that is not from this feature: confirm it fails
   the same way on the commit before step 1 (`git stash` is not allowed;
   use `git archive <commit> | tar -x -C <temp dir>` and run it there), then
   list it under Status and leave it.
3. `python3 tests/sb-agents/verify_tui.py` (sandbox disabled): read the
   changed cells, confirm each is this feature, update the goldens in their
   own commit.
4. The panel-host walk-through of "Checking in a terminal" at 200, 120, 100,
   80 and 60 columns, with Devin shown: row 0 folds in the order of
   Assumption 1, the chips fold together, Devin moves down, nothing drifts,
   clicks land.
5. Docs of Design 4: code map, guide, curses-tui skill.
6. Write the final status: what works, what does not, what was assumed.

Leaves committed: fixes, goldens (own commit), docs (own commit), this doc.

## Risks

- **Emoji width.** A terminal that disagrees with libc about a width shifts
  the row. `⭐`, `🫓`, `📥` agree here (table above). If one of them drifts
  in the panel host anyway, draw it through the overlay too, with two blank
  cells under it.
- **The overlay goes stale.** ncurses repaints the two blank cells whenever
  their attribute changes, which wipes the emoji until the next `draw()`
  writes it again. If a path redraws the main screen without going through
  `draw(flush=True)` and leaves the chip blank, write the overlays there as
  well. If it cannot be made reliable, take the fallback.
- **A row number used somewhere else.** A fixed row constant missed in the
  shift shows up as a click one row off, only when Devin has wrapped. Grep
  for every use of `MSG_Y`, `VIEW_TOP_Y`, `VIEW_Y`, `TABLE_TOP_Y`,
  `HEADER_Y`, `SEP_Y`, `ROWS_Y`, `JOBS_LAYOUT` and `PLAIN_LAYOUT` in
  `scripts/sb-agents-dash/` and test clicks in the shifted state.
- **Tests that pin a width.** Unit tests with a fake screen of a fixed
  width, and the `ht` and tmux tests, may now see folded labels or a shifted
  row. Fix the test to the new behaviour; do not widen the feature's rules
  to keep an old assertion.
- **Other jobs in this working tree.** Another job may edit the same
  dashboard files. Before editing, `git status` and `git log -5` on the
  files; commit only your own files; if a file has someone else's
  uncommitted edits, do not commit it and say so.
- **The user's live dashboard.** It runs this code from the checkout and
  shows a "restart" chip when the code on disk changes. Do not restart it,
  and never drive it: use a private tmux socket and temp state.
- **A step that cannot finish.** Commit what is done and checked, write what
  is left under Status, and end with a `result:` line that says so.

## Status


## Status — 2026-12-17 — step 1: Row 0, `⚙ Settings` and `☕ Stay Awake`

Done.

- `dash_awake.py`: module-level `top_right_labels(room, awake_on, countdown)`
  (room = `clock_x - tabs_end`, widths by `display_width`) picks the labels
  by the six levels of Assumption 1. Labels are module constants
  `COG_LABEL` (` ⚙ `), `COG_SETTINGS_LABEL` (` ⚙ Settings `),
  `AWAKE_IDLE_LABEL`, `AWAKE_ICON_LABEL` (` ☕ `), mirrored on the mixin.
  `_draw_top_right(clock_x, tabs_end)` reads the awake state once and calls
  `_draw_cog_button(clock_x, label)` and `_draw_awake_button(right_x, label,
  on)`; they no longer decide fit themselves. `_awake_label` is gone (only
  the old draw code used it). Spacing, colours and focus marks unchanged.
- `dash_draw.py`: the clock block calls `_draw_top_right`.
- `ht_frames.py`: `AWAKE_RE` accepts every folded form, the cog alone
  included.
- `test_dash_awake.py`: `TopRightLevelTests` (six levels off and on, the
  exact room where each level starts, drawn labels = spans, clicks on the
  short and long cog and the short awake button, focus marks beside the
  short forms and the long cog). The old header helper now draws the cog
  too, as `draw()` does, so the focus-order tests now pass through the cog.
- Thresholds with the four tabs (room = w − 54): keep-awake off, level 1 at
  ≥ 88 columns, 2 at 79–87, 3/4 (same labels when off) at 68–78, 5 at
  62–67, 6 below 62. On (`3h12m`): 1 at ≥ 94, 2 at 85–93, 3 at 74–84, 4 at
  68–73, 5 at 62–67.
- Checked: the six Step 1 test scripts pass; `py_compile` of the parts.
  Real dashboard under `ht` (temp root, temp HOME, fake keep-awake process
  for "on") at 200, 120, 100, 80, 60 and also 76, 72, 64 columns: 200/120/100
  show `☕ Stay Awake [3h12m]  ⚙ Settings`; 80 shows `☕ Stay Awake  ⚙` (off)
  and `☕ 3h12m  ⚙` (on); 72 shows `☕  ⚙`; 64 shows `⚙` alone; 60 shows only
  the clock. Not checked in the tmux panel host (Step 4 does that walk).
- Note for later steps: the code and test edits were committed in five
  pieces (`dfffac74` … `0861c5db`) by something else in the shared tree
  while this step was still working; the content is this step's and HEAD
  matched the tested working copy.

## Status — 2026-12-17 — step 2: View chips, emoji and folded form

Done. **The overlay shipped** (not the fallback): `⛓️` is never passed to
`addstr`.

- `editor_text.py`: `glyph_cells(s)`, which is `display_width` plus one for
  each width-1 character followed by VS16 (`⛓️` = 2).
- `dash_draw.py`: the layout is a module-level pure function,
  `view_block_boxes(rule_len, sort, group, flat_value)`, which returns
  `(placed, folded)`. It tries full labels first. If any left or right box
  would be dropped or shrunk, it builds the row again with the four chips
  folded (`VIEW_CHIP_EMOJI`: `⭐`, `⛓️`, `🫓`, `📥`), then applies today's
  rules. Every box is sized with `glyph_cells`. `_draw_view_block` draws
  what that returns, with the same attributes as before.
- Overlay: `OVERLAY_GLYPHS = ("⛓️",)`. Curses gets two blank cells with the
  chip's attribute (`_curses_text`). `_overlay(y, x, text, attr)` adds an
  entry to `self._overlays`, which `draw()` resets.
  `_write_overlays()` runs after `scr.refresh()` only when `flush` is true.
  It writes `ESC 7`, CUP, the SGR from `overlay_sgr(attr)`, the glyph,
  `ESC[0m` and `ESC 8` with `os.write(1, …)`. It writes only when
  `_overlay_tty` is true. That flag defaults to False and is set in
  `__init__` from `os.isatty(1)`, so fake screens and `--render` write
  nothing.
- Help labels (Assumption 7): `click ⭐ prioritized`, `click 🫓 grouped/flat`
  and `click 📥 queues`. `click ⛓ chains` is unchanged.
- Thresholds (sort `date`, group `none`): full labels from 139 columns with
  `grouped` and from 136 with `flat`; with `category` / `category` they start
  at 147 and 144. So toggling flat at 136–138 columns also switches between
  full labels and emoji.
- Tests: new `tests/sb-agents/test_dash_view_chips.py` (23 tests, registered
  in `unit.test.ts`). Three existing tests needed changes for the new
  behaviour: `test_dash_chain_entry` (the folded chip has no "chains" text),
  `test_dash_hide_done` (the folded `⭐` chip now fits at 100 columns: its
  test now sets `prioritize` off) and `test_dash_jira` (every box fits at
  its width now).
- Checked: the Step 2 check list, `test_dash_view_chips`, `test_dash_jira`
  and `test_dash_awake` pass, and `py_compile` passes on all parts.
  `integration_saved_views.py`: ALL PASS (sandbox off). Outside the sandbox,
  `test_dash_devin`, `test_dash_editor_copy`, `test_dash_jira_frames` and
  `test_dash_sgr_mouse` pass. `test_dash_sort_picker` and `test_dash_tooltip`
  also fail on `dfa07e68` (before this step), the same way: not this
  feature.
- Panel host (private socket, temp HOME and root, a throwaway script based on
  `integration_saved_views.Dash`) at 200, 120, 100, 80 and 60 columns. Every
  check passed: 200, 120 and 100 in one run, then 80 and 60 in a second run,
  after the script was fixed. It had expected the chains chip at 80 columns,
  where today's rules drop it:
  - Full labels at 200. Emoji only at 120 and 100. At 80 and 60 the chips are
    dropped by today's rules.
  - The last right box ends in the `≡` column at every width and after every
    action.
  - Every `│` on the view row sits under a `╭` / `╮`.
  - `⛓️` appears exactly once: through ← / → across the whole row and after
    clicking each chip on and off.
  - Its SGR in `capture-pane -e` matches the chip: dim when unlit, cyan when
    focused, cyan and reverse when lit and focused.
  - The `?` legend (full screen) shows no `⛓️`. In the Settings box the chip
    is covered and nothing shows through. The emoji is back after both
    close.
  - Resizing the window to 100, 139, 160 and 85 columns while the dashboard
    runs redraws it in the right place.
- Not done here: the `/verify-tui` goldens will now differ on the view row
  (emoji and folded chips). Step 4 updates them. Docs (code map, guide,
  curses-tui skill) are also Step 4.
- Note: as in step 1, something in the shared tree committed most of this
  step's edits as soon as they were made (`64266739` … `88d82f5f`). The
  content is this step's, and HEAD matches the tested working copy.

## Status — 2026-12-17 — step 3: Devin on its own row

Done.

- `dash_draw.py`: two module-level pure functions. `models_row_buttons(w, rx,
  widths)` counts the right-edge buttons (≡, ⛓ Chains, Setup) that today's
  rules draw when the left content ends at `rx`. `devin_wraps(w, claude_end,
  devin_cells, right_buttons)` says whether Devin moves (Assumption 5).
  `_models_row_parts(w)` reads the getters once and returns the chips, the
  rate limits, where they end, Devin `(name, colour)` and `wraps`. `draw()`
  calls it first and sets `self._models_extra` (0 or 1, class default 0 in
  `dash_init.py`) before it reads `_layout()`. It is 0 on any other tab. When
  Devin wraps, the Devin row is `MODELS_Y + 1`: `Devin ` dim at x = 1, then
  the name in today's colour.
- `_topbar_items` keeps its shape and order. The new parallel
  `_topbar_rows` records each item's row. The focus highlight, the click loop
  (`dash_keys_mouse.py`), `_tooltip_text` and `_tooltip_anchor` (through
  the new `_topbar_y(idx)` in `dash_input.py`) use it. A click on the Devin
  row outside Devin does nothing.
- `dash_expand.py`: `_layout()` adds `_models_extra` on the Jobs tab and
  returns `JOBS_LAYOUT` / `PLAIN_LAYOUT` themselves when it is 0. The new
  `_row_y(y)` shifts a row under `MODELS_Y`. The new `_has_view_block()`
  replaces both `lay is JOBS_LAYOUT` checks.
- `_row_y` is used for:
  - `MSG_Y` in `draw()` and the Jira `my < MSG_Y` test (always 0 there);
  - `VIEW_TOP_Y`, `VIEW_Y` and `TABLE_TOP_Y` in `_draw_view_block`, so the
    chain emoji overlay follows the shift;
  - the view-block click test;
  - the view-chip tooltip anchor.
- Uses of the row constants that were left alone, by the grep:
  - `HEADER_Y`, `SEP_Y`, `ROWS_Y` and the layouts are only read through
    `_layout()`.
  - `_right_click`, the wheel, Docker and Jira already use `lay.*`.
  - `dash_jira_modal.py`'s `MSG_Y` is on the Jira tab only.
  - The ≡ right-click stays on `MODELS_Y` (≡ never moves).
- `dash_setup.py`: the new `_setup_button_label()` holds the "is the Setup
  button wanted" rule once. `_draw_setup_button` and the wrap rule both
  use it.
- The zombie view draws the Models row too (`tab == TAB_JOBS`). Its plain
  table therefore moves with the Devin row, and it has no view block.
  Assumption: this is the "not shifted wrongly" case. The PRs, Jira and
  Docker tabs never shift.
- Small fix on the way: the tooltip text of a focused view chip used to read
  its label from the Models row. It now reads the chip's own (shifted) row.
- Tests: the new `tests/sb-agents/test_dash_devin_row.py` (27 tests,
  registered in `unit.test.ts`) covers:
  - the wrap rule at its edges;
  - wide (200, 78): nothing moves;
  - narrow (77, 70): Devin on `MODELS_Y + 1`; the search bar, view block,
    overlay, header and rows each one row lower; ⛓ Chains and ≡ still on
    the Models row;
  - a resize back;
  - Devin off (CLI missing or pref off): no shift from 40 to 200 columns;
  - clicks on Devin, on the Devin row outside it, on the same x on the
    Models row, on a shifted view chip, header and job row, and a
    right-click;
  - ← / → reaching Devin, the focus highlight and the tooltip anchor and
    text on the Devin row;
  - other tabs, the PRs tab draw and the zombie view.
- Two existing tests broke here only because the `devin` CLI is installed on
  this machine, so Devin showed and wrapped at their 60 columns:
  - `test_dash_panel.py`: the header row and `row_y` now read `_layout()`.
  - `test_dash_full_name.py`: its 18-row draw test turns Devin off.
- Checked:
  - Every Step 3 check script passes, plus `test_dash_view_chips`,
    `test_dash_awake` and `test_dash_full_name`.
  - Outside the sandbox, `test_dash_devin`, `test_dash_editor_copy`,
    `test_dash_jira_frames` and `test_dash_sgr_mouse` also pass.
  - `py_compile` passes on every part. `dash_draw.py` is 842 lines.
  - `test_dash_sort_picker`, `test_dash_tooltip` and `test_jira_client`
    fail in the sandbox the same way on `2fbce669`, before this step.
- Real dashboard, in the panel host on a private socket (temp root and HOME,
  `integration_saved_views.Dash`). Resized with `TIOCSWINSZ` + `SIGWINCH`
  to the tmux client.
  - The default fixture (`Claude mode: default   Devin not set`): Devin
    stays on the Models row down to 63 columns and wraps at 62.
  - With a Claude model, effort and Devin model `swe-1.7-lightning`
    (`Claude Opus 5 5[1M]  effort: high  mode: default   Devin SWE-1.7
    Lightning`): at 200 and 120 (and down to 101) Devin is on the Models
    row as before. At 100 and 80 it is on row 4 at x = 1, and Setup,
    ⛓ Chains and ≡ stay on row 3.
  - Moved down one row: the flash line (5), view block (6–8), header (9)
    and rows (11+). The `⛓️` overlay sits in its chip and the boxes line up.
  - Resizing 200 → 90 → 140 → 85 → 120 → 80 moved Devin each time.
  - At 80 columns (wrapped), each click hit the right target:
    - Devin opened the Devin model picker.
    - The sort chip opened "Sort by".
    - `Age` in the shifted header sorted by age ("Sorted by age" on row 5).
    - A job row opened the job.
- Note: as in steps 1 and 2, something in the shared tree committed this
  step's edits as soon as they were made (`1ab6ad56` … `4f4d62a7`). The
  content is this step's, and HEAD matches the tested working copy. I made
  only `e11a0314` (test registration) and this status commit myself.
- Left for Step 4: docs (code map "Devin on / off", runtime-state paragraph)
  and the `/verify-tui` goldens. The goldens run at 80 columns with the
  `devin` shim, so they may now show the Devin row there if the seed's
  Models row is long enough.

## Status — 2026-12-17 — step 4: Whole feature check, docs and goldens

Done. The feature works. **The chain emoji shipped as the overlay**, not the
fallback.

What the user asked for, and how each was checked (panel host = the real
dashboard in the tmux side-panel host on a private socket, temp root and
HOME, Devin CLI installed, Claude model, effort and Devin model set so the
Models row is long; a throwaway script on `integration_saved_views.Dash`):

- **"Settings" beside the cog; only the cog when the row is too small.**
  Works. Panel host: `⚙ Settings` at 200, 120, 100 and 90; `⚙` alone at 80
  and 70; nothing at 60 (below 62 columns, the old rule). Unit tests:
  `TopRightLevelTests` in `test_dash_awake.py`.
- **Same for `☕ Stay Awake`.** Works. `☕ Stay Awake` down to 80, `☕` at 70,
  dropped at 60, in the order of Assumption 1. Same tests.
- **Devin moves to the next row when the Models row is too small.** Works.
  Panel host: Devin on row 3 at 200, 140 and 120; on its own row 4 at 100,
  90, 80, 70 and 60, with Setup, ⛓ Chains and ≡ still on row 3. Job rows move
  from y 12 to 13. A click on Devin on row 4 opens the Devin model picker; a
  click on the shifted sort chip opens Sort by. A resize 200 → 90 → 140 → 70
  → 120 → 60 → 100 moved it each time. Unit tests: `test_dash_devin_row.py`.
- **`⭐ prioritized`, `🫓 flat`, `📥 queues`, `⛓️ chains`, emoji only when the
  tab row is too small.** Works. Full labels at 200 and 140; emoji only at
  120, 100 and 90. At 80 and below today's rules drop chips from the end (80
  keeps `⭐`). In every frame, at every width, the last view box ends in the
  ≡ column. `⛓️` shows exactly once:
  - after a click on `⭐` and after walking the row with →;
  - after the `?` legend and Settings close (it is hidden while they are open).
  Unit tests: `test_dash_view_chips.py`. The flat chip reads `🫓 grouped` /
  `🫓 flat` (Assumption 3).

Fix made in this step (`f5da99b9`, test `7a4e00cf`, doc `3887e6c5`): the
overlay was written to the terminal on every `draw()`. `draw()` runs every
100 ms, so a Jobs tab showing the chains chip never went quiet. `ht send
--wait-idle` then timed out, and five integration suites failed on HEAD
while they pass on `3e882bf0` (the commit before step 1): `panel`,
`queue-chain`, `queue-park`, `queue-unqueue` and `stuck`.
`_write_overlays` now writes the same glyphs again only after a change, a
`draw(flush=False)` (a modal), a resize (`KEY_RESIZE`) or 2 s
(`OVERLAY_REFRESH_SECS`, for screens such as the legend that repaint stdscr
past `draw()`). After the fix all five pass. The full project run went from
412 s to 164 s.

Tests run:

- `bash -n scripts/sb-agents`: OK.
- `python3 -m py_compile scripts/sb-agents-dash.py scripts/sb-agents-dash/*.py`:
  OK. `test_dash_parts.py`: OK. `dash_draw.py` is 861 lines.
- `python3 tests/sb-agents/verify_tui.py`: 16 frames changed, only rows 5–7
  (the view block), as this plan says:
  - 80: `⭐` now fits;
  - 120: the chips fold to emoji;
  - 200: full labels with emoji;
  - box borders line up in all three.
  Updated with `--expect r5-7 --update` (`ff98833a`, goldens only). A
  rerun with no `--expect` gives PASS, 33/33 frames match.
- `npx vitest run --project sb-agents` (sandbox off), three runs:
  - before the fix: 7 failed (the five suites above, `verify-tui`, whose
    goldens were not yet updated, and `SGR mouse decoding`);
  - after it, twice: 277/278 pass. The one failure is `SGR mouse decoding
    unit tests pass` (`test_sgr_click_switches_tabs`, `ht send --wait-idle
    700ms` timed out on the click that opens the Jira tab).
- Each of the five suites alone, after the fix: all pass. On `3e882bf0`
  (a `git archive` copy): all pass.

Not caused by this feature, left as is:

- `test_sgr_click_switches_tabs` is a timing race that was already there.
  The Jira tab has no overlay. Its screen changes twice a second: the clock,
  and "synced Ns ago" a fraction of a second later. The quiet gap is the
  second minus that offset. On `3e882bf0` the shortest gap was 0.71, 0.72,
  0.73 and 0.91 s in four runs, against the 700 ms the test waits for. So
  it passes by a few ms on either version and fails when the machine is
  busy. Alone it passed 5/5 on HEAD, and 12/12 run six at a time. Once,
  right after another full suite, six at a time all failed. The baseline
  full run passed it once.
- On the `git archive` copy, three suites fail only because the copy is not
  a git repo (`new code: restart notice`, `kit groups …`, `bundle mode …`).
  They pass on HEAD.

Docs (Design 4):

- `sb-agents-code-map.md`: the part rows of `dash_draw.py` and
  `dash_awake.py`, "Devin on / off" (the Devin row, `_models_extra`,
  `_row_y`, `_topbar_rows`), the flat-view row (`🫓`), and in the
  runtime-state paragraph the view block folding, the overlay and its write
  rule, the `⛓️ chains` and `📥 queues` chips, and how row 0 folds.
- `sb-agents-guide.html`: one paragraph under "The rows above the table".
  It has no date stamp to bump. The published artifact was not republished
  (not part of this step).
- `curses-tui` SKILL.md (it lives at `.devin/skills/curses-tui/`, linked
  from `.claude/skills/`): the overlay rule next to the VS16 rule.

Notes:

- As in steps 1–3, something in the shared tree committed this step's edits
  as soon as they were made: `d8d69a16`, `4639c17a`, `f8e4f527` (docs, three
  commits, not one), `ff98833a` (goldens, their own commit), `f5da99b9`,
  `7a4e00cf`. I made `3887e6c5` and this status commit. The content is this
  step's.
- Assumption kept: the help rows keep the bare `⛓` (`click ⛓ chains`), as
  Assumption 7 says.
- Not checked: colour of the overlay in the panel host in this step (step 2
  checked its SGR with `capture-pane -e`); nothing in this step changed it.

## Status — 2026-12-17 — follow-up: icons on the save and load boxes

Asked for after the chain was launched, done directly once it finished:

> In the `./sb agents` jobs tab, the save and load buttons above the data
> table should have icons. Save: 💾. Load: ⏏️
>
> Make them only show the icons when the panel size is too small

Done.

- `dash_draw.py`: `VIEW_RIGHT_BOXES` holds the two boxes (emoji, word, key
  hint, action). Full form `💾 save ^S` and `⏏️ load ^L`; folded form `💾`
  and `⏏️`. They fold together with the four chips, by the same rule: full
  labels only when every box of the view block fits (Assumption 2).
- `⏏️` is U+23CF plus VS16, the same width problem as `⛓️` (libc 1 cell,
  tmux 2), so it is in `OVERLAY_GLYPHS` and drawn by the overlay. `💾` is a
  plain wide emoji.
- The folded right boxes are small, so they would have pushed out the group
  box on a narrow row with long names (50 columns, `category` /
  `category`). The space held back for sort + group is now 41 cells as
  before, or what the two boxes really need when that is more.
- New thresholds (sort `date`, group `none`): full labels from 145 columns
  with `grouped` and 142 with `flat` (153 / 150 with `category` /
  `category`). Folded, the two right boxes take 14 cells instead of 24, so a
  narrow row keeps more chips: at 80 columns `⭐` and `⛓️` both show, and
  both right boxes stay down to 56 columns (`💾` alone down to 49).
- Assumption: the `^S` / `^L` hints go when the box folds, like the words.
  The `?` help row for Ctrl-S / Ctrl-L is unchanged.
- Tests: `test_dash_view_chips.py` (the two boxes full and folded, the load
  overlay and its focus attribute, the new widths, sort + group ahead of
  the right boxes) and `test_dash_saved_views.py` (the boxes at the right
  edge in both forms; its row helper now counts cells).
- Checked in the real dashboard, in the panel host on a private socket
  (temp root and HOME): at 187 columns full labels; at 120, 100 and 80 only
  the icons; one `💾` and one `⏏️` on the row at each width, before and
  after the Load box opens and closes; the last box ends in the last
  column and every `│` sits under a box corner. At 100 columns a click on
  `💾` opens the Save picker and a click on `⏏️` opens the Load box.
- `integration_saved_views.py`: ALL PASS. `verify_tui.py`: 20 frames
  changed, all on rows 5–7 (the view block), goldens updated.
- Docs: code map (the saved-views row and the runtime-state paragraph),
  guide, curses-tui skill.
