#!/usr/bin/env python3
"""Unit tests for the top-right 24-hour clock in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_clock.py
"""

import datetime
import importlib.util
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


class FormatClockTests(unittest.TestCase):
    def test_afternoon_is_24_hour(self):
        now = datetime.datetime(2026, 11, 26, 15, 4, 9)
        self.assertEqual(dash.format_clock(now), "15:04:09")

    def test_midnight_and_zero_padding(self):
        now = datetime.datetime(2026, 11, 26, 0, 0, 0)
        self.assertEqual(dash.format_clock(now), "00:00:00")

    def test_default_is_hh_mm_ss(self):
        self.assertRegex(dash.format_clock(), r"^\d{2}:\d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
