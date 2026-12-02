#!/usr/bin/env python3
"""How a queue is laid out in the Jobs tab.

The header: its name starts in the first cell of the State column (right
above the state of the job the queue hangs off and the ↳ of its queued rows),
the fold arrow hangs two cells left of it, and the notes after the name (step
count, failures, the head job's state when folded) give way to the name on a
narrow screen.

The queued rows: a fresh one has only State, Date/Time and, when a step of
its queue sets one, Model and Effort, each followed by the column gap, then
its name; a parked job keeps every job column.

Run directly:  python3 tests/sb-agents/test_dash_queue_layout.py
"""

import curses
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


class AttrGrid(tq.Grid):
    """A Grid that also keeps the attribute each cell was written with."""

    def __init__(self, h, w):
        super().__init__(h, w)
        self.attrs = [[0] * w for _ in range(h)]

    def addnstr(self, y, x, text, n, attr=0):
        cells = dash.display_width(text)
        for cx in range(x, min(self.w, x + cells)):
            self.attrs[y][cx] = attr
        super().addnstr(y, x, text, n, attr)


def header_row(**kw):
    row = {
        "kind": dash.ROW_QUEUE_HEADER, "id": "queuehdr:j1", "parent_id": "j1",
        "name": "Night shift", "queue_count": 3, "queue_failed": 0,
        "head_state": "working", "expanded": True, "indent": 0,
    }
    row.update(kw)
    return row


def text_of(segments):
    return "".join(text for text, _ in segments)


class QueueHeaderSegmentTests(unittest.TestCase):
    def test_open_header_is_name_and_count(self):
        segs = dash.queue_header_segments(header_row(), 80)
        self.assertEqual(segs, [("Night shift", "name"), (" (3 queued)", "note")])

    def test_failed_steps_are_named(self):
        segs = dash.queue_header_segments(header_row(queue_failed=2), 80)
        self.assertEqual(text_of(segs), "Night shift (3 queued) · 2 failed")
        self.assertIn(("2 failed", "failed"), segs)

    def test_folded_header_shows_the_head_job_state(self):
        # Folding hides the job the queue hangs off, so its state moves up.
        segs = dash.queue_header_segments(header_row(expanded=False), 80)
        self.assertEqual(text_of(segs), "Night shift (3 queued) · working")
        self.assertEqual(segs[-1], ("working", "state"))
        blocked = header_row(expanded=False, head_state="blocked", queue_failed=1)
        self.assertEqual(
            text_of(dash.queue_header_segments(blocked, 80)),
            "Night shift (3 queued) · 1 failed · blocked",
        )

    def test_open_header_leaves_the_state_to_the_job_row(self):
        self.assertNotIn("working", text_of(dash.queue_header_segments(header_row(), 80)))

    def test_orphan_queue_has_no_head_state(self):
        row = header_row(expanded=False, head_state="")
        self.assertEqual(
            text_of(dash.queue_header_segments(row, 80)), "Night shift (3 queued)"
        )

    def test_long_name_is_cut_with_an_ellipsis_before_any_note_goes(self):
        row = header_row(name="A queue with quite a long name indeed", queue_failed=1)
        segs = dash.queue_header_segments(row, 40)
        self.assertEqual(dash.display_width(text_of(segs)), 40)
        self.assertTrue(segs[0][0].endswith("…"))
        self.assertTrue(text_of(segs).endswith(" (3 queued) · 1 failed"))

    def test_notes_go_last_first_when_the_name_would_drop_below_its_floor(self):
        row = header_row(
            name="A queue with quite a long name", expanded=False, queue_failed=1,
        )
        full = " (3 queued) · 1 failed · working"
        floor = dash.QUEUE_NAME_MIN_CELLS
        segs = dash.queue_header_segments(row, floor + len(full))
        self.assertTrue(text_of(segs).endswith(full))
        segs = dash.queue_header_segments(row, floor + len(full) - 1)
        self.assertTrue(text_of(segs).endswith(" (3 queued) · 1 failed"))
        segs = dash.queue_header_segments(row, floor + len(" (3 queued)"))
        self.assertTrue(text_of(segs).endswith(" (3 queued)"))
        segs = dash.queue_header_segments(row, floor)
        self.assertEqual([style for _, style in segs], ["name"])

    def test_never_wider_than_the_room(self):
        row = header_row(
            name="🚀 emoji queue name that runs long", expanded=False, queue_failed=4,
        )
        for room in range(0, 70):
            width = dash.display_width(text_of(dash.queue_header_segments(row, room)))
            self.assertLessEqual(width, room, room)

    def test_short_name_keeps_its_notes_in_a_tight_room(self):
        row = header_row(name="Q")
        self.assertEqual(text_of(dash.queue_header_segments(row, 12)), "Q (3 queued)")

    def test_unnamed_queue_falls_back(self):
        self.assertEqual(
            dash.queue_header_segments(header_row(name="", queue_count=0), 20),
            [("Queue", "name")],
        )


