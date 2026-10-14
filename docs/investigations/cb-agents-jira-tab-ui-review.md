# `./cb agents` Jira tab: UI review

Phase 1 of the Jira-tab review/redesign. Read-only: no code changed. Phase 2 (the
proposal) is appended below once this part is approved.

Subject: the Jira tab (`3`, `--tab jira`) of `scripts/cb-agents-dash.py` and its
curses-free data layer `scripts/cb-agents-jira.py`, as shipped on 2026-10-14. The
spec it was built to is `docs/todos/todo-agents-jira-tab.md` §3 (UI) and §4.5
(tests). Method: `tui-design` "Review existing interfaces" priority order;
feasibility judged against `curses-tui`.

Supersedes the "What is wrong today" section of
`docs/todos/todo-agents-jira-tab-redesign.md` §1, whose frames came from the test
harness' mocked screen rather than the real dash. One claim there was wrong and is
corrected here (§3.1: the board already uses `PLAIN_LAYOUT`; there are two
spare rows above the header, not five).

## 1. Evidence

All evidence is local and gitignored under `tmp/cb-agents-jira-ui-review/`:

- `frames/` — 316 `ht view` text frames (`NO_COLOR=1`; ANSI twins with
  bold/dim/reverse in `frames/ansi/`), indexed in `INDEX.md` / `index.jsonl`
  (the `reverse` field gives the cursor position, which the text frames hide).
  Naming: `<scenario>__<WxH>__cl<cardlines>__<step>.txt`. Sizes 80x24, 60x24,
  120x40, 200x50; card lines 1 / 2 / 3.
- `seed.py` + `tests/cb-agents/fake_jira.py` — the isolated fixture: 59 tickets
  in PAYM / BENG; 32 cards in In Progress; PAYM-207 is the kitchen-sink card
  (current 🔥, Bug/Blocker, stale 12d, 120-char summary, 40-line wiki description,
  one passing PR, two linked jobs); PAYM-208 pinned; PAYM-209 CJK summary;
  PAYM-210 emoji summary; PAYM-301 / PAYM-302 flagged (→ Blocked) with real
  statuses In Review / In Progress; PAYM-901 watched, assigned to Jane;
  PAYM-950 ghost (reassigned away); Staged / Testing / QA → Stage; Deployed;
  Done; three unmapped statuses → Other. Fake server modes `ok | hang | auth |
  rate | down`. Nothing touched `~/.claude` or real Jira (HOME and every
  `CB_AGENTS_*` path were redirected; `open`, `pbcopy`, `osascript`,
  `terminal-notifier`, `claude`, `devin`, `gh` were shimmed).
- `test-inventory.md` — every test in the ten Jira suites, classified by what it
  asserts on.
- `./cb jira` outputs: `frames/plain__*.txt`.

Limits: `ht` cannot resize a PTY, so the resize frames (`E-resize__*`) were taken
through tmux (non-UTF-8 tmux server; its `_` glyphs are a tmux artefact). The
pre-sync first frame of the `ok` state could not be caught (`ht run` returns after
the first paint); the `hang` state stands in for it. Mouse frames used raw X10
sequences; SGR sequences did nothing under `ht`, which may be the harness rather
than the dash, so no mouse finding below rests on SGR.

Fixture caveat: the fixture summaries are 30–45 characters. Real PAYM / BENG
summaries (the 73-ticket real cache rendered in the earlier session) are mostly
50–80, so the truncation percentages in §5 are a floor, not a typical value.

## 2. Product shape

**What the tab is for.** Per spec §1 and the hotkey map: see my tickets by
status, move one (`s`), open it (Enter / `o`), start a job on it (`n`), and see
which tickets already have PRs / jobs. The dominant loop is *scan → pick → act*.

**What the screen is shaped for.** A kanban of up to eight equal 24-cell
columns, each an independent vertical list. The shape serves "see the
distribution across statuses"; it works against "scan what needs me" because:

