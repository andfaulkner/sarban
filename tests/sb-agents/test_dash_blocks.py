#!/usr/bin/env python3
"""Queue and chain blocks in the Jobs tab.

A queue header and a chain header have their fold arrow in the two cells
left of the State column and their text at the State column. Unfolded, a
line runs down from the arrow past every row of the block, those rows start
two cells right of the header's text (their Sel, ID and Pin cells stay in
their columns), and a dashed line closes the block.

test_dash_queue_layout.py has the queue side; this file has the chains, the
pass that works the layout out (layout_blocks) and what else has to know
about the closing row.

Run directly:  python3 tests/sb-agents/test_dash_blocks.py
"""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tq = _load("test_dash_queue", TESTS_DIR / "test_dash_queue.py")
dash, entry = tq.dash, tq.entry


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


def job(jid, name, hour):
    stamp = f"2026-01-01T{hour:02d}:00:00Z"
    return {"_id": jid, "name": name, "state": "working",
            "createdAt": stamp, "updatedAt": stamp}


JOBS = [
    job("plain001", "Plain", 9),
    job("chn1aaaa", "Chain [1/2] first", 6),
    job("chn2bbbb", "Chain [2/2] second", 7),
    job("last0001", "Last", 1),
]
CHAIN = "chain:Chain"
HIDDEN_SETS = (
    set(), {"id"}, {"pin"}, {"id", "pin"}, {"done", "icon"},
    {"id", "pin", "done", "icon"}, {"age", "run", "mem", "prs", "opened"},
)


def rows_for(jobs=JOBS, expanded=("Chain",), **kw):
    kw.setdefault("group_mode", "none")
    return dash.prepare_rows(
        jobs, {}, set(), sort_key="date", expanded_chains=set(expanded), **kw,
    )


def draw(rows, hidden=frozenset(), w=170, cursor=None, name_lines=None):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = tq.Grid(len(rows) + 4, w)
    d.hidden_columns = set(hidden)
    d.expanded_names = set()
    d.show_full_name = False
    d.sort_idx = d.group_idx = 0
    d.zombie_mode = False
    d.panel_hosted = False
    d.panel_job = None
    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        for y, row in enumerate(rows):
            lines, name_x = (name_lines or {}).get(row["id"], (None, None))
            d._draw_row(y, w, row, y == cursor, False,
                        name_lines=lines, name_x=name_x)
    return d.scr


def line(grid, y):
    return "".join(grid.text[y])


