#!/usr/bin/env python3
"""Ctrl-Shift-? shows a tooltip for whatever is focused in the dashboard."""

import importlib.util
import unittest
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
        self.assertEqual(d.flash_msg, "[FIX] long job name here [working]")

    def test_tab_focus(self):
        d = _d()
        d._tab_focus = 1
        d._show_tooltip()
        self.assertIn(dash.TABS[1], d.flash_msg)

    def test_raw_ctrl_slash_byte(self):
        d = _d()
        self.assertTrue(d._handle_key(31))
        self.assertIn("long job name", d.flash_msg)


if __name__ == "__main__":
    unittest.main()