- Every column is `max(24, min(60, (w − n + 1 − strips) / n_normal))` cells
  (`cb-agents-dash.py:7989-7992`). With the default eight columns the divisor
  pins the width at 24 on every terminal up to 200 columns: at 80 the packer
  fits 3 columns (75 cells, 5 wasted); at 120, 4 columns (99 cells, **21 cells
  — 17 % of the width — blank** right of In Review:
  `frames/A-board__120x40__cl2__02-cursor207.txt` row 6); at 200, all 8 (199).
  Columns never get wider than 24 unless fewer than four are visible, so a
  bigger terminal buys more columns, never more summary.
- Done, Deployed and Other get the same width and the same visual weight as In
  Progress (`frames/A-board__200x50__cl2__01-landing.txt`). In Review, the
  column a developer most needs to see next to In Progress, is the first one
  off-screen at 80 columns (`frames/A-board__80x24__cl2__01-landing.txt`: Ready,
  In Progress, Blocked, `›`).
- Which columns are on screen depends on the cursor
  (`_jira_layout`, `:8013-8021`): moving the cursor right into Deployed
  scrolls Ready off. Column position is not stable, so spatial memory is lost
  exactly when the user navigates.
- The title row repeats every column count a row above the column headers
  (`frames/A-board__200x50__cl2__01-landing.txt` rows 3 and 6: `6 ready  34 in
  progress …` and `Ready (6) │ In Progress (34) │ …`).

Spec vs shipped: spec §3.1 asked for this board, and the implementation is
faithful to it. The spec is the thing to revisit: an eight-column kanban at a
24-cell floor cannot show a 50-character summary, and the developer's own
tickets rarely spread across eight statuses in a way that needs eight parallel
lists. (Proposal in Phase 2.)

## 3. Exit paths and modes

The lifecycle rules checked: every overlay returns to the board with a known
key; Esc never does something destructive; the board itself has a non-quitting
Esc.

| Surface | Exit that worked | Issue |
|---|---|---|
| Board | — | **Esc on the board asks "Quit the dashboard?"** unless a selection exists (`:10954-10957`). A user who has just typed a filter and sees `No tickets match` presses Esc and is asked to quit; the filter stays (`frames/A-board__80x24__cl2__08-filter-nomatch.txt`, then `08b-filter-esc.txt`). Esc also does not collapse an expanded card or clear an active filter. |
| Detail modal (Enter) | Esc, `[` / `]` move between tickets | Esc asks before discarding only when a field changed. OK. |
| Status menu `s` | Esc / `q` | Option 1 is the ticket's *current* status (`→ In Progress (via "In Progress (2)")`, `frames/D-s__80x24__cl2__08-s-status-open.txt`): a no-op listed as the default destination. |
| Assignee `a`, Link job `L`, Presets `F`, Watch `W`, Settings `S` | Esc | OK. In `F`, Esc **clears the presets** and `q` cancels (`frames/D-F__80x24__cl2__22-F-presets-open.txt` footer) — the only picker in the dash where Esc changes state. |
| Comments `v` | `←` / `q` | Footer at 80 cuts before `o=brows…`; Esc is not listed but works. |
| Description editor `D`, Implement editor `n` | Esc → `y` | `n` asks "Cancel this new job?" even when the prompt is untouched (`INDEX.md` anomaly 8). Two keys to leave a screen you opened by accident. |
| Help `?` | any key | "any other key closes" (`:16295`), so `→` or Space — the keys a reader presses to see more — close it (`frames/D-help__80x24__cl2__30-help-p1.txt` footer). |
| Credentials prompt | Esc | Tab does not move to the token field (`frames/B-nocreds__80x24__cl2__04-tab-typed-y.txt`: the `y` lands in the email). |

Modes a user can be in without a visible indicator: an expanded card (`e`) has
no marker on the card, only extra rows; a collapsed column shows `│34│` with no
hint that `x` reopens it; a selection shows `●` per card but no count in the
title or footer.

## 4. Drawing, blocking, resize, cell width

Checked against `curses-tui`.

- **One refresh per frame, `erase` not `clear`:** the main loop erases once and
  refreshes once (`:8530` / `:8564`); overlays draw through `_safe_addstr` and
  their own single `refresh`. No `clear()` on the Jira path. OK.
- **Clipping:** `_safe_addstr` clips by cells to the screen edge
  (`:12868-12879`); column clipping is done upstream by `fit` / `_fit_segments`
  to `col_w`. OK, with one exception: the horizontal-scroll marker `‹` is drawn
  *after* the headers at x=0 (`:8223`) over the first header's first cell:
  `‹eployed (2)` (`frames/A-board__80x24__cl2__07-hscroll-last.txt` row 6),
  `‹one (3)` (`frames/A-board__60x24__cl2__07-hscroll-last.txt`).