class ChainBlockTests(unittest.TestCase):
    def drawn(self, hidden=frozenset(), **kw):
        rows = rows_for(**kw)
        return rows, draw(rows, hidden), {r["id"]: y for y, r in enumerate(rows)}

    def test_rows_are_header_steps_and_a_closing_row(self):
        rows = rows_for()
        self.assertEqual([r["id"] for r in rows], [
            "plain001", CHAIN, "chn1aaaa", "chn2bbbb", f"end:{CHAIN}", "last0001",
        ])
        end = rows[4]
        self.assertEqual(end["kind"], dash.ROW_BLOCK_END)
        self.assertEqual(end["block"], CHAIN)
        self.assertFalse(end["selectable"])
        # One level deeper than the header, like the steps it closes.
        self.assertEqual(end["indent"], 1)

    def test_header_text_starts_where_a_regular_jobs_state_does(self):
        for hidden in HIDDEN_SETS:
            _, grid, ys = self.drawn(hidden)
            state_x = grid.cell_x(ys["plain001"], "working")
            self.assertEqual(state_x, dash.column_x("state", hidden), sorted(hidden))
            y = ys[CHAIN]
            self.assertEqual(grid.cell_x(y, "▾"), state_x - 2, sorted(hidden))
            self.assertEqual(
                grid.cell_x(y, dash.CHAIN_HEADER_GLYPH), state_x, sorted(hidden)
            )

    def test_folded_header_is_in_the_same_place_and_has_no_block(self):
        rows = rows_for(expanded=())
        self.assertFalse([r for r in rows if r["kind"] == dash.ROW_BLOCK_END])
        grid = draw(rows)
        y = [r["id"] for r in rows].index(CHAIN)
        self.assertEqual(grid.cell_x(y, "▸"), dash.column_x("state") - 2)
        self.assertNotIn(dash.TREE_LINE, "".join(line(grid, i) for i in range(len(rows))))

    def test_steps_start_two_cells_in_and_keep_their_lead_cells(self):
        for hidden in HIDDEN_SETS:
            rows, grid, ys = self.drawn(hidden)
            state_x = dash.column_x("state", hidden)
            for sid in ("chn1aaaa", "chn2bbbb"):
                y = ys[sid]
                msg = (sorted(hidden), sid)
                self.assertEqual(grid.cell_x(y, "working"), state_x + 2, msg)
                # Sel, ID and Pin are not indented: only a job group does that.
                if "id" not in hidden:
                    self.assertEqual(
                        grid.cell_x(y, sid), grid.cell_x(ys["plain001"], "plain001"), msg
                    )
                self.assertEqual(grid.text[y][state_x - 2], dash.TREE_LINE, msg)
                # Nothing but the line between the lead cells and the state.
                between = "".join(grid.text[y][state_x - 2:state_x + 2])
                self.assertEqual(between, dash.TREE_LINE + "   ", msg)

    def test_later_columns_move_with_the_state(self):
        rows, grid, ys = self.drawn()
        by_id = {r["id"]: r for r in rows}
        plain, step = by_id["plain001"], by_id["chn1aaaa"]
        self.assertEqual((plain["shift"], step["shift"]), (0, 2))
        self.assertEqual(
            grid.cell_x(ys["chn1aaaa"], step["date_display"]),
            grid.cell_x(ys["plain001"], plain["date_display"]) + 2,
        )
        self.assertEqual(
            grid.cell_x(ys["chn1aaaa"], "Chain [1/2] first"),
            grid.cell_x(ys["plain001"], "Plain") + 2,
        )
        self.assertEqual(
            dash.row_column_x("name", step), dash.column_x("name") + 2
        )

    def test_a_dashed_line_closes_the_block_under_the_arrow(self):
        for hidden in HIDDEN_SETS:
            rows, grid, ys = self.drawn(hidden)
            arrow_x = grid.cell_x(ys[CHAIN], "▾")
            y = ys[f"end:{CHAIN}"]
            text = line(grid, y)
            self.assertEqual(text[:arrow_x].strip(), "", sorted(hidden))
            self.assertEqual(text[arrow_x], dash.BLOCK_END_CORNER)
            dashes = text[arrow_x + 1:].rstrip()
            self.assertEqual(set(dashes), {dash.BLOCK_END_DASH})
            # Partway across: half of what is left of the row, up to a cap.
            self.assertEqual(
                len(dashes),
                min(dash.BLOCK_END_MAX_CELLS, (170 - arrow_x - 2) // 2),
            )
            self.assertLess(arrow_x + 1 + len(dashes), 170 * 2 // 3)

    def test_closing_line_is_capped_and_fits_a_narrow_screen(self):
        rows = rows_for()
        end = next(r for r in rows if r["kind"] == dash.ROW_BLOCK_END)
        wide = dash.block_end_text(end, set(), 400)
        self.assertEqual(wide.count(dash.BLOCK_END_DASH), dash.BLOCK_END_MAX_CELLS)
        corner_x = dash.column_x("state") - 2
        for w in (corner_x + 3, 40, 60):
            text = dash.block_end_text(end, set(), w)
            self.assertLess(dash.display_width(text), w, w)
            self.assertIn(dash.BLOCK_END_DASH, text, w)
        # Narrower than the lead cells: the draw clips it, nothing wraps.
        for w in (10, corner_x, corner_x + 1):
            grid = draw(rows, w=w)
            y = [r["id"] for r in rows].index(end["id"])
            self.assertEqual(dash.display_width(line(grid, y)), w)
        grid = draw(rows, w=40)
        y = [r["id"] for r in rows].index(end["id"])
        self.assertIn(dash.BLOCK_END_CORNER, line(grid, y))

    def test_state_column_hidden(self):
        hidden = {"state"}
        rows, grid, ys = self.drawn(hidden)
        by_id = {r["id"]: r for r in rows}
        # Where the State column would start: the next column's x.
        x0 = dash.column_x("state", hidden)
        self.assertEqual(
            grid.cell_x(ys["plain001"], by_id["plain001"]["date_display"]), x0
        )
        self.assertEqual(grid.cell_x(ys[CHAIN], "▾"), x0 - 2)
        self.assertEqual(grid.cell_x(ys[CHAIN], dash.CHAIN_HEADER_GLYPH), x0)
        # A row in a block keeps the two cells a queued row's ↳ goes in, so
        # every row of a block has its columns at the same x.
        step = by_id["chn1aaaa"]
        self.assertEqual(grid.cell_x(ys["chn1aaaa"], step["date_display"]), x0 + 4)
        self.assertEqual(grid.text[ys["chn1aaaa"]][x0 - 2], dash.TREE_LINE)

    def test_plain_render_is_what_is_drawn(self):
        for hidden in HIDDEN_SETS + ({"state"},):
            rows, grid, ys = self.drawn(hidden)
            for row in rows:
                plain = "".join(
                    ch for ch in dash.format_row_plain(row, hidden=hidden)
                    if dash.char_width(ch)
                )
                shown = line(grid, ys[row["id"]]).rstrip()
                if row["kind"] == dash.ROW_BLOCK_END:
                    # --render has no width: it draws the full-length line.
                    cut = shown.index(dash.BLOCK_END_CORNER) + 2
                    self.assertEqual(shown[:cut], plain[:cut], sorted(hidden))
                else:
                    self.assertEqual(shown, plain.rstrip(), (sorted(hidden), row["id"]))

    def test_wrapped_name_lines_keep_the_line(self):
        rows = rows_for()
        by_y = [r["id"] for r in rows]
        y = by_y.index("chn1aaaa")
        # Draw only the step, with a name wrapped over three screen lines.
        step = rows[y]
        name_x = dash.row_column_x("name", step)
        grid = draw([step], name_lines={
            "chn1aaaa": (["first line", "second line", "third line"], name_x),
        })
        line_x = dash.column_x("state") - 2
        for row_y in (0, 1, 2):
            self.assertEqual(grid.text[row_y][line_x], dash.TREE_LINE, row_y)
        self.assertEqual(grid.cell_x(1, "second line"), name_x)
        self.assertEqual(line(grid, 1)[:name_x].replace(dash.TREE_LINE, "").strip(), "")

    def test_cursor_bar_covers_the_line_cells(self):
        import curses
        rows = rows_for()
        y = [r["id"] for r in rows].index("chn1aaaa")

        class Attrs(tq.Grid):
            def __init__(self, h, w):
                super().__init__(h, w)
                self.attrs = [[0] * w for _ in range(h)]

            def addnstr(self, yy, x, text, n, attr=0):
                for cx in range(x, min(self.w, x + dash.display_width(text))):
                    self.attrs[yy][cx] = attr
                super().addnstr(yy, x, text, n, attr)

        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = Attrs(len(rows) + 1, 170)
        d.hidden_columns = set()
        d.expanded_names = set()
        d.show_full_name = False
        d.sort_idx = d.group_idx = 0
        d.zombie_mode = False
        d.panel_hosted = False
        d.panel_job = None
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(y, 170, rows[y], True, False)
        line_x = dash.column_x("state") - 2
        name_x = dash.row_column_x("name", rows[y])
        self.assertTrue(d.scr.attrs[y][line_x] & curses.A_DIM)
        self.assertTrue(all(a & curses.A_REVERSE for a in d.scr.attrs[y][:name_x]))


class ChainInGroupTests(unittest.TestCase):
    GROUPS = [{"id": "g1", "name": "G", "created": "t",
               "jobs": ["chn1aaaa", "chn2bbbb", "last0001"]}]

    def rows(self):
        return rows_for(groups=self.GROUPS, expanded_groups={"g1"})

    def test_a_group_indents_the_lead_and_the_chain_does_not(self):
        rows = self.rows()
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(
            [(r["id"], r["indent"], r["pad"], r["shift"]) for r in rows
             if r["kind"] != dash.ROW_SEPARATOR],
            [("plain001", 0, 0, 0),
             ("jobgroup:g1", 0, 0, 0),
             (CHAIN, 1, 1, 0),
             ("chn1aaaa", 2, 1, 2), ("chn2bbbb", 2, 1, 2),
             (f"end:{CHAIN}", 2, 1, 0),
             ("last0001", 1, 1, 0)],
        )
        grid = draw(rows)
        ys = {r["id"]: y for y, r in enumerate(rows)}
        state_x = grid.cell_x(ys["last0001"], "working")
        self.assertEqual(state_x, dash.column_x("state", indent=1))
        self.assertEqual(grid.cell_x(ys[CHAIN], "▾"), state_x - 2)
        self.assertEqual(grid.cell_x(ys[CHAIN], dash.CHAIN_HEADER_GLYPH), state_x)
        for sid in ("chn1aaaa", "chn2bbbb"):
            self.assertEqual(grid.cell_x(ys[sid], "working"), state_x + 2)
            self.assertEqual(
                grid.cell_x(ys[sid], sid), grid.cell_x(ys["last0001"], "last0001")
            )
            self.assertEqual(grid.text[ys[sid]][state_x - 2], dash.TREE_LINE)
        self.assertEqual(
            grid.text[ys[f"end:{CHAIN}"]][state_x - 2], dash.BLOCK_END_CORNER
        )
        self.assertEqual(by_id["last0001"]["tree"], ())


class QueueOnAChainStepTests(unittest.TestCase):
    """A block inside a block: one step further right, with both lines."""

    def test_inner_block_is_one_step_in(self):
        rows = rows_for(queue=[entry("q1", after="chn2bbbb")])
        ids = [r["id"] for r in rows]
        self.assertEqual(ids, [
            "plain001", CHAIN, "chn1aaaa", "queuehdr:chn2bbbb", "chn2bbbb",
            "queued:q1", "end:queuehdr:chn2bbbb", f"end:{CHAIN}", "last0001",
        ])
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(
            {i: (by_id[i]["tree"], by_id[i]["shift"]) for i in ids[1:8]},
            {CHAIN: ((), 0),
             "chn1aaaa": ((-2,), 2),
             "queuehdr:chn2bbbb": ((-2,), 2),
             "chn2bbbb": ((-2, 0), 4),
             "queued:q1": ((-2, 0), 4),
             "end:queuehdr:chn2bbbb": ((-2,), 2),
             f"end:{CHAIN}": ((), 0)},
        )
        self.assertEqual({by_id[i]["pad"] for i in ids}, {0})
        grid = draw(rows)
        ys = {r["id"]: y for y, r in enumerate(rows)}
        x0 = dash.column_x("state")
        y = ys["queuehdr:chn2bbbb"]
        # The inner header: its arrow where the steps' text starts less two,
        # its name where their state starts.
        self.assertEqual(grid.cell_x(y, "▾"), x0)
        self.assertEqual(grid.cell_x(y, "name q1"), x0 + 2)
        self.assertEqual(grid.text[y][x0 - 2], dash.TREE_LINE)
        for rid, needle in (("chn2bbbb", "working"), ("queued:q1", "↳")):
            self.assertEqual(grid.cell_x(ys[rid], needle), x0 + 4, rid)
            self.assertEqual(grid.text[ys[rid]][x0 - 2], dash.TREE_LINE, rid)
            self.assertEqual(grid.text[ys[rid]][x0], dash.TREE_LINE, rid)
        inner_end = ys["end:queuehdr:chn2bbbb"]
        self.assertEqual(grid.text[inner_end][x0 - 2], dash.TREE_LINE)
        self.assertEqual(grid.text[inner_end][x0], dash.BLOCK_END_CORNER)
        self.assertEqual(grid.text[ys[f"end:{CHAIN}"]][x0 - 2], dash.BLOCK_END_CORNER)


class HeaderMarkTests(unittest.TestCase):
    """What a queue header shows left of its arrow, and its colour."""

    QUEUE = [entry("q1", after="last0001")]
    HEADER = "queuehdr:last0001"

    def drawn(self, hidden=frozenset(), **kw):
        rows = rows_for(queue=self.QUEUE, **kw)
        return rows, draw(rows, hidden), {r["id"]: y for y, r in enumerate(rows)}

    def test_pin_mark_is_in_the_pin_column(self):
        # The queue's own job and a job outside the queue are both pinned.
        marks = (("pin_set", "📌"), ("current_set", "🔥"), ("active_set", "⭐"))
        for hidden in (set(), {"id"}, {"done", "icon"}, {"id", "done", "icon"}):
            for arg, glyph in marks:
                tiers = {"pin_set": set(), arg: {"plain001", "last0001"}}
                rows = dash.prepare_rows(
                    JOBS, {}, tiers.pop("pin_set"), sort_key="date",
                    queue=self.QUEUE, **tiers,
                )
                grid = draw(rows, hidden)
                ys = {r["id"]: y for y, r in enumerate(rows)}
                msg = (sorted(hidden), glyph)
                pin_x = dash.column_x("pin", hidden)
                self.assertEqual(grid.cell_x(ys["plain001"], glyph), pin_x, msg)
                self.assertEqual(grid.cell_x(ys[self.HEADER], glyph), pin_x, msg)
                # Once on the line, and not in the Sel cell any more.
                self.assertEqual(line(grid, ys[self.HEADER]).count(glyph), 1, msg)
                self.assertEqual(
                    grid.cell_x(ys[self.HEADER], "▾"), dash.column_x("state", hidden) - 2
                )
                header = rows[ys[self.HEADER]]
                plain = dash.format_row_plain(header, hidden=hidden)
                self.assertEqual(
                    dash.display_width(plain[:plain.index(glyph)]), pin_x, msg
                )

    def test_no_pin_mark_when_the_pin_column_is_hidden(self):
        rows = dash.prepare_rows(
            JOBS, {}, {"last0001"}, sort_key="date", queue=self.QUEUE,
        )
        header = next(r for r in rows if r["id"] == self.HEADER)
        self.assertTrue(header["pinned"])
        self.assertIn("📌", dash.format_row_plain(header))
        self.assertNotIn("📌", dash.format_row_plain(header, hidden={"pin"}))
        grid = draw(rows, {"pin"})
        y = [r["id"] for r in rows].index(self.HEADER)
        self.assertNotIn("📌", line(grid, y))
        self.assertEqual(grid.cell_x(y, "▾"), dash.column_x("state", {"pin"}) - 2)

    def test_queue_header_has_an_icon_in_the_icon_column(self):
        icon = dash.QUEUE_HEADER_ICON
        self.assertEqual(dash.display_width(icon), 2)
        # A wide-class base, so curses and the terminal agree on its width.
        self.assertNotEqual(icon, dash.ICON_CELL_BLANK)
        self.assertNotIn(icon, dash.TAG_ICONS.values())
        for hidden in (set(), {"done"}, {"id", "pin"}):
            rows, grid, ys = self.drawn(hidden)
            y = ys[self.HEADER]
            self.assertEqual(
                grid.cell_x(y, icon[0]), dash.column_x("icon", hidden), sorted(hidden)
            )
            plain = dash.format_row_plain(rows[y], hidden=hidden)
            self.assertEqual(
                dash.display_width(plain[:plain.index(icon[0])]),
                dash.column_x("icon", hidden),
            )
            # Only the header: not the job at its head, not the queued rows.
            others = "".join(line(grid, i) for i in range(len(rows)) if i != y)
            self.assertNotIn(icon[0], others)
        rows, grid, ys = self.drawn({"icon"})
        self.assertNotIn(icon[0], line(grid, ys[self.HEADER]))
        self.assertEqual(
            grid.cell_x(ys[self.HEADER], "▾"), dash.column_x("state", {"icon"}) - 2
        )

    def test_folded_queue_header_keeps_the_icon(self):
        rows = rows_for(queue=self.QUEUE, collapsed_queues={"last0001"})
        grid = draw(rows)
        y = [r["id"] for r in rows].index(self.HEADER)
        self.assertEqual(
            grid.cell_x(y, dash.QUEUE_HEADER_ICON[0]), dash.column_x("icon")
        )

    def test_chain_header_keeps_its_own_icon(self):
        rows = rows_for()
        header = next(r for r in rows if r["id"] == CHAIN)
        self.assertNotIn(dash.QUEUE_HEADER_ICON[0], dash.format_row_plain(header))

    def test_header_colour_is_its_own_with_256_colours(self):
        import curses
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8):
            with mock.patch.object(dash, "_queue_pair_ok", True):
                self.assertEqual(
                    dash.queue_header_attr(), (dash.C_QUEUE << 8) | curses.A_BOLD
                )
            with mock.patch.object(dash, "_queue_pair_ok", False):
                self.assertEqual(
                    dash.queue_header_attr(), (dash.C_BLUE << 8) | curses.A_BOLD
                )
        # No other pair has this number, and no state or tag uses it.
        pairs = [getattr(dash, n) for n in dir(dash)
                 if n.startswith("C_") and isinstance(getattr(dash, n), int)]
        self.assertEqual(pairs.count(dash.C_QUEUE), 1)
        self.assertNotIn(dash.C_QUEUE, dash.STATE_COLORS.values())
        self.assertNotIn(dash.C_QUEUE, dash.COLOR_CHOICES.values())

    def test_init_sets_the_header_colour_only_with_256_colours(self):
        import os

        def init(colors, no_color=False):
            env = {"NO_COLOR": "1"} if no_color else {}
            with mock.patch.object(dash.curses, "start_color"), \
                    mock.patch.object(dash.curses, "use_default_colors"), \
                    mock.patch.object(dash.curses, "init_pair") as ip, \
                    mock.patch.object(dash.curses, "COLORS", colors, create=True), \
                    mock.patch.dict(os.environ, env):
                if not no_color:
                    os.environ.pop("NO_COLOR", None)
                dash._init_colors()
                return ip.call_args_list

        try:
            calls = init(256)
            self.assertTrue(dash._queue_pair_ok)
            self.assertIn(
                mock.call(dash.C_QUEUE, dash.QUEUE_HEADER_COLOR, -1), calls
            )
            for colors, no_color in ((16, False), (8, False), (256, True)):
                calls = init(colors, no_color)
                self.assertFalse(dash._queue_pair_ok, (colors, no_color))
                self.assertNotIn(dash.C_QUEUE, [c.args[0] for c in calls])
        finally:
            dash._queue_pair_ok = False
            dash._dark_pair_ok = False

    def test_drawn_arrow_and_name_use_the_header_colour(self):
        import curses
        rows = rows_for(queue=self.QUEUE)
        y = [r["id"] for r in rows].index(self.HEADER)

        class Attrs(tq.Grid):
            def __init__(self, h, w):
                super().__init__(h, w)
                self.attrs = [[0] * w for _ in range(h)]

            def addnstr(self, yy, x, text, n, attr=0):
                for cx in range(x, min(self.w, x + dash.display_width(text))):
                    self.attrs[yy][cx] = attr
                super().addnstr(yy, x, text, n, attr)

        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = Attrs(len(rows) + 1, 170)
        d.hidden_columns = set()
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8), \
                mock.patch.object(dash, "_queue_pair_ok", True):
            d._draw_row_body(y, 170, rows[y], False, False)
        arrow_x, name_x = dash.queue_header_x(rows[y], set())
        for x in (arrow_x, name_x):
            self.assertEqual(d.scr.attrs[y][x] & 0xFF00, dash.C_QUEUE << 8)
            self.assertTrue(d.scr.attrs[y][x] & curses.A_BOLD)
        # The "(1 queued)" note stays dim, in no colour.
        note_x = d.scr.cell_x(y, "(1 queued)")
        self.assertEqual(d.scr.attrs[y][note_x] & 0xFF00, 0)
        self.assertTrue(d.scr.attrs[y][note_x] & curses.A_DIM)


