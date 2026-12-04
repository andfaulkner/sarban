# Part of scripts/sb-agents-dash.py: Col, JOB_COLUMNS, row cells, queue header row.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Job-table columns ──────────────────────────────────────────────────────
# JOB_COLUMNS is the ONLY place a column's order, width, label and alignment
# are written down. The header, the rows (curses and --render), the click
# targets and the narrow-pane hiding are all built from it, so they cannot
# drift apart. To change the layout, change this table and nothing else:
#   - never write a width, an offset or a padded label anywhere else;
#     ask column_x() / job_row_cells() instead;
#   - never draw a cell a second time on top of the row to restyle it: give
#     the column its own attribute in the one pass that draws the row
#     (_draw_row_body). A hand-kept offset is what once painted the coloured
#     model one cell left, over the gap after Opened, and left the last
#     character of the plain model showing beside it.
# Tests: tests/sb-agents/test_dash_columns.py.
#
# COL_GAP blank cells follow every column, so two neighbours never touch. A
# column can set a smaller `gap` of its own (at least 1).
COL_GAP = 2


class Col(NamedTuple):
    """One job-table column. `cells` is the width of its data cell and of its
    header label, `sort` the SORT_MODES key a click on the header selects,
    `hide` its id in the hide-columns setting (None = cannot be hidden)."""
    id: str
    label: str
    cells: int
    sort: Optional[str] = None
    hide: Optional[str] = None
    align: str = "<"                # "<" left, ">" right (numbers)
    gap: int = COL_GAP              # blank cells after the column


JOB_COLUMNS = (
    Col("done", "✓", 2, hide="done", gap=1),                # ✅ when marked done
    Col("icon", "I", 2, hide="icon", gap=1),                # tag icon
    # ● when selected, a blank, then the 2-cell row glyph (⛅ on a Devin row,
    # the tier glyph on a chain / group header). The tree indent goes in front.
    Col("sel", "Sel", 4),
    Col("id", "ID", 8, hide="id"),
    Col("pin", "Pin", 3, hide="pin"),     # 2-cell tier glyph; always left of State
    Col("state", "State", 8, "state", "state"),   # a queued row's "↳ " + 6 fills it
    Col("datetime", "Date/Time", 14, "date", "datetime"),   # yy-mm-dd hh:mm
    Col("age", "Age", 4, "age", "age", ">"),                # fits "12mo"
    Col("run", "Run", 4, "run", "run", ">"),      # time spent working; "-" = none
    Col("mem", "Mem", 5, "mem", "mem", ">"),      # live RSS; "-" = no live worker
    Col("prs", "PRs", 8, "prs", "prs"),                     # "▸ 12 PRs"
    Col("opened", "Opened", 14, "opened", "opened"),        # yy-mm-dd hh:mm
    Col("model", "Model", 10, None, "model"),               # "sonnet 5.5"
    Col("effort", "Effort", 6, None, "effort"),             # "medium"
    Col("category", "Category", 12, "category", "category"),
    Col("group", "Group", 14, "group", "group"),            # only with show_group
    Col("name", "Name", 0, "name"),                         # the rest of the row
)
_COLS = {col.id: col for col in JOB_COLUMNS}
_COL_ORDER = {col.id: i for i, col in enumerate(JOB_COLUMNS)}
# Drawn dim: the cells left of State.
LEAD_COLUMNS = frozenset(("done", "icon", "sel", "id", "pin"))
ROW_INDENT_CELLS = 4            # one tree level, in front of the Sel cell

PRS_COL_CELLS = _COLS["prs"].cells
MODEL_COL_CELLS = _COLS["model"].cells
EFFORT_COL_CELLS = _COLS["effort"].cells
GROUP_COL_CELLS = _COLS["group"].cells


def _header_label(col):
    """A column's header text: the label padded to the cell, plus the gap."""
    if col.id == "name":
        return col.label
    label = col.label.rjust(col.cells) if col.align == ">" else col.label.ljust(col.cells)
    return label + " " * col.gap


# (label, sort_key, hide_id) per column, without Group: the labels joined are
# the header line. Built from JOB_COLUMNS; see visible_segments().
HEADER_SEGMENTS = [
    (_header_label(col), col.sort, col.hide) for col in JOB_COLUMNS if col.id != "group"
]
GROUP_SEGMENT = (_header_label(_COLS["group"]), "group", "group")


def short_model(name):
    """Short display form of a `--model` value: `claude-sonnet-5-5` ->
    `sonnet 5.5`, `claude-opus-4-6[1m]` -> `opus 4.6`, `opus` -> `opus`."""
    name = re.sub(r"\[.*?\]$", "", (name or "").strip())
    name = re.sub(r"^claude-", "", name)
    m = re.match(r"^([a-z]+)((?:-\d+)+)$", name)
    if m:
        return f"{m.group(1)} {m.group(2)[1:].replace('-', '.')}"
    return name


