# cb agents: Jira tab redesign

Plan for reworking the contents of the Jira tab in `./sb agents`
(`scripts/sb-agents-dash.py`, `scripts/sb-agents-jira.py`). Written
2026-10-14 against the tab as built by `docs/todos/todo-agents-jira-tab.md`
(phases 1-7, 105 commits, 518 Python test cases). Nothing below is built.

The data layer (REST client, sync model, cache, ghosts, pins, links bridge,
transitions, assignee, editmeta modal, notifications) is not in question and
stays as it is. This plan is about what is on screen and how it is reached.

## 1. What is wrong today

Frames were captured from the real on-disk cache (73 tickets, PAYM / BENG /
SEC / CAB) with the test harness' mocked screen, at 200×50, 120×40 and 80×24.
The capture script is `tmp/jira-frame-dump.py` (local, gitignored); it is the
seed for the golden-frame tests in §6.

### 1.1 The screen

| # | Observation | Evidence | User harm |
|---|---|---|---|
| A | ~~Five blank rows between the tab strip and the board~~ **Corrected** (see `docs/investigations/sb-agents-jira-tab-ui-review.md` §3.1/§5.1): the real dash uses `PLAIN_LAYOUT (5, 6, 7)` via `_layout()`; the mocked-screen capture drew at `ROWS_Y=10`. Two rows sit between the tab strip and the header: y=3 (never written on this tab) and y=4 (message/flash row) | At 80×24: 16 card rows → 5⅓ cards per column at 2 lines; 8 of 24 rows are chrome |
| B | Seven equal columns at a 24-cell minimum | `JIRA_COL_MIN = 24`; the board scrolls horizontally with `‹ ›` markers | At 120 cols only Ready / In Progress / In Review / Stage are visible; Deployed, Done, Other are off-screen with a single `›` as the cue, while the title row still lists all seven counts. Which column is on screen depends on where the cursor is, so spatial memory breaks |
| C | Summaries get ~21 cells × 2 rows | `card_segments` line 2 is `width - 3`; `JIRA_SUMMARY_LINES = 2` | Nearly every summary truncates (`[PSDK] Mobile payment UX: card icon overla…`). Prefixes the team writes (`[FE]`, `[SDK]`, `[PSW]`) and the `[Product Definition]` status badge consume the first row of the summary in Other |
| D | Column height is independent per column | Expanding a card (`e`) pushes only its own column | After one `e` the rows of neighbouring columns no longer line up; the 20-cell wrapped description is unreadable (`Two mobile UX issues / observed while paying / on a property's / booking engine`) |
| E | Equal weight for unequal columns | Done (7 resolved tickets) and Other (18 backlog tickets) get the same width and position as In Progress | The question the tab exists to answer ("what am I on, what do I need to move") competes for space with history and backlog |
| F | Orphan `(no PRs or jobs)` line after the last card of every fully visible column | `_jira_card_base_lines` returns `JIRA_CARD_LINES` (= 3) in 2-line mode; `card_segments(..., lines=3)` treats `lines >= 3` as "add the links line". Every card therefore renders four lines into a three-line slot; the next card overdraws the fourth except at the end of a column | Visible garbage under In Progress, In Review, Deployed and Done in the 200×50 frame; wasted render work on every card |
| G | 1-line mode is unusable | `PAYM-12883 PSW: Cr… 138d` - key (10) + age (4) + spacing leave 7 cells of summary at 24 wide | The "dense board" option is denser but conveys nothing |

### 1.2 The signals

Clutter audit on the 200×50 frame (card line 1 = `KEY type pri flag stale ghost watched PR jobs … age`):

| # | Observation | User harm |
|---|---|---|
| H | A type glyph on **every** card: `▲ ☐ ✹ ◆ ↳ ◇` | A marker present on every row marks nothing. `◇` ("other type") is what Improvement gets - the most common type on this board wears the "unknown" glyph |
| I | Priority letters `B C M` red, `m t` dim | `M` (Major) and `m` (Minor) differ by case only; at a glance they are the same mark. Minor / Trivial never change what a developer does next |
| J | `◷` stale on 7 of 8 In Progress cards | When almost everything is stale the stale mark is noise. The age cell (`120d`) already says it; two signals for one fact |
| K | Age right-aligned on every card, including Ready (`138d`, `315d`) and Other (`847d`) | Age matters where a ticket is in motion (In Progress, In Review, Stage waiting for verification). On a backlog card it is only a reminder of how old the backlog is |
| L | Badge drop order when the column is narrow: type, priority, flag, stale, ghost, watched, **PR, jobs** last | The ticket ↔ PR ↔ job bridge - "the second half of the value" per the original plan - is the first thing cut. At 24 cells it is effectively never shown on the card |
| M | Title row: `18 ready  8 in progress  6 in review  14 stage  2 deployed  7 done  18 other` | Duplicates the column headers (`Ready (18)` …) one row above them |
| N | `[Product Definition]` / `[In Refinement]` / `[Pending]` / `[Backlog]` prefixes in Other | Four real statuses are flattened into one bucket and then re-labelled card by card, eating the summary row. The status is the single most useful fact about an Other ticket and it is rendered as a dim prefix |

