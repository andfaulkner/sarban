#!/usr/bin/env python3
"""Unit tests for cursor navigation in scripts/sb-agents-dash.py.

Covers _jump_cursor (Ctrl-D / Ctrl-U / Shift+arrow "jump 10 jobs") and
decode_csi_arrow, the fallback that turns a raw shifted-arrow escape
sequence into the KEY_SR / KEY_SF constants ncurses normally supplies, and
decode_csi_key, which turns CSI-u / modifyOtherKeys sequences for Ctrl+letter
and Shift-Space into the byte the key handler expects, and decode_shifted_key,
which turns the CSI-u / modifyOtherKeys form of Shift+letter and shifted
punctuation (what tmux `extended-keys always` sends) back into the character.

Run directly:  python3 tests/sb-agents/test_dash_nav.py
"""

import curses
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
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

    def test_selectable_section_headers_do_not_count_towards_the_jump(self):
        rows = []
        for i in range(30):
            rows.append(
                {"id": f"h{i}", "kind": dash.ROW_GROUP_HEADER, "selectable": True}
            )
            rows.append({"id": f"j{i}", "selectable": True})
        d = FakeDash(rows, cursor=1)
        d._jump_cursor(10)
        self.assertEqual(d.rows[d.cursor]["id"], "j10")
        rows = jobs(5) + [
            {"id": "h", "kind": dash.ROW_GROUP_HEADER, "selectable": True}
        ]
        d = FakeDash(rows)
        d._jump_cursor(10)
        self.assertEqual(d.cursor, 4)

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


class PageStepTest(unittest.TestCase):
    def step(self, height):
        class Scr:
            def getmaxyx(self):
                return (height, 80)

        class D:
            scr = Scr()
            _page_step = dash.Dashboard._page_step
            _layout = dash.Dashboard._layout

        return D()._page_step()

    def test_full_page_on_a_normal_terminal(self):
        self.assertEqual(self.step(40), 40 - dash.ROWS_Y - 2)

    def test_never_zero_on_a_tiny_terminal(self):
        self.assertEqual(self.step(7), 1)
        self.assertEqual(self.step(1), 1)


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

    def test_shift_left_right_are_decoded(self):
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;2C"), curses.KEY_SRIGHT)
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;2D"), curses.KEY_SLEFT)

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


class DecodeShiftedKeyTest(unittest.TestCase):
    def test_decodes(self):
        cases = {
            "[78;2u": 78,
            "[110;2u": 78,
            "[110:78;2u": 78,
            "[27;2;78~": 78,
            "[27;2;110~": 78,
            "[62;2u": 62,
            "[46:62;2u": 62,
            "[110;1u": 110,
        }
        for seq, expected in cases.items():
            with self.subTest(seq=seq):
                self.assertEqual(dash.Dashboard.decode_shifted_key(seq), expected)

    def test_rejects(self):
        for seq in ("[110;5u", "[110;3u", "[110;6u", "[32;2u", "[13;2u",
                    "[27;2;13~", "[127;2u", "[1;2B", ""):
            with self.subTest(seq=seq):
                self.assertIsNone(dash.Dashboard.decode_shifted_key(seq))

    def test_escape_key_chain(self):
        self.assertEqual(dash.Dashboard.decode_escape_key("[78;2u"), 78)
        self.assertEqual(dash.Dashboard.decode_escape_key("[114;5u"), 18)


class DecodeAltKeyTest(unittest.TestCase):
    def test_alt_letter_csi_u(self):
        self.assertEqual(dash.Dashboard.decode_alt_key("[98;3u"), 98)

    def test_alt_backspace_modify_other_keys(self):
        self.assertEqual(dash.Dashboard.decode_alt_key("[27;3;127~"), 127)

    def test_ctrl_is_not_alt(self):
        self.assertIsNone(dash.Dashboard.decode_alt_key("[98;5u"))

    def test_shift_is_not_alt(self):
        self.assertIsNone(dash.Dashboard.decode_alt_key("[13;2u"))

    def test_alt_arrow_is_not_decoded(self):
        self.assertIsNone(dash.Dashboard.decode_alt_key("[1;3D"))