def job_model_effort(job):
    """(model, effort) a job was launched with, from its `respawnFlags`
    (`--model X`, `--effort Y`), or its own `model` / `effort` keys; '' when
    unknown (the session default applies)."""
    flags = job.get("respawnFlags") or []
    vals = {}
    if isinstance(flags, list):
        for i, f in enumerate(flags[:-1]):
            if f in ("--model", "--effort") and isinstance(flags[i + 1], str):
                vals[f[2:]] = flags[i + 1]
    model = vals.get("model") or job.get("model") or ""
    effort = vals.get("effort") or job.get("effort") or ""
    return (short_model(model) if isinstance(model, str) else "",
            effort if isinstance(effort, str) else "")


def format_pr_count(n, expanded=False):
    if not n:
        return ""
    return f"{'▾' if expanded else '▸'} {n} PR{'s' if n != 1 else ''}"

HIDEABLE_COLUMNS = [
    ("done", "Done"),
    ("icon", "Icon"),
    ("id", "ID"),
    ("pin", "Pin"),
    ("state", "State"),
    ("datetime", "Date/Time"),
    ("age", "Age"),
    ("run", "Run"),
    ("mem", "Mem"),
    ("prs", "PRs"),
    ("opened", "Opened"),
    ("model", "Model"),
    ("effort", "Effort"),
    ("category", "Category"),
    ("group", "Group (flat view / state grouping / clustering off)"),
]


def visible_columns(hidden=None, show_group=False):
    """The JOB_COLUMNS drawn with these hidden-column ids, left to right."""
    hidden = hidden or ()
    return [
        col for col in JOB_COLUMNS
        if (col.id != "group" or show_group) and col.hide not in hidden
    ]


def visible_segments(hidden=None, show_group=False):
    """(label, sort_key, hide_id) of every visible column: the header line."""
    return [
        (_header_label(col), col.sort, col.hide)
        for col in visible_columns(hidden, show_group)
    ]


def column_x(col_id, hidden=None, show_group=False, indent=0):
    """Screen x where column `col_id` starts on a row at tree depth `indent`
    (0 = the header's own x). Counts the visible columns left of it, so it
    also answers for a hidden column: where that one would start."""
    x = 0
    for col in visible_columns(hidden, show_group):
        if _COL_ORDER[col.id] >= _COL_ORDER[col_id]:
            break
        x += col.cells + col.gap
    if _COL_ORDER[col_id] >= _COL_ORDER["sel"]:
        x += ROW_INDENT_CELLS * indent
    return x


def _col_cell(col, text):
    """`text` as column `col`'s cell plus the gap after it: always exactly
    col.cells + col.gap cells, so a long value is cut and never pushes the
    columns to its right."""
    text = text or ""
    if text.isascii() and text.isprintable():       # one cell a character
        text = text[:col.cells]
        pad = " " * (col.cells - len(text))
    else:
        text = fit_cells(text, col.cells)
        pad = " " * (col.cells - display_width(text))
    return (pad + text if col.align == ">" else text + pad) + " " * col.gap


def _cell_pad(text, cells):
    """`text` cut and padded to `cells` cells, with no gap. For a job-table
    column use _col_cell(), which takes the width from JOB_COLUMNS."""
    text = fit_cells(text or "", cells)
    return text + " " * (cells - display_width(text))


def _group_cell(row):
    return _col_cell(_COLS["group"], row.get("group_name"))


def _category_text(row):
    if row.get("kind") == ROW_CHAIN_STEP:
        return CHAIN_CATEGORY_GLYPH
    return f"[{row['category']}]" if row.get("category") else ""


def _sel_text(selected, glyph):
    """The Sel cell: the selection mark, a blank, then the row's 2-cell glyph."""
    return ("●" if selected else " ") + " " + glyph


SEL_GLYPH_OFFSET = 2            # cells from the start of the Sel cell to its glyph


def _pin_letter(row):
    return "C" if row.get("current") else ("P" if row.get("pinned") else "")


