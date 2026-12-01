#!/usr/bin/env python3
"""Key handling and drawing for the tab strip focus (arrow keys + Space / Enter).

Run directly:  python3 tests/sb-agents/test_dash_tab_focus.py
"""

import curses
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

ESC = 27
ENTER = 10
SPACE = ord(" ")
JOBS, PRS, JIRA = (dash.TABS.index(t) for t in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA))


def _make_dash(tab=dash.TAB_JOBS, view=False, topbar=False, cursor=0):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d.tab = tab
    d.zombie_mode = False
    d.rows = [{"id": "a", "kind": dash.ROW_JOB}, {"id": "b", "kind": dash.ROW_JOB}]
    d.cursor = cursor
    d.selected = set()
    d.flash_msg = ""
    d._read_escape_seq = lambda: ""
    d._rebuild_rows = mock.Mock()
    d._move_cursor = mock.Mock()
    d._switch_tab = mock.Mock()
    d._view_items = ((2, 14, "_action_pick_sort_mode"),) if view else ()
    d._topbar_items = ((1, 8, "_action_pick_claude_model"),) if topbar else ()
    d._topbar_focus = None
    d._view_focus = None
    d._tab_focus = None
    d.jira_cursor = 0
    d.jira_card_lines = 1
    d._jira_move = mock.Mock()
    return d


class EntryTests(unittest.TestCase):
    def test_jobs_up_at_top_without_other_blocks(self):
        d = _make_dash()
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, JOBS)
        d._move_cursor.assert_not_called()

    def test_topbar_up_reaches_tabs(self):
        d = _make_dash(topbar=True)
        d._topbar_focus = 0
        d._handle_key(curses.KEY_UP)
        self.assertIsNone(d._topbar_focus)
        self.assertEqual(d._tab_focus, JOBS)

    def test_view_up_reaches_tabs_without_topbar(self):
        d = _make_dash(view=True)
        d._view_focus = 0
        d._handle_key(curses.KEY_UP)
        self.assertIsNone(d._view_focus)
        self.assertEqual(d._tab_focus, JOBS)

    def test_prs_up(self):
        d = _make_dash(tab=dash.TAB_PRS)
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, PRS)
        d = _make_dash(tab=dash.TAB_PRS, cursor=1)
        d._handle_key(curses.KEY_UP)
        d._move_cursor.assert_called_once_with(-1)
        self.assertIsNone(d._tab_focus)

    def test_jira_up(self):
        d = _make_dash(tab=dash.TAB_JIRA)
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, JIRA)
        d._jira_move.assert_not_called()
        d = _make_dash(tab=dash.TAB_JIRA)
        d.jira_cursor = 1
        d._handle_key(curses.KEY_UP)
        d._jira_move.assert_called_once_with(-1)
        self.assertIsNone(d._tab_focus)


class StripKeyTests(unittest.TestCase):
    def test_left_right_wrap(self):
        last = len(dash.TABS) - 1
        d = _make_dash()
        d._tab_focus = 0
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._tab_focus, 1)
        d._tab_focus = last
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._tab_focus, 0)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._tab_focus, last)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._tab_focus, last - 1)

    def test_topbar_left_right_wrap(self):
        d = _make_dash()
        d._topbar_items = ((1, 8, "a"), (9, 16, "b"), (17, 24, "c"))
        d._topbar_focus = 1
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._topbar_focus, 2)
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._topbar_focus, 0)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._topbar_focus, 2)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._topbar_focus, 1)

    def test_enter_and_space_switch_and_keep_focus(self):
        for key in (ENTER, SPACE):
            with self.subTest(key=key):
                d = _make_dash()
                d._tab_focus = PRS
                self.assertTrue(d._handle_key(key))
                d._switch_tab.assert_called_once_with(dash.TAB_PRS)
                self.assertEqual(d._tab_focus, PRS)

    def test_enter_on_current_tab_does_nothing(self):
        d = _make_dash()
        d._tab_focus = JOBS
        d._handle_key(ENTER)
        d._switch_tab.assert_not_called()
        self.assertEqual(d._tab_focus, JOBS)

    def test_up_swallowed(self):
        d = _make_dash()
        d._tab_focus = 0
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, 0)

    def test_down_moves_to_next_block(self):
        d = _make_dash(topbar=True, view=True)
        d._tab_focus = 0
        d._handle_key(curses.KEY_DOWN)
        self.assertIsNone(d._tab_focus)
        self.assertEqual(d._topbar_focus, 0)
        d = _make_dash(view=True)
        d._tab_focus = 0
        d._handle_key(curses.KEY_DOWN)
        self.assertEqual(d._view_focus, 0)
        d = _make_dash(tab=dash.TAB_PRS, topbar=True, view=True)
        d._tab_focus = 1
        d._handle_key(curses.KEY_DOWN)
        self.assertIsNone(d._tab_focus)
        self.assertIsNone(d._topbar_focus)
        self.assertIsNone(d._view_focus)

    def test_esc_and_q_clear(self):
        for key in (ESC, ord("q")):
            with self.subTest(key=key):
                d = _make_dash()
                d._tab_focus = 1
                self.assertTrue(d._handle_key(key))
                self.assertIsNone(d._tab_focus)

    def test_number_key_clears_and_switches(self):
        d = _make_dash()
        d._tab_focus = 0
        d._handle_key(ord("2"))
        self.assertIsNone(d._tab_focus)
        d._switch_tab.assert_called_once_with(dash.TAB_PRS)