class LayoutBlocksTests(unittest.TestCase):
    @staticmethod
    def header(rid="chain:X", **kw):
        return {"kind": dash.ROW_CHAIN_HEADER, "id": rid, "name": "X",
                "indent": 0, "expanded": True, **kw}

    @staticmethod
    def step(rid, indent=1):
        return {"kind": dash.ROW_CHAIN_STEP, "id": rid, "name": rid,
                "indent": indent, "state": "done"}

    def test_a_closing_row_with_no_open_header_is_dropped(self):
        stray = dash.block_end_row({"id": "chain:gone", "indent": 0})
        rows = dash.layout_blocks([self.step("a", 0), stray, self.step("b", 0)])
        self.assertEqual([r["id"] for r in rows], ["a", "b"])
        self.assertEqual({(r["tree"], r["shift"]) for r in rows}, {((), 0)})

    def test_a_header_with_no_closing_row_opens_no_block(self):
        rows = dash.layout_blocks([self.header(), self.step("a"), self.step("b", 0)])
        self.assertEqual([r["tree"] for r in rows], [(), (), ()])
        # Nothing takes the chain's level off the step either.
        self.assertEqual([r["pad"] for r in rows], [0, 1, 0])

    def test_an_inner_block_left_open_ends_with_the_outer_one(self):
        outer, inner = self.header("chain:O"), self.header("chain:I", indent=1)
        rows = dash.layout_blocks([
            outer, inner, self.step("a", 2),
            dash.block_end_row(outer), self.step("after", 0),
        ])
        self.assertEqual([r["id"] for r in rows],
                         ["chain:O", "chain:I", "a", "end:chain:O", "after"])
        self.assertEqual(rows[-1]["tree"], ())
        self.assertEqual(rows[-1]["shift"], 0)

    def test_a_row_built_by_hand_is_laid_out_by_its_indent(self):
        row = {"kind": dash.ROW_JOBGROUP_MEMBER, "id": "m", "indent": 2}
        self.assertEqual(dash.row_pad(row), 2)
        self.assertEqual(dash.row_shift(row), 0)
        self.assertEqual(dash.row_pad({**row, "pad": 0}), 0)

    def test_tree_cells(self):
        self.assertEqual(dash.tree_cells((-2,), -2, 2), "│   ")
        self.assertEqual(dash.tree_cells((-2, 0), -2, 4), "│ │   ")
        self.assertEqual(dash.tree_cells((-2, 4), 0, 6), "    │ ")
        self.assertEqual(dash.tree_cells((), -2, 2), "    ")
        self.assertEqual(dash.tree_cells((-2,), 3, 3), "")

    def test_tree_overlay_only_takes_blank_cells(self):
        x0 = dash.column_x("state")
        row = {"kind": dash.ROW_JOB_PR, "id": "p", "indent": 0, "pad": 0,
               "tree": (-2, 0), "shift": 4}
        text = " " * (x0 - 2) + "  X   ├ "
        out = dash.tree_overlay(text, row)
        self.assertEqual(out, " " * (x0 - 2) + "│ X   ├ ")
        self.assertEqual(dash.tree_overlay(text, {**row, "tree": ()}), text)
        # A line past the end of the text is left out.
        self.assertEqual(dash.tree_overlay("   ", row), "   ")

    def test_columns_from_state_on_take_the_shift(self):
        for col in ("state", "datetime", "prs", "name"):
            self.assertEqual(
                dash.column_x(col, shift=4), dash.column_x(col) + 4, col
            )
        for col in ("done", "icon", "sel", "id", "pin"):
            self.assertEqual(dash.column_x(col, shift=4), dash.column_x(col), col)
        # State hidden: a row in a block keeps the ↳'s two cells as well.
        self.assertEqual(
            dash.column_x("datetime", {"state"}, shift=4),
            dash.column_x("datetime", {"state"}) + 6,
        )
        self.assertEqual(
            dash.column_x("datetime", {"state"}, shift=0),
            dash.column_x("datetime", {"state"}),
        )