class QueueHeaderRowTests(unittest.TestCase):
    def test_header_row_carries_the_head_job_state(self):
        parent = {"id": "j1", "state": "blocked", "indent": 1}
        row = dash._queue_header_row("j1", [entry("q1")], parent)
        self.assertEqual((row["head_state"], row["indent"]), ("blocked", 1))
        orphan = dash._queue_header_row("gone", [entry("q1", after="gone")])
        self.assertEqual(orphan["head_state"], "")


class QueueHeaderLayoutTests(unittest.TestCase):
    """Three queues at three depths (top level, group member, chain step in
    the group), drawn and plain, with different columns hidden."""

    # Not bound at module level: unittest would run that class here too.
    JOBS = tq.QueuedRowLayoutTests.JOBS
    GROUPS = tq.QueuedRowLayoutTests.GROUPS
    QUEUE = tq.QueuedRowLayoutTests.QUEUE
    NARROW = {"age", "category", "id", "prs", "run"}
    HIDDEN_SETS = tq.QueuedRowLayoutTests.HIDDEN_SETS + (NARROW,)

    def rows(self, collapsed=(), **kw):
        kw.setdefault("group_mode", "none")
        return dash.prepare_rows(
            self.JOBS, {}, set(), sort_key="date", queue=self.QUEUE,
            groups=self.GROUPS, expanded_groups={"g1"}, expanded_chains={"Chain"},
            collapsed_queues=set(collapsed), queue_names={"job1aaaa": "Night shift"},
            **kw,
        )

    def queues(self, rows, depths=3):
        """(header, head job row, its queued rows) for each queue."""
        out = []
        for i, row in enumerate(rows):
            if row["kind"] != dash.ROW_QUEUE_HEADER:
                continue
            queued = []
            for later in rows[i + 2:]:
                if later["kind"] != dash.ROW_QUEUED:
                    break
                queued.append(later)
            out.append((row, rows[i + 1], queued))
        self.assertEqual(len(out), 3)
        if depths:
            self.assertEqual(len({h["indent"] for h, _, _ in out}), depths)
        return out

    def draw(self, rows, hidden=frozenset(), w=170, cursor=None):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = AttrGrid(len(rows) + 1, w)
        d.hidden_columns = set(hidden)
        d.expanded_names = set()
        d.show_full_name = False
        d.sort_idx = d.group_idx = 0
        d.zombie_mode = False
        d.panel_hosted = False
        d.panel_job = None
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            for y, row in enumerate(rows):
                d._draw_row(y, w, row, y == cursor, False)
        return d.scr

    @staticmethod
    def line(grid, y):
        return "".join(grid.text[y])

    def test_drawn_name_starts_in_the_state_column(self):
        for mode in ("none", "state", "category"):
            for hidden in self.HIDDEN_SETS:
                rows = self.rows(group_mode=mode)
                grid = self.draw(rows, hidden)
                ys = {r["id"]: y for y, r in enumerate(rows)}
                # State grouping lists group members flat.
                depths = None if mode == "state" else 3
                for header, head, queued in self.queues(rows, depths):
                    msg = (mode, sorted(hidden), header["id"])
                    y = ys[header["id"]]
                    state_x = grid.cell_x(ys[head["id"]], "working")
                    self.assertEqual(grid.cell_x(y, header["name"]), state_x, msg)
                    # The fold arrow hangs in the two cells left of the name.
                    self.assertEqual(grid.text[y][state_x - 2], "▾", msg)
                    self.assertEqual(grid.text[y][state_x - 1], " ", msg)
                    self.assertEqual(self.line(grid, y)[:state_x - 2].strip(), "", msg)
                    for q in queued:
                        self.assertEqual(
                            grid.text[ys[q["id"]]][state_x], dash.QUEUED_GLYPH, msg
                        )

    def test_drawn_name_with_the_state_column_hidden(self):
        # No State column: the name takes the first cell after the lead, where
        # the next column starts, and the arrow lines up with each row's ↳.
        hidden = {"state"}
        rows = self.rows()
        grid = self.draw(rows, hidden)
        ys = {r["id"]: y for y, r in enumerate(rows)}
        for header, head, queued in self.queues(rows):
            y = ys[header["id"]]
            date_x = grid.cell_x(ys[head["id"]], head["date_display"])
            self.assertEqual(grid.cell_x(y, header["name"]), date_x)
            self.assertEqual(grid.text[y][date_x - 2], "▾")
            for q in queued:
                self.assertEqual(
                    grid.text[ys[q["id"]]][date_x - 2], dash.QUEUED_GLYPH
                )

    def test_plain_render_name_starts_in_the_state_column(self):
        for hidden in self.HIDDEN_SETS:
            rows = self.rows()
            lines = {r["id"]: dash.format_row_plain(r, hidden=hidden) for r in rows}
            for header, head, queued in self.queues(rows):
                msg = (sorted(hidden), header["id"])
                state_x = lines[head["id"]].index("working")
                line = lines[header["id"]]
                self.assertEqual(line.index(header["name"]), state_x, msg)
                self.assertEqual(line[:state_x], " " * (state_x - 2) + "▾ ", msg)
                for q in queued:
                    self.assertEqual(
                        lines[q["id"]].index(dash.QUEUED_GLYPH), state_x, msg
                    )

    def test_plain_render_keeps_the_count_right_after_the_name(self):
        rows = self.rows()
        header = next(r for r in rows if r["id"] == "queuehdr:job1aaaa")
        self.assertIn("▾ Night shift (2 queued)", dash.format_row_plain(header))

    def test_folded_header_names_the_hidden_job_state(self):
        rows = self.rows(collapsed={"job1aaaa"})
        ids = [r["id"] for r in rows]
        self.assertNotIn("job1aaaa", ids)
        header = rows[ids.index("queuehdr:job1aaaa")]
        grid = self.draw([header])
        self.assertIn("▸ Night shift (2 queued) · working", self.line(grid, 0))
        self.assertIn(
            "▸ Night shift (2 queued) · working", dash.format_row_plain(header)
        )

    def test_failed_steps_show_on_the_header(self):
        rows = self.rows()
        header = next(r for r in rows if r["id"] == "queuehdr:job2bbbb")
        grid = self.draw([header])
        self.assertIn("(1 queued) · 1 failed", self.line(grid, 0))

    def test_name_is_as_strong_folded_as_open(self):
        for collapsed in ((), ("job1aaaa",)):
            rows = self.rows(collapsed=collapsed)
            y = [r["id"] for r in rows].index("queuehdr:job1aaaa")
            grid = self.draw(rows)
            x = grid.cell_x(y, "Night shift")
            self.assertTrue(grid.attrs[y][x] & curses.A_BOLD, collapsed)
            self.assertTrue(grid.attrs[y][x - 2] & curses.A_BOLD, collapsed)
            self.assertFalse(grid.attrs[y][x] & curses.A_DIM, collapsed)
            count_x = grid.cell_x(y, "(2 queued)")
            self.assertTrue(grid.attrs[y][count_x] & curses.A_DIM, collapsed)

    def test_cursor_row_is_reversed_from_the_arrow_on(self):
        rows = self.rows()
        y = [r["id"] for r in rows].index("queuehdr:job1aaaa")
        grid = self.draw(rows, cursor=y)
        x = grid.cell_x(y, "Night shift")
        for cx in (x - 2, x, grid.cell_x(y, "(2 queued)")):
            self.assertTrue(grid.attrs[y][cx] & curses.A_REVERSE, cx)

    def test_drawn_header_never_passes_the_screen_edge(self):
        long_name = {"job1aaaa": "A queue name far too long for a narrow pane " * 3}
        rows = dash.prepare_rows(
            self.JOBS, {}, set(), sort_key="date", group_mode="none",
            queue=self.QUEUE, queue_names=long_name,
        )
        y = [r["id"] for r in rows].index("queuehdr:job1aaaa")
        for hidden in (set(), self.NARROW):
            for w in (40, 60, 80, 120):
                grid = self.draw(rows, hidden, w=w)
                line = self.line(grid, y).rstrip()
                self.assertLessEqual(dash.display_width(line), w)
                _, name_x = dash.queue_header_x(rows[y], hidden)
                if w - name_x >= dash.QUEUE_NAME_MIN_CELLS + len(" (2 queued)"):
                    # Room for the name's floor and the count: both show.
                    self.assertTrue(line.endswith("… (2 queued)"), (w, line))
                else:
                    self.assertTrue(line.endswith("…"), (w, line))