# What each column shows for a row: col id -> text(row, plain). `plain` is the
# --render form (letters for the done and pin marks).
_CELL_TEXT = {
    "done": lambda row, plain: (
        ("D" if plain else DONE_CELL) if row.get("done") else ""
    ),
    "icon": lambda row, plain: _row_icon(row),
    "sel": lambda row, plain: _sel_text(
        row.get("_selected"), DEVIN_GLYPH if row.get("backend") == "devin" else ""
    ),
    "id": lambda row, plain: (
        "" if row.get("_pending") else (row.get("id") or "")[:8]
    ),
    "pin": lambda row, plain: _pin_letter(row) if plain else tier_glyph(row),
    "state": lambda row, plain: row.get("state") or "",
    "datetime": lambda row, plain: row.get("date_display") or "",
    "age": lambda row, plain: row.get("age") or "",
    "run": lambda row, plain: row.get("run") or "-",
    "mem": lambda row, plain: row.get("mem") or "-",
    "prs": lambda row, plain: format_pr_count(
        len(row.get("prs") or []), row.get("prs_expanded", False)
    ),
    "opened": lambda row, plain: row.get("opened_display") or "",
    "model": lambda row, plain: row.get("model") or "",
    "effort": lambda row, plain: row.get("effort") or "",
    "category": lambda row, plain: _category_text(row),
    "group": lambda row, plain: row.get("group_name") or "",
}


def job_row_cells(row, hidden=None, show_group=False, plain=False, width=None):
    """[(col_id, text)] for every visible column of a job row except Name,
    left to right: the one description of a row that the curses draw, the
    --render line and job_row_parts() all use. Each text is the column's
    cell plus its gap (see _col_cell); the Sel cell also has the row's tree
    indent in front. `plain` is the --render form: the same cells, with
    letters for the done and pin marks. With `width`, cells past that many
    screen cells are cut."""
    return _job_row_cells(row, hidden, show_group, plain, width)[0]


def _job_row_cells(row, hidden, show_group, plain=False, width=None):
    """job_row_cells() plus the screen cells they take: (cells, used)."""
    cells, used = [], 0
    for col in visible_columns(hidden, show_group):
        if col.id == "name":
            continue
        text = _col_cell(col, _CELL_TEXT[col.id](row, plain))
        cells_w = col.cells + col.gap
        if col.id == "sel":
            indent = ROW_INDENT_CELLS * (row.get("indent") or 0)
            text = " " * indent + text
            cells_w += indent
        if width is not None and used + cells_w > width:
            text = fit_cells(text, max(0, width - used))
            cells_w = display_width(text)
        cells.append((col.id, text))
        used += cells_w
    return cells, used


def header_row_lead(row, hidden=None, selected=False, plain=False):
    """The cells left of the ▾ on a chain or job-group header: a job row's
    done, icon and Sel cells, with the row's tier glyph as the Sel cell's
    glyph (so it sits where a Devin row has its ⛅). `plain` is the --render
    form, which is the same."""
    hidden = hidden or ()
    lead = done_cell(row, hidden)
    if "icon" not in hidden:
        lead += icon_cell_for_row(row)
    lead += " " * (ROW_INDENT_CELLS * (row.get("indent") or 0))
    return lead + _col_cell(_COLS["sel"], _sel_text(selected, tier_glyph(row, hidden)))


def sort_key_at_x(x, hidden=None, show_group=False):
    """
    Map a click x-position on the column-header row to a SORT_MODES key,
    or None for non-sortable segments. Clicks beyond the last label fall
    into the Name column (it visually extends to the screen edge).
    """
    segs = visible_segments(hidden, show_group)
    pos = 0
    for label, key, _col_id in segs:
        end = pos + len(label)
        if pos <= x < end:
            return key
        pos = end
    return segs[-1][1] if x >= pos else None


def job_row_parts(row, width, hidden=None, show_group=False):
    """
    The six parts of a job row - (prefix, state_text, mid, cat_text,
    group_text, name_text) - grouped from job_row_cells(), so every column
    lines up under its header: prefix is the cells left of State (the Pin
    cell closes it), mid the ones from Date/Time to Effort. Hidden columns
    are omitted; group_text is empty unless show_group. The parts together
    never pass `width` cells.
    """
    parts = ["", "", "", "", ""]
    cells, used = _job_row_cells(row, hidden, show_group, width=width)
    for col_id, text in cells:
        parts[_ROW_PART.get(col_id, 0 if col_id in LEAD_COLUMNS else 2)] += text
    return (*parts, fit_cells(row.get("name") or "", max(0, width - used)))


_ROW_PART = {"state": 1, "category": 3, "group": 4}


# ── Queue header row ───────────────────────────────────────────────────────
# The fold arrow of a queue header aligns with the fold arrow of a chain
# header: right after the done + icon + indent + sel prefix that
# header_row_lead() builds. Both header types use header_row_lead() for
# their prefix, so a queue's "▾ Name" starts at the same x as a chain's
# "▸ ⛓ Name".

QUEUE_ARROW_CELLS = 2          # arrow + space
QUEUE_NAME_MIN_CELLS = 10      # the name is never cut below this for a note


def queue_header_arrow(row):
    return ("▾" if row.get("expanded") else "▸") + " "


