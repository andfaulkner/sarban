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

## Phase 2 — Redesign proposal

Written against the Phase 1 evidence above (frames, clutter numbers, floor
test, D1–D15, G1–G15), `docs/todos/todo-agents-jira-tab.md` §1 / §3 / §4.5 and
`docs/todos/todo-agents-jira-tab-redesign.md` (whose §3 design direction is one
of the candidates below, not a decision). Constraints: stdlib curses inside the
existing dashboard; `curses-tui` rules are code requirements, not aspirations.

### P2.1 Product shape and the dominant loop

The tab is a full-screen session inside an alt-screen dashboard; `./cb jira` is
its one-shot twin and must stay a faithful linear rendering of the same data.

**Dominant loop** (hypothesis from §2, checked against `_handle_jira_key`
`cb-agents-dash.py:10076-10187` and spec §1): *scan my columns → pick a ticket →
act on it*, where "act" is one of: move it (`s`), open it (Enter / `o`), start
a job from it (`n`), or hand it over (`a`). The handler confirms the shape:
of the ~35 bindings, the navigation keys and these four actions are the only
ones a user needs on every visit; everything else (pins, watch, presets,
hide, link, copy, sync, settings) is occasional. The 5–8 most common actions,
in order:

1. `↑ ↓` move between tickets (and `PgUp / PgDn`, `Home / End`)
2. `Enter` open the ticket (details)
3. `s` change status
4. `n` start an "implement this" job
5. `a` reassign
6. `o` open in the browser
7. `/` filter (and `F` presets)
8. `c` / `t` mark current / pin

Secondary loop, run while the first one is on screen: *see which of my
tickets already have a PR / a job*, i.e. the ticket↔PR↔job bridge (spec §1
"the second half of the value"). D1 and D2 show the current card drops exactly
this.

### P2.2 Shape decision: grouped list, full width — the kanban goes

Three candidates were weighed against §2, §5 and §7:

| Candidate | What it fixes | What it cannot fix |
|---|---|---|
| Keep-and-fix kanban (fold Done / Deployed / Other to strips by default, let columns grow past 24, hide columns at narrow widths) | G2, part of G1 | G3 (visible set still follows the cursor), §5.3 (a column that fits a 50-char summary needs ≥ 55 cells, so 80 cols fits one), §7.1 (horizontal scroll is the only floor), D1 / D2 (badges still compete with the summary for the same 24 cells), the data-share curve of §5.1 |
| Grouped list (status groups stacked vertically, one row per ticket, fixed cells) + detail pane | G1, G2, G3, G8, G10, §5.3, §7.1, D1 / D2 (links become a column) | Loses the side-by-side "distribution" glance; a pane adds a second focus model and a second layout band (`≥ 140`) to test |
| Grouped list without the pane, expand-in-place kept | same as above minus the pane's cost | Reading a description is a full-width in-place expansion or the modal; no "glance while keeping my place" at ≥ 140 cols |

**Decision: grouped list, full width, no pane in this phase; in-place expand
(`e`) is kept because in a single-column list it no longer misaligns anything
and gets the whole width.** The detail pane is a *deliberate deferral*, not a
rejection: it is curses-feasible (a second `_safe_addstr` region and a focus
flag), but it is a second layout band with its own goldens and key model, and
nothing in D1–D15 needs it. The kanban is replaced, not kept as a toggle: two
layouts double the hit-testing, the help text and the frame goldens, and
G1–G3 are properties of the kanban's shape, not of its tuning.