class SettleCursorTest(unittest.TestCase):
    """_rebuild_rows must never leave the cursor on a divider or header."""

    class Settler:
        _settle_cursor = dash.Dashboard._settle_cursor

        def __init__(self, rows, cursor):
            self.rows = rows
            self.cursor = cursor

    def test_divider_under_cursor_moves_to_the_job_below(self):
        rows = jobs(2) + [{"id": "", "selectable": False}] + jobs(2)
        d = self.Settler(rows, cursor=2)
        d._settle_cursor()
        self.assertEqual(d.cursor, 3)

    def test_divider_with_nothing_below_moves_to_the_job_above(self):
        rows = jobs(3) + [{"id": "", "selectable": False}]
        d = self.Settler(rows, cursor=3)
        d._settle_cursor()
        self.assertEqual(d.cursor, 2)

    def test_selectable_row_is_left_alone(self):
        d = self.Settler(jobs(5), cursor=3)
        d._settle_cursor()
        self.assertEqual(d.cursor, 3)

    def test_cursor_past_the_end_is_clamped_then_settled(self):
        rows = jobs(2) + [{"id": "h", "selectable": False}]
        d = self.Settler(rows, cursor=9)
        d._settle_cursor()
        self.assertEqual(d.cursor, 1)

    def test_empty_rows_reset_to_zero(self):
        d = self.Settler([], cursor=4)
        d._settle_cursor()
        self.assertEqual(d.cursor, 0)


class RebuildAfterTierShrinksTest(unittest.TestCase):
    """
    The user-visible bug: delete the last pinned job while the cursor is on
    it and the tier divider slides into the cursor's index. The cursor
    must land on the first regular job (right below the divider), not on
    the divider itself.
    """

    class Dash(dash.Dashboard):
        def __init__(self, jobs_, pins):
            self.scr = None
            self.jobs = jobs_
            self.groups = []
            self.sidecar = {}
            self.pins = list(pins)
            self.pin_set = set(pins)
            self.current = []
            self.current_set = set()
            self.mem_map = {}
            self.sort_idx = 0
            self.group_idx = 0
            self.search = ""
            self.tab = dash.TAB_JOBS
            self.expanded_chains = set()
            self.expanded_groups = set()
            self.selected = set()
            self.cursor = 0
            self.scroll = 0
            self.zombie_mode = False
            self.total_jobs = len(jobs_)
            self._rebuild_rows()

        def _clamp_scroll(self):
            pass

    @staticmethod
    def job(jid, name, day):
        ts = f"2026-10-0{day}T10:00:00.000Z"
        return {
            "_id": jid, "_dir": f"/tmp/{jid}", "name": name, "state": "done",
            "createdAt": ts, "updatedAt": ts, "backend": "daemon",
        }

    def test_cursor_lands_on_the_job_below_the_divider(self):
        all_jobs = [
            self.job("p1", "[AIW] Pinned one", 7),
            self.job("p2", "[AIW] Pinned two", 6),
            self.job("r1", "[PR] Regular one", 5),
            self.job("r2", "[PR] Regular two", 4),
        ]
        d = self.Dash(all_jobs, pins=["p1", "p2"])
        kinds = [r["kind"] for r in d.rows]
        self.assertEqual(kinds[2], dash.ROW_SEPARATOR)
        d.cursor = 1  # last pinned job
        self.assertEqual(d.rows[d.cursor]["id"], "p2")

        d.jobs = [j for j in all_jobs if j["_id"] != "p2"]
        d._rebuild_rows()

        self.assertEqual(d.rows[1]["kind"], dash.ROW_SEPARATOR)
        self.assertTrue(d.rows[d.cursor].get("selectable"))
        self.assertEqual(d.rows[d.cursor]["id"], "r1")


