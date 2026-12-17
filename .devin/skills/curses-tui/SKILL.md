---
name: curses-tui
description: >
  Implementation rules for Python stdlib curses TUIs, distilled from
  scripts/sb-agents-dash.py and its tests. Covers what curses itself gets
  wrong: terminal lifecycle and handoff, byte-at-a-time UTF-8 and escape
  input, bracketed paste, mouse on macOS, flicker-free refresh, cell-width
  clipping, colour pairs, and testing without a TTY. TRIGGER when: editing
  sb-agents-dash.py or sb-agents-attach.py, writing or reviewing any
  `import curses` code, or debugging a curses bug (garbled emoji, dead Esc
  key, flicker, cursor drift, broken terminal after exit, paste handled as
  keystrokes). For layout and UX design use the tui-design skill; this one
  is the curses-specific layer underneath it.
---

# curses TUI (Python stdlib)

Layout, hierarchy and interaction design belong to the `tui-design` skill
(clutter audit, 80x24 floor, `NO_COLOR`). This skill is the layer under it:
the ncurses behaviours that are not in the Python docs and that the agents
dashboard learned by breaking. Reference implementation:
`scripts/sb-agents-dash.py` (`Dashboard` class) and `tests/sb-agents/test_dash_*.py`.
The dashboard's code is in `scripts/sb-agents-dash/`; the entry file only loads those parts.

## Lifecycle

- Enter through `curses.wrapper(main)`. Set `os.environ.setdefault("ESCDELAY", "25")`
  *before* calling it: the 1000 ms default makes Esc feel dead and swallows
  Esc-then-key. 25 ms still catches terminal-emitted bursts (alt-arrows).
- Refuse to start without a TTY (`sys.stdin.isatty()`), and give scripts a
  plain mode instead (`--render` / `--render-json` in the dashboard). Pure
  row/format functions stay module-level so the plain mode and the tests
  share them with the curses view.
- Reset `signal.signal(SIGINT, default_int_handler)` before `wrapper`: a
  parent that ignores SIGINT leaves Python with `SIG_IGN` and Ctrl-C vanishes.
  Catch `KeyboardInterrupt` *outside* `wrapper` (the terminal is already
  restored there) and exit 130. Inside the loop, `getch() == 3` (raw ETX,
  when the tty is not generating SIGINT) must also raise `KeyboardInterrupt`
  so Ctrl-C reaches the quit prompt instead of being swallowed.
- Handoff to an editor, shell or attach session:
  `curses.def_prog_mode(); curses.endwin(); subprocess.run(...); curses.reset_prog_mode()`
  then re-apply everything `wrapper` set only once — `keypad(True)`,
  `curs_set(0)`, `timeout(...)`, the mouse mask, bracketed paste — and reload
  externally mutable data. Redrawing alone repaints stale state.
- Anything you enabled by raw escape (bracketed paste `\x1b[?2004h`) is
  invisible to `endwin`; disable it in the run loop's `finally`.
- macOS: after init, clear `IEXTEN` via `termios` on stdin. `cbreak()` leaves
  `^Y` (dsusp → SIGTSTP), `^O` and `^T` active, so `^Y` in a text editor
  suspends the whole app. `endwin` restores the shell's modes afterwards.

## Input

- Poll loop: `scr.timeout(100)`; `getch() == -1` is the tick where background
  work is polled (threads, subprocess results, auto-refresh). Nothing in the
  loop may block on disk, network or a subprocess.
- UTF-8 arrives through `getch` one byte at a time. On a lead byte
  (`0xC2..0xF4`) read the continuation bytes, require each in `0x80..0xBF`,
  decode once, and return `""` if the tail timed out or failed to decode.
  Do not mix `get_wch` into a `getch` loop: the escape and paste handling
  below assumes bytes.
- Esc: after a 27, `nodelay(True)` and burst-read the trailing bytes;
  `""` is a lone Escape, `[1;3D`-style strings are untranslated alt-keys,
  and ncurses-translated keys are recorded by name so they are not mistaken
  for a lone Esc. Restore `nodelay(False); timeout(100)` in `finally`.
- Bracketed paste: `[200~` starts a paste; drain until `[201~` (the end
  marker often misses the first nodelay burst), then decode the whole paste
  once — a multi-byte character can straddle the burst and the drain. Paste
  content is data; it never dispatches as keystrokes.
- Mouse: `mousemask(ALL_MOUSE_EVENTS | REPORT_MOUSE_POSITION)`. macOS python
  is a mouse-v1 build with no `BUTTON5` bit; wheel-down arrives as a bare
  position event that `ALL_MOUSE_EVENTS` alone masks out. Set
  `mousemask(0)` while a text editor is open so the terminal's own
  drag-select and copy work again, and re-enable on close.
- `KEY_RESIZE` is delivered as a key: rebuild layout from `getmaxyx()`.
  Never cache dimensions; every draw re-reads them.
- Synthesised keys use `curses.KEY_MAX + n`. `flushinp()` after a long
  operation so queued keypresses do not replay into the new screen.

## Drawing