- **Blocking while syncing:** the sync runs on a thread and the loop stays
  responsive; with the fake server hanging, `↓ ↓ →` moved the cursor and the
  title read `syncing… (cached 3h ago)`
  (`frames/C-sync__hang__80x24__cl2__02-keys-during-hang.txt`). OK.
- **Resize:** `KEY_RESIZE` on the board rebuilds rows (`:10185-10186`); the
  detail modal re-laid out at 80x24 and an expanded card reflowed at 60x24
  (`frames/E-resize__*`). OK. There is no "too small" state for the Jira tab
  (the only one in the dash is a job-attach path, `:12343`); below 25 columns
  the first column is clipped mid-cell.
- **Cell width:** `cell_width` (`cb-agents-jira.py:1523-1528`) counts W/F and
  anything ≥ U+1F300 as 2. The CJK and emoji summaries render aligned
  (`frames/A-board__120x40__cl2__02-cursor207.txt` rows 33–36). Badge glyphs
  by class: `🔥` `📌` are W (2 cells, agreed by libc and terminals); `◷ ⚑ ↷ ⚙ ✓
  ✗ ⇡ ▸` are N (1 cell); `● ◇ ◆ ▲ ☐ · │ ─ …` are A (ambiguous, 1 cell in
  Western locales). **`👁` U+1F441 is N-class but ≥ U+1F300**, so the dash
  budgets 2 cells for it while libc `wcwidth` (which ncurses uses to place the
  cursor) says 1 — exactly the drift the dash's own comment warns about for
  `⛓` (`cb-agents-dash.py:135-138`). The watched badge (`👁 Jane`) is the only
  badge in that class; the card line is one cell short on terminals that draw
  it at 1 cell. Not visible in the `ht` frames (ht agrees with the dash); a
  real-terminal check belongs in the Phase 2 harness.
- **Redraw cost:** `_jira_draw_card_line` writes the whole line then overdraws
  each toned segment (`:8088-8098`); with four tones per card and ~40 visible
  cards that is ~200 `addnstr` calls per frame, all clipped — fine at a
  120 s auto-sync and key-driven redraw.

## 5. Clutter audit (numeric)

Measured on the cursor-on-PAYM-207 frames at card lines 2 unless stated.
"Data" = non-blank cells inside card rows excluding dividers; "chrome" = every
other non-blank cell (tab strip, title, headers, rules, dividers, `‹ ›`,
footer).

### 5.1 Board

| Size | Data cells | Chrome cells | Chrome : data | Blank | Data share of screen |
|---|---|---|---|---|---|
| 80x24 | 566 | 445 | 0.79 : 1 | 909 (47 %) | 29 % |
| 120x40 | 1 098 | 651 | 0.59 : 1 | 3 051 (64 %) | 23 % |
| 200x50 | 1 657 | 1 176 | 0.71 : 1 | 7 167 (72 %) | 17 % |

(`frames/A-board__{80x24,120x40,200x50}__cl2__02-cursor207.txt`.) The data
share *falls* as the terminal grows because columns stay at 24 cells and the
extra width goes to more columns of short, padded cards.

Rows at 80x24: tab strip + title 3, spare row 1, message row 1 (empty except
during a flash), header 1, rule 1, footer 1 = **8 of 24 rows (33 %) before the
first card**; 16 rows carry cards. The spare row (y=3) is never written on this
tab.

Per card at cl2, 24 cells wide: 72 cells per card; line 1 is key (8) + age
(2–4) + badges (median 2, see below) + padding; lines 2–3 start with a 3-cell
indent. At most ~44 of 72 cells can carry text; measured 566 / 14 cards ≈ 40.

Title row vs headers: the eight column counts appear twice, 3 rows apart
(`frames/A-board__200x50__cl2__01-landing.txt` rows 3 and 6). At 80 the title
row's copy is cut mid-word (`6 in revie`); at 60 it reads `… 2`.