class ClosingRowBehaviourTests(unittest.TestCase):
    def shell(self, rows, cursor):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.rows = rows
        d.cursor = cursor
        d._clamp_scroll = lambda: None
        return d

    def test_cursor_never_lands_on_a_closing_row(self):
        # The chain is the last thing in the list: its closing row ends it.
        rows = rows_for(jobs=JOBS[:3])
        self.assertEqual(rows[-1]["kind"], dash.ROW_BLOCK_END)
        last_step = len(rows) - 2
        d = self.shell(rows, last_step)
        d._move_cursor(1)
        self.assertEqual(d.cursor, last_step)
        d._move_cursor(5)
        self.assertEqual(d.cursor, last_step)
        d._move_cursor(-1)
        self.assertEqual(d.cursor, last_step - 1)

    def test_cursor_steps_over_a_closing_row(self):
        rows = rows_for()
        ids = [r["id"] for r in rows]
        d = self.shell(rows, ids.index("chn2bbbb"))
        d._move_cursor(1)
        self.assertEqual(rows[d.cursor]["id"], "last0001")
        d._move_cursor(-1)
        self.assertEqual(rows[d.cursor]["id"], "chn2bbbb")

    def test_prs_click_follows_the_shifted_cell(self):
        rows = rows_for()
        step = dict(next(r for r in rows if r["id"] == "chn1aaaa"), prs=["u"])
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.hidden_columns = set()
        d.panel_hosted = False
        d._show_group_column = lambda: False
        hits = [x for x in range(200) if d._x_in_prs_cell(step, x)]
        x0 = dash.column_x("prs") + 2
        self.assertEqual(hits, list(range(x0, x0 + dash.PRS_COL_CELLS)))
        grid = draw([step])
        self.assertEqual(grid.cell_x(0, "▸ 1 PR"), x0)

    def test_hollow_cursor_cell_is_blank_on_block_rows(self):
        rows = rows_for(queue=[entry("q1", after="chn2bbbb")])
        for hidden in (set(), {"done", "icon"}, {"id", "pin"}):
            grid = draw(rows, hidden)
            for y, row in enumerate(rows):
                if not row.get("selectable", True):
                    continue
                x = dash.hollow_cursor_x(row, hidden)
                self.assertEqual(grid.text[y][x], " ", (sorted(hidden), row["id"]))

    def test_render_json_rows_can_be_dumped(self):
        import json
        json.dumps(rows_for(queue=[entry("q1", after="chn2bbbb")]))


if __name__ == "__main__":
    unittest.main()