Why the evidence points this way, in `tui-design` terms: the dominant loop is
*scan a list and act on one row* (k9s, lazygit's per-panel lists), not *compare
two columns side by side* (the only case `visual-patterns.md` gives for a
persistent multi-panel). A fixed grid has nowhere to go at 80 and 60 columns
(§7.1: three columns, two columns, horizontal scroll), while a single list
"just narrows" (`visual-patterns.md` → *Responsive design*). The §5.1 curve —
data share *falling* from 29 % to 17 % as the terminal grows — is the signature
of a layout whose unit (a 24-cell card) does not scale with width; a row whose
summary cell is the flex cell inverts that curve.

**Spatial memory: what the choice costs and what it buys back.**

| Lost | Bought back |
|---|---|
| Columns as places: "In Review is to the right of In Progress" | Groups as a fixed vertical order that never depends on the cursor (G3). `▾ In Progress` is always above `▾ In Review`; folding is the only thing that moves rows, and the user does it |
| `←` / `→` as "go to the neighbouring status" | `←` / `→` fold / unfold the cursor's group; `Tab` / `Shift-Tab` jump to the next / previous group header — one keystroke per status, as before, and the Jobs-tab meaning of `←` (collapse) now matches instead of colliding |
| A column header per status always on screen (the distribution glance) | Folded groups are one header row each with their count (`▸ Done (3)`), so the whole distribution is on screen as a stack of headers once the open groups are scrolled past; the title row keeps the two actionable counts (`34 in progress · 2 blocked`) |
| Independent per-column vertical scroll | One scroll axis with a position indicator (`row 3/61`) on the header row (G8) |

**Group order** (attention-first; `DEFAULT_COLUMNS` is reordered, a user's own
`aiw-jira-columns.json` keeps its order because the group order *is* the
config order): In Progress, Blocked, In Review, Ready, Stage, Deploying,
Deployed, Done, then one group per unmapped status (split from `other` by
status name, sorted by count) — a row never has to say what its group header
already says, which removes the `[Status]` prefix (G5, redesign §1.2 N).
Default fold state when the `jira_collapsed_columns` pref is absent: Stage,
Deployed, Done and the unmapped groups folded; a folded group whose tickets
include a 🔥 / 📌 shows `🔥 1` after the count so a tier is never hidden.
Empty groups stay hidden under the existing `jira_hide_empty`.

### P2.3 Sketches

Fixture data (`tmp/cb-agents-jira-ui-review/seed.py`), cursor on PAYM-207,
`NO_COLOR`, card lines 1 unless stated. Cells per column come from
`row_layout(w)` (P2.5); `KEY` width is the longest key on the board clamped to
8..14 (fixture: 9, real boards: 10).

**200 columns** (band `≥ 100`: `MK 3 · KEY · T 1 · P 3 · AGE 5 · LINKS 16`; summary = 200 − 45 = 155):

```
 ╭────────╮ ╭───────╮ ╭────────╮
 │ 1:Jobs │ │ 2:PRs │ │ 3:Jira │  sort:rank  synced 15s ago  auto:120s
─┴────────┴─┴───────┴─╯        ╰─ 59 tickets · 34 in progress · 2 blocked ─────────────────────────────────────────────────────────────────────────────────────────────── RAM: 18.2GB / 24GB used ─


    KEY        SUMMARY                                                                                                                                      T P      AGE  LINKS                row 2/61
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
▾ In Progress (34)  · 1 stale
🔥  PAYM-207   Checkout widget retries the charge with a stale idempotency token after the gateway answers 202 and leaves the spinner running forever ✹ !!!   ◷12d  MPW#547✓A ⚙2!
📌  PAYM-208   Pinned item: audit the ledger export                                                                                                           !       12h
    PAYM-201   In-progress item 1: webhook retry handling                                                                                                     !!!      7h
    PAYM-209   日本語のサマリー テスト 決済ウィジェット                                                                                                        !       12h
    PAYM-210   Fix 🔥 hot path ✅ done                                                                                                                      ✹ !!      12h  ⚙1
    PAYM-212   Sub-task of the retry epic                                                                                                                   ↳          12h
    PAYM-950   Reassigned away from me ↷ unassigned                                                                                                           !        7h
▾ Blocked (2)
    PAYM-301   Flagged while in review: PCI scope question · In Review                                                                                      ✹ ⚑        1d  MC#99✗A
    PAYM-302   Checkout widget retries the charge with a stale idempotency token after the gateway answers 202 … · In Progress                            ✹ ⚑       ◷9d  ⚙1!
▾ In Review (6)  · 5 no PR
    PAYM-401   In review item 1: ledger totals                                                                                                                !!       1d  no PR
    PAYM-901   Watched: Jane's chargeback dashboard @Jane                                                                                                     !       11d  no PR
▾ Ready (6)
    PAYM-101   Ready item 1: refund flow polish                                                                                                               !!       1d
▸ Stage (3)
▸ Deployed (2)
▸ Done (3)
▸ Backlog (1)
▸ In Refinement (1)
▸ Product Definition (1)
 Enter=view  s=status  a=assign  n=implement  /=filter  F=presets  .=actions  Space=select  o=browser  c=current  t=pin  e=expand  r=sync  q=quit  ?=help
```

**120 columns** (same band; summary 75): identical cells, summary truncates
PAYM-207 at `…answers 202 and leaves th…`; the footer shows through
`e=expand`.

**80 columns** (band `72–99`: `MK 3 · KEY · T 1 · P 3 · AGE 5 · LINKS 14`; summary = 80 − 43 = 37):

```
 ╭────────╮ ╭───────╮ ╭────────╮
 │ 1:Jobs │ │ 2:PRs │ │ 3:Jira │  sort:rank  synced 15s ago  auto:120s
─┴────────┴─┴───────┴─╯        ╰─ 59 tickets · 34 in progress · 2 blocked ──────


    KEY        SUMMARY                                 T P    AGE  LINKS  2/61
────────────────────────────────────────────────────────────────────────────────
▾ In Progress (34)  · 1 stale
🔥  PAYM-207   Checkout widget retries the charge w… ✹ !!!  ◷12d  MPW#547✓A ⚙2!
📌  PAYM-208   Pinned item: audit the ledger export    !      12h
    PAYM-201   In-progress item 1: webhook retry ha…   !!!     7h
    PAYM-202   In-progress item 2: webhook retry ha… ✹ !!     12h
    PAYM-203   In-progress item 3: webhook retry ha…   !!     16h
    PAYM-204   In-progress item 4: webhook retry ha… ↳ !      21h
    PAYM-205   In-progress item 5: webhook retry ha… ◆ !       2h
    PAYM-206   In-progress item 6: webhook retry ha…           7h
    PAYM-209   日本語のサマリー テスト 決済ウィジェット      !      12h
    PAYM-210   Fix 🔥 hot path ✅ done                ✹ !!     12h  ⚙1
    PAYM-211   No description on this one                      12h
    PAYM-212   Sub-task of the retry epic             ↳         12h
    PAYM-213   In-progress item 13: webhook retry h…   !!!    16h
    PAYM-214   In-progress item 14: webhook retry h… ✹ !!     21h
    PAYM-215   In-progress item 15: webhook retry h…   !!      2h
 Enter=view  s=status  a=assign  n=implement  /=filter  F=preset  .=menu  ?=help
```

16 rows carry the list (1 header + 15 tickets) against 16 rows for 5⅓ cards
today; the summary gets 37 cells on one row against 21 × 2 with word-wrap
loss. The footer is exactly 80 cells and shows every key D6 asked for.

**80 columns, card lines 2** — a dim second line under each row, starting at
the summary's x, holding the rest of a truncated summary and then
` · sprint · labels · ↑ parent`:

```
🔥  PAYM-207   Checkout widget retries the charge w… ✹ !!!  ◷12d  MPW#547✓A ⚙2!
               ith a stale idempotency token after the gateway answers 202 and l…
📌  PAYM-208   Pinned item: audit the ledger export    !      12h
               PAYM 2026-20
```

**60 columns** (band `56–71`: `MK 3 · KEY · TP 4 merged · AGE 5 · LINKS 8 compact`; summary = 60 − 35 = 25):

```
    KEY        SUMMARY                   TP    AGE  LINKS  2/61
────────────────────────────────────────────────────────────
▾ In Progress (34)  · 1 stale
🔥  PAYM-207   Checkout widget retries… ✹!!! ◷12d  PR✓ ⚙2!
📌  PAYM-208   Pinned item: audit the …  !     12h
    PAYM-201   In-progress item 1: web…  !!!    7h
    PAYM-210   Fix 🔥 hot path ✅ done   ✹!!    12h  ⚙1
▾ Blocked (2)
    PAYM-301   Flagged while in review… ✹⚑      1d  PR✗
 Enter=view  s=status  a=assign  n=implement  ?=help
```

The compact LINKS cell keeps the bridge (D1) by dropping the repo abbreviation
and PR number (`PR✓` = PR with passing CI) and keeping `⚙N!` verbatim.

**60 columns, card lines 2**: as at 80, the dim line carries the summary rest;
at this width it is the only way to read a long summary without Enter.

**40–55 columns** (band `40–55`: `MK 3 · KEY · LINKS 8`; T, P and AGE drop; summary = w − 24): the key, the summary and the bridge survive; age and priority
live on line 2 / in the modal. Below 40 columns or below 9 rows the dashboard's
existing floor applies with a truthful message: `Terminal too small — need
40×9` (`cb-agents-dash.py:12342`, message sharpened).

**Card** (one row; cells left to right, fixed except SUMMARY):

| Cell | Width | Content | Rule |
|---|---|---|---|
| MK | 3 | `🔥` current / `📌` pinned (2 cells, W-class) then `●` when multi-selected, else space; plain rows blank | the only per-row marker that is *not* on every row |
| KEY | 8..14 | key, bold, key tone by priority (P2.4) | never truncated |
| SUMMARY | flex | summary; ghost appends ` ↷ Jane` / ` ↷ unassigned` (dim); watched-not-mine appends ` @Jane` (dim); Blocked rows append ` · In Review` (dim, real status); all suffixes yield to the summary when the cell is short | the only cell that shrinks |
| T | 1 | `✹` Bug · `◆` Epic · `↳` Sub-task; blank for Task / Story / Improvement / other | marks only what changes handling (G4) |
| P | 3 | `!!!` Blocker · `!!` Critical · `!` Major; blank Standard / Minor / Trivial; `⚑` replaces the marks when flagged | no case-only pairs (G4); blocked = group + `⚑`, two cues (G5) |
| AGE | 5 | `12d` right-aligned; `◷12d` when stale (In Progress / In Review, ≥ `jira_stale_days`) | one glyph only on the exception (G6) |
| LINKS | 16 / 14 / 8 | `MPW#547✓A ⚙2!`; compact `PR✓ ⚙2!`; `no PR` dim only in In Review | fixed column: never dropped before the summary (D1) |

Expanded row (`e`): up to `JIRA_EXPAND_LINES` rendered description lines
below the row, dim, indented to the summary x, full width to the right edge,
then `… (Enter for the full ticket)` when cut (G10: there are no neighbouring
columns to misalign).

#### State transitions

| State | Title row (tabs row, right) | Message row (y = 4) | Body (from rows_y) | Footer |
|---|---|---|---|---|
| No credentials | `not synced` | blank | `No Jira credentials — press Enter to set JIRA_EMAIL / JIRA_API_TOKEN (saved to .env)` | ` Enter=set credentials  S=settings  ?=help  q=quit` |
| First sync (credentials, empty cache) | `syncing…` | blank | `Syncing your tickets…` then `Syncing your tickets… 4s` once past 2 s | ` r=sync  S=settings  ?=help  q=quit` |
| Loading with a cache | `syncing… (cached 3h ago)` | blank | the list from the cache, keys live | normal |
| Empty board (synced, nothing assigned) | `synced 2s ago` | blank | `No tickets assigned to you — W watches one by key, r syncs again` | ` W=watch key  r=sync  S=settings  ?=help  q=quit` |
| Filtered to nothing | normal | ` filter: nomatch` | `No tickets match — Esc clears the filter` | normal |
| Partial sync (incremental failed, cache present) | `cached 3h ago · retry in 42s` (`auto:120s` suppressed while backing off) | ` jira: <error>  (r=retry)` | list from the cache | normal |
| Auth error | as partial sync | ` jira: 401 — check JIRA_API_TOKEN  (Enter=set credentials · r=retry)` | list from cache, or the no-credentials body when the cache is empty | adds `Enter=credentials` when the body is empty |
| Rate limit | `cached 3h ago · retry in 43s` | ` jira: rate limited — retry in 43s` | list from cache | normal |
| Network | `cached 3h ago · retry in 120s` | ` jira: Jira unreachable (connection refused)  (r=retry)` — errno stripped (G15) | list from cache | normal |
| Stale cache (older than 2× refresh, no error) | `cached 3h ago` in the warning tone | blank | list | normal |
| Too small | — | — | `Terminal too small — need 40×9` at (0, 0); keys still processed | — |

The three-fold repetition of the no-credentials state (G12) collapses to one
body line plus a context footer; the message row carries only live errors.

### P2.4 Badge hierarchy and semantic tokens

Which indicators earn a cell on the row, by band (P2.3), and where the rest
goes:

| Indicator | 40–55 | 56–71 | 72–99 | ≥ 100 | Elsewhere |
|---|---|---|---|---|---|
| Tier 🔥 / 📌 | MK | MK | MK | MK | group header `🔥 1` when folded |
| Selection `●` | MK | MK | MK | MK | title `[N selected]` |
| Key (priority tone) | KEY | KEY | KEY | KEY | — |
| PR label + CI / review | compact | compact | full | full | modal Links row, `P` |
| Jobs `⚙N!` | yes | yes | yes | yes | modal Links row, `J` |
| Ghost `↷ who` | summary suffix | summary suffix | summary suffix | summary suffix | modal header |
| Watched `@who` | summary suffix | summary suffix | summary suffix | summary suffix | `F` → `is:watched` |
| Flag `⚑` | — | TP | P | P | Blocked group itself |
| Priority `! !! !!!` | — | TP | P | P | line 2 / modal |
| Type `✹ ◆ ↳` | — | TP | T | T | modal header |
| Stale `◷` + age | — | AGE | AGE | AGE | group header `· N stale` |
| Real status (Blocked / unmapped) | — | — | summary suffix | summary suffix | own group for unmapped; modal header |
| Sprint · labels · parent | — | — | line 2 | line 2 | modal |
| `no PR` (In Review) | — | — | LINKS | LINKS | header `· N no PR` |

Drop rule: cells are fixed; only SUMMARY shrinks, and its suffixes (`↷`, `@`,
`· status`) are dropped before its text. Nothing in LINKS is ever cut for the
summary's sake, which closes D1 by construction; the ghost cue is 1 cell plus
a name, so D2 cannot recur. For the kanban interim (step 2), `_badges` is
reordered to `↷ · PR · ⚙ · ⚑ · ◷ · type · priority · name` and the loop skips a
badge that does not fit instead of breaking.

**Semantic style tokens.** Today's tones are colour names (`red`, `yellow`,
`dim`, `red_bold`, …) chosen at ~14 call sites. The tokens below replace them;
one table in `cb-agents-jira.py` maps token → ANSI SGR (plain render) and one
in `cb-agents-dash.py` maps token → `curses.color_pair(C_*) | attrs`, built on
the `C_RED / C_YELLOW / C_GREEN / C_DIM / C_CYAN` pairs the Jobs and PRs tabs
already use. Colour never stands alone: every token names the non-colour cue
that carries its meaning under `NO_COLOR` or on a monochrome terminal.