Footer: `JIRA_FOOTER` (`:5205`) is 324 cells, 31 hints. Hints visible by width
(computed from the string; frames confirm the 80 / 120 cuts):

| Width | Hints shown | Last hint | Not shown |
|---|---|---|---|
| 60 | 5 | `e=` (cut) | everything from `D` |
| 80 | 8 | `v=comm` (cut) | `s a A H n L P J c t +/- F x O w W y / r R S ? q` |
| 120 | 12 | `H=hide` | `n L P J c t +/- F x O w W y / r R S ? q` |
| 160 | 16 | `J=jobs` | `c t +/- F x O w W y / r R S ? q` |
| 200 | 20 | `x` (cut) | `O w W y / r R S ? q` |

`?=help` starts at cell 310 and `q=quit` at 318: **the help key is not
advertised on any terminal narrower than 317 columns.** `/=filter` needs 275,
`F=presets` 197, `n=implement` 131, `s=status` / `a=assign` 104.

### 5.2 Card, line 1

Badge census (type glyph, priority letter, `⚑`, `◷`, `↷ who`, `👁 who`,
`no PR`, PR label, `⚙N`; `🔥`/`📌` prefix and age excluded):

| Frame | Cards | Badges per card: median / mean / max |
|---|---|---|
| 80x24 cl2 | 14 | 2 / 2.2 / 4 |
| 120x40 cl2 | 25 | 2 / 2.3 / 4 |
| 200x50 cl2 | 39 | 2 / 2.0 / 4 |

The median card carries the two badges that mark nothing (below); the max of 4
is the budget, not the need.

**Budget vs need at 24 cells.** Key 8 + space + age 3 (`12d`) leaves 12 cells
for badges, 9 with a `🔥 ` prefix. The kitchen-sink card needs `✹ B ◷` (6) +
` MPW#547✓A` (10) + ` ⚙2` (3) = 19. `card_segments` drops badges from the right
with a `break` on the first that does not fit (`cb-agents-jira.py:1731-1736`),
so when the 10-cell PR label misses, the 3-cell `⚙2` that *would* fit is
dropped too. Result: **PAYM-207 shows `🔥 PAYM-207 ✹ B ◷ 12d` at every width,
with no PR and no jobs badge** (`frames/A-board__200x50__cl2__02-cursor207.txt`
row 8), while PAYM-302 — same width, no PR — keeps its `⚙1`. The ghost badge
(`↷ unassigned`, 13 cells) is dropped on every ghost that has a type and a
priority: PAYM-950 renders `PAYM-950 ☐ M 7h`, indistinguishable from a live
card except by `A_DIM` (`frames/A-board__80x24__cl2__01-landing.txt` row 20).
The ticket↔PR↔job bridge and the ghost state are the two things the badge row
exists to carry, and they are the first two things it drops.

**Markers that mark nothing** (present on so many cards they carry no
information):

| Marker | Where | Share of cards |
|---|---|---|
| Type glyph `▲ ☐ ✹ ◆ ↳ ◇` | every card | 100 % (`_badges`, `:1586`) |
| Age `1d` / `12h` | every card incl. Ready, Done, Other | 100 % |
| `(no PRs or jobs)` third line at cl3 | every card without links | 9 of 10 visible cards at 200x50 (`frames/A-board__200x50__cl3__02-cursor207.txt`) |
| `no PR` | In Review cards without a PR | 5 of 6 (`frames/A-board__120x40__cl2__02-cursor207.txt` col 4) |
| Priority letter | every card with a non-Standard priority | ~85 % of the fixture; `M` vs `m` differ by case only |

`◇` is `TYPE_GLYPH_OTHER` (`:80`) and is what Improvement gets — on the real
board the most common type wears the "unknown" glyph.

**Signals per state** (how many separate cues say the same thing):

| State | Cues on the board | Of which colour-only |
|---|---|---|
| current | `🔥` prefix (3 cells) + hoisted to column top | 0 |
| pinned | `📌` prefix + hoisted under current | 0 |
| blocked (flagged) | Blocked column + `⚑` on line 1 + `[In Review]` prefix on line 2 (eats 12 of 21 summary cells) + red `⚑` | 1 |
| stale | `◷` + red age | 1 of 2 |
| ghost | `↷ who` (dropped at 24 cells, see above) + `A_DIM` | effectively dim-only |
| priority | letter + key colour (`PRIORITY_TONE`, `:84-87`) | 1 of 2 |
| watched, not mine | `👁 Name` (7–12 cells) | 0 |
| linked PR | `MPW#547✓A` + CI glyph colour | 1 of 2 |
| In Review without PR | `no PR` (dim) | 0 |
| age bands | dim < 2 d, yellow > 7 d | colour-only |