### 1.3 The interaction

| # | Observation | User harm |
|---|---|---|
| O | `JIRA_FOOTER` is ~330 cells, 30 bindings | At 120 cols it truncates after `H=hide`; the keys that follow (`n`, `L`, `P`, `J`, `c`, `t`, `F`, `x`, `O`, `w`, `W`, `y`, `/`, `r`, `R`, `S`, `?`, `q`) are invisible. A footer that cannot be read is not discoverability |
| P | ~35 single-key bindings on one screen, several contradicting the sibling tabs (`a` archive → assign, `s` sort → status, `x` delete → collapse, `w` wrap → watch) | High memorisation load; a Jobs-tab reflex on the wrong tab does something unexpected. The capitals (`D`, `H`) were chosen as guards, which admits the problem |
| Q | Two disclosure paths with different costs: `e` (in place, breaks alignment, 20-cell wrap) and `Enter` (full-screen modal, loses the board) | No middle ground: "glance at this ticket while keeping my place" does not exist |
| R | Modal footer `JIRA_MODAL_FOOTER` is ~200 cells | Same as O |

## 2. Principles for the redesign

1. **The screen answers one question first.** "What am I on and what do I
   need to move" is the stated purpose. Tickets in motion (In Progress, In
   Review, Blocked) get the top of the screen and the full width; history
   (Done) and backlog (Other) are present but folded.
2. **One axis of scrolling.** A terminal is wide and short. Stack the status
   groups vertically so every row has the whole width for its summary; never
   scroll columns sideways.
3. **Stable spatial model.** Group order and positions do not depend on the
   cursor. Collapsing a group is the only thing that moves rows, and the user
   does it.
4. **Progressive disclosure, three steps.** Row (one line) → detail pane
   (read, no mode change) → modal / browser (edit). Each step is one key and
   one key back.
5. **One signal per fact, no marker on every row.** Glyphs appear only when
   they carry information (Bug, Epic, Blocker, flagged, pinned); everything
   routine is blank. Colour never stands alone.
6. **Aligned columns over inline badges.** A fixed, right-aligned age column
   is scannable; `◷` inside a badge string is not.
7. **Advertise ten keys, keep the rest reachable.** Footer = the keys for the
   current context, ≤ 100 cells. Everything else is in the `.` Actions menu
   and `?`.
8. **Degrade by hiding columns, not by truncating the key.** 80×24 and a
   60-column split both have a defined layout (§3.6).

## 3. Proposed design

### 3.1 Shape: grouped list + detail pane

The kanban is replaced by a **grouped list**: status groups stacked top to
bottom, one row per ticket, with an optional **detail pane** on the right.
This is the k9s / lazygit model. The existing `build_board` output
(`{col_id: [cards]}`) is exactly the data a grouped list needs; only the
rendering changes.

Decision: replace, do not keep the board as a second layout. Two layouts
double the test surface, the hit-testing and the help text, and the board's
problems (B, C, D, E, G, L) are structural, not cosmetic. The columns config
file (`~/.claude/aiw-jira-columns.json`) keeps working - a "column" is now a
group.

### 3.2 Layout at 160×40 (pane shown)