| Token | Colour | Monochrome | Non-colour cue |
|---|---|---|---|
| `key.urgent` (Blocker / Critical) | red bold | bold | `!!!` / `!!` in P |
| `key.major` | yellow | — | `!` in P |
| `key.low` (Minor / Trivial) | dim | dim | blank P |
| `ghost` | dim | dim | `↷ who` suffix |
| `blocked` | red | — | `⚑` in P, Blocked group |
| `age.fresh` (< 2 d) | dim | dim | the number |
| `age.old` (> 7 d) | yellow | — | the number |
| `age.stale` | red bold | bold | `◷` in AGE |
| `ci.pass` / `ci.fail` / `ci.pending` / `ci.merged` | green / red / yellow / dim | — / — / — / dim | `✓ ✗ ● ⇡` in the label |
| `watch` | dim | dim | `@who` |
| `muted` (headers' facts, line 2, hints) | dim | dim | position |
| `emphasis` (keys, group titles, column header) | bold | bold | — |
| `sync.warn` (message-row errors, stale title age) | yellow | — | the words `jira:` / `cached` |

Colour-only today, fixed by the pairing above: priority tone on the key (now
paired with `!` marks), the age bands (dim/yellow stay colour-only on purpose —
they are *tuning*, the number is the information), stale (paired with `◷`),
CI tone (already paired with the glyph), blocked (paired with `⚑`). `NO_COLOR`
is honoured dashboard-wide: `_init_colors` initialises no pairs and
`color_pair()` resolves to 0, so bold / dim / reverse remain.

**Glyph audit** (`curses-tui`: W/F-class for 2 cells, text presentation for 1):
kept — `🔥` `📌` (W, 2 cells), `✹ ◆ ↳ ⚑ ◷ ⚙ ✓ ✗ ⇡ ↷ ▸ ▾` (N, 1 cell, no VS16),
`● …` (A, 1 cell in Western locales, already in use on the other tabs);
dropped — `👁` (N-class but ≥ U+1F300, so `cell_width` budgeted 2 while
`wcwidth` says 1: D13) replaced by the ASCII `@who`; `☐ ▲ ◇` (type glyphs for
Task / Story / other); the `B C M m t` letters. `cell_width`
(`cb-agents-jira.py:1523`) adopts the dash's `char_width` rule (W/F → 2,
`Mn Me Cf Cc` → 0, else 1) so the two width functions can never disagree
again. `✅` inside a *summary* is user data and is measured, not chosen.