class DrawTests(unittest.TestCase):
    def test_focused_tab_label_uses_focus_color(self):
        import test_dash_jira as tj

        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._tab_focus = PRS
        tj.draw_texts(d)
        calls = [(c.args[0], c.args[2], c.args[-1]) for c in d.scr.addnstr.call_args_list]
        focused = [a for y, t, a in calls if y == tj.dash.TABS_Y and t == " 2:PRs "]
        self.assertEqual(len(focused), 1)
        # color_pair is mocked to 0 in draw_texts, so we see A_BOLD;
        # the real terminal adds C_CYAN.
        self.assertTrue(focused[0] & curses.A_BOLD)
        texts = [t for y, t, _ in calls if y == tj.dash.TABS_Y]
        self.assertNotIn("│ 2:PRs │", texts)
        self.assertIn("│ 1:Jobs │", texts)


class RamOnTabsRowTests(unittest.TestCase):
    RAM = "RAM: 22.8GB / 36GB used"

    def _calls(self, tab):
        import test_dash_jira as tj

        d = tj.make_dash(tab=tab)
        with mock.patch.object(tj.dash.curses, "color_pair", return_value=0), \
                mock.patch.object(tj.dash, "_get_system_ram", return_value=self.RAM), \
                mock.patch.object(tj.dash, "_get_effort", return_value=[]), \
                mock.patch.object(tj.dash, "_get_rate_limits", return_value=[]), \
                mock.patch.dict(os.environ, {"SB_AGENTS_REFRESH_SECS": "30"}):
            d.draw()
        return [(c.args[0], c.args[1], c.args[2], c.args[-1])
                for c in d.scr.addnstr.call_args_list]

    def test_jobs_tab_puts_ram_left_of_auto_on_tabs_row(self):
        calls = self._calls(dash.TAB_JOBS)
        ram = [(x, t) for y, x, t, _ in calls if y == dash.TABS_Y and self.RAM in t]
        self.assertEqual([t for _, t in ram], [f"  {self.RAM}"])
        auto = [(x, t) for y, x, t, _ in calls if y == dash.TABS_Y and t == "  auto:30s"]
        self.assertEqual(len(auto), 1)
        self.assertEqual(auto[0][0], ram[0][0] + len(ram[0][1]))
        self.assertFalse(any(y == dash.TABS_BASE_Y and self.RAM in t for y, _, t, _ in calls))

    def test_ram_drawn_with_dark_attr(self):
        # color_pair is patched to 0 in _calls, so only the fallback's A_DIM survives.
        for tab, row in ((dash.TAB_JOBS, dash.TABS_Y), (dash.TAB_PRS, dash.TABS_BASE_Y)):
            calls = self._calls(tab)
            ram_attr = [a for y, _, t, a in calls if y == row and self.RAM in t]
            self.assertEqual(ram_attr, [curses.A_DIM], tab)

    def test_other_tabs_keep_ram_on_base_row(self):
        calls = self._calls(dash.TAB_PRS)
        self.assertTrue(any(y == dash.TABS_BASE_Y and self.RAM in t for y, _, t, _ in calls))
        self.assertFalse(any(y == dash.TABS_Y and self.RAM in t for y, _, t, _ in calls))


class DarkAttrTests(unittest.TestCase):
    def test_uses_dark_pair_when_initialised(self):
        with mock.patch.object(dash, "_dark_pair_ok", True), \
                mock.patch.object(dash.curses, "color_pair", side_effect=lambda p: p << 8):
            self.assertEqual(dash.dark_attr(), dash.C_DARK << 8)

    def test_falls_back_to_dim_white(self):
        with mock.patch.object(dash, "_dark_pair_ok", False), \
                mock.patch.object(dash.curses, "color_pair", side_effect=lambda p: p << 8):
            self.assertEqual(dash.dark_attr(), (dash.C_DIM << 8) | curses.A_DIM)

    def test_init_picks_grey_by_colour_depth(self):
        for colors, expected in ((256, 240), (16, 8)):
            with mock.patch.object(dash.curses, "start_color"), \
                    mock.patch.object(dash.curses, "use_default_colors"), \
                    mock.patch.object(dash.curses, "init_pair") as ip, \
                    mock.patch.object(dash.curses, "COLORS", colors, create=True), \
                    mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("NO_COLOR", None)
                dash._init_colors()
                self.assertTrue(dash._dark_pair_ok)
                self.assertIn(mock.call(dash.C_DARK, expected, -1), ip.call_args_list)
        with mock.patch.object(dash.curses, "start_color"), \
                mock.patch.object(dash.curses, "use_default_colors"), \
                mock.patch.object(dash.curses, "init_pair") as ip, \
                mock.patch.object(dash.curses, "COLORS", 8, create=True):
            dash._init_colors()
            self.assertFalse(dash._dark_pair_ok)
            self.assertNotIn(dash.C_DARK, [c.args[0] for c in ip.call_args_list])
        dash._dark_pair_ok = False


if __name__ == "__main__":
    unittest.main()
