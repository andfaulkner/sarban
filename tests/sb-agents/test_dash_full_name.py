#!/usr/bin/env python3
"""Unit tests for the `w` full-name mode in scripts/sb-agents-dash.py.

Covers wrap_cells, Dashboard._name_lines, and the scroll / mouse / draw
bookkeeping for a cursor row expanded onto extra screen lines.

Run directly:  python3 tests/sb-agents/test_dash_full_name.py
"""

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

W, H = 60, 18
WIDE = 185
LONG = " ".join(f"word{i:03d}" for i in range(25))


class WrapCellsTests(unittest.TestCase):
    def test_fits(self):
        self.assertEqual(dash.wrap_cells("abc def", 10), ["abc def"])

    def test_wraps_at_spaces(self):
        self.assertEqual(dash.wrap_cells("aaa bbb ccc", 7), ["aaa bbb", "ccc"])

    def test_hard_splits_long_word(self):
        self.assertEqual(
            dash.wrap_cells("abcdefghij", 4), ["abcd", "efgh", "ij"]
        )

    def test_wide_chars_count_two_cells(self):
        self.assertEqual(dash.wrap_cells("🚀🚀🚀", 4), ["🚀🚀", "🚀"])

    def test_empty(self):
        self.assertEqual(dash.wrap_cells("", 5), [""])

    def test_first_cells_limits_only_first_line(self):
        s = " ".join(f"w{i:02d}" for i in range(20))
        lines = dash.wrap_cells(s, 20, first_cells=10)
        self.assertGreater(len(lines), 2)
        self.assertLessEqual(dash.display_width(lines[0]), 10)
        for line in lines[1:]:
            self.assertLessEqual(dash.display_width(line), 20)
        self.assertEqual("".join(lines).replace(" ", ""), s.replace(" ", ""))

    def test_first_cells_hard_split(self):
        lines = dash.wrap_cells("abcdefghijkl", 5, first_cells=3)
        self.assertEqual(lines, ["abc", "defgh", "ijkl"])


def make_rows(n=6):
    jobs = [
        {
            "_id": f"j{i}", "name": f"{i} {LONG}", "state": "done",
            "createdAt": f"2026-01-01T0{i}:00:00Z",
            "updatedAt": f"2026-01-01T0{i}:00:00Z",
        }
        for i in range(n)
    ]
    return dash.prepare_rows(
        jobs, {}, set(), groups=[], expanded_groups=set(),
        sort_key="date", group_mode="none",
    )


class FakeDash(dash.Dashboard):
    def __init__(self, show=True, cursor=0, scroll=0, w=W):
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (H, w)
        self.expanded_names = set()
        self.hidden_columns = set()
        self.show_full_name = show
        self.rows = make_rows()
        self.cursor = cursor
        self.scroll = scroll
        self.selected = set()
        self.flash_msg = ""
        self.sort_idx = 0
        self.group_idx = 0
        self.searching = False
        self.search = ""
        self.tab = dash.TAB_JOBS
        self.zombie_mode = False
        self.total_jobs = len(self.rows)