### P2.5 Hotkeys, footer, help, Actions menu

Every key keeps firing through `_handle_jira_key` (spec §3.4), so no Jira key
can trigger a Jobs-tab action. Changes, checked against §3.4's collision list
(`a` archive→assign, `s` sort→status, `x` delete→fold, `w` wrap→watch, `Tab`
sort→group):

| Key | Today | Proposed | Why |
|---|---|---|---|
| `←` / `→` | previous / next column; `←` collapses an expanded card | fold / unfold the cursor's group (`←` on an expanded row still collapses it first) | there are no columns; `←` = collapse now *matches* the Jobs / PRs meaning |
| `Tab` / `Shift-Tab` | next / previous column | next / previous group header | one key per status, as before; non-destructive on both tabs |
| `x` | collapse the column to a strip | toggle fold of the cursor's group | same intent, same pref (`jira_collapsed_columns`) |
| `↑ ↓ PgUp PgDn Home End Ctrl-D/U` | within the column | across the flat row list (headers are landable) | one code path; `↑` at the top still focuses the tab strip |
| `Esc` | clear selection, else quit confirm (D5) | clear selection → clear filter → collapse expanded rows → quit confirm | the "get me out" ladder |
| `.` | inert on this tab | Actions menu for the cursor ticket / selection, every Jira action with its key | the long tail the footer no longer lists |
| `e` / `E` | expand in place (breaks alignment: G10) | expand in place, full width | kept; the pane is deferred |
| `O` | open the current 🔥 ticket(s) | unchanged | — |
| everything else (`Enter o D v s a A H w W n ^N L P J y Y c t p + - F r R S ? m q Space /`) | — | unchanged | — |