Under `NO_COLOR` the priority of the key, the stale/age band and CI state
survive only through the letter, `◷` and `✓/✗` respectively, so nothing is lost
outright — but blocked carries four cues where one would do, and the summary
pays for the fourth.

### 5.3 Summary truncation

| Frame | Cards | Summary truncated (`…`) |
|---|---|---|
| 120x40 cl2 | 25 | 10 (40 %) |
| 200x50 cl2 | 39 | 14 (36 %) |
| 80x24 cl1 | 24 | 24 (100 %) |
| 200x50 cl1 | 59 | 56 (95 %) |

Fixture summaries are 32–43 characters; a 24-cell column gives 21 × 2 = 42
cells of summary minus word-wrap loss, so anything over ~35 characters is cut.
At card lines 1 the summary gets 9–12 cells (`PAYM-201 In-progress… 7h`,
`frames/A-board__80x24__cl1__02-cursor207.txt`): the dense mode is denser and
conveys the key and the age only.

### 5.4 Detail modal

At 200x50 the modal is a 19-row form (`Summary` … `[ Save ]`) followed by
Description and Comments panes (`frames/D-enter__200x50__cl2__01-enter-top.txt`).
The form lists every editmeta field including `Quality Check`, `Red Alert?`,
`Responsibility`, `Story Points`, `Epic/Theme` — nine of the nineteen rows are
fields a developer never edits from a dashboard. At 80x24 the form alone fills
rows 3–23 and **the Description and Comments panes are off-screen entirely**;
the `Description` form row shows the first raw wiki line (`h2. Background`)
(`frames/D-enter__80x24__cl2__01-enter-top.txt`). The header is cut at `MPW#54`
and labels at `Quality Che…`. The modal footer is 192 cells; at 80 it ends at
`a=assig`, so `Esc=close` (cell 178) is not shown.

## 6. First-time discoverability

Question: can someone who has never seen the tab find Enter, `s`, `a`, `n`,
`/` and `F` from the footer and `?` alone?

- **Enter**: yes at every width (`Enter=details`, cell 35).
- **`s`, `a`**: footer only at ≥ 104 columns. At 80 and 100 the only visible
  action keys are `o=open e=desc D=edit` — the three a new user needs least.
- **`n`**: footer only at ≥ 131 columns.
- **`/`**: footer only at ≥ 275 columns. The filter is otherwise reachable by
  the Jobs-tab reflex (`f` also works, help p1 row 16).
- **`F`**: footer only at ≥ 197 columns.
- **`?` itself**: footer only at ≥ 317 columns. The help key is undiscoverable
  from the footer on every real terminal; `q=quit` likewise.
- **Help**: 82 lines, 5 pages at 80x24, no section index; `s` / `a` appear on
  page 2 row 21 and page 3 rows 8–9, `n` on page 3 row 18, `F` on pages 4–5
  (`frames/D-help__80x24__cl2__3*-help-p*.txt`). Two thirds of the lines are
  cut mid-sentence at 80 (`Filter by text (key, summary, labels, status,
  assignee`). Pressing `→` to read on closes it.
- **Empty tab**: the no-credentials state says the same thing three times
  (title `not synced`, message row `jira: set JIRA_EMAIL / JIRA_API_TOKEN in
  .env`, body `Set JIRA_EMAIL / JIRA_API_TOKEN in .env to load your tickets —
  press Enter to s…` cut at 80) while the footer still lists 8 board keys that
  do nothing (`frames/B-nocreds__80x24__cl2__01-empty.txt`).
- **Settings › Jira**: ten rows, only `Credentials` shows its current value;
  `Card lines`, `Done window`, `Ghost TTL`, `Stale after N days`, `Sort within
  column` show nothing until opened (`frames/D-S__80x24__cl2__37-S-end.txt`;
  same at 200).