class NameLinesTests(unittest.TestCase):
    def test_off_returns_nothing(self):
        d = FakeDash(show=False)
        self.assertEqual(d._name_lines(d.rows[0], W)[1], [])

    def test_expanded_by_set_without_mode(self):
        d = FakeDash(show=False, w=WIDE)
        row = d.rows[0]
        d.expanded_names.add(row["id"])
        name_x, lines = d._name_lines(row, WIDE)
        self.assertGreaterEqual(len(lines), 2)
        self.assertLessEqual(
            dash.display_width(lines[0]), WIDE - name_x - dash.BTN_CELLS
        )

    def test_mode_applies_to_cursor_row_only(self):
        d = FakeDash(show=True, cursor=0, w=WIDE)
        self.assertEqual(d._name_lines(d.rows[1], WIDE)[1], [])
        self.assertEqual(d._name_lines(d.rows[1], WIDE, True)[1] != [], True)

    def test_empty_rows_safe(self):
        d = FakeDash()
        d.rows = []
        self.assertEqual(d._cursor_name_lines(W), [])

    def test_wraps_without_losing_text(self):
        d = FakeDash()
        row = d.rows[0]
        name_x, lines = d._name_lines(row, W, True)
        self.assertGreaterEqual(len(lines), 2)
        for line in lines:
            self.assertLessEqual(dash.display_width(line), W - name_x)
        self.assertEqual(
            "".join(l.replace(" ", "") for l in lines),
            row["name"].replace(" ", ""),
        )

    def test_clamp_scroll_keeps_expanded_row_visible(self):
        avail = H - dash.ROWS_Y - 1
        d = FakeDash(cursor=avail - 1)
        d.rows = make_rows(10)
        n = len(d._cursor_name_lines(W))
        self.assertGreaterEqual(n, 2)
        d._clamp_scroll()
        self.assertLessEqual(d.cursor - d.scroll + n, avail)

    def test_toggle_flashes(self):
        d = FakeDash(show=False)
        d._action_toggle_full_name()
        self.assertTrue(d.show_full_name)
        self.assertEqual(d.flash_msg, "Full names: on")
        d._action_toggle_full_name()
        self.assertEqual(d.flash_msg, "Full names: off")

    def short_row_dash(self, name):
        d = FakeDash(show=False, w=WIDE)
        d.rows[0]["name"] = d.rows[0]["full_name"] = name
        return d

    def test_toggle_hint_when_name_fits(self):
        d = self.short_row_dash("short")
        d._action_toggle_full_name()
        self.assertEqual(
            d.flash_msg,
            "Full names: on — this name already fits; move to a [+] row to expand one",
        )

    def test_toggle_hint_when_cut_at_creation(self):
        d = self.short_row_dash("cut at creation…")
        d._action_toggle_full_name()
        self.assertTrue(
            d.flash_msg.endswith("the full text wasn't recorded")
        )

    def test_toggle_hint_on_header_row(self):
        d = FakeDash(show=False)
        d.rows = [{"kind": dash.ROW_GROUP_HEADER, "id": "g1", "name": "x"}]
        d._action_toggle_full_name()
        self.assertTrue(
            d.flash_msg.endswith("move to a job row to see its full name")
        )

    def test_toggle_hint_empty_rows(self):
        d = FakeDash(show=False)
        d.rows = []
        d._action_toggle_full_name()
        self.assertTrue(
            d.flash_msg.endswith("move to a job row to see its full name")
        )
        d._action_toggle_full_name()
        self.assertEqual(d.flash_msg, "Full names: off")


class MouseTests(unittest.TestCase):
    def click(self, my):
        d = FakeDash(cursor=2)
        d._enter_job = mock.Mock()
        d._on_mouse(1, my, dash.curses.BUTTON1_CLICKED)
        return d

    def test_continuation_line_selects_cursor_row(self):
        d = FakeDash(cursor=2)
        self.assertGreaterEqual(len(d._cursor_name_lines(W)), 3)
        self.assertEqual(self.click(dash.ROWS_Y + 3).cursor, 2)

    def test_row_below_shifts_by_extra_lines(self):
        n = len(FakeDash(cursor=2)._cursor_name_lines(W))
        self.assertEqual(self.click(dash.ROWS_Y + 2 + n).cursor, 3)
        self.assertEqual(self.click(dash.ROWS_Y + 1).cursor, 1)


def addstr_calls(d):
    return [
        (c.args[0], c.args[1], c.args[2]) for c in d.scr.addnstr.call_args_list
    ]


def draw(d):
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_system_ram", return_value=""), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return addstr_calls(d)