Nothing is removed: all 35 bindings stay reachable, and all of them appear in
`.` and `?`.

**Footer** (D6). Hints are a priority-ordered list rendered by a pure
`footer_hints_text(hints, width, tail)` that emits the longest prefix of the
list that fits with the tail always present; the PRs / Jobs footers can adopt
it later. Board context:

```
 Enter=view  s=status  a=assign  n=implement  /=filter  F=preset  .=menu  ?=help      (80 cells exactly)
 Enter=view  s=status  a=assign  n=implement  ?=help                                   (60)
 … F=presets  .=actions  Space=select  o=browser  c=current  t=pin  e=expand  r=sync  q=quit  ?=help   (≥ 120; long labels when ≥ 100)
```

`?=help` is the pinned tail at every width; `q` joins at ≥ 100 (it is also
under `?`, and Ctrl-C works). Context footers for the empty states are in
P2.3. The modal footer uses the same renderer with the tail `Esc=close`:
` ↑↓=field  Enter=edit  Space=toggle  Ctrl-S=save  s=status  a=assign  Esc=close` fits 80.

**`.` Actions** carries the whole Jira action list with keys, titled with the
ticket (`Actions — PAYM-207`) or `Actions — 3 selected`, grouped in the menu's
existing fuzzy picker: open / details / browser / copy key / copy URL, status /
assign / assign to me / hide, implement (Claude) / implement (Devin) / link job
/ open PRs / jump to jobs, current / pin / promote / demote / watch / unwatch,
fold group / expand description / comments / edit description, sync / full
sync / presets / settings.