Verdict: a first-time user at 80–120 columns can open a ticket and little else
without guessing; the two keys the loop depends on (`s`, `n`) and the key that
would teach them (`?`) are off the end of the footer.

## 7. Floor test

### 7.1 Board

| Width | Columns at `JIRA_COL_MIN` 24 | Cells unused | Cards per column (cl1 / cl2 / cl3) at 24 rows | Frame |
|---|---|---|---|---|
| 200 | 8 (all) | 1 | 42 / 14 / 10 (50 rows) | `A-board__200x50__cl2__01-landing.txt` |
| 120 | 4 | 21 | 32 / 10 / 8 (40 rows) | `A-board__120x40__cl2__01-landing.txt` |
| 80 | 3 (Ready, In Progress, Blocked) | 5 | 16 / 5⅓ / 4 | `A-board__80x24__cl2__01-landing.txt` |
| 60 | 2 (Ready, In Progress) | 10 | 16 / 5⅓ / 4 | `A-board__60x24__cl2__02-cursor207.txt` |
| 40 | 1 | 15 | same | (by `_jira_packer`) |
| < 25 | 1, clipped mid-cell | — | — | no "too small" state |

Nothing hides or collapses automatically; `hide_empty` and `x` are manual.
Horizontal scroll is the only fallback, cued by one `›` cell at the far right
of the header row and `‹` overwriting the first header character. The last
visible card is cut after its first line (`PAYM-106 ✹ B 1d` with no summary,
`frames/A-board__80x24__cl2__02-cursor207.txt` row 23). No column shows its
scroll position: In Progress has 34 cards and 5 on screen, and nothing on the
header or rule says "29 more" (`frames/A-board__120x40__cl2__06-vscroll-bottom.txt`).

What the card keeps when it drops from the right at 24 cells: key, age, type
glyph, priority letter, flag, stale — i.e. the cues that mark nothing survive,
the links and ghost cues go (§5.2).

Right fallback (to be designed in Phase 2): below the width that fits In
Progress *and* In Review side by side at a readable summary width, the board
should become a single-column drill-down (one status group at a time, `←`/`→`
to switch) rather than scroll an 8-column kanban one 24-cell column at a time.
An honest "too small" line belongs in the message row (y=4) below ~40 columns
or ~12 rows, not a clipped column.

### 7.2 Overlays

| Overlay | 80x24 | 60 columns | Minimum that still works |
|---|---|---|---|
| Detail modal | Form fits (rows 3–23); description + comments off-screen; header, labels, footer cut (§5.4) | Form labels at 12 cells + values at ~45; radio rows wrap to 3 lines | ~70 cols for the form; description needs ≥ 32 rows or a scrolling body |
| Status menu `s` | 8 destinations in 60-wide box; fine | Box is `min(w−4, 60)`; fine | ~40 cols |
| Assignee `a` | Fine; one row per person (`frames/D-a__80x24__cl2__11-a-assignee-bo.txt`) | Fine | ~40 cols |
| Presets `F` | 20 rows: fits 24 exactly; a longer sprint list would scroll with no indicator | Fine | 24 rows |
| Comments `v` | Fine; wraps at width | Fine | ~40 cols |
| Editors `D` / `n` | Bottom 10 rows of the board; header hint cut at `Ctrl-O=model/` | Same | ~50 cols |
| Help `?` | 5 pages, lines cut | Lines cut harder | needs wrapping, not a minimum |

## 8. Non-TTY, `NO_COLOR`, plain mode

`./cb jira` (`--render --tab jira --jira-from-cache`):

- Ignores the terminal width: the 80- and 200-column outputs are byte-identical
  with 175-cell lines (`frames/plain__80.txt` = `frames/plain__200.txt`). The
  120-character summary is hard-cut at 120 with no ellipsis.
- Column alignment breaks on wide type names: `Improvement` is 11 cells in an
  8-cell column, shifting priority and age right on those rows
  (`frames/plain__80.txt` rows 4, 14).
- Carries none of the board's state: no `🔥` / `📌` / `👁`, no PR label, no
  `⚙N`, no stale mark. Only the ghost survives (`↷ unassigned`). A linked PR is
  the one thing a user would grep `./cb jira` for.
