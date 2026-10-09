#!/usr/bin/env python3
"""Unit tests for the Settings menu in cb-agents-dash.

The first menu item is Username (one-shot prompt). Leaving a settings
sub-screen (tag colours / tag icons / columns) with
Esc or q must land back on the Settings menu, not the dashboard.

Run directly:  python3 tests/cb-agents/test_dash_settings.py
"""

import curses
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


def _run_settings(keys):
    """Run _action_settings with `keys` replayed; returns (sub-screen calls, keys consumed)."""
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d._read_escape_seq = lambda: ""  # a bare Esc
    d.consumed = []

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
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        state = {"mode": "normal"}
        d._settings_editor_mode_value = lambda: state["mode"]
        toggled = []

        def toggle():
            toggled.append(1)
            state["mode"] = "vim"

        d._settings_editor_mode = toggle
        n_items = 17
        keys = [curses.KEY_DOWN] * (n_items - 1) + [10, ord("q")]
        it = iter(keys)
        d._getch = lambda: next(it)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(toggled, [1])
        row = 3 + n_items - 1
        values = [t for y, t in drawn if y == row and t in ("normal", "vim")]
        # drawn once per repaint: every keypress repaints, the toggle repaints too
        self.assertEqual(values[0], "normal")
        self.assertEqual(values[-1], "vim")


if __name__ == "__main__":
    unittest.main()