```
 ╭────────╮ ╭───────╮ ╭────────╮
 │ 1:Jobs │ │ 2:PRs │ │ 3:Jira │  73 tickets  sort:rank  synced 3m ago  auto:120s
─┴────────┴─┴───────┴─╯        ╰───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────── RAM 12G/32G ─
 filter: proj:PAYM                                                                                  ← row 3: filter / flash (MSG row), else blank
    KEY          SUMMARY                                                                     P  AGE  LINKS            │ PAYM-17979  Task · Standard
 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────  │ In Progress · PAYM 2026-20 · mine
 ▾ In Progress (8)                                                                                                    │ updated 1h ago · created 1d ago
 🔥 PAYM-17979   [Payment SDK] Publish @cloudbeds/payment-sdk-react-native to GitHub Packages (…    1h             │ parent PAYM-17456 [Groundwork] React Nat…
    PAYM-17456   [Groundwork] React Native Payments SDK Port                                 ◆      26d            │ ─────────────────────────────────────────
    PAYM-16402   [PSDK] Mobile payment UX: card icon overlap + numeric keyboard on digit fiel…   120d            │ Links
    PAYM-16732   [PSDK] Add numeric keyboard on mobile for card number, expiry, and CVV fields ↳     120d            │   PSW#547  ✓ CI · approved          (P)
    PAYM-16624   CardReader does not intercept pasted ISO 7813 card data after paste fix      ✹     110d            │   ⚙ 1 job · working                  (J)
 ▾ In Review (6)  · 1 no PR                                                                                           │ ─────────────────────────────────────────
    PAYM-17463   Payment SDK should fail loudly when mapping service is unavailable           ✹      39d  PSW#547 ✓  │ Description                   (D=edit)
    PAYM-16808   Add PBL rollback workflow to payment-sdk-workspaces                                116d  no PR      │  Publish the RN package so consumers…
 ▸ Blocked (0)                                                                                                        │
 ▾ Ready (18)                                                                                                         │  * Package: @cloudbeds/payment-sdk-…
    PAYM-17931   [RN SDK] Terminal and Pay by Link availability from the v2 settings capabil…       23h            │  * Registry: GitHub Packages
    PAYM-17473   PaymentElement loops /v2/settings forever when the call fails, rate limiting … ✹ !   49d            │
    …                                                                                                                 │ ─────────────────────────────────────────
 ▸ Stage (14)  · oldest 260d                                                                                          │ Comments (2)                  (v=all)
 ▸ Deployed (2)                                                                                                       │  Jane Doe · 2d: looks good, merging…
 ▸ Done (7)                                                                                                           │
 ▸ Product Definition (8)                                                                                             │
 ▸ In Refinement (6)                                                                                                  │
 ▸ Pending (3)                                                                                                        │
 ▸ Backlog (1)                                                                                                        │
 ↑↓=move  ←→=fold  Tab=detail  Enter=edit  s=status  a=assign  o=browser  /=filter  .=actions  ?=help
```

Rows: tab strip 0-2 as today; row 3 = filter / flash (today's `MSG_Y`
content); row 4 = list header; row 5 = rule; rows 6 … h-2 = list; h-1 =
footer. That is `PLAIN_LAYOUT` shifted by one for the message row - the
constants become `JIRA_LAYOUT = TableLayout(4, 5, 6)` and `_draw_jira`
stops using `HEADER_Y / SEP_Y / ROWS_Y`. Gain over today: 4 rows.

### 3.3 Row anatomy

```
 MK KEY          SUMMARY (flex) ………………………………………………………………………………  T P   AGE  LINKS
 🔥 PAYM-17463   Payment SDK should fail loudly when mapping service is unav…  ✹ !    39d  PSW#547 ✓ ⚙1
```

| Cell | Width | Content | Rule |
|---|---|---|---|
| MK | 2 + 1 | `🔥` current, `📌` pinned, `●` selected (selected + tier → `●` wins, tier colour on the key) | blank on plain rows |
| KEY | 12 + 2 | `PAYM-17463`, bold; colour by priority (Blocker / Critical red, Major yellow, else default) as today; ghosts dim | never truncated |
| SUMMARY | flex | `summary` through `fit()`; ghost → dim; a ghost appends ` ↷ Jane`; watched-not-mine appends ` 👁 Jane` | the only cell that shrinks |
| T | 1 + 1 | `✹` Bug, `◆` Epic, `↳` Sub-task; **blank** for Task / Story / Improvement / everything else | marks only what changes handling |
| P | 1 + 2 | `!` Major, `!!` Critical, `!!!` Blocker (red bold); `⚑` flagged takes the cell when set (flag outranks priority: a flagged ticket is blocked regardless) ; blank for Standard / Minor / Trivial | no case-only pairs |
| AGE | 4 + 2 | `1h`, `23h`, `39d`, right-aligned, since `updated` | dim < 2 d; default 2-7 d; yellow > 7 d; **red bold when stale** (`is_stale`, In Progress / In Review only). `◷` is dropped - the red age is the signal |
| LINKS | 14 | first PR label with its CI glyph (`PSW#547 ✓`), then `⚙N` / `⚙N!`; `no PR` dim in In Review when there is none | fixed width, never dropped before the summary |