class ButtonDrawTests(unittest.TestCase):
    def buttons(self, calls):
        return [(y, t) for y, x, t in calls
                if x == WIDE - 3 and t in ("[+]", "[-]")]

    def test_collapsed_overflowing_row_has_plus_and_ellipsis(self):
        d = FakeDash(show=False, w=WIDE)
        calls = draw(d)
        self.assertEqual(
            self.buttons(calls)[:2], [(dash.ROWS_Y, "[+]"), (dash.ROWS_Y + 1, "[+]")]
        )
        self.assertTrue(any(t.endswith("…") for _, _, t in calls))

    def test_expanded_row_has_minus_and_continuation(self):
        d = FakeDash(show=False, w=WIDE)
        d.expanded_names.add(d.rows[1]["id"])
        n = len(d._name_lines(d.rows[1], WIDE)[1])
        self.assertGreaterEqual(n, 2)
        calls = draw(d)
        self.assertIn((dash.ROWS_Y + 1, "[-]"), self.buttons(calls))
        name_x = d._name_lines(d.rows[1], WIDE)[0]
        self.assertIn(dash.ROWS_Y + 2, {y for y, x, _ in calls if x == name_x})
        self.assertIn(
            d.rows[2]["id"], "".join(t for y, _, t in calls if y == dash.ROWS_Y + 1 + n)
        )

    def test_short_name_has_no_button(self):
        d = FakeDash(show=False, w=WIDE)
        for r in d.rows:
            r["name"] = r["full_name"] = "short"
        self.assertEqual(self.buttons(draw(d)), [])


class ButtonClickTests(unittest.TestCase):
    def setUp(self):
        self.d = FakeDash(show=False, w=WIDE)
        self.d._enter_job = mock.Mock()

    def click(self, mx, my):
        self.d._on_mouse(mx, my, dash.curses.BUTTON1_CLICKED)

    def test_plus_expands_selects_and_toggles_back(self):
        d = self.d
        rid = d.rows[1]["id"]
        self.click(WIDE - 2, dash.ROWS_Y + 1)
        self.assertEqual(d.cursor, 1)
        self.assertIn(rid, d.expanded_names)
        d._enter_job.assert_not_called()
        self.click(WIDE - 2, dash.ROWS_Y + 1)
        self.assertNotIn(rid, d.expanded_names)
        d._enter_job.assert_not_called()

    def test_continuation_click_of_sticky_row_opens_it(self):
        d = self.d
        d.expanded_names.add(d.rows[1]["id"])
        self.click(10, dash.ROWS_Y + 2)
        self.assertEqual(d.cursor, 1)
        d._enter_job.assert_called_once()

    def test_minus_collapses_mode_expansion(self):
        d = self.d
        d.show_full_name = True
        d.cursor = 1
        self.click(WIDE - 2, dash.ROWS_Y + 1)
        self.assertFalse(d.show_full_name)
        self.assertEqual(d.cursor, 1)
        d._enter_job.assert_not_called()

    def test_button_column_on_fitting_name_opens_row(self):
        d = self.d
        d.rows[1]["name"] = d.rows[1]["full_name"] = "short"
        self.click(WIDE - 2, dash.ROWS_Y + 1)
        d._enter_job.assert_called_once()
        self.assertEqual(d.expanded_names, set())


class StickyScrollTests(unittest.TestCase):
    def test_clamp_accounts_for_expanded_rows_above_cursor(self):
        d = FakeDash(show=False, cursor=3, w=WIDE)
        d._clamp_scroll()
        self.assertEqual(d.scroll, 0)
        for r in d.rows[:2]:
            d.expanded_names.add(r["id"])
        heights = [d._row_height(i, WIDE) for i in range(4)]
        self.assertGreater(sum(heights), H - dash.ROWS_Y - 1)
        d._clamp_scroll()
        self.assertGreater(d.scroll, 0)
        self.assertLessEqual(sum(heights[d.scroll:]), H - dash.ROWS_Y - 1)


