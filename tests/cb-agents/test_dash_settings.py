#!/usr/bin/env python3
"""Unit tests for the Settings menu in cb-agents-dash.

The first menu item is Username (one-shot prompt). Leaving a settings
sub-screen (tag colours / tag icons / columns) with
Esc or q must land back on the Settings menu, not the dashboard.

Run directly:  python3 tests/cb-agents/test_dash_settings.py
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


def _run_settings(keys, size=(40, 100)):
    """Run _action_settings with `keys` replayed; returns (sub-screen calls, keys consumed)."""
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = size
    _run_settings.last = d
    d._read_escape_seq = lambda: ""  # a bare Esc
    d.consumed = []
    d.pinned_group_modes = []

    it = iter(keys)

    def getch():
        ch = next(it)
        d.consumed.append(ch)
        return ch

    d._getch = getch

    calls = []
    d._settings_username = lambda: calls.append("username")
    d._settings_tag_colours = lambda: calls.append("colours")
    d._settings_tag_icons = lambda: calls.append("icons")
    d._settings_columns = lambda: calls.append("columns")

    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        d._action_settings()
    return calls, d.consumed


class SettingsMenuTests(unittest.TestCase):
    def test_short_terminal_scrolls_selected_item_into_view(self):
        # 20 rows: the menu is taller than the screen. Every highlighted row
        # must land above the footer, and the last item must be reachable.
        downs = [curses.KEY_DOWN] * 25
        _run_settings(downs + [27], size=(20, 100))
        d = _run_settings.last
        highlighted = [
            (c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list
            if len(c.args) > 4 and c.args[4] == curses.A_REVERSE
        ]
        self.assertTrue(highlighted)
        self.assertTrue(all(y < 19 for y, _ in highlighted), highlighted)
        self.assertIn("Notify on watched/pinned ticket changes", highlighted[-1][1])
        # scrolling back up brings the first item back on screen
        _run_settings(downs + [curses.KEY_UP] * 25 + [27], size=(20, 100))
        d = _run_settings.last
        last_hl = [
            c.args[2] for c in d.scr.addnstr.call_args_list
            if len(c.args) > 4 and c.args[4] == curses.A_REVERSE
        ][-1]
        self.assertIn("Customize tag colours", last_hl)

    def test_escape_from_sub_screen_returns_to_settings_menu(self):
        calls, consumed = _run_settings([curses.KEY_DOWN, 10, 27])
        self.assertEqual(calls, ["colours"])
        self.assertEqual(len(consumed), 3)

    def test_can_open_several_items_before_leaving(self):
        keys = [curses.KEY_DOWN, 10, curses.KEY_DOWN, 10, curses.KEY_DOWN, 10, ord("q")]
        calls, consumed = _run_settings(keys)
        self.assertEqual(calls, ["colours", "icons", "columns"])
        self.assertEqual(len(consumed), 7)

    def test_enter_on_first_item_opens_username(self):
        calls, _ = _run_settings([10, 27])
        self.assertEqual(calls, ["username"])

    def test_bare_escape_on_menu_leaves_settings(self):
        calls, consumed = _run_settings([27])
        self.assertEqual(calls, [])
        self.assertEqual(len(consumed), 1)

    def test_q_on_menu_leaves_settings(self):
        calls, _ = _run_settings([ord("q")])
        self.assertEqual(calls, [])

    def test_editor_mode_row_shows_current_value(self):
        """The editor-mode row shows vim/normal and updates after toggling."""
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d.pinned_group_modes = []
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        state = {"mode": "normal"}
        d._settings_editor_mode_value = lambda: state["mode"]
        toggled = []

        def toggle():
            toggled.append(1)
            state["mode"] = "vim"

        d._settings_editor_mode = toggle
        keys = [curses.KEY_DOWN] * 6 + [10, ord("q")]
        it = iter(keys)
        d._getch = lambda: next(it)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(toggled, [1])
        row = 10
        values = [t for y, t in drawn if y == row and t in ("normal", "vim")]
        # drawn once per repaint: every keypress repaints, the toggle repaints too
        self.assertEqual(values[0], "normal")
        self.assertEqual(values[-1], "vim")

    def test_open_new_jobs_row_toggles_and_persists(self):
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d.pinned_group_modes = []
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        d._settings_editor_mode_value = lambda: "normal"
        keys = [curses.KEY_DOWN] * 6 + [10, ord("q")]
        it = iter(keys)
        d._getch = lambda: next(it)
        with tempfile.TemporaryDirectory() as tmp:
            prefs = Path(tmp) / "prefs.json"
            with mock.patch.object(dash, "DASH_PREFS_FILE", prefs), \
                    mock.patch.object(dash.curses, "color_pair", return_value=0):
                d._action_settings()
            self.assertTrue(json.loads(prefs.read_text())["open_new_jobs"])
        row = 10
        values = [t for y, t in drawn if y == row and t in ("on", "off")]
        self.assertEqual(values[0], "off")
        self.assertEqual(values[-1], "on")
        self.assertTrue(d.open_new_jobs)

    def test_sections_are_drawn_as_headers(self):
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        d._settings_editor_mode_value = lambda: "normal"
        d._getch = iter([ord("q")]).__next__
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertIn((3, "── General ──"), drawn)
        self.assertIn((13, "── PRs ──"), drawn)
        self.assertIn((14, " Min PR link confidence "), drawn)
        self.assertIn((17, "── Jira ──"), drawn)
        self.assertIn((18, " Columns "), drawn)
        self.assertFalse([t for _, t in drawn if t.startswith(" Jira: ")])


class GroupClusteringToggleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        p = mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs)
        p.start()
        self.addCleanup(p.stop)
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.sort_idx = 0
        d.group_idx = 0
        d.selected = {"j1"}
        d.zombie_mode = False
        d.flash_msg = ""
        d._rebuild_rows = mock.Mock()
        d._persist_view_mode = mock.Mock()
        d.group_clustering = True
        self.d = d

    def test_toggle_flips_persists_and_rebuilds(self):
        d = self.d
        self.assertEqual(d._settings_group_clustering_value(), "on")
        d._settings_group_clustering()
        self.assertFalse(d.group_clustering)
        self.assertEqual(d._settings_group_clustering_value(), "off")
        self.assertIs(json.loads(self.prefs.read_text())["group_clustering"], False)
        d._rebuild_rows.assert_called_once()
        self.assertEqual(d.selected, set())
        d._persist_view_mode.assert_not_called()

    def test_turning_clustering_on_resets_group_sort(self):
        d = self.d
        d.sort_idx = dash.SORT_MODES.index("group")
        d.group_idx = dash.GROUP_MODES.index("none")
        d.group_clustering = False
        d._settings_group_clustering()
        self.assertTrue(d.group_clustering)
        self.assertEqual(d.sort_idx, 0)
        d._persist_view_mode.assert_called_once()

    def test_turning_clustering_off_keeps_sort(self):
        d = self.d
        d.sort_idx = dash.SORT_MODES.index("group")
        d.group_idx = dash.GROUP_MODES.index("state")
        d._settings_group_clustering()
        self.assertFalse(d.group_clustering)
        self.assertEqual(d.sort_idx, dash.SORT_MODES.index("group"))
        d._persist_view_mode.assert_not_called()


if __name__ == "__main__":
    unittest.main()