class QueuedRowCompactTests(unittest.TestCase):
    """Fresh queued rows: no blank run between the date and the name, the
    same gap between cells as the job table, one name edge per queue."""

    JOBS = QueueHeaderLayoutTests.JOBS
    GAP = " " * dash.COL_GAP
    QUEUE = [
        # Queue A: no step sets a model or an effort.
        entry("a1", after="job1aaaa", name="alpha one"),
        entry("a2", after="queued:a1", name="alpha two", paused=True),
        # Queue B: one step sets both.
        entry("b1", after="job2bbbb", name="beta one"),
        entry("b2", after="queued:b1", name="beta two",
              model="claude-opus-4-8[1m]", effort="high"),
        entry("b3", after="queued:b2", name="beta three", category="FOO"),
        # Queue C: only an effort.
        entry("c1", after="chn1cccc", name="gamma one", effort="low"),
        entry("c2", after="queued:c1", name="gamma two"),
    ]

    def rows(self, queue=None, **kw):
        return dash.prepare_rows(
            self.JOBS, {}, set(), sort_key="date", group_mode="none",
            queue=self.QUEUE if queue is None else queue,
            expanded_chains={"Chain"}, **kw,
        )

    draw = QueueHeaderLayoutTests.draw
    line = staticmethod(QueueHeaderLayoutTests.line)

    def drawn(self, hidden=frozenset(), w=170):
        rows = self.rows()
        grid = self.draw(rows, hidden, w=w)
        return rows, grid, {r["id"]: y for y, r in enumerate(rows)}

    def test_queue_optional_columns(self):
        cols = dash.queue_optional_columns
        self.assertEqual(cols([entry("x"), entry("y")]), ())
        self.assertEqual(cols([entry("x"), entry("y", model="m")]), ("model",))
        self.assertEqual(cols([entry("x", effort="low")]), ("effort",))
        self.assertEqual(
            cols([entry("x", effort="low"), entry("y", model="m")]),
            ("model", "effort"),
        )

    def test_rows_carry_their_queues_columns(self):
        by_id = {r["id"]: r for r in self.rows()}
        self.assertEqual(by_id["queued:a1"]["queue_cols"], ())
        self.assertEqual(by_id["queued:b1"]["queue_cols"], ("model", "effort"))
        self.assertEqual(by_id["queued:b3"]["queue_cols"], ("model", "effort"))
        self.assertEqual(by_id["queued:c2"]["queue_cols"], ("effort",))

    def test_name_is_right_beside_the_date_when_no_step_sets_a_model(self):
        rows, grid, ys = self.drawn()
        for qid, name in (("queued:a1", "alpha one"), ("queued:a2", "alpha two")):
            date = next(r for r in rows if r["id"] == qid)["date_display"]
            self.assertIn(f"{date}{self.GAP}{name}", self.line(grid, ys[qid]))

    def test_every_cell_is_followed_by_the_column_gap(self):
        # Nothing pressed together: state, date, model, effort and name each
        # start a full gap after the cell before.
        rows, grid, ys = self.drawn()
        date = next(r for r in rows if r["id"] == "queued:b2")["date_display"]
        self.assertIn(
            f"↳ queued{self.GAP}{date}{self.GAP}{'opus 4.8':10s}{self.GAP}"
            f"{'high':6s}{self.GAP}beta two",
            self.line(grid, ys["queued:b2"]),
        )
        self.assertIn(f"↳ paused{self.GAP}", self.line(grid, ys["queued:a2"]))

    def test_names_of_one_queue_share_a_left_edge(self):
        _, grid, ys = self.drawn()
        for names in (
            (("queued:a1", "alpha one"), ("queued:a2", "alpha two")),
            (("queued:b1", "beta one"), ("queued:b2", "beta two"),
             ("queued:b3", "[FOO] beta three")),
            (("queued:c1", "gamma one"), ("queued:c2", "gamma two")),
        ):
            xs = {grid.cell_x(ys[qid], name) for qid, name in names}
            self.assertEqual(len(xs), 1, names)

    def test_only_the_columns_a_queue_uses_take_room(self):
        _, grid, ys = self.drawn()
        date_w = dash._COLS["datetime"].cells + dash.COL_GAP
        model_w = dash._COLS["model"].cells + dash.COL_GAP
        effort_w = dash._COLS["effort"].cells + dash.COL_GAP
        for qid, name, extra in (
            ("queued:a1", "alpha one", 0),
            ("queued:b1", "beta one", model_w + effort_w),
            ("queued:c2", "gamma two", effort_w),
        ):
            y = ys[qid]
            date_x = grid.cell_x(y, "↳") + dash._COLS["state"].cells + dash.COL_GAP
            self.assertEqual(grid.cell_x(y, name), date_x + date_w + extra, qid)

    def test_cells_stay_under_the_job_columns_they_share(self):
        # The ↳ under State and the date under Date/Time, at every depth.
        rows, grid, ys = self.drawn()
        heads = {"queued:a1": "job1aaaa", "queued:b2": "job2bbbb", "queued:c1": "chn1cccc"}
        by_id = {r["id"]: r for r in rows}
        for qid, head in heads.items():
            state_x = grid.cell_x(ys[head], "working")
            date_x = grid.cell_x(ys[head], by_id[head]["date_display"])
            self.assertEqual(grid.cell_x(ys[qid], "↳"), state_x)
            self.assertEqual(
                grid.cell_x(ys[qid], by_id[qid]["date_display"]), date_x
            )

    def test_model_reads_as_it_does_on_a_job_row(self):
        row = {"model": "claude-opus-4-8[1m]"}
        self.assertEqual(dash.queued_model_cell(row), "opus 4.8")
        self.assertEqual(dash.queued_model_cell({"model": "sonnet"}), "sonnet")
        self.assertEqual(dash.queued_model_cell({}), "")
        fusion = "fusion-claude-fable-5-1-high-sidekick-claude-sonnet-5-5-medium"
        self.assertEqual(
            dash.queued_model_cell({"model": fusion}), dash.model_display_name(fusion)
        )

    def test_hidden_model_and_date_columns_are_left_out(self):
        rows, grid, ys = self.drawn(hidden={"model"})
        line = self.line(grid, ys["queued:b2"])
        self.assertNotIn("opus", line)
        date = next(r for r in rows if r["id"] == "queued:b2")["date_display"]
        self.assertIn(f"{date}{self.GAP}{'high':6s}{self.GAP}beta two", line)
        _, grid, ys = self.drawn(hidden={"datetime", "effort"})
        self.assertIn(
            f"↳ queued{self.GAP}{'opus 4.8':10s}{self.GAP}beta two",
            self.line(grid, ys["queued:b2"]),
        )

    def test_plain_render_has_the_same_cells(self):
        by_id = {r["id"]: r for r in self.rows()}
        date = by_id["queued:b2"]["date_display"]
        self.assertTrue(dash.format_row_plain(by_id["queued:b2"]).endswith(
            f"↳ queued{self.GAP}{date}{self.GAP}{'opus 4.8':10s}{self.GAP}"
            f"{'high':6s}{self.GAP}beta two"
        ))
        self.assertTrue(dash.format_row_plain(by_id["queued:a1"]).endswith(
            f"↳ queued{self.GAP}{by_id['queued:a1']['date_display']}{self.GAP}alpha one"
        ))

    def test_colours_match_a_job_row(self):
        _, grid, ys = self.drawn()
        y = ys["queued:b2"]
        dim = curses.A_DIM
        self.assertTrue(grid.attrs[y][grid.cell_x(y, "↳")] & dim)
        self.assertFalse(grid.attrs[y][grid.cell_x(y, "queued")] & dim)
        self.assertFalse(grid.attrs[y][grid.cell_x(y, "opus 4.8")] & dim)
        self.assertFalse(grid.attrs[y][grid.cell_x(y, "high")] & dim)
        self.assertFalse(grid.attrs[y][grid.cell_x(y, "beta two")] & dim)
        # The date a step was queued is secondary: the grey pair, but
        # readable (no A_DIM).
        date_x = grid.cell_x(y, "↳") + dash._COLS["state"].cells + dash.COL_GAP
        self.assertFalse(grid.attrs[y][date_x] & dim)

    def test_selected_row_shows_the_mark(self):
        rows = self.rows()
        y = [r["id"] for r in rows].index("queued:a1")
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = AttrGrid(len(rows) + 1, 170)
        d.hidden_columns = set()
        d.expanded_names = set()
        d.show_full_name = False
        d.sort_idx = d.group_idx = 0
        d.zombie_mode = False
        d.panel_hosted = False
        d.panel_job = None
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(y, 170, rows[y], False, True)
            d._draw_row(y + 1, 170, rows[y + 1], False, False)
        self.assertIn("●", self.line(d.scr, y))
        self.assertNotIn("●", self.line(d.scr, y + 1))
        # The mark sits in the Sel column and moves nothing.
        self.assertEqual(d.scr.cell_x(y, "●"), dash.column_x("sel"))
        self.assertEqual(d.scr.cell_x(y, "↳"), d.scr.cell_x(y + 1, "↳"))

    def test_narrow_screen_gives_up_cells_before_the_name(self):
        # Effort goes first, then Model, then the date, until the name has
        # QUEUED_NAME_MIN_CELLS; every row of the queue gives up the same.
        narrow = QueueHeaderLayoutTests.NARROW
        for w, kept in (
            (120, f"25-12-31 19:00{self.GAP}{'opus 4.8':10s}{self.GAP}{'high':6s}{self.GAP}beta two"),
            (80, f"25-12-31 19:00{self.GAP}{'opus 4.8':10s}{self.GAP}beta two"),
            (60, f"↳ queued{self.GAP}beta two"),
        ):
            rows, grid, ys = self.drawn(hidden=narrow, w=w)
            date = next(r for r in rows if r["id"] == "queued:b2")["date_display"]
            line = self.line(grid, ys["queued:b2"]).rstrip()
            self.assertLessEqual(dash.display_width(line), w)
            self.assertTrue(line.endswith(kept.replace("25-12-31 19:00", date)), (w, line))
            xs = {
                grid.cell_x(ys[qid], name) for qid, name in (
                    ("queued:b1", "beta one"), ("queued:b2", "beta two"),
                    ("queued:b3", "[FOO] beta three"),
                )
            }
            self.assertEqual(len(xs), 1, w)
            self.assertGreaterEqual(w - xs.pop(), dash.QUEUED_NAME_MIN_CELLS, w)

    def test_long_name_is_cut_at_the_screen_edge(self):
        queue = [entry("a1", after="job1aaaa", name="n" * 300)]
        for w in (40, 60, 100):
            rows = self.rows(queue=queue)
            grid = self.draw(rows, QueueHeaderLayoutTests.NARROW, w=w)
            y = [r["id"] for r in rows].index("queued:a1")
            self.assertEqual(dash.display_width(self.line(grid, y).rstrip()), w)