- `erase()` per frame, never `clear()` (`clear` forces a full repaint and
  flickers). Exactly one `refresh()` per frame: an overlay (editor, modal)
  paints the backdrop with `draw(flush=False)` and issues the only refresh.
  `test_dash_editor_flicker.py` asserts `refresh.call_count == 1`.
- Route every write through one guard (`_safe_addstr`): skip if `y >= h` or
  `x >= w`, clip to `w - x` **cells** with a width-aware `fit_cells`, then
  `addnstr` inside `try/except curses.error`. `addnstr`'s limit counts
  characters, so emoji still cross the margin and ncurses wraps the tail onto
  the next line; and writing the bottom-right cell always raises.
- Cell width: `unicodedata.east_asian_width in ("W", "F")` → 2; categories
  `Mn`/`Me`/`Cf`/`Cc` → 0; else 1 (`char_width` / `display_width`). Zero-width
  marks stay with their base character when truncating.
- Glyph choice: ncurses' `wcwidth` and the terminal disagree on
  N-class base + VS16 (ncurses says 1 cell, terminal draws 2) and the cursor
  drifts for the rest of the row. Pick W/F-class bases for 2-cell icons
  (`⛅` works, `☁️` drifts), append VS16 only to W/F bases, and use text
  presentation (no VS16) for 1-cell glyphs (`⛓`, `▣`). Check any new glyph
  in the real terminal, not just in Python.
- When the UI must show an N-class glyph with VS16 (`⛓️`, `⏏️`), never pass it to
  curses: put two blank cells there, then after `refresh()` write the glyph
  straight to the terminal (save cursor, CUP, SGR, glyph, reset, restore),
  only on a tty and never over a modal (`_write_overlays` in `dash_draw.py`).
- Tables: write each column's width, label and alignment once, in one
  table (`JOB_COLUMNS`), with one gap constant after every column
  (`COL_GAP`). Build the header, the row cells, the plain output and the
  click targets from it (`job_row_cells`, `column_x`). A width or offset
  copied anywhere else goes stale the next time a column changes. Cut and
  pad every value to its cell (`_col_cell`) so a long one cannot push the
  columns after it.
- Style a cell in the pass that draws it: one write per run of cells, each
  with its own attribute. Never draw the row and then write a coloured
  copy of one cell on top at a computed x: when the x is off by one, the
  copy eats the gap on its left and the last character of the first write
  shows on its right in the wrong colour.
- Too-small state: below the minimum (`h < ROWS_Y + 2 or w < 40`) draw one
  line and keep processing keys so `q` still works.

## Colour

- `start_color(); use_default_colors(); init_pair(n, fg, -1)` — `-1` keeps
  the user's terminal background so the app looks native in light and dark
  themes. Name pairs semantically (`C_GREEN`, `C_DIM`) and map state → pair in
  one table; call sites never pick a colour literal.
- Skip `A_BOLD` on pairs that carry their own background
  (`BACKGROUND_PAIRS`): bold black renders grey on many terminals.
- `A_DIM` for secondary text. Colour never carries meaning alone — pair it
  with a glyph or label (see `tui-design`).

## Testing without a TTY

- Build a shell with `Dashboard.__new__(Dashboard)`: set `scr = MagicMock()`
  with `getmaxyx.return_value`, replay keys via `d._getch = lambda: next(it)`,
  stub `_draw_editor`/`_safe_addstr`, and `mock.patch.object(curses, "color_pair",
  return_value=0)` (it raises without `initscr`). See `test_dash_editor_unicode.py`.
- Feed byte sequences, not strings, for UTF-8 and paste tests; assert refresh
  counts for flicker; test pure functions (`fit_cells`, `format_row_plain`)
  directly.
- For a rendered frame use `ht` (headless terminal, installed via
  `brew install montanaflynn/tap/ht`): `ht run --name d -- python3 scripts/sb-agents-dash.py`,
  `ht send d --wait-idle 300ms --view "j"`, `ht view d --format png --output /tmp/d.png`,
  then `ht stop d && ht remove d`. Redirecting stdout does not work: curses
  needs a real PTY.
- After a change to what the Jobs tab or its menus draw, run the `/verify-tui`
  check (`python3 tests/sb-agents/verify_tui.py --expect <region>`): it replays a
  screen tour at 80, 120 and 200 columns and prints the cells that differ from
  the golden frames, failing on any outside the region you expected.
- `SB_AGENTS_KEYLOG=/tmp/keys.log` records raw key codes from `_getch` for
  key-encoding bugs.

## Review checklist

1. Every exit path (normal, Ctrl-C, exception, handoff) restores the
   terminal, including bracketed paste and the mouse mask.
2. No blocking call in the poll loop; background work completes on the
   `-1` tick.
3. Every write goes through the cell-clipping guard; no raw `addstr`.
4. One `refresh` per frame; overlays use `draw(flush=False)`.
5. New glyphs are W/F-class or text-presentation, verified in the terminal.
6. UTF-8 and paste are assembled from bytes before any key dispatch.
7. Behaviour has a `Dashboard.__new__` test, not only a manual check.
8. A table change touches the column table only, and no cell of a row is
   written twice (`test_dash_columns.py`).
