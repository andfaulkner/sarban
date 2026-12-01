#!/usr/bin/env python3
"""Layout rules of the Jobs-tab table in sb-agents-dash: one column table
(JOB_COLUMNS) drives the header, the rows, the --render lines and the click
targets, every column is followed by COL_GAP blank cells, and no cell of a
row is drawn twice.

Run directly:  python3 tests/sb-agents/test_dash_columns.py
"""

import importlib.util
import itertools
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp.cleanup()


# A row whose every cell is as wide as its column: neighbours would touch if
# any gap were missing.
FULL = {
    "kind": dash.ROW_JOB, "id": "jobaaaa1", "state": "disabled",
    "date_display": "26-07-30 14:32", "age": "12mo", "run": "1h05",
    "mem": "17.8G", "prs": ["u"] * 12, "opened_display": "26-11-29 15:00",
    "model": "sonnet 5.5", "effort": "medium", "category": "CATEGORYXX",
    "group_name": "G" * 14, "name": "The job name", "indent": 0,
    "pinned": True, "done": True, "backend": "devin", "_selected": True,
    "selectable": True,
}
# What each column shows for FULL, in the drawn row and in --render.
SHOWN = {
    "done": dash.DONE_CELL, "icon": None,
    "sel": "● " + dash.DEVIN_GLYPH, "id": "jobaaaa1", "pin": "📌", "state": "disabled",
    "datetime": "26-07-30 14:32", "age": "12mo", "run": "1h05",
    "mem": "17.8G", "prs": "▸ 12 PRs", "opened": "26-11-29 15:00",
    "model": "sonnet 5.5", "effort": "medium", "category": "[CATEGORYXX]",
    "group": "G" * 14,
}
PLAIN_SHOWN = {**SHOWN, "done": "D", "pin": "P"}

HIDEABLE = [col_id for col_id, _name in dash.HIDEABLE_COLUMNS]
HIDDEN_SETS = (
    [set()] + [{c} for c in HIDEABLE]
    + [set(pair) for pair in itertools.combinations(HIDEABLE, 2)]
    + [{"done", "icon", "id", "pin"}, {"age", "run", "mem", "prs", "opened"},
       set(HIDEABLE) - {"state"}, set(HIDEABLE)]
)


def cells_of(text):
    """`text` as a list of screen cells: a wide character takes two (the
    second is ""), a zero-width one joins the cell before it."""
    out = []
    for ch in text:
        cw = dash.char_width(ch)
        if cw == 0:
            if out:
                out[-1 if out[-1] else -2] += ch
            continue
        out.append(ch)
        if cw == 2:
            out.append("")
    return out


def spans(row, hidden, show_group, plain=False):
    """{col_id: (x0, x1, text)} of every drawn cell, gap excluded."""
    got, x = {}, 0
    for col_id, text in dash.job_row_cells(row, hidden, show_group, plain=plain):
        col = dash._COLS[col_id]
        width = dash.display_width(text)
        start = x + width - col.cells - dash.COL_GAP   # after the tree indent
        got[col_id] = (start, start + col.cells, text)
        x += width
    return got


class Screen:
    """Records every addnstr call and the cells it covers."""

    def __init__(self, h=4, w=220):
        self.h, self.w = h, w
        self.grid = [[" "] * w for _ in range(h)]
        self.attrs = [[0] * w for _ in range(h)]
        self.writes = []            # (y, x0, x1, text, attr)

    def getmaxyx(self):
        return (self.h, self.w)

    def addnstr(self, y, x, text, n, attr=0):
        x0 = x
        for cell in cells_of(text):
            if x >= self.w:
                break
            self.grid[y][x] = cell
            self.attrs[y][x] = attr
            x += 1
        if x > x0:
            self.writes.append((y, x0, x, text, attr))

    def line(self, y):
        return "".join(self.grid[y])


def shell(w=220, hidden=(), show_group=False):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = Screen(w=w)
    d.hidden_columns = set(hidden)
    d.show_full_name = False
    d.expanded_names = set()
    d._show_group_column = lambda: show_group
    return d


