---
name: verify-tui
description: >
  Check a visual change to the `./sb agents` dashboard against golden frames.
  Runs the real curses dashboard headless (under `ht`) on an isolated copy of
  a seed state at 80, 120 and 200 columns, replays the screen tour, captures
  every frame, prints only the cells that differ from the committed goldens
  (with row and column), and fails when a change lands outside the region the
  caller said would change. TRIGGER when: changing what the Jobs tab or its
  menus draw (layout, columns, labels, footer, boxes), before saying such a
  change is done, when asked to verify the TUI or update the golden frames,
  or when the "Jobs tab tour matches its golden frames" test fails.
when_to_use: >
  verify tui, verify the dashboard, golden frames, frame diff, screen tour,
  visual change to sb agents, check the Jobs tab at 80 columns, update the
  goldens, verify-tui test fails, did my change move anything else
argument-hint: "[--expect REGION ...] [--update] [--rows]"
---

# verify-tui

`tests/sb-agents/verify_tui.py` answers one question: **what did my change
move on screen, and is all of it where I meant it to be?**

```bash
python3 tests/sb-agents/verify_tui.py [--expect REGION]... [--rows] [--update]
```

It needs a PTY, so run it **outside the Bash sandbox**. It needs `ht`
(`brew install montanaflynn/tap/ht`). One run takes about 20 seconds.

| Exit | Means |
|------|-------|
| 0 | No change, or every changed cell is inside an expected region |
| 1 | A cell changed outside the expected regions, or a golden is missing |
| 2 | It could not run (no `ht`, no PTY, the dashboard did not start, bad arguments) |

## What it runs

| Piece | File |
|-------|------|
| Seed state: jobs, sidecar, pins, groups, prefs | `tests/sb-agents/fixtures/verify-tui/state.json` |
| Screen tour: named steps of keys | `tests/sb-agents/fixtures/verify-tui/tour.json` |
| Golden frames, `<size>__<step>.txt` | `tests/sb-agents/fixtures/verify-tui/frames/` |
| Captured frames of a run | `tmp/verify-tui/<run>/` (the run prints the path) |

Each width gets its own temp root with a temp `HOME`: the seed is copied
there as real `jobs/<id>/state.json` files, and the dashboard starts in a
folder that is not a Sarban checkout. Nothing of yours is read or written.
Widths 80, 120 and 200 run as 80x24, 120x40 and 200x50. `--list` prints the
tour.

## The loop for a visual change

1. **Say where the change will show before you make it.** Write the regions
   down from the intent ("the footer", "the State column of job rows"), not
   from the tool's output. A region copied from the output proves nothing.
2. Make the change.
3. Run with those regions:

   ```bash
   python3 tests/sb-agents/verify_tui.py --expect 'r-1' --rows
   ```

4. Read every line marked `<-- outside the expected region`. Each one is
   either a bug in the change (fix the code) or a place you did not think of
   (decide whether it is meant, then widen the region on purpose).
5. Repeat until the run prints `PASS`, then run the tests:
   `npx vitest run --project sb-agents` (outside the sandbox).
6. Update the goldens with **the same regions**. The update is refused while
   a change is outside them:

   ```bash
   python3 tests/sb-agents/verify_tui.py --expect 'r-1' --update
   ```

7. Run it once more with no `--expect`: it must print `PASS` with 0 changed.
8. Commit the code and the golden frames it lists, by explicit path.
9. In the report, show a few changed rows before and after. `--rows` prints
   them (`-` is the golden, `+` is the new frame).

No `--expect` at all means "nothing may change": use it for a refactor.

## Regions

`[SIZE:][STEP:]RECT`, repeatable. Rows and columns are 0-based, like curses
`y` and `x`. A negative number counts from the bottom or the right edge.

| Region | Covers |
|--------|--------|
| `r-1` | The last row (the footer) at every size and step |
| `r8,c20-29` | Row 8, columns 20 to 29 |
| `c95-110` | Those columns on every row |
| `80:r3` | Row 3, only at width 80 (`80x24` works too) |
| `03-help:all` | The whole frame of step `03-help` |
| `120:0*:r10-22,c38-45` | Steps `01` to `09` at width 120, that block |

A changed run prints as `r17 c104-106  "5.2" -> "9.9"`: row 17, columns 104
to 106, old text, new text. A wide character (most emoji) takes two columns.

Column positions differ per width, because columns hide as the screen
narrows. Give one region per width when that is the case.

## What it does not see

- **Colour, bold, reverse video and the cursor row.** Frames are plain text.
  A change that is only an attribute needs a unit test of the draw, or
  `ht view --format png` by hand (see `/curses-tui`).
- **Dates and the clock.** The seed's times are offsets from now (`-3d12h`),
  so date digits are masked as `YY-MM-DD HH:MM`; their place is still
  compared. The clock, RAM and the Stay Awake button are masked too.
- **Live jobs.** Seed jobs have no process, so there is no `working`, `idle`
  or `stuck` row, no memory value and no queue. `tests/sb-agents/integration_*.py`
  cover those.
- **The PRs, Jira and Docker tabs.** The tour stays on the Jobs tab. The Jira
  board has its own goldens (`test_dash_jira_frames.py`).

## Changing the seed or the tour

To cover a new screen, add a step to `tour.json` (`name`, `keys` in `ht`
notation such as `<Down>`, `<Esc>`, `<C-l>`, and a `wait` text that proves the
step arrived; `sizes` limits a step to some widths). To cover a new kind of
row, add a job to `state.json`. Each step starts where the one before it
ended, so close a menu (`<Esc>`) at the start of the next step.

Then write the new baseline in a commit of its own, before any visual change:

```bash
python3 tests/sb-agents/verify_tui.py --update --force
```

`--force` writes whatever changed, so read the printed diff first.

## When the suite's golden test fails and you changed nothing visual

Run the tool with no `--expect` and read the cells. Either another change
moved the screen and its author did not update the goldens (update them in a
commit that says so), or your change has a side effect you did not expect.