def queue_header_x(row, hidden):
    """(arrow_x, name_x) of a queue header row, drawn or in --render.
    Aligned with chain headers: the arrow starts right after the
    done + icon + indent + sel prefix (column_x("id"))."""
    arrow_x = max(
        QUEUE_ARROW_CELLS,
        column_x("id", hidden, indent=row.get("indent") or 0),
    )
    return arrow_x, arrow_x + QUEUE_ARROW_CELLS


def queue_header_segments(row, room):
    """The text of a queue header right of its fold arrow, as (text, style)
    pairs that fit in `room` cells: the name, `(N queued)`, `N failed` when
    steps failed and, on a folded queue (its rows are hidden), the state of
    the job at its head. Styles: name / note / failed / state. When the room
    runs out the name is cut first (with an …, down to QUEUE_NAME_MIN_CELLS),
    then the notes are dropped, last first."""
    name = row.get("name") or "Queue"
    notes = []
    count = row.get("queue_count", 0)
    if count:
        notes.append([(f" ({count} queued)", "note")])
    failed = row.get("queue_failed", 0)
    if failed:
        notes.append([(" · ", "note"), (f"{failed} failed", "failed")])
    head = row.get("head_state") or ""
    if head and not row.get("expanded"):
        notes.append([(" · ", "note"), (head, "state")])

    def cells(groups):
        return sum(display_width(text) for group in groups for text, _ in group)

    floor = min(display_width(name), QUEUE_NAME_MIN_CELLS)
    while notes and room - cells(notes) < floor:
        notes.pop()
    room = max(0, room - cells(notes))
    if display_width(name) > room:
        name = fit_cells(name, room - 1) + "…" if room > 1 else fit_cells(name, room)
    return [(name, "name")] + [seg for group in notes for seg in group]


# ── Chain nested under its launching job ───────────────────────────────────
# A chain launched by a job shows under that job (see _attach_nested_chains)
# with a ↳ at the parent job's State column, so the ↳ aligns with the
# parent's status text. When the job also heads a queue the chain is part
# of that queue's block (see attach_queued_rows), and the ↳ steps two cells
# right of the queued rows' glyph.

QUEUE_CHAIN_STEP_IN = 2


def queued_glyph_x(hidden=None, indent=0):
    """Screen x of the ↳ on the queued rows of a job at tree depth `indent`:
    the first cell of the State column or, with State hidden, the last two
    blank cells of the lead (see queued_row_cells)."""
    x = column_x("state", hidden, indent=indent)
    if "state" in (hidden or ()):
        x = max(0, x - QUEUE_ARROW_CELLS)
    return x


def chain_header_link(row, hidden=None):
    """The cells between a chain header's lead (header_row_lead) and its fold
    arrow: blanks and "↳ " when the chain is nested under a job. The ↳ sits
    at the parent's State column so it aligns with the parent job's state
    text; when the chain's job also heads a queue (`queue_nested`), it steps
    two cells right of the queued rows' glyph. A chain that is itself a step
    of the queue (`queue_entry`, see queue_chains.py) has its ↳ under the
    queued rows' own. Drawn and --render both use it."""
    if not (row.get("nested_under") or row.get("queue_nested")
            or row.get("queue_entry")):
        return ""
    indent = row.get("indent") or 0
    lead_end = column_x("id", hidden, indent=indent)
    if row.get("queue_nested") and not row.get("queue_entry"):
        x = queued_glyph_x(hidden, indent) + QUEUE_CHAIN_STEP_IN
    else:
        x = queued_glyph_x(hidden, indent)
    return " " * max(0, x - lead_end) + QUEUED_GLYPH + " "




# Columns a narrow dashboard drops (side panel open), first to last, until
# the Name column has NAME_MIN_CELLS. Done, icon, state and name always stay.
AUTO_HIDE_ORDER = ("id", "mem", "effort", "model", "opened", "datetime", "run", "group", "category", "prs", "pin", "age")
NAME_MIN_CELLS = 24


def auto_hidden_columns(width, hidden, show_group):
    """The hidden-column set to draw with at `width` cells: the user's
    `hidden` set plus the AUTO_HIDE_ORDER columns that must go so the Name
    column keeps NAME_MIN_CELLS. Returns `hidden` itself (same object) when
    nothing more has to go; the user's pref is never changed."""
    hidden = set() if hidden is None else hidden
    segs = visible_segments(hidden, show_group)
    widths = {col: display_width(label) for label, _key, col in segs if col}
    fixed = sum(display_width(label) for label, _key, _col in segs if label != "Name")
    extra = set()
    for col in AUTO_HIDE_ORDER:
        if width - fixed >= NAME_MIN_CELLS:
            break
        if col in widths:
            extra.add(col)
            fixed -= widths[col]
    return hidden | extra if extra else hidden