def draw_row(row, w=220, hidden=(), show_group=False, is_cursor=False):
    d = shell(w, hidden, show_group)
    with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8):
        dash.Dashboard._draw_row_body(d, 0, w, row, is_cursor, bool(row.get("_selected")))
    return d.scr


class ColumnTableTests(unittest.TestCase):
    def test_gap_is_at_least_two(self):
        self.assertGreaterEqual(dash.COL_GAP, 2)

    def test_ids_are_unique_and_every_hideable_column_is_in_the_table(self):
        ids = [col.id for col in dash.JOB_COLUMNS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(
            [col.hide for col in dash.JOB_COLUMNS if col.hide], HIDEABLE
        )
        for col in dash.JOB_COLUMNS:
            if col.hide:
                self.assertEqual(col.hide, col.id)
            if col.sort:
                self.assertIn(col.sort, dash.SORT_MODES)

    def test_every_label_fits_its_cell(self):
        for col in dash.JOB_COLUMNS:
            if col.id == "name":
                continue
            # Header x positions are counted with len(): one cell a character.
            self.assertEqual(dash.display_width(col.label), len(col.label), col.id)
            self.assertLessEqual(len(col.label), col.cells, col.id)

    def test_state_cell_fits_a_queued_rows_glyph_and_state(self):
        self.assertEqual(
            dash._COLS["state"].cells,
            dash.display_width(dash.QUEUED_GLYPH + " ") + dash.QUEUED_STATE_CELLS,
        )

    def test_auto_hide_order_names_real_columns(self):
        for col_id in dash.AUTO_HIDE_ORDER:
            self.assertIn(col_id, HIDEABLE)

    def test_segments_are_the_table(self):
        self.assertEqual(
            [seg[2] for seg in dash.HEADER_SEGMENTS],
            [col.hide for col in dash.JOB_COLUMNS if col.id != "group"],
        )
        self.assertEqual(dash.visible_segments(), dash.HEADER_SEGMENTS)
        self.assertEqual(
            len(dash.visible_segments(show_group=True)), len(dash.JOB_COLUMNS)
        )


class HeaderTests(unittest.TestCase):
    def test_two_blank_cells_between_all_labels(self):
        for hidden in HIDDEN_SETS:
            for show_group in (False, True):
                header = "".join(
                    label for label, _k, _c in dash.visible_segments(hidden, show_group)
                )
                # A single blank between two labels would be a touching pair.
                self.assertIsNone(
                    re.search(r"\S \S", header), (sorted(hidden), header)
                )

    def test_each_segment_is_cell_plus_gap(self):
        for col in dash.JOB_COLUMNS:
            if col.id == "name":
                continue
            label = dash._header_label(col)
            self.assertEqual(len(label), col.cells + dash.COL_GAP, col.id)
            self.assertTrue(label.endswith(" " * dash.COL_GAP), col.id)

    def test_number_columns_are_right_aligned(self):
        for col_id in ("age", "run", "mem"):
            col = dash._COLS[col_id]
            self.assertEqual(col.align, ">")
            self.assertEqual(
                dash._header_label(col).rstrip(), col.label.rjust(col.cells)
            )

    def test_sort_click_follows_the_drawn_label(self):
        for hidden in ({"icon"}, set(), {"mem", "prs"}):
            x = 0
            for label, key, _hide in dash.visible_segments(hidden, True):
                at = x + len(label) - len(label.lstrip())
                if label.strip():
                    self.assertEqual(
                        dash.sort_key_at_x(at, hidden, True), key, label
                    )
                x += len(label)


class RowCellTests(unittest.TestCase):
    def test_every_cell_is_exactly_cell_plus_gap(self):
        for hidden in HIDDEN_SETS:
            for col_id, text in dash.job_row_cells(FULL, hidden, True):
                col = dash._COLS[col_id]
                self.assertEqual(
                    dash.display_width(text), col.cells + dash.COL_GAP, col_id
                )
                self.assertTrue(text.endswith(" " * dash.COL_GAP), col_id)

    def test_cells_start_where_column_x_says(self):
        for hidden in HIDDEN_SETS:
            for show_group in (False, True):
                for indent in (0, 1, 3):
                    row = dict(FULL, indent=indent)
                    for col_id, (x0, _x1, _t) in spans(row, hidden, show_group).items():
                        self.assertEqual(
                            x0, dash.column_x(col_id, hidden, show_group, indent),
                            (col_id, sorted(hidden), indent),
                        )

    def test_cells_sit_under_their_header_label(self):
        for hidden in HIDDEN_SETS:
            header = "".join(
                label for label, _k, _c in dash.visible_segments(hidden, True)
            )
            for col_id, (x0, x1, _text) in spans(FULL, hidden, True).items():
                col = dash._COLS[col_id]
                self.assertEqual(
                    header[x0:x1].strip(), col.label, (col_id, sorted(hidden))
                )

    def test_two_blank_cells_between_all_neighbours(self):
        """The rule the user asked for: no two columns closer than 2 cells,
        whatever is hidden, even when every cell is full."""
        for hidden in HIDDEN_SETS:
            for plain in (False, True):
                shown = PLAIN_SHOWN if plain else SHOWN
                line = cells_of("".join(
                    t for _c, t in dash.job_row_cells(FULL, hidden, True, plain=plain)
                ))
                got = spans(FULL, hidden, True, plain=plain)
                order = list(got)
                for left, right in zip(order, order[1:]):
                    gap = line[got[left][1]:got[right][0]]
                    self.assertEqual(
                        gap, [" "] * dash.COL_GAP, (left, right, sorted(hidden))
                    )
                for col_id, (x0, x1, _text) in got.items():
                    want = shown[col_id]
                    if want is None:
                        continue
                    cell = "".join(line[x0:x1])
                    self.assertEqual(cell.strip(), want, (col_id, plain))

    def test_values_are_aligned_inside_the_cell(self):
        row = dict(FULL, age="3d", run="5m", mem="42M", state="done", model="opus")
        line = cells_of("".join(t for _c, t in dash.job_row_cells(row, None, False)))
        got = spans(row, None, False)
        for col_id, want in (("age", "  3d"), ("run", "  5m"), ("mem", "  42M"),
                             ("state", "done    "), ("model", "opus      ")):
            x0, x1, _text = got[col_id]
            self.assertEqual("".join(line[x0:x1]), want, col_id)

    def test_a_long_value_is_cut_and_never_pushes_the_next_column(self):
        long_row = dict(
            FULL, state="disconnected-for-good", age="123456", run="100h00",
            mem="1024.5G", model="claude-something-very-long",
            effort="extra-high", category="A-VERY-LONG-CATEGORY",
            date_display="2026-07-30 14:32:10", opened_display="2026-11-29 15:00:00",
            group_name="G" * 40, prs=["u"] * 1200,
        )
        for hidden in HIDDEN_SETS:
            want = spans(FULL, hidden, True)
            got = spans(long_row, hidden, True)
            self.assertEqual(
                {c: s[:2] for c, s in got.items()}, {c: s[:2] for c, s in want.items()}
            )
            parts = dash.job_row_parts(long_row, 300, hidden, True)
            name_x = sum(dash.display_width(p) for p in parts[:-1])
            self.assertEqual(name_x, dash.column_x("name", hidden, True))

    def test_parts_are_the_cells(self):
        for hidden in HIDDEN_SETS:
            cells = dash.job_row_cells(FULL, hidden, True)
            parts = dash.job_row_parts(FULL, 300, hidden, True)
            self.assertEqual("".join(parts[:-1]), "".join(t for _c, t in cells))
            self.assertEqual(parts[-1], FULL["name"])
            by_id = dict(cells)
            self.assertEqual(parts[1], by_id.get("state", ""))
            self.assertEqual(parts[3], by_id.get("category", ""))
            self.assertEqual(parts[4], by_id.get("group", ""))

    def test_parts_never_pass_the_width(self):
        for width in (0, 1, 30, 60, 80, 100, 120, 137, 138, 160, 200):
            for hidden in (set(), {"id"}, {"mem", "prs", "opened"}):
                row = dict(FULL, name="🧠🧠🧠 a long job name with emoji 🧠🧠🧠")
                parts = dash.job_row_parts(row, width, hidden, True)
                self.assertLessEqual(
                    dash.display_width("".join(parts)), width, (width, hidden)
                )

    def test_plain_cells_sit_where_the_drawn_ones_do(self):
        for hidden in HIDDEN_SETS:
            drawn = spans(dict(FULL, indent=2), hidden, True)
            plain = spans(dict(FULL, indent=2), hidden, True, plain=True)
            self.assertEqual(
                {c: v[:2] for c, v in plain.items()},
                {c: v[:2] for c, v in drawn.items()},
            )

    def test_plain_line_matches_the_plain_parts(self):
        line = dash.format_row_plain(FULL, show_group=True)
        parts = dash._plain_job_parts(FULL, set(), True)
        self.assertEqual(line, "".join(parts) + FULL["name"])
        self.assertTrue(line.startswith("D "))
        self.assertIn("  P    disabled  ", line)

    def test_sel_cell_holds_the_mark_then_the_row_glyph(self):
        """One column, not two: the gap between the icon and Sel stays small."""
        self.assertEqual(dash.column_x("sel"), dash.column_x("icon") + 2 + dash.COL_GAP)
        header = "".join(label for label, _k, _c in dash.visible_segments())
        self.assertIn("I" + " " * (1 + dash.COL_GAP) + "Sel", header)
        for selected, devin, want in (
            (True, True, "● " + dash.DEVIN_GLYPH), (False, True, "  " + dash.DEVIN_GLYPH),
            (True, False, "●   "), (False, False, "    "),
        ):
            row = dict(FULL, _selected=selected, backend="devin" if devin else "claude")
            x0, x1, text = spans(row, None, False)["sel"]
            self.assertEqual(text, want + " " * dash.COL_GAP)
            self.assertEqual(dash.display_width(text), 4 + dash.COL_GAP)


class DrawnRowTests(unittest.TestCase):
    """What reaches the screen, through the real _draw_row_body."""

    def test_the_drawn_row_is_the_cells_then_the_name(self):
        for hidden in HIDDEN_SETS:
            scr = draw_row(FULL, hidden=hidden, show_group=True)
            want = "".join(
                t for _c, t in dash.job_row_cells(FULL, hidden, True)
            ) + FULL["name"]
            self.assertEqual(scr.line(0).rstrip(), want.rstrip(), sorted(hidden))

    def test_no_cell_is_drawn_twice(self):
        """A second write over part of the row is how the model once showed
        with a stray character beside it."""
        rows = (
            FULL, dict(FULL, model="haiku 5.5", effort="max"),
            dict(FULL, model="", effort=""), dict(FULL, indent=2, backend="claude"),
        )
        for row in rows:
            for hidden in HIDDEN_SETS:
                for is_cursor in (False, True):
                    scr = draw_row(row, hidden=hidden, show_group=True,
                                   is_cursor=is_cursor)
                    seen = set()
                    for y, x0, x1, text, _attr in scr.writes:
                        cells = {(y, x) for x in range(x0, x1)}
                        self.assertFalse(
                            seen & cells, (text, sorted(hidden), scr.line(0))
                        )
                        seen |= cells

    def test_a_model_ending_in_5_shows_once_in_one_colour(self):
        for model in ("sonnet 5.5", "haiku 5.5", "opus 5.5", "fable 5"):
            row = dict(FULL, model=model)
            scr = draw_row(row)

            def cells(a, b):
                return "".join(scr.grid[0][a:b])

            x0 = dash.column_x("model")
            x1 = x0 + dash.MODEL_COL_CELLS
            self.assertEqual(cells(x0, x1).rstrip(), model)
            self.assertEqual(scr.line(0).count(model), 1)
            # Two blank cells between the end of Opened and the model.
            ox = dash.column_x("opened")
            self.assertEqual(cells(ox, ox + 14), FULL["opened_display"])
            self.assertEqual(ox + 14 + dash.COL_GAP, x0)
            self.assertEqual(cells(ox + 14, x0), " " * dash.COL_GAP)
            want = dash._short_model_color_pair(model) << 8
            self.assertEqual(set(scr.attrs[0][x0:x1]), {want}, model)
            # ... and two between the model and the effort, in its own style.
            ex = dash.column_x("effort")
            self.assertEqual(ex, x1 + dash.COL_GAP)
            self.assertEqual(cells(x1, ex), " " * dash.COL_GAP)
            self.assertEqual(cells(ex, ex + 6), "medium")
            self.assertEqual(
                set(scr.attrs[0][ex:ex + 6]), {dash.EFFORT_COLORS["medium"] << 8}
            )

    def test_columns_keep_their_own_style(self):
        scr = draw_row(dict(FULL, category=""))
        dim = dash.curses.A_DIM
        for col_id in ("id", "state", "datetime", "opened", "effort"):
            x0 = dash.column_x(col_id)
            attrs = set(scr.attrs[0][x0:x0 + dash._COLS[col_id].cells])
            self.assertEqual(len(attrs), 1, col_id)
            if col_id == "id":
                self.assertEqual(attrs, {dim})
            if col_id == "state":
                self.assertEqual(
                    attrs, {dash.STATE_COLORS.get("disabled", dash.C_DEFAULT) << 8}
                )
            if col_id in ("datetime", "opened"):
                self.assertEqual(attrs, {0})
            if col_id == "effort":
                self.assertEqual(attrs, {dash.EFFORT_COLORS["medium"] << 8})

    def test_a_narrow_row_stays_inside_its_width(self):
        for w in (40, 60, 80, 100, 137, 140):
            scr = Screen(w=220)
            d = shell(220)
            d.scr = scr
            with mock.patch.object(dash.curses, "color_pair", return_value=0):
                dash.Dashboard._draw_row_body(d, 0, w, FULL, False, True)
            self.assertEqual(scr.line(0)[w:].strip(), "", w)


class ClickTargetTests(unittest.TestCase):
    def test_prs_click_is_the_prs_cell(self):
        for hidden in (set(), {"opened"}, {"model", "effort"}, {"id", "mem"}):
            for indent in (0, 2):
                row = dict(FULL, indent=indent)
                d = shell(hidden=hidden)
                x0, x1, _text = spans(row, hidden, False)["prs"]
                hits = [x for x in range(220) if d._x_in_prs_cell(row, x)]
                self.assertEqual(hits, list(range(x0, x1)), (sorted(hidden), indent))

    def test_no_prs_click_when_the_column_is_hidden(self):
        d = shell(hidden={"prs"})
        self.assertFalse(any(d._x_in_prs_cell(FULL, x) for x in range(220)))

    def test_hollow_cursor_sits_in_a_blank_cell(self):
        for hidden in (set(), {"done"}, {"icon"}, {"done", "icon"}):
            for indent in (0, 1):
                row = dict(FULL, indent=indent)
                line = cells_of("".join(
                    t for _c, t in dash.job_row_cells(row, hidden, False)
                ))
                self.assertEqual(line[dash.hollow_cursor_x(row, hidden)], " ")


class HeaderRowLeadTests(unittest.TestCase):
    def test_marks_line_up_with_a_job_row(self):
        header = {"kind": dash.ROW_CHAIN_HEADER, "indent": 1, "pinned": True,
                  "category": "", "done": True}
        for hidden in (set(), {"icon"}, {"done"}, {"done", "icon"}):
            lead = dash.header_row_lead(header, hidden, selected=True)
            self.assertEqual(
                dash.display_width(lead), dash.column_x("id", hidden, indent=1)
            )
            cells = cells_of(lead)
            sel_x = dash.column_x("sel", hidden, indent=1)
            self.assertEqual(cells[sel_x], "●")
            self.assertEqual(cells[sel_x + dash.SEL_GLYPH_OFFSET], "📌")
            # The glyph sits where a Devin job row has its ⛅.
            job = cells_of("".join(t for _c, t in dash.job_row_cells(
                dict(FULL, indent=1), hidden, False
            )))
            self.assertEqual(job[sel_x + dash.SEL_GLYPH_OFFSET], dash.DEVIN_GLYPH)
            plain = dash.header_row_lead(header, hidden, plain=True)
            self.assertEqual(dash.display_width(plain), dash.display_width(lead))


if __name__ == "__main__":
    unittest.main()
