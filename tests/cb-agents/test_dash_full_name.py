#!/usr/bin/env python3
"""Unit tests for the `w` full-name mode in scripts/cb-agents-dash.py.

Covers wrap_cells, Dashboard._name_lines, and the scroll / mouse / draw
bookkeeping for a cursor row expanded onto extra screen lines.

Run directly:  python3 tests/cb-agents/test_dash_full_name.py
"""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

W, H = 60, 12
LONG = " ".join(f"word{i:03d}" for i in range(25))


class WrapCellsTests(unittest.TestCase):
    def test_fits(self):
        self.assertEqual(dash.wrap_cells("abc def", 10), ["abc def"])

    def test_wraps_at_spaces(self):
        self.assertEqual(dash.wrap_cells("aaa bbb ccc", 7), ["aaa bbb", "ccc"])

    def test_hard_splits_long_word(self):
        self.assertEqual(
            dash.wrap_cells("abcdefghij", 4), ["abcd", "efgh", "ij"]
        )

    def test_wide_chars_count_two_cells(self):
        self.assertEqual(dash.wrap_cells("🚀🚀🚀", 4), ["🚀🚀", "🚀"])

    def test_empty(self):
        self.assertEqual(dash.wrap_cells("", 5), [""])


def make_rows(n=6):
    jobs = [
        {
            "_id": f"j{i}", "name": f"{i} {LONG}", "state": "done",
            "createdAt": f"2026-01-01T0{i}:00:00Z",
            "updatedAt": f"2026-01-01T0{i}:00:00Z",
        }
        for i in range(n)
    ]
    return dash.prepare_rows(
        jobs, {}, set(), groups=[], expanded_groups=set(),
        sort_key="date", group_mode="none",
    )


class FakeDash(dash.Dashboard):
    def __init__(self, show=True, cursor=0, scroll=0):
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (H, W)
        self.hidden_columns = set()
        self.show_full_name = show
        self.rows = make_rows()
        self.cursor = cursor
        self.scroll = scroll
        self.selected = set()
        self.flash_msg = ""
        self.sort_idx = 0
        self.group_idx = 0
        self.searching = False
        self.search = ""
        self.tab = dash.TAB_JOBS
        self.zombie_mode = False
        self.total_jobs = len(self.rows)


class NameLinesTests(unittest.TestCase):
    def test_off_returns_nothing(self):
        d = FakeDash(show=False)
        self.assertEqual(d._name_lines(d.rows[0], W)[1], [])

    def test_empty_rows_safe(self):
        d = FakeDash()
        d.rows = []
        self.assertEqual(d._cursor_name_lines(W), [])

    def test_wraps_without_losing_text(self):
        d = FakeDash()
        row = d.rows[0]
        name_x, lines = d._name_lines(row, W)
        self.assertGreaterEqual(len(lines), 2)
        for line in lines:
            self.assertLessEqual(dash.display_width(line), W - name_x)
        self.assertEqual(
            "".join(l.replace(" ", "") for l in lines),
            row["name"].replace(" ", ""),
        )

    def test_clamp_scroll_keeps_expanded_row_visible(self):
        avail = H - 5
        d = FakeDash(cursor=avail - 1)
        d.rows = make_rows(10)
        n = len(d._cursor_name_lines(W))
        self.assertGreaterEqual(n, 2)
        d._clamp_scroll()
        self.assertLessEqual(d.cursor - d.scroll + n, avail)

    def test_toggle_flashes(self):
        d = FakeDash(show=False)
        d._action_toggle_full_name()
        self.assertTrue(d.show_full_name)
        self.assertEqual(d.flash_msg, "Full names: on")
        d._action_toggle_full_name()
        self.assertEqual(d.flash_msg, "Full names: off")


class MouseTests(unittest.TestCase):
    def click(self, my):
        d = FakeDash(cursor=2)
        d._enter_job = mock.Mock()
        d._on_mouse(1, my, dash.curses.BUTTON1_CLICKED)
        return d

    def test_continuation_line_selects_cursor_row(self):
        d = FakeDash(cursor=2)
        self.assertGreaterEqual(len(d._cursor_name_lines(W)), 3)
        self.assertEqual(self.click(4 + 3).cursor, 2)

    def test_row_below_shifts_by_extra_lines(self):
        n = len(FakeDash(cursor=2)._cursor_name_lines(W))
        self.assertEqual(self.click(4 + 2 + n).cursor, 3)
        self.assertEqual(self.click(4 + 1).cursor, 1)


class DrawTests(unittest.TestCase):
    def test_footer_untouched_and_next_row_shifted(self):
        d = FakeDash(cursor=1)
        n = len(d._cursor_name_lines(W))
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        calls = [(c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list]
        footer = [t for y, t in calls if y == H - 1]
        self.assertEqual(len(footer), 1)
        self.assertTrue(footer[0].startswith(" 1/2=tabs"))
        ys = {y for y, _ in calls}
        self.assertIn(4 + 1 + n, ys)
        below = [t for y, t in calls if y == 4 + 1 + n and t.strip()]
        self.assertTrue(
            any(d.rows[2]["name"].startswith(t.strip()[:12]) for t in below
                if t.strip()[:12].startswith(d.rows[2]["name"][:1]))
        )


if __name__ == "__main__":
    unittest.main()