class ParkedRowKeepsTheJobColumnsTests(unittest.TestCase):
    def test_parked_job_name_is_in_the_name_column(self):
        jobs = [
            {"_id": "j1aaaaaa", "name": "Root job", "state": "working",
             "createdAt": "2026-01-01T01:00:00Z", "updatedAt": "2026-01-01T01:00:00Z"},
            {"_id": "j3bbbbbb", "name": "Parked job", "state": "working",
             "createdAt": "2026-01-01T02:00:00Z", "updatedAt": "2026-01-01T02:00:00Z"},
        ]
        queue = [
            {**entry("h3", after="j1aaaaaa", name="Entry"), "job_id": "j3bbbbbb",
             "hold": {"pid": 0, "mid_turn": False, "at": "2026-01-02T00:00:00Z"}},
            entry("q4", after="queued:h3", name="Fresh prompt"),
        ]
        rows = dash.prepare_rows(
            jobs, {}, set(), sort_key="date", group_mode="none", queue=queue,
        )
        grid = QueueHeaderLayoutTests.draw(self, rows)
        ys = {r["id"]: y for y, r in enumerate(rows)}
        name_x = grid.cell_x(ys["j1aaaaaa"], "Root job")
        self.assertEqual(grid.cell_x(ys["queued:h3"], "Parked job"), name_x)
        self.assertLess(grid.cell_x(ys["queued:q4"], "Fresh prompt"), name_x)


if __name__ == "__main__":
    unittest.main()
