#!/usr/bin/env python3
"""Unit tests for the Sort-by picker modal in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_sort_picker.py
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
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _make_dash(keys, show_group=False, pinned=()):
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
    d.pinned_sort_modes = list(pinned)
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

    def test_pin_persists(self):
        d = self.run_picker([ord("p"), 27])
        self.assertEqual(d.pinned_sort_modes, ["date"])
        text = self.prefs.read_text()
        self.assertIn("pinned_sort_modes", text)
        self.assertIn("date", json.loads(text)["pinned_sort_modes"])
        self.assertEqual(d.rebuilds, 0)

    def test_pin_toggle_off(self):
        d = self.run_picker([ord("p"), ord("p"), 27])
        self.assertEqual(d.pinned_sort_modes, [])

    def test_pinned_entries_come_first(self):
        d = self.run_picker([ord("1")], pinned=["age"])
        self.assertEqual(self.mode(d), "age")
        d = self.run_picker([ord("2")], pinned=["age"])
        self.assertEqual(self.mode(d), "date")

    def test_pin_keeps_selection_on_mode(self):
        d = self.run_picker([curses.KEY_DOWN, curses.KEY_DOWN, ord("p"), 10])
        self.assertEqual(self.mode(d), "category")
        self.assertEqual(d.pinned_sort_modes, ["category"])

    def test_pinned_group_hidden_without_column(self):
        d = self.run_picker([ord("1")], pinned=["group", "age"])
        self.assertEqual(self.mode(d), "age")

    def test_mouse_click_with_pinned_sections(self):
        click = (0, 5, 4, 0, curses.BUTTON1_CLICKED)
        with mock.patch.object(dash.curses, "getmouse", return_value=click):
            d = self.run_picker([curses.KEY_MOUSE], pinned=["age"])
        self.assertEqual(self.mode(d), "age")


class SortCycleHelperTests(unittest.TestCase):
    def test_cycle_uses_pins_in_order(self):
        self.assertEqual(dash.sort_mode_cycle(["age", "date"], False), ["age", "date"])

    def test_group_pin_without_column_falls_back_to_all(self):
        self.assertEqual(dash.sort_mode_cycle(["group"], False), dash.sort_modes_for(False))

    def test_next_sort_mode_with_pins(self):
        self.assertEqual(dash.next_sort_mode("date", False, ["age", "date"]), "age")
        self.assertEqual(dash.next_sort_mode("name", False, ["age"]), "age")
        self.assertEqual(dash.next_sort_mode("age", False, ["age"]), "age")

    def test_summary(self):
        self.assertEqual(dash.sort_cycle_summary([]), "all")
        self.assertEqual(dash.sort_cycle_summary(["age", "date"]), "age, date")

    def test_load_pinned_filters(self):
        prefs = {"pinned_sort_modes": ["age", "bogus", "age", 3]}
        self.assertEqual(dash._load_pinned_sort_modes(prefs), ["age"])
        self.assertEqual(dash._load_pinned_sort_modes({"pinned_sort_modes": "age"}), [])

    def test_picker_entries(self):
        entries = dash.sort_picker_entries(["age"], False)
        self.assertEqual(entries[0], ("age", True))
        self.assertNotIn("group", [m for m, _ in entries])


if __name__ == "__main__":
    unittest.main()