**`?` help** (D8): `→ / l / Space / PgDn` page down, `← / h / b / PgUp` page
up; only `Esc`, `q`, `?` and Enter (when not typing) close it. Descriptions
wrap to the width (`help_lines(sections, query, width)` emits continuation
lines) so nothing is cut mid-sentence at 80. Sections renamed Board → List,
column wording → group wording.

**Other overlays**: `F` presets — Esc cancels like every other picker, `c`
clears the presets (footer says so) (G13); status menu omits the ticket's
current status unless it is the only destination (D14); `n` skips "Cancel this
new job?" when the prompt is untouched (D15); the credentials prompt accepts
Tab as "next field" (D10); single-line prompts blank the whole bottom row
(D11); Settings › Jira rows show their current value (D12).

**Modal** (D7, G11): rows reorder to Summary · Status · Assignee · Priority ·
Labels · Parent · Links · **Description** (6 rendered lines, `e` expands) ·
Comments · ── custom editable fields ── · `[ Save ]`; the raw `description`
form row goes (the section is the field; `D` edits). At 80x24 the description
starts on row 12 and the custom fields scroll in below.

### P2.6 `./cb jira`

Stays a faithful linear rendering (D9): same group order and titles as the
list (`## In Progress (34)`), same row cells through the same `row_segments`
(`KEY  SUMMARY  T P  AGE  LINKS`, so a linked PR, `⚙N`, `◷`, `↷ who`, `@who`
all print), the type / priority word columns dropped (fixes the
`Improvement` overrun). Width: the terminal width when stdout is a TTY,
`--width N` to pin it, no truncation when piped (a `grep` consumer wants the
whole line). Folded groups print in full (plain output has no folds);
`--hyperlinks` / `--color` as today. The 80-column `--color never
--hyperlinks never` form:

```
## In Progress (34)  · 1 stale
🔥  PAYM-207   Checkout widget retries the charge w… ✹ !!!  ◷12d  MPW#547✓A ⚙2!
📌  PAYM-208   Pinned item: audit the ledger export    !      12h
    PAYM-201   In-progress item 1: webhook retry ha…   !!!     7h
    …
    PAYM-950   Reassigned away from me ↷ unassigned     !       7h

## Blocked (2)
    PAYM-301   Flagged while in review: PCI scope q… ✹ ⚑       1d  MC#99✗A
```

### P2.7 Findings → where each is resolved