class DrawTests(unittest.TestCase):
    def test_footer_untouched_and_next_row_shifted(self):
        d = FakeDash(cursor=1)
        n = len(d._cursor_name_lines(W))
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]), \
                mock.patch.object(dash, "_devin_off", True):
            # Devin off: on this 60-column screen it would take a row of
            # its own (test_dash_devin_row.py covers that).
            d.draw()
        calls = [(c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list]
        footer = [t for y, t in calls if y == H - 1]
        self.assertEqual(len(footer), 1)
        self.assertTrue(footer[0].startswith(" 1/2=tabs"))
        ys = {y for y, _ in calls}
        self.assertIn(dash.ROWS_Y + 1 + n, ys)
        below = [t for y, t in calls if y == dash.ROWS_Y + 1 + n]
        self.assertTrue(any(d.rows[2]["id"] in t for t in below))


class FullJobNameTests(unittest.TestCase):
    def test_category_prefix_kept(self):
        self.assertEqual(
            dash.full_job_name(
                {"intent": "create a `./sb chain` to perform the refactoring outlined here: https://x"},
                "[API] Create a `./sb chain` to perform the refactoring…",
            ),
            "[API] Create a `./sb chain` to perform the refactoring outlined here: https://x",
        )

    def test_no_category(self):
        self.assertEqual(
            dash.full_job_name(
                {"intent": "Fix all issues with this PR (Unblocked, Devin, etc) and push"},
                "Fix all issues with this PR (Unblocked, Devin…",
            ),
            "Fix all issues with this PR (Unblocked, Devin, etc) and push",
        )

    def test_rstripped_punctuation(self):
        self.assertEqual(
            dash.full_job_name({"intent": "foo bar, then baz."}, "Foo bar…"),
            "Foo bar, then baz",
        )

    def test_intent_carrying_category(self):
        self.assertEqual(
            dash.full_job_name(
                {"intent": "[AIW] Do the thing properly"}, "[AIW] Do the thing…"
            ),
            "[AIW] Do the thing properly",
        )

    def test_not_truncated_unchanged(self):
        self.assertEqual(
            dash.full_job_name({"intent": "Do the thing now"}, "Do the thing"),
            "Do the thing",
        )

    def test_no_intent_unchanged(self):
        self.assertEqual(dash.full_job_name({}, "Do the…"), "Do the…")

    def test_renamed_unchanged(self):
        self.assertEqual(
            dash.full_job_name({"intent": "Do the thing"}, "Something else…"),
            "Something else…",
        )

    def test_blank_intent_unchanged(self):
        self.assertEqual(
            dash.full_job_name({"intent": "  \n "}, "Do the…"), "Do the…"
        )

    def test_name_from_prompt_uncapped(self):
        self.assertEqual(
            dash.name_from_prompt(LONG, max_len=None), "W" + LONG[1:]
        )


def make_truncated_rows():
    jobs = [
        {
            "_id": "t1", "name": "[API] Short name that was cut…",
            "intent": "Short name that was cut at creation " + LONG,
            "state": "done",
            "createdAt": "2026-01-01T01:00:00Z",
            "updatedAt": "2026-01-01T01:00:00Z",
        }
    ]
    return dash.prepare_rows(
        jobs, {}, set(), groups=[], expanded_groups=set(),
        sort_key="date", group_mode="none",
    )


class TruncatedNameRowTests(unittest.TestCase):
    FULL = "[API] Short name that was cut at creation " + LONG

    def make(self, show):
        d = FakeDash(show=show, cursor=0, w=WIDE)
        d.rows = make_truncated_rows()
        d.total_jobs = len(d.rows)
        return d

    def test_row_carries_full_name(self):
        row = self.make(False).rows[0]
        self.assertEqual(row["full_name"], self.FULL)
        self.assertEqual(row["name"], "[API] Short name that was cut…")

    def test_overflows_despite_fitting(self):
        d = self.make(False)
        row = d.rows[0]
        name_x, _ = d._name_geometry(row, WIDE)
        self.assertLess(dash.display_width(row["name"]), WIDE - name_x)
        self.assertTrue(d._name_overflows(row, WIDE))

    def test_name_lines_wrap_full_name(self):
        d = self.make(True)
        lines = d._name_lines(d.rows[0], WIDE, True)[1]
        self.assertGreaterEqual(len(lines), 2)
        self.assertEqual(
            "".join(lines).replace(" ", ""), self.FULL.replace(" ", "")
        )

    def test_collapsed_draws_plus_and_stored_name(self):
        d = self.make(False)
        calls = draw(d)
        self.assertIn((dash.ROWS_Y, WIDE - 3, "[+]"), calls)
        self.assertIn(
            (dash.ROWS_Y, "[API] Short name that was cut…"),
            [(y, t) for y, _, t in calls],
        )
        self.assertFalse(any(t.endswith("……") for _, _, t in calls))

    def test_expanded_draws_minus_and_continuation(self):
        d = self.make(True)
        calls = draw(d)
        self.assertIn((dash.ROWS_Y, WIDE - 3, "[-]"), calls)
        self.assertTrue(any(y == dash.ROWS_Y + 1 and t.strip() for y, _, t in calls))


if __name__ == "__main__":
    unittest.main()
