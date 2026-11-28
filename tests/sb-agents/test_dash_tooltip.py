#!/usr/bin/env python3
"""Ctrl-Shift-? shows a tooltip for whatever is focused in the dashboard."""

import importlib.util
import unittest
from unittest.mock import MagicMock
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _d():
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d.rows = [{"name": "[FIX] long job name here", "state": "working"}]
    d.cursor = 0
    d._tab_focus = None
    d._topbar_focus = None
    d._view_focus = None
    d._awake_focus = False
    d._tab_spans = [(0, 10, "jobs"), (11, 20, "prs")]
    d._cursor_y = 12
    d.scr = MagicMock()
    d.scr.getmaxyx.return_value = (30, 100)
    return d


class TooltipTest(unittest.TestCase):
    def test_decodes_ctrl_shift_question(self):
        dec = dash.Dashboard.decode_tooltip_key
        self.assertEqual(dec("[63;6u"), dash.KEY_TOOLTIP)
        self.assertEqual(dec("[27;6;63~"), dash.KEY_TOOLTIP)
        self.assertEqual(dec("[47;5u"), dash.KEY_TOOLTIP)
        self.assertIsNone(dec("[63;2u"))  # plain ? stays help
        self.assertIsNone(dec("[114;5u"))

    def test_selected_row(self):
        d = _d()
        d._show_tooltip()
        text, y, x0, x1 = d._tooltip
        self.assertEqual(text, "[FIX] long job name here [working]")
        self.assertEqual(y, 12)

    def test_tab_focus(self):
        d = _d()
        d._tab_focus = 1
        d._show_tooltip()
        text, y, x0, x1 = d._tooltip
        self.assertIn(dash.TABS[1], text)
        self.assertEqual((y, x0, x1), (dash.TABS_Y, 11, 20))

    def test_box_beside_button(self):
        y, x, lines, bw = dash.Dashboard.tooltip_box("hello world", (3, 10, 20), 30, 100)
        self.assertEqual(x, 21)  # right of the item
        self.assertEqual(y, 2)
        self.assertEqual(bw, len(lines[0]) + 4)

    def test_box_flips_left_then_below(self):
        y, x, lines, bw = dash.Dashboard.tooltip_box("hello world", (3, 80, 99), 30, 100)
        self.assertEqual(x, 80 - 1 - bw)
        y, x, lines, bw = dash.Dashboard.tooltip_box("hello", (12, 0, 100), 30, 100)
        self.assertEqual(y, 13)  # full-width row: box goes below

    def test_any_key_closes(self):
        d = _d()
        d._show_tooltip()
        d._handle_key(-1)
        self.assertIsNone(d._tooltip)

    def test_raw_ctrl_slash_byte(self):
        d = _d()
        self.assertTrue(d._handle_key(31))
        self.assertIn("long job name", d._tooltip[0])


if __name__ == "__main__":
    unittest.main()