| Finding | Step | Finding | Step |
|---|---|---|---|
| D1 badge drop stops at first miss | 2 (interim) → 4 (links column) | G1 24-cell columns | 4 |
| D2 ghost badge never fits | 2 → 4 | G2 Done / Deployed weigh as In Progress | 4 (order + folds) |
| D3 orphan `(no PRs or jobs)` | 2 | G3 visible columns follow the cursor | 4 |
| D4 `‹` overdraw | 3a (markers move to the rule row; gone in 4) | G4 markers on 100 % of cards | 4 (cells) + 5 (glyph set) |
| D5 Esc asks to quit | 3a | G5 blocked = four cues | 4 |
| D6 footer cannot show `?` | 3b | G6 stale / `no PR` noise | 4 + 5 |
| D7 modal hides the description | 6a | G7 title repeats counts | 5 |
| D8 help closes on `→`, cut lines | 3b | G8 no scroll indicator | 4 |
| D9 `./cb jira` width / cues | 6b | G9 card lines 1 unusable | 4 (one row *is* the design) |
| D10 Tab in credentials | 3a | G10 expand misaligns | 4 |
| D11 stray `m` | 3a | G11 modal field order | 6a |
| D12 Settings values | 6a | G12 empty state ×3 | 6c |
| D13 `👁` width | 5 | G13 `F` Esc clears | 3a |
| D14 current status as destination | 6a | G14 35 bindings, reflex risk | 3b (footer + `.`), 4 (`←` now matches) |
| D15 `n` cancel confirm | 6a | G15 back-off title / errno | 6c |

**Deliberately left alone, with reasons**: the detail pane (P2.2 — deferred,
not needed by any D); sticky group headers and `g`+digit group jumps (no
evidence of need; `Tab` covers it); the spare row y = 3 (`MSG_Y` is shared
by every tab, so moving the message row is a dashboard change, not a Jira
one; the list already quadruples rows-per-ticket); the ~20 occasional
bindings (reachable through `.` and `?`, which is where the long tail belongs
per `interaction-patterns.md` → *Discoverability*); the status / assignee /
comments overlays' own layouts (§7.2 found them fine down to 40 columns).

### P2.8 Implementation plan

One commit per step; each names the goldens it changes and the tests that
prove it. Golden frames change only in the step whose purpose is that change.
Isolated state for every run (redirected `HOME`, every `CB_AGENTS_*` path,
`--jobs-dir` / `--sidecar` / `--archive-dir` / `--archive-log`, `fake_jira.py`
through `seed.py`, the Phase 1 shims).