class FitCellsTest(unittest.TestCase):
    def test_plain_text_is_cut_by_length(self):
        self.assertEqual(dash.fit_cells("abcdef", 4), "abcd")

    def test_wide_chars_count_two_cells(self):
        self.assertEqual(dash.fit_cells("🧠🧠🧠", 4), "🧠🧠")

    def test_wide_char_that_would_straddle_the_limit_is_dropped(self):
        self.assertEqual(dash.fit_cells("ab🧠", 3), "ab")

    def test_zero_width_marks_stay_with_their_base(self):
        self.assertEqual(dash.fit_cells("🧰️x", 2), "🧰️")

    def test_text_that_fits_is_unchanged(self):
        self.assertEqual(dash.fit_cells("🧠 ok", 5), "🧠 ok")

    def test_no_room_gives_empty(self):
        self.assertEqual(dash.fit_cells("abc", 0), "")


class RowNeverCrossesTheMarginTest(unittest.TestCase):
    """
    A job name with emoji must be clipped by screen cells. Clipping by
    len() let the row overflow the terminal width and ncurses wrapped the
    tail onto the next line - visibly corrupting the tier divider below.
    """

    def row(self, name):
        return {
            "kind": dash.ROW_JOB, "id": "job-aaaa1111", "state": "done",
            "date_display": "26-10-07 10:00", "age": "<1d", "mem": "-",
            "category": "API", "pinned": True, "name": name, "indent": 0,
        }

    def test_name_with_emoji_fits_the_width(self):
        width = 120
        name = "🧠🧠🧠 INTEGRATION/E2E TEST API 🧠🧠🧠 long tail here"
        parts = dash.job_row_parts(self.row(name), width)
        self.assertLessEqual(dash.display_width("".join(parts)), width)

    def test_safe_addstr_clips_by_cells(self):
        calls = []

        class Scr:
            def getmaxyx(self):
                return (10, 20)

            def addnstr(self, y, x, text, n, attr=0):
                calls.append((x, text))

        class D:
            scr = Scr()
            _safe_addstr = dash.Dashboard._safe_addstr

        D()._safe_addstr(0, 10, "🧠🧠🧠🧠🧠🧠", 0)
        x, text = calls[0]
        self.assertLessEqual(x + dash.display_width(text), 20)
        self.assertEqual(text, "🧠🧠🧠🧠🧠")


class PeekViewerWheelTest(unittest.TestCase):
    def _run(self, keys, bstate, start_scroll=None):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (24, 80)
        recorded = []
        d._draw_thread = lambda row, lines, scroll, h, w: recorded.append(scroll)
        feed = iter(keys)
        d._getch = lambda: next(feed)
        segments = [("user", f"line {i}") for i in range(100)]
        with mock.patch.object(dash, "find_transcript", return_value="/x"), \
                mock.patch.object(dash, "parse_transcript", return_value=segments), \
                mock.patch.object(dash, "_file_stamp", return_value=None), \
                mock.patch.object(dash.curses, "getmouse",
                                  return_value=(0, 0, 0, 0, bstate)):
            d._view_thread({"session_id": "s"})
        return recorded

    def test_wheel_up_scrolls_three_lines_per_notch(self):
        got = self._run([curses.KEY_MOUSE, curses.KEY_MOUSE, ord("q")],
                        curses.BUTTON4_PRESSED)
        self.assertGreater(got[0], 6)
        self.assertEqual(got, [got[0], got[0] - 3, got[0] - 6])

    def test_wheel_down_returns_to_end(self):
        wheel_down = getattr(curses, "BUTTON5_PRESSED", 0) or \
            curses.REPORT_MOUSE_POSITION
        up = self._run([curses.KEY_MOUSE, ord("q")], curses.BUTTON4_PRESSED)
        keys = [curses.KEY_UP] * 4 + [curses.KEY_MOUSE, curses.KEY_MOUSE, ord("q")]
        got = self._run(keys, wheel_down)
        top = up[0]
        self.assertEqual(got[4], top - 4)
        self.assertEqual(got[5], top - 1)
        self.assertEqual(got[6], top)


if __name__ == "__main__":
    unittest.main(verbosity=2)