- `--filter PAYM-207` prints the single matching section
  (`frames/plain__80--filter-PAYM-207.txt`). Good.
- `--color always` adds priority / age tones; `--hyperlinks always` wraps keys
  in OSC 8. With both `never` the output is clean ASCII plus the glyphs. Good.
- `NO_COLOR=1` in the TUI: all state remains legible via glyphs except the age
  bands and the priority tone on the key (§5.2). `A_DIM` for ghosts survives
  `NO_COLOR` but is weak on light themes.

## 9. Test layers

`tests/cb-agents/` Jira suites, from `test-inventory.md` (~566 tests):

| Asserts on | Count | Examples |
|---|---|---|
| Text drawn through the curses stub (`draw_texts`) | 72 | board header counts, `no client … shows hint`, auth-error title |
| Rendered strings from the data layer / `--render` | 49 | `card_lines`, `format_board_plain`, footer text |
| State / HTTP calls only | 445 | navigation, sync planning, transitions, pins, links |

Surfaces with state tests but **no rendered-frame coverage at any size**: the
whole board layout (column packing, horizontal scroll markers, per-column
vscroll, the orphan links line), badge drop order at 24 cells, card lines 1 / 3,
expanded cards, collapsed strips, the detail modal's layout at 80x24, every
picker's layout, the footer's truncation, the help pager, and the `./cb jira`
width handling. No test runs the dash in a PTY; nothing pins a frame at 80x24
or 60 columns. The stub's `draw_texts` captures strings, not positions, so a
column overlap or a one-cell drift passes.

## 10. Findings ranked by user harm

### 10.1 Defects (broken today)

| # | Defect | Evidence | User-visible failure |
|---|---|---|---|
| D1 | Badge drop stops at the first miss, so the PR label's length removes the jobs badge too; the kitchen-sink card shows no PR and no jobs at any width | `cb-agents-jira.py:1731-1736`; `frames/A-board__200x50__cl2__02-cursor207.txt` row 8 | The ticket↔PR↔job bridge is invisible on exactly the tickets that have one |
| D2 | Ghost badge (`↷ who`, 13 cells) never fits a 24-cell card with type + priority; ghost = `A_DIM` only | `frames/A-board__80x24__cl2__01-landing.txt` row 20 (PAYM-950) | A reassigned / resolved ticket looks live; the only cue is dimness |
| D3 | Orphan `(no PRs or jobs)` row under the last card of every column at cl2 | `_jira_card_base_lines` returns `JIRA_CARD_LINES` (=3) in 2-line mode (`:8034-8042`), which `card_segments` reads as "add the links line" (`:1758`); `frames/A-board__120x40__cl2__02-cursor207.txt` row 26, `frames/A-board__200x50__cl2__02-cursor207.txt` rows 14, 17, 26 | Garbage text under columns; each card renders a fourth line the next card overdraws |
| D4 | `‹` overwrites the first header character | `:8145` then `:8223`; `frames/A-board__80x24__cl2__07-hscroll-last.txt` row 6 `‹eployed (2)` | Column name unreadable after scrolling right |
| D5 | Esc on the board asks to quit; it does not clear a filter, collapse an expansion or close anything | `:10954-10957`; `frames/A-board__80x24__cl2__08b-filter-esc.txt` | The universal "get me out" key threatens the session instead |
| D6 | Footer cannot show `?` or `q` below 317 columns, `s`/`a` below 104, `n` below 131 | `JIRA_FOOTER` `:5205`; `frames/A-board__80x24__cl2__01-landing.txt` row 24 | The tab's core actions and its help are undiscoverable at common widths |
| D7 | Detail modal at ≤ 24 rows hides the description and comments entirely; form row shows raw `h2. Background` | `frames/D-enter__80x24__cl2__01-enter-top.txt` | Enter on a ticket at 80x24 shows nine custom fields and no description |
| D8 | Help closes on any key including `→` / Space; 82 lines cut mid-sentence at 80 | `:16295`; `frames/D-help__80x24__cl2__30-help-p1.txt` | Reading the help past page 1 is a guessing game |
| D9 | `./cb jira` ignores width, cuts without ellipsis, misaligns on `Improvement`, and drops every link / tier / stale cue | `frames/plain__80.txt`, `plain__200.txt` | Plain output is not a faithful rendering of the board |
| D10 | Credentials prompt: Tab does not move to the token field | `frames/B-nocreds__80x24__cl2__04-tab-typed-y.txt` | First-run setup fails for anyone who tabs |
| D11 | Stray `m` at column 80 under bottom-line prompts (`W`, credentials) | `frames/D-W__80x24__cl2__24-W-watch-open.txt` row 24 | Cosmetic; the footer's last cell is not cleared |
| D12 | Settings › Jira rows show no current value | `frames/D-S__200x50__cl2__34-S-end.txt` | Users cannot see card lines / done window / stale days without opening each |
| D13 | `👁` budgeted at 2 cells, libc says 1 | `cb-agents-jira.py:1526` vs `cb-agents-dash.py:135-138` | One-cell drift on watched cards in terminals that draw it narrow (unverified in `ht`) |
| D14 | Status menu lists the current status as destination 1 | `frames/D-s__80x24__cl2__08-s-status-open.txt` row 4 | Enter on the default row is a no-op transition |
| D15 | `n` editor asks "Cancel this new job?" on an untouched prompt; Esc then needs `y` | `INDEX.md` anomaly 8 | Two keys to back out of an accidental `n` |

