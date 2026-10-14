#!/usr/bin/env python3
"""Unit tests for the Sort-by picker modal in cb-agents-dash.

Run directly:  python3 tests/cb-agents/test_dash_sort_picker.py
"""

import curses
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _make_dash(keys, show_group=False):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d._read_escape_seq = lambda: ""
    it = iter(keys)
    d._getch = lambda: next(it)
    d.selected = set()
    d.rebuilds = 0

    def rebuild():
        d.rebuilds += 1

    d._rebuild_rows = rebuild
    d._show_group_column = lambda: show_group
    d.flash_msg = ""
    d.sort_idx = 0
    d.group_idx = 0
    return d


class SortPickerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        for p in (
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs),
        ):
            p.start()
            self.addCleanup(p.stop)

    def run_picker(self, keys, **kw):
        d = _make_dash(keys, **kw)
        d._action_pick_sort_mode()
        return d

    def mode(self, d):
        return dash.SORT_MODES[d.sort_idx]

    def test_enter_keeps_current(self):
        d = self.run_picker([10])
        self.assertEqual(self.mode(d), "date")
        self.assertEqual(d.rebuilds, 1)

    def test_down_enter_picks_name_and_persists(self):
        d = self.run_picker([curses.KEY_DOWN, 10])
        self.assertEqual(self.mode(d), "name")
        self.assertEqual(d.rebuilds, 1)
        self.assertEqual(json.loads(self.prefs.read_text())["sort_mode"], "name")
        self.assertEqual(d.flash_msg, "Sorted by name")

    def test_hotkey_five_picks_age(self):
        d = self.run_picker([ord("5")])
        self.assertEqual(self.mode(d), "age")

    def test_zero_ignored_without_group_column(self):
        d = self.run_picker([ord("0"), 27])
        self.assertEqual(self.mode(d), "date")
        self.assertEqual(d.rebuilds, 0)

    def test_zero_picks_tenth_with_group_column(self):
        d = self.run_picker([ord("0")], show_group=True)
        self.assertEqual(self.mode(d), "manual")

    def test_escape_cancels(self):
        d = self.run_picker([curses.KEY_DOWN, 27])
        self.assertEqual(self.mode(d), "date")
        self.assertEqual(d.rebuilds, 0)

    def test_mouse_click_on_second_row(self):
        click = (0, 5, 4, 0, curses.BUTTON1_CLICKED)
        with mock.patch.object(dash.curses, "getmouse", return_value=click):
            d = self.run_picker([curses.KEY_MOUSE])
        self.assertEqual(self.mode(d), "name")

    def test_group_listed_and_pickable_when_column_shown(self):
        d = self.run_picker([ord("9")], show_group=True)
        self.assertEqual(self.mode(d), "group")

    def test_group_not_listed_without_group_column(self):
        d = self.run_picker([ord("9")])
        self.assertEqual(self.mode(d), "manual")


if __name__ == "__main__":
    unittest.main()