| Step | Change | Goldens changed | Tests |
|---|---|---|---|
| 1 | Frame-snapshot harness: `tests/cb-agents/ht_frames.py` (from `htlib.py`), `tests/cb-agents/jira_seed.py` (from `seed.py`), `test_dash_jira_frames.py` driven by `dash-jira-frames.test.ts`; goldens under `tests/cb-agents/fixtures/jira-frames/` pinning today's board at 80x24 and 60x24, card lines 1 and 2 (cursor on PAYM-207, Blocked, a collapsed column, ghost, watched, pinned, current) and `./cb jira --color never --hyperlinks never` at 80; `UPDATE_GOLDEN=1`; unified diff on failure; skip with reason without `ht` (`brew install montanaflynn/tap/ht`) | none (pins) | `test_dash_jira_frames.py` |
| 2 | Badge order `↷ PR ⚙ ⚑ ◷ type priority name`, skip-not-break; ghost = `↷` + optional name; `_jira_card_base_lines` passes the pref, not the row count (D1 D2 D3) | `board__80x24__cl2__*`, `board__60x24__cl2__*` (PAYM-207 gains `⚙2!`, PAYM-950 gains `↷`, orphan rows vanish) | `test_jira_board.py` `card_segments` at 24 / 40 / 60: PAYM-207 shows `⚙2!` at 24 and the PR at 40; ghost shows `↷` at 24; no links line unless `lines == 3`; `test_dash_jira_board.py` orphan-row case |
| 3a | `‹ ›` on the rule row (D4); Esc ladder (D5); Tab accepts in `_input_prompt` (D10); prompts blank the bottom row (D11); `F` Esc cancels, `c` clears (G13) | `board__80x24__cl2__hscroll-last`, `board__60x24__cl2__hscroll-last` | `test_dash_jira.py`: Esc with filter clears it, with expansion collapses, bare → quit confirm; `test_dash_jira_credentials.py`: Tab moves to the token field; `test_dash_jira_board.py`: `F` Esc leaves presets, `c` clears |
| 3b | `footer_hints_text`; `JIRA_FOOTER_HINTS` / modal hints; `.` → `jira_action_entries`; help paging keys + wrap (D6 D8 G14) | every board / modal golden's last row; help goldens | `test_jira_board.py` footer at 60 / 80 / 120 contains the D6 keys and ends with `?=help`; `test_dash_actions_menu.py` Jira entries cover every `_handle_jira_key` action; `test_dash_help_search.py` wrap + `→` pages; the existing footer-vs-help grep test |
| 4 | Grouped list: `build_groups`, `flatten_rows`, `row_layout`, `row_segments`, `header_segments`, `links_cell` in `cb-agents-jira.py`; `_draw_jira` list + hits; `jira_cursor` / `jira_scroll` replace `jira_col` / `jira_row` / `jira_hscroll` / `jira_vscroll`; `←→ Tab x` fold / group keys; mouse; `DEFAULT_COLUMNS` order; default folds; `other` split; `JIRA_CARD_LINE_CHOICES = (1, 2)` with 3 → 2 migration; packer / layout / dividers / strips removed (G1 G2 G3 G5 G8 G9 G10 + D1 D2 by construction) | every board golden re-pinned (the step's purpose); new `board__120x40`, `board__200x50`, `board__40x24` | `test_jira_board.py` for every new pure function at each band width; `test_dash_jira.py` / `test_dash_jira_board.py` navigation, fold, group-jump, Esc, mouse, `_tab_state`; the change / links / edit / modal suites pass unchanged except cursor helpers |
| 5 | Semantic tokens + `NO_COLOR` + `cell_width` + title counts (`59 tickets · 34 in progress · 2 blocked`) (D13 G4 G6 G7) | title row of every golden | `test_jira_board.py`: every token in the table has a monochrome mapping and every stateful row cue survives with tones stripped; `cell_width("👁") == 1`; `test_dash_jira.py` title counts |
| 6a | Modal row order + description section; status menu omits current; `n` untouched-prompt; Settings values (D7 D11 D12 D14 D15 G11) | `modal__80x24__*` | `test_dash_jira_modal.py` row order and 80x24 description visibility; `test_dash_jira_change.py` menu omits current; `test_dash_jira_links.py` `n` Esc without confirm; `test_dash_settings.py` values |
| 6b | `./cb jira` through `row_segments`, width handling, `--width` (D9) | `plain__80` | `test_jira_board.py` `format_board_plain` at 80 / unlimited with links, ghost, stale; `test_dash_jira.py` `RenderCliTests` |
| 6c | Empty / error states and context footers; back-off title; errno stripped (G12 G15) | `nocreds__80x24`, `sync-*__80x24` | `test_dash_jira.py` `SyncTests` / `DrawSmokeTests` per state |
| 7 | Docs: todo entry, Shipped table, deferrals | — | — |

Verification per step: `python3 -m py_compile scripts/cb-agents-*.py`, the
suites named in the row, `test_dash_jira_frames.py`; one full
`npx vitest run --project cb-agents` before the final commit.

### P2.9 Shipped

Branch `feat/jira-tab-redesign`. The working tree's auto-commit loop split
each step into several commits; the ranges are the step boundaries
(`tmp/cb-agents-jira-redesign/progress.md` has the per-step test counts and
`step*-frames.diff` the frame diffs).

| Step | Commits | Frames changed | Findings closed |
|---|---|---|---|
| 1 harness | `de529f8..3301b76` | 15 board goldens + `plain__80` pinned as-is | — (D1 D4 D6 pinned verbatim) |
| 2 badges | `88d6643..3c1d8e7` | 10 (card line 1; orphan rows gone) | D1 (interim), D2, D3 |
| 3a markers / Esc / prompts | `1d88c89..26d9c78` | 14 (`‹ ›` to the rule row) | D4 D5 D10 D11 G13 |
| 3b footer / `.` / help | `76e635a..d78755f` | 15 footers; `07-help-p1` new | D6 D8 G14 (part) |
| 4 grouped list | `75e1973..a50f38c` | every board golden; 120x40 / 200x50 / 40x24 / 80x40 added | G1 G2 G3 G5 G8 G9 G10; D1 D2 final; D4 moot |
| 5 tokens / cues | `61fffe4..e2b5ba1` | title row everywhere; cl2 word boundaries; `no PR` rows | D13 G4 G6 G7 + NO_COLOR, Esc→`e` crash |
| 6a modal / menus / settings | `e5029c4..814db3f` | `modal__80x24` new | D7 D12 D14 D15 G11 |
| 6b `./cb jira` | `22cc963..23903fa`, `7e72557..` | `plain__80` (rows + links at `--width 80`) | D9 |
| 6c states | `acd3478..206ad13`, `..99a7c47` | `06-filter-nomatch`; 6 state goldens new; `sync-auth` title | G12 G15; D6 (context footers) |

Deviations from the plan above, all deliberate: the plain render needed the
PR cache + jobs sidecar loaded in `main()` to show links (6d, done); at 80
columns the no-credentials line wraps to two rows; auth errors show
`· retry: r` in the title because they have no `retry_at`; the seed's
"blocked" jobs read as stale in an isolated HOME, so no golden exercises
`⚙N!` (unit tests do). Deferred as stated in P2.7: detail pane, sticky
headers, `g`+digit, the `MSG_Y` row. Full suite: 195 / 203 vitest cases; the
8 failures pre-date the branch or belong to concurrent work in the same tree
(listed in `docs/todos/todo-agents-jira-tab.md`, last section).
