#!/usr/bin/env python3
"""Unit tests for the Group-by picker in sb-agents-dash.

Covers the pure pin/cycle helpers, the modal loop and the g / view-box
click entry points.

Run directly:  python3 tests/sb-agents/test_dash_group_picker.py
"""

import os

# These suites assert full-screen menu layouts; test_dash_modal_menus.py covers the modal box.
os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import curses
import importlib.util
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


class CycleTests(unittest.TestCase):
    def test_no_pins_follows_all_modes_and_wraps(self):
        seen = ["none"]
        for _ in range(len(dash.GROUP_MODES)):
            seen.append(dash.next_group_mode(seen[-1], []))
        self.assertEqual(seen[:-1], dash.GROUP_MODES)
        self.assertEqual(seen[-1], "none")

    def test_pins_cycle_through_none(self):
        pins = ["pr", "state"]
        self.assertEqual(dash.next_group_mode("none", pins), "pr")
        self.assertEqual(dash.next_group_mode("pr", pins), "state")
        self.assertEqual(dash.next_group_mode("state", pins), "none")

    def test_current_outside_cycle_goes_to_none(self):
        self.assertEqual(dash.next_group_mode("date", ["pr"]), "none")

    def test_none_in_pins_not_duplicated(self):
        self.assertEqual(dash.group_mode_cycle(["none", "pr"]), ["none", "pr"])

    def test_summary_all_when_unpinned(self):
        self.assertEqual(dash.group_cycle_summary([]), "all")

    def test_summary_lists_cycle(self):
        self.assertEqual(dash.group_cycle_summary(["pr", "state"]), "none, pr, state")
        self.assertEqual(dash.group_cycle_summary(["none", "pr"]), "none, pr")


class EntriesTests(unittest.TestCase):
    def test_pinned_first_in_pin_order(self):
        self.assertEqual(
            dash.group_picker_entries(["state", "pr"]),
            [("state", True), ("pr", True), ("none", False),
             ("chain", False), ("category", False), ("date", False)],
        )


class LoadPinnedTests(unittest.TestCase):
    def test_filters_unknown_dupes_keeps_order(self):
        prefs = {"pinned_group_modes": ["state", "bogus", "pr", "state", 3]}
        self.assertEqual(dash._load_pinned_group_modes(prefs), ["state", "pr"])

    def test_non_list_is_empty(self):
        self.assertEqual(
            dash._load_pinned_group_modes({"pinned_group_modes": "pr"}), []
        )
        self.assertEqual(dash._load_pinned_group_modes({}), [])


def _make_dash(tmp, keys, pinned=(), group_idx=0):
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
    d.flash_msg = ""
    d.sort_idx = 0
    d.group_idx = group_idx
    d.pinned_group_modes = list(pinned)
    return d


class PickerModalTests(unittest.TestCase):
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
        d = _make_dash(self.tmp, keys, **kw)
        d._action_pick_group_mode()
        return d

    def mode(self, d):
        return dash.GROUP_MODES[d.group_idx]

    def test_enter_picks_current(self):
        d = self.run_picker([10])
        self.assertEqual(self.mode(d), "none")
        self.assertEqual(d.rebuilds, 1)

    def test_down_enter(self):
        d = self.run_picker([curses.KEY_DOWN, 10])
        self.assertEqual(self.mode(d), "chain")

    def test_hotkey(self):
        d = self.run_picker([ord("3")])
        self.assertEqual(self.mode(d), "pr")

    def test_escape_cancels(self):
        d = self.run_picker([curses.KEY_DOWN, 27])
        self.assertEqual(self.mode(d), "none")
        self.assertEqual(d.rebuilds, 0)

    def test_pin_persists(self):
        d = self.run_picker([ord("p"), 27])
        self.assertEqual(d.pinned_group_modes, ["none"])
        self.assertIn('"pinned_group_modes": [\n    "none"', self.prefs.read_text())

    def test_pin_toggle_off(self):
        d = self.run_picker([ord("p"), ord("p"), 27])
        self.assertEqual(d.pinned_group_modes, [])

    def test_pinned_entries_come_first(self):
        d = self.run_picker(
            [curses.KEY_DOWN, 10], pinned=["pr"], group_idx=dash.GROUP_MODES.index("pr")
        )
        self.assertEqual(self.mode(d), "none")

    def test_mouse_click_on_entry(self):
        click = (0, 5, 4, 0, curses.BUTTON1_CLICKED)
        with mock.patch.object(dash.curses, "getmouse", return_value=click):
            d = self.run_picker([curses.KEY_MOUSE])
        self.assertEqual(self.mode(d), "chain")

    def test_mouse_click_elsewhere_ignored(self):
        click = (0, 5, 30, 0, curses.BUTTON1_CLICKED)
        with mock.patch.object(dash.curses, "getmouse", return_value=click):
            d = self.run_picker([curses.KEY_MOUSE, 27])
        self.assertEqual(d.rebuilds, 0)