### 10.2 Design (works, but worse than it should)

| # | Design issue | Evidence | Cost |
|---|---|---|---|
| G1 | Eight equal 24-cell columns; width never grows past 24 with the default column set; In Review off-screen at 80 | §2; `_jira_packer` `:7989-7992` | Summaries truncate at 36–100 %; the scan loop needs horizontal scrolling |
| G2 | Done / Deployed / Other weigh the same as In Progress | `frames/A-board__200x50__cl2__01-landing.txt` | History and backlog take 3 of 8 columns of attention |
| G3 | Visible columns depend on the cursor (`_jira_layout`) | `:8013-8021` | Spatial memory breaks on navigation |
| G4 | Type glyph and age on 100 % of cards; `◇` for the most common type; `M`/`m` case-only | §5.2 | Two badges per card that carry no decision |
| G5 | Blocked = column + `⚑` + `[status]` prefix + colour; the prefix eats 12 of 21 summary cells | `frames/A-board__80x24__cl2__02-cursor207.txt` rows 9, 12 | The blocked ticket's own summary is the one you can't read |
| G6 | Stale = `◷` + red age; `no PR` on 5 of 6 In Review cards | §5.2 | Noise on the column that matters most |
| G7 | Title row repeats the column counts; `RAM:` fills the rest | §5.1 | One row of chrome saying what the next row says |
| G8 | No per-column scroll indicator; last card cut after line 1 | §7.1 | "34" in the header is the only hint that 29 cards are hidden |
| G9 | Card lines 1 shows 9–12 cells of summary | §5.3 | The dense option is unusable as a scan view |
| G10 | Expanded description wraps at 21 cells in-column and pushes only its own column | `frames/A-board__80x24__cl2__03-expand.txt` | Neighbouring rows misalign; 12 lines of 3-word text |
| G11 | Detail modal shows every editmeta field (Quality Check, Red Alert?, Responsibility, Story Points, Epic/Theme) before the description | §5.4 | 9 of 19 rows for fields never edited here |
| G12 | Empty / no-credentials state says one thing three times and keeps the full footer | §6 | First-run screen reads as broken |
| G13 | `F` Esc clears presets while every other picker's Esc cancels | §3 | Inconsistent destructive Esc |
| G14 | ~35 single-key bindings on the tab, several inverting Jobs-tab meaning (`a`, `s`, `t`, `c`, `n`) | spec §3.4; `JIRA_FOOTER` | Reflex errors between tabs; nothing in the footer disambiguates |
| G15 | Error states keep `auto:120s` in the title during back-off; `[Errno 61] Connection refused` shown raw | `frames/C-sync__down__80x24__cl2__02-settled.txt` | Misleading "will retry in 120 s"; errno noise |

Where the shipped tab differs from spec §3 it is mostly faithful; the harm is in
the spec's shape (G1–G3) and in the badge rule (D1–D2), which the spec
describes as "drop from the right" without the first-miss break.

---

Stop point: Phase 2 (redesign proposal) follows after review of the above.
