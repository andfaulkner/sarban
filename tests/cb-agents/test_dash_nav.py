#!/usr/bin/env python3
"""Unit tests for cursor navigation in scripts/cb-agents-dash.py.

Covers _jump_cursor (Ctrl-D / Ctrl-U / Shift+arrow "jump 10 jobs") and
decode_csi_arrow, the fallback that turns a raw shifted-arrow escape
sequence into the KEY_SR / KEY_SF constants ncurses normally supplies, and
decode_csi_key, which turns CSI-u / modifyOtherKeys sequences for Ctrl+letter
and Shift-Space into the byte the key handler expects.

Run directly:  python3 tests/cb-agents/test_dash_nav.py
"""

import curses
import importlib.util
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


class FakeDash:
    """Minimal stand-in exposing only what _jump_cursor touches."""

    _jump_cursor = dash.Dashboard._jump_cursor

    def __init__(self, rows, cursor=0):
        self.rows = rows
        self.cursor = cursor
        self.clamped = 0

    def _clamp_scroll(self):
        self.clamped += 1


def jobs(n):
    return [{"id": f"j{i}", "selectable": True} for i in range(n)]


class JumpCursorTest(unittest.TestCase):
    def test_jumps_ten_jobs_down(self):
        d = FakeDash(jobs(50))
        d._jump_cursor(10)
        self.assertEqual(d.cursor, 10)

    def test_jumps_ten_jobs_up(self):
        d = FakeDash(jobs(50), cursor=25)
        d._jump_cursor(-10)
        self.assertEqual(d.cursor, 15)

    def test_stops_on_last_job_near_the_bottom(self):
        d = FakeDash(jobs(50), cursor=45)
        d._jump_cursor(10)
        self.assertEqual(d.cursor, 49)

    def test_stops_on_first_job_near_the_top(self):
        d = FakeDash(jobs(50), cursor=3)
        d._jump_cursor(-10)
        self.assertEqual(d.cursor, 0)

    def test_group_headers_do_not_count_towards_the_jump(self):
        # A header before every job: 10 jobs down is 20 rows down.
        rows = []
        for i in range(30):
            rows.append({"id": f"h{i}", "selectable": False})
            rows.append({"id": f"j{i}", "selectable": True})
        d = FakeDash(rows, cursor=1)  # on job 0
        d._jump_cursor(10)
        self.assertEqual(d.rows[d.cursor]["id"], "j10")

    def test_never_lands_on_a_header(self):
        rows = jobs(5) + [{"id": "h", "selectable": False}]
        d = FakeDash(rows)
        d._jump_cursor(10)
        self.assertEqual(d.cursor, 4)

    def test_empty_list_is_a_no_op(self):
        d = FakeDash([])
        d._jump_cursor(10)
        self.assertEqual(d.cursor, 0)
        self.assertEqual(d.clamped, 0)

    def test_clamps_scroll_after_moving(self):
        d = FakeDash(jobs(50))
        d._jump_cursor(10)
        self.assertEqual(d.clamped, 1)


class DecodeCsiArrowTest(unittest.TestCase):
    def test_shift_down(self):
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;2B"), curses.KEY_SF)

    def test_shift_up(self):
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;2A"), curses.KEY_SR)

    def test_ctrl_shift_down_still_counts_as_shift(self):
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;6B"), curses.KEY_SF)

    def test_plain_arrow_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_arrow("[B"))

    def test_alt_arrow_without_shift_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_arrow("[1;3B"))

    def test_left_right_are_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_arrow("[1;2C"))
        self.assertIsNone(dash.Dashboard.decode_csi_arrow("[1;2D"))

    def test_ctrl_letter_sequence_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_arrow("[114;5u"))


class DecodeCsiKeyTest(unittest.TestCase):
    def test_ctrl_r_csi_u(self):
        self.assertEqual(dash.Dashboard.decode_csi_key("[114;5u"), 18)

    def test_ctrl_r_modify_other_keys(self):
        self.assertEqual(dash.Dashboard.decode_csi_key("[27;5;114~"), 18)

    def test_shift_space_modify_other_keys_is_a_space(self):
        self.assertEqual(dash.Dashboard.decode_csi_key("[27;2;32~"), 32)

    def test_shift_space_csi_u_is_a_space(self):
        self.assertEqual(dash.Dashboard.decode_csi_key("[32;2u"), 32)

    def test_ctrl_space_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_key("[27;5;32~"))

    def test_shift_letter_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_key("[27;2;114~"))

    def test_shifted_arrow_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_csi_key("[1;2B"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