class FakeMouseDash:
    _on_mouse = dash.Dashboard._on_mouse
    _layout = dash.Dashboard._layout
    _set_sort_mode = dash.Dashboard._set_sort_mode

    def __init__(self, tab=dash.TAB_JOBS):
        self._view_items = (
            (2, 14, "_action_pick_sort_mode"),
            (16, 30, "_action_pick_group_mode"),
        )
        self.zombie_mode = False
        self.tab = tab
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (40, 100)
        self.rows = []
        self.scroll = 0
        self.hidden_columns = set()
        self.sort_idx = 0
        self.flash_msg = ""
        self._persist_view_mode = mock.Mock()
        self.sort_picked = mock.Mock()
        self.picked = mock.Mock()
        self._action_pick_sort_mode = self.sort_picked
        self._action_pick_group_mode = self.picked
        self._rebuild_rows = mock.Mock()

    def _keylog(self, *args):
        pass

    def _is_wheel_down(self, bstate):
        return False

    def _show_group_column(self):
        return False


class ViewBoxClickTests(unittest.TestCase):
    click = curses.BUTTON1_CLICKED

    def test_click_in_sort_box_opens_sort_picker(self):
        d = FakeMouseDash()
        d._on_mouse(5, dash.VIEW_Y, self.click)
        d.sort_picked.assert_called_once()
        d.picked.assert_not_called()

    def test_click_in_group_box_on_rule_opens_group_picker(self):
        d = FakeMouseDash()
        d._on_mouse(20, dash.TABLE_TOP_Y, self.click)
        d.picked.assert_called_once()
        d.sort_picked.assert_not_called()

    def test_click_on_view_button_moves_focus_to_it(self):
        d = FakeMouseDash()
        d._topbar_focus = 0
        d._on_mouse(20, dash.TABLE_TOP_Y, self.click)
        self.assertIsNone(d._topbar_focus)
        self.assertEqual(d._view_focus, 1)

    def test_click_outside_boxes_ignored(self):
        d = FakeMouseDash()
        d._on_mouse(45, dash.VIEW_Y, self.click)
        d.picked.assert_not_called()
        d.sort_picked.assert_not_called()

    def test_prs_tab_ignored(self):
        d = FakeMouseDash(tab=dash.TAB_PRS)
        d._on_mouse(20, dash.VIEW_Y, self.click)
        d.picked.assert_not_called()
        d.sort_picked.assert_not_called()

    def test_header_click_still_sorts(self):
        d = FakeMouseDash()
        before = d.sort_idx
        with mock.patch.object(dash, "sort_key_at_x", return_value="name"):
            d._on_mouse(10, dash.HEADER_Y, self.click)
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "name")
        self.assertNotEqual(before, d.sort_idx)
        d.picked.assert_not_called()
        d.sort_picked.assert_not_called()


class GKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(
            dash, "DASH_PREFS_FILE", Path(self.tmp.name) / "prefs.json"
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_g_cycles_pinned_modes(self):
        d = _make_dash(None, [], pinned=["pr"])
        d.rows = []
        d.tab = dash.TAB_JOBS
        d.zombie_mode = False
        d._handle_key(ord("g"))
        self.assertEqual(dash.GROUP_MODES[d.group_idx], "pr")
        d._handle_key(ord("g"))
        self.assertEqual(dash.GROUP_MODES[d.group_idx], "none")


class GroupCycleSettingsTests(unittest.TestCase):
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

    def run_screen(self, keys, **kw):
        d = _make_dash(self.tmp, keys, **kw)
        d._settings_group_cycle()
        return d

    def test_space_pins_mode_and_persists(self):
        d = self.run_screen([curses.KEY_DOWN, ord(" "), 27])
        self.assertEqual(d.pinned_group_modes, ["chain"])
        text = self.prefs.read_text()
        self.assertIn("pinned_group_modes", text)
        self.assertIn("chain", text)

    def test_none_row_is_locked(self):
        d = self.run_screen([ord(" "), 27])
        self.assertEqual(d.pinned_group_modes, [])
        self.assertFalse(self.prefs.exists())

    def test_enter_unpins(self):
        d = self.run_screen([curses.KEY_DOWN, 10, ord("q")], pinned=["chain"])
        self.assertEqual(d.pinned_group_modes, [])

    def test_preserves_pin_order(self):
        down, up = curses.KEY_DOWN, curses.KEY_UP
        keys = [down] * 4 + [ord(" ")] + [up] * 3 + [ord(" "), 27]
        d = self.run_screen(keys)
        self.assertEqual(d.pinned_group_modes, ["date", "chain"])
        self.assertEqual(
            dash.group_mode_cycle(d.pinned_group_modes), ["none", "date", "chain"]
        )

    def test_no_rebuild_on_exit(self):
        d = self.run_screen([27])
        self.assertEqual(d.rebuilds, 0)


if __name__ == "__main__":
    unittest.main()