Second row (pref `jira_card_lines = 2`, default **1**): a dim line under
the summary with `sprint · labels · parent key · remaining PR labels`.
Replaces today's 1 / 2 / 3 choice; 3 is gone (the links are a column now).

The status badge `[Product Definition]` disappears: every status that is
not in the column map gets its **own group** (§3.4), so a row never needs
to say what its group already says. In the derived Blocked group the real
status appears in the detail pane header and as a dim suffix after the
summary (`… · In Review`) when there is room.

### 3.4 Groups

Order is by attention, not by workflow flow (a vertical list is read top
down; the top is what the user sees first):

| Group | Statuses (from the columns config, unchanged) | Default fold |
|---|---|---|
| In Progress | In Progress, In Development | open |
| In Review | In Review, Code Review | open |
| Blocked | named blocked statuses **or** `flagged` | open; hidden when empty (today's `jira_hide_empty`) |
| Ready | Ready for Development | open |
| Deploying | Deploying | open; hidden when empty |
| Stage | Staged, Staging, Testing, QA, Ready for QA | **folded** |
| Deployed | Deployed | folded |
| Done | Done, Done - Deployed, Closed, Resolved, `statusCategory = done` | folded |
| *one group per unmapped status* (Product Definition, In Refinement, Pending, Backlog, …) | that status | folded; sorted by count desc; replaces the `other` bucket in display - the config id `other` remains the catch-all for prefs |

Group header row: `▾ In Review (6)` bold, plus up to two dim derived facts
that make the fold worth opening: `· 2 approved` (PRs approved, not
merged), `· 1 no PR`, `· oldest 260d` (Stage / Deployed: longest wait), `· 3
stale`. A folded group with a pinned / current ticket inside shows `🔥 1`
after the count so the tier is never hidden.

Fold state is per group id in the dash prefs - reuse `jira_collapsed_columns`
(rename to `jira_folded_groups`, migrate on load). `jira_hidden_columns`
keeps hiding a group entirely (Settings › Jira columns, as today).

### 3.5 Detail pane

Shown on the right when `w ≥ 140` (width `min(60, w // 3)`), togglable
with `Tab` between 100 and 139 (off by default; pref `jira_pane`), and a
full-width **drill-down** below 100 (`Tab` / `Enter` shows the detail in
place of the list, `Esc` / `Tab` returns - the same ladder the tui-design
reference prescribes for narrow terminals).

Content, top to bottom, all read-only in the pane itself:

1. `KEY  Type · Priority` (bold; priority tone)
2. `Status · Sprint · assignee-if-not-me · ↷ ghost reason`
3. `updated 1h ago · created 3d ago · reporter`
4. `parent KEY summary…` when there is a parent
5. **Links**: one row per PR (`label  CI glyph · review state`, `P` hint),
   one row for jobs (`⚙ N · k working · j blocked`, `J` hint); `(no PRs or
   jobs)` dim when empty - this is where that line belongs
6. **Description** - `render_wiki_lines(text, pane_w - 2)`, up to the
   remaining height, `… (Enter for the full ticket)` when cut; `D` edits
7. **Comments (n)** - the newest one, `v` for all

The pane follows the cursor. With pane focus (`Tab`), `↑ ↓ PgUp PgDn` scroll
the pane; every ticket hotkey keeps working on the cursor ticket. In-place
expand (`e`, `E`, `←`-to-collapse) is removed: the pane is the expansion,
it never misaligns rows, and it has 3× the width.

The full-screen modal (`Enter`) stays as the **edit** surface: field
editing, labels, checkboxes, Save. Its first screen is unchanged; its footer
is cut to the modal's own ten keys (§3.7).

### 3.6 Responsive floor

| Width | Layout |
|---|---|
| ≥ 140 | list + pane |
| 100-139 | list; `Tab` toggles the pane (list shrinks to ≥ 70) |
| 72-99 | list only; `Tab` / `Enter` drill into a full-width detail |
| 60-71 | list only, LINKS column hidden, T and P merged into one cell |
| 40-59 | list only, AGE hidden too: `MK KEY SUMMARY` |
| < 40 or `h < 10` | `Terminal too small` (today's rule) |

Summary width at 80 cols, no pane: `80 − 3 − 14 − 2 − 3 − 6 − 14 = 38`
cells on one row, versus ~21 × 2 today, with 17 rows for tickets instead of
13. At 60 cols: `60 − 3 − 14 − 3 − 6 = 34`.

Heights: the list virtualises - only the rows that fit are built; cursor
row always on screen; group headers scroll with their rows (no sticky
headers - keep it simple, the fold glyph on the header is enough).

### 3.7 Keys

Rule: the footer advertises the ten keys for the current context; the `.`
Actions menu (already on the dash) lists every Jira action with its key;
`?` keeps the full tables. No key changes meaning on the other tabs.

Board context footer (≤ 100 cells):

```
 ↑↓=move  ←→=fold  Tab=detail  Enter=edit  s=status  a=assign  o=browser  /=filter  .=actions  ?=help
```

Changes to today's bindings (everything not listed is unchanged):

| Key | Today | Proposed |
|---|---|---|
| `←` / `→` | previous / next column (`←` collapses an expanded card) | fold / unfold the cursor's group; on a group header row `→` also moves to its first ticket (tree convention: lazygit, yazi) |
| `Tab` / `Shift-Tab` | next / previous column | focus / unfocus the detail pane (or drill in / out below 100 cols) |
| `e` / `E` | expand / expand all | **removed** (pane). `E` free; `e` → same as `Tab` for muscle memory, flashed once "e = Tab now" |
| `x` | collapse column to a count strip | fold the group (alias of `←`); `X` folds all but In Progress / In Review |
| `↑` / `↓` | within column | across the whole list; group header rows are landable (so `s` on a header → "bulk: 6 tickets?" confirm, same path as multi-select) |
| `Space` on a header | - | select / deselect the whole group |
| `PgUp` / `PgDn` | one screen of cards | one screen of rows (or the pane when focused) |
| `Home` / `End` | first / last card in column | first / last row |
| `g` then `1`-`9` | - | jump to the n-th group (pressing `g` shows a one-line prompt with the group numbers) |
| `O` | open every ticket in the cursor column | open every ticket in the cursor's group (confirms, as today) |

The ~20 remaining keys (`n`, `Ctrl-N`, `L`, `P`, `J`, `c`, `t`, `p`, `+`, `-`,
`F`, `w`, `W`, `y`, `Y`, `H`, `D`, `v`, `A`, `r`, `R`, `S`) keep working and
appear in `.` and `?`, not the footer.

Modal footer: ` ↑↓=field  Enter=edit  Space=toggle  Ctrl-S=save  s=status  a=assign  D=desc  [/]=prev/next  o=browser  Esc=close`.

### 3.8 Title row and counts

Title counts become ` 73 tickets · 8 in progress · 1 blocked` - the total
plus the two groups where a number is actionable; the per-group counts live
on the group headers. `sort:rank  synced 3m ago  auto:120s` stays on the
right as today. Selection suffix `[N selected]` unchanged.

### 3.9 `./sb jira` (plain render)

`format_board_plain` already prints a grouped list; align it with the TUI:
same group order and headers (folded groups still print in full - plain
output has no folds), same row cells (`KEY  SUMMARY  T P  AGE  LINKS`), the
issue-type word column dropped (fixes the `Improvement Minor` overrun noted
in the 2026-10-08 verification), `--render-json` unchanged.

## 4. What is removed

- Kanban column drawing: `_jira_packer`, `_jira_layout`, `jira_hscroll`,
  per-column `jira_vscroll`, `_jira_draw_dividers`, the collapsed-strip
  branch, `‹ ›` markers, `JIRA_COL_MIN / MAX`.
- In-place expand: `jira_expanded`, `_jira_expanded_lines`,
  `_jira_card_height`, `_jira_card_base_lines`, `JIRA_EXPAND_LINES`, the
  `desc` hit kind.
- `card_segments` / `card_lines` (replaced by `row_segments`), the orphan
  links line with them (fixes F).
- `jira_card_lines = 3` and `JIRA_CARD_LINE_CHOICES` → `(1, 2)`.
- Title-row per-column counts (M).
- `◷` glyph, `m` / `t` priority letters, type glyphs for Task / Story /
  Improvement / other, `[status]` summary prefixes.

## 5. Architecture of the change

All new drawing logic that does not need curses goes in
`scripts/sb-agents-jira.py` as pure functions, mirroring how `build_board`
and `card_segments` are placed today:

- `build_groups(board, folded, now, identity, links) -> [Group]` where
  `Group = {id, title, cards, folded, facts: [str], hidden_tier: int}`;
  consumes `build_board`'s output, splits `other` by status name, computes
  the header facts.
- `flatten_rows(groups) -> [Row]` with `Row = ("header", group) |
  ("ticket", group, card)`; the cursor is an index into this list, so
  `↑ ↓ Home End PgUp PgDn` are one code path.
- `row_layout(w, pane) -> RowLayout` (named tuple of cell x-offsets and
  widths for the ladder in §3.6).
- `row_segments(row, layout, selected, now, stale_days) -> [(text, tone)]`
  and `header_segments(group, layout)`.
- `pane_lines(card, width, height, comments) -> [[(text, tone)]]`.
- `title_summary(board) -> str`.

`sb-agents-dash.py`: `_draw_jira` becomes list drawing + pane drawing +
hits (`header`, `ticket`, `pr`, `jobs`, `pane`, `fold`); `_handle_jira_key`
loses the column keys and gains fold / pane / `g`; `_jira_cursor_card`
reads the flat row list; `_jira_select_key` searches it;
`_on_mouse` Jira branch maps clicks on a header to fold, on a row to cursor,
double-click to `Enter`, wheel to `↑ ↓` (or pane scroll when the pointer is
over the pane). `JIRA_LAYOUT = TableLayout(4, 5, 6)`.

State: `jira_cursor` (int, replaces `jira_col` + `jira_row`), `jira_scroll`,
`jira_pane_focus`, `jira_pane_scroll`, `jira_folded` (set of group ids).
`_tab_state`'s Jira slot becomes `(jira_cursor, jira_scroll)`. Prefs:
`jira_folded_groups` (migrated from `jira_collapsed_columns`), `jira_pane`
(`auto` | `on` | `off`), `jira_card_lines` ∈ {1, 2}.

Nothing in the data layer, sync, cache, ghosts, pins, links map, modal,
status menu, assignee picker, comments pane, notifications, `agents-cli`
Jira commands or the doctor changes.

## 6. Tests

Existing: `test_jira_board.py` (155), `test_dash_jira.py` (76),
`test_dash_jira_board.py` (43), `test_dash_jira_edit.py` (33),
`test_dash_jira_change.py` (29), `test_dash_jira_modal.py` (30),
`test_dash_jira_links.py` (69), `test_jira_change.py` (25),
`test_jira_client.py` (38), `test_cli_doctor_jira.py` (20).

- Untouched: client, change, modal, doctor, most of edit (description /
  comments writes) and links (the links map).
- Rewritten: `test_jira_board.py` cases on `card_segments` / `card_lines` /
  `format_board_plain` → `row_segments`, `header_segments`, `build_groups`,
  `flatten_rows`, `row_layout` at each ladder width, `title_summary`.
  `test_dash_jira_board.py` collapse / hscroll / column packer cases →
  fold / pane / `g` / cursor-on-header cases. `test_dash_jira.py` draw
  assertions that look for column headers → list headers.
- New: **golden frames**. Promote `tmp/jira-frame-dump.py`'s `Screen` buffer
  into `tests/sb-agents/screen.py` and pin text frames of the fake-Jira
  fixture at 200×50, 160×40, 120×40, 80×24, 60×24 and 40×12 under
  `tests/sb-agents/fixtures/frames/jira-*.txt`; one test per frame, diff on
  failure. The same harness is worth adding to the PRs tab later.
- Verification per phase: `python3 -m py_compile scripts/sb-agents-*.py`,
  `python3 tests/sb-agents/test_jira_board.py`,
  `python3 tests/sb-agents/test_dash_jira_board.py`, and the full
  `npx vitest run --project sb-agents` once at the end of each phase.

## 7. Phases

Each phase is one PR, independently shippable; the tab is usable after
every one.

### Phase 0 - fixes that survive any layout (small, ship first)

- `_draw_jira` and the Jira key handler use `JIRA_LAYOUT = TableLayout(4, 5,
  6)` instead of `HEADER_Y / SEP_Y / ROWS_Y` (A). Also move the flash /
  filter row to row 3 on the Jira tab.
- Kill the orphan links line: pass the user's pref, not the row count, to
  `card_segments` (F).
- Badge order: PR label and `⚙N` move ahead of type / stale / watched (L).
- Footer: cut `JIRA_FOOTER` to the §3.7 ten keys; the rest already appear
  in `?` - confirm `.` Actions lists every Jira action (O, P).
- Acceptance: 80×24 shows 5 cards per column instead of 4; no `(no PRs or
  jobs)` outside 3-line mode; footer fits 100 cells.

### Phase 1 - grouped list replaces the board

- `build_groups`, `flatten_rows`, `row_layout`, `row_segments`,
  `header_segments`, `title_summary` in `sb-agents-jira.py`.
- `_draw_jira` draws the list; fold state, `←/→/x/X`, whole-list `↑ ↓ Home
  End PgUp PgDn`, `g` + digit, `Space` on headers, `O` per group; mouse hits
  for headers / rows / PR / jobs; `_tab_state` slot; prefs migration.
- Unmapped statuses become their own groups; `other` id keeps the prefs
  valid.
- Remove the column code and in-place expand (§4); `e` aliases `Enter`
  until Phase 2.
- `format_board_plain` aligned (§3.9).
- Golden frames at 200×50, 120×40, 80×24, 60×24 (list only).
- Acceptance: at 120×40 every group is reachable without horizontal
  scrolling; summaries ≥ 70 cells; In Progress is the first thing on screen;
  Done / Stage / unmapped groups start folded; all existing hotkeys other
  than the removed ones behave as before (the `test_dash_jira_change.py`,
  `_links.py`, `_edit.py`, `_modal.py` suites pass unchanged except for
  cursor-placement helpers).

### Phase 2 - detail pane

- `pane_lines`; pane drawing at ≥ 140, `Tab` toggle 100-139, drill-down
  below 100; pane focus and scroll; `e` → `Tab`; wheel over the pane.
- Links section with CI / review state and job state (reuse the PRs cache
  rows and `jira_card_links`).
- Golden frames at 160×40 (pane) and 80×24 (drill-down).
- Acceptance: reading a description never changes the list's row alignment;
  the modal is only needed to edit fields.

### Phase 3 - signal cleanup

- Row cells per §3.3: type only for Bug / Epic / Sub-task, `! !! !!!`
  priority, `⚑` in the P cell, red-bold stale age and no `◷`, `no PR` only
  in In Review.
- Group header facts (`· 2 approved`, `· 1 no PR`, `· oldest 260d`, `· 3
  stale`, `🔥 1` on folded groups).
- Title summary (§3.8); modal footer cut (§3.7); `?` help sections rewritten
  for the list (`HELP_JIRA_SECTIONS`: Board → List, Ticket, Change, Jobs &
  PRs, Prioritise, Elsewhere); the footer-vs-help grep test keeps passing.
- `jira_card_lines ∈ {1, 2}` with the second row content from §3.3.
- Acceptance: the clutter audit on the 200×50 frame counts zero markers
  present on every row; no two priority marks differ by case only; the
  stale fact is encoded once.

### Phase 4 - attention (optional, after the first three land)

- `needs_me(card, links, now) -> reason | None`: In Review with an approved
  unmerged PR, In Progress stale, Blocked / flagged, Stage or Deployed older
  than `jira_verify_days` (new pref, default 7), Deploying.
- `F` preset "needs me" and filter token `needs:me`; `!` marker in the MK
  cell (yields to 🔥 / 📌); title summary `· 3 need me`.
- Acceptance: the preset lists exactly the tickets with a reason, each
  reason visible in the pane header.

## 8. Decisions taken here (flag if you disagree)

1. **Replace** the kanban with the grouped list; no board toggle (§3.1).
2. **Attention-first group order** (In Progress at the top) rather than
   workflow order (Ready at the top) (§3.4).
3. **Stage, Deployed, Done and unmapped statuses start folded**; Ready stays
   open (§3.4).
4. **Pane is read-only; the modal stays the editor** (§3.5).
5. **Default one row per ticket**; the second row is a pref (§3.3).
6. `Tab` moves to the pane, `←/→` fold - the column keys are repurposed, not
   kept as dead aliases (§3.7).

## 9. Out of scope

Data layer, sync cadence, Jira API usage, the modal's field model, status
menu, assignee picker, comments pane, notifications, `agents-cli` commands,
the PRs and Jobs tabs (though `PLAIN_LAYOUT` and the golden-frame harness
would serve the PRs tab too - separate plan).
