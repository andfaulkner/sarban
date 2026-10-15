#!/usr/bin/env python3
"""SGR-1006 mouse decoding for cb-agents-dash (macOS ncurses leaves it undecoded).

Run directly:  python3 tests/cb-agents/test_dash_sgr_mouse.py
"""

import importlib.util
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

HT_MISSING = shutil.which("ht") is None
PRESS_RELEASE = "\x1b[<0;%d;2M\x1b[<0;%d;2m"


def K(text):
    return [ord(c) for c in text]


def _dash():
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    return d


class ParseSgrMouseTests(unittest.TestCase):
    def test_press(self):
        self.assertEqual(
            dash.Dashboard.parse_sgr_mouse("[<0;14;2M"), [(0, 13, 1, True)]
        )

    def test_batched_press_release(self):
        self.assertEqual(
            dash.Dashboard.parse_sgr_mouse("[<0;14;2M\x1b[<0;14;2m"),
            [(0, 13, 1, True), (0, 13, 1, False)],
        )

    def test_wheel(self):
        self.assertEqual(
            dash.Dashboard.parse_sgr_mouse("[<64;5;9M"), [(64, 4, 8, True)]
        )

    def test_not_mouse(self):
        for seq in ("[1;3D", "", "[<0;14;2Mx", "[<0;14;2M[<0;14;2m"):
            self.assertIsNone(dash.Dashboard.parse_sgr_mouse(seq), seq)


class SgrBstateTests(unittest.TestCase):
    def setUp(self):
        self.d = _dash()

    def test_click_then_double_click_same_cell(self):
        with mock.patch.object(dash.time, "monotonic", side_effect=[10.0, 10.2]):
            self.assertEqual(
                self.d._sgr_bstate(0, 3, 4, True), dash.curses.BUTTON1_CLICKED
            )
            self.assertEqual(
                self.d._sgr_bstate(0, 3, 4, True),
                dash.curses.BUTTON1_DOUBLE_CLICKED,
            )
        self.assertEqual(self.d._sgr_last_click, (0.0, -1, -1))

    def test_slow_or_moved_second_press_is_single(self):
        with mock.patch.object(
            dash.time, "monotonic", side_effect=[10.0, 10.2, 11.0]
        ):
            self.d._sgr_bstate(0, 3, 4, True)
            self.assertEqual(
                self.d._sgr_bstate(0, 5, 4, True), dash.curses.BUTTON1_CLICKED
            )
            self.assertEqual(
                self.d._sgr_bstate(0, 5, 4, True), dash.curses.BUTTON1_CLICKED
            )

    def test_release_and_motion_ignored(self):
        self.assertEqual(self.d._sgr_bstate(0, 1, 1, False), 0)
        self.assertEqual(self.d._sgr_bstate(32, 1, 1, True), 0)

    def test_wheel(self):
        self.assertEqual(
            self.d._sgr_bstate(64, 1, 1, True), dash.curses.BUTTON4_PRESSED
        )
        down = self.d._sgr_bstate(65, 1, 1, True)
        self.assertTrue(dash.Dashboard._is_wheel_down(down))

    def test_shift_modified_click(self):
        self.assertEqual(
            self.d._sgr_bstate(4, 1, 1, True), dash.curses.BUTTON1_CLICKED
        )

    def test_other_buttons(self):
        self.assertEqual(
            self.d._sgr_bstate(1, 1, 1, True), dash.curses.BUTTON2_CLICKED
        )
        self.assertEqual(
            self.d._sgr_bstate(2, 1, 1, True), dash.curses.BUTTON3_CLICKED
        )
        self.assertEqual(self.d._sgr_bstate(3, 1, 1, True), 0)


class GetchSgrTests(unittest.TestCase):
    def test_click_becomes_key_mouse(self):
        d = _dash()
        d.scr.getch.side_effect = (
            [27] + K("[<0;14;2M") + [-1, dash.curses.KEY_MOUSE]
        )
        with mock.patch.object(dash.curses, "ungetmouse") as um:
            self.assertEqual(d._getch(), dash.curses.KEY_MOUSE)
        um.assert_called_once_with(0, 13, 1, 0, dash.curses.BUTTON1_CLICKED)

    def test_press_release_batched_delivers_once(self):
        d = _dash()
        d.scr.getch.side_effect = (
            [27] + K("[<0;14;2M\x1b[<0;14;2m") + [-1, dash.curses.KEY_MOUSE]
        )
        with mock.patch.object(dash.curses, "ungetmouse") as um:
            self.assertEqual(d._getch(), dash.curses.KEY_MOUSE)
        self.assertEqual(um.call_count, 1)
        self.assertEqual(d._sgr_pending, ())

    def test_release_only_is_idle(self):
        d = _dash()
        d.scr.getch.side_effect = [27] + K("[<0;14;2m") + [-1]
        with mock.patch.object(dash.curses, "ungetmouse") as um:
            self.assertEqual(d._getch(), -1)
        um.assert_not_called()

    def test_non_mouse_burst_still_reaches_escape_reader(self):
        d = _dash()
        d.scr.getch.side_effect = [27] + K("[1;3D") + [-1]
        self.assertEqual(d._getch(), 27)
        self.assertEqual(d._read_escape_seq(), "[1;3D")
        self.assertEqual(d._esc_codes, [91, 49, 59, 51, 68])
        self.assertEqual(d.scr.getch.call_count, 7)
        self.assertIsNone(d._esc_pending)


class MouseModeTests(unittest.TestCase):
    def test_enable_requests_1006_disable_releases_it(self):
        d = _dash()
        with mock.patch.object(dash.curses, "mousemask"), mock.patch.object(
            dash.sys, "stdout", io.StringIO()
        ) as out:
            d._enable_mouse()
            self.assertIn("\x1b[?1006h", out.getvalue())
            d._disable_mouse()
            self.assertTrue(out.getvalue().endswith("\x1b[?1006l"))


@unittest.skipIf(HT_MISSING, "ht not installed: brew install montanaflynn/tap/ht")
class SgrClickEndToEnd(unittest.TestCase):
    def test_sgr_click_switches_tabs(self):
        sys.path.insert(0, str(HERE))
        import ht_frames as hf

        root = Path(tempfile.mkdtemp(prefix="cb-sgr-mouse-"))
        seed = hf.Seed(root)
        d = hf.Dash(seed.frame_env, "sgr-mouse", "100x30")
        try:
            self.assertTrue(d.wait_synced(40))
            d.send("<Home>")
            base = d.view()
            self.assertNotIn("assigned", base)
            self.click(d, 14)
            prs = d.view()
            self.assertRegex(prs, r"mine\s+\d+")
            self.assertIn("to review", prs)
            self.click(d, 25)
            self.assertNotIn("to review", d.view())
        finally:
            d.close()
            seed.stop()
            shutil.rmtree(root, ignore_errors=True)

    @staticmethod
    def click(d, col):
        hf_send = ["ht", "send", "--raw", "--wait-idle", "700ms",
                   "--timeout", "15s", d.sid, PRESS_RELEASE % (col, col)]
        import subprocess
        subprocess.run(hf_send, check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
