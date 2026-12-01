#!/usr/bin/env python3
"""Key handling for the Jobs-tab sort / group boxes (view block) focus.

Run directly:  python3 tests/sb-agents/test_dash_view_focus.py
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

ESC = 27


def _make_dash(tab=dash.TAB_JOBS, view=True):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d.tab = tab
    d.zombie_mode = False
    d.rows = [{"id": "a", "kind": dash.ROW_JOB}, {"id": "b", "kind": dash.ROW_JOB}]
    d.cursor = 0
    d.selected = set()
    d.flash_msg = ""
    d._read_escape_seq = lambda: ""
    d._rebuild_rows = mock.Mock()
    d._move_cursor = mock.Mock()
    d._switch_tab = mock.Mock()
    d.sort_picker = mock.Mock()
    d.group_picker = mock.Mock()
    d._action_pick_sort_mode = d.sort_picker
    d._action_pick_group_mode = d.group_picker
    d._view_items = (
        ((2, 14, "_action_pick_sort_mode"), (16, 30, "_action_pick_group_mode"))
        if view else ()
    )
    d._topbar_items = ((1, 8, "_action_pick_claude_model"),)
    d._topbar_focus = None
    d._view_focus = None
    return d


class ViewFocusTests(unittest.TestCase):
    def test_up_at_top_row_focuses_sort_box(self):
        d = _make_dash()
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._view_focus, 0)
        self.assertIsNone(d._topbar_focus)

    def test_right_left_wrap(self):
        d = _make_dash()
        d._view_focus = 0
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._view_focus, 1)
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._view_focus, 0)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._view_focus, 1)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._view_focus, 0)

    def test_enter_opens_sort_picker_and_keeps_focus(self):
        d = _make_dash()
        d._view_focus = 0
        d._handle_key(10)
        d.sort_picker.assert_called_once()
        d.group_picker.assert_not_called()
        self.assertEqual(d._view_focus, 0)

    def test_enter_on_second_box_opens_group_picker_and_keeps_focus(self):
        d = _make_dash()
        d._view_focus = 1
        d._handle_key(10)
        d.group_picker.assert_called_once()
        d.sort_picker.assert_not_called()
        self.assertEqual(d._view_focus, 1)

    def test_up_from_view_block_reaches_topbar(self):
        d = _make_dash()
        d._view_focus = 1
        d._handle_key(curses.KEY_UP)
        self.assertIsNone(d._view_focus)
        self.assertEqual(d._topbar_focus, 0)

    def test_down_from_topbar_lands_on_view_block(self):
        d = _make_dash()
        d._topbar_focus = 0
        d._handle_key(curses.KEY_DOWN)
        self.assertIsNone(d._topbar_focus)
        self.assertEqual(d._view_focus, 0)

    def test_down_escape_q_clear_focus(self):
        for key in (curses.KEY_DOWN, ESC, ord("q")):
            d = _make_dash()
            d._view_focus = 0
            self.assertTrue(d._handle_key(key))
            self.assertIsNone(d._view_focus, key)

    def test_shift_left_right_jump_to_ends_in_view_block(self):
        d = _make_dash()
        d._view_focus = 0
        d._handle_key(curses.KEY_SRIGHT)
        self.assertEqual(d._view_focus, 1)
        d._handle_key(curses.KEY_SLEFT)
        self.assertEqual(d._view_focus, 0)

    def test_shift_left_right_jump_to_ends_in_tab_strip_and_topbar(self):
        d = _make_dash()
        d._tab_focus = 1
        d._handle_key(curses.KEY_SRIGHT)
        self.assertEqual(d._tab_focus, len(dash.TABS) - 1)
        d._handle_key(curses.KEY_SLEFT)
        self.assertEqual(d._tab_focus, 0)
        d._tab_focus = None
        d._topbar_items = ((1, 8, "a"), (9, 16, "b"), (17, 24, "c"))
        d._topbar_focus = 1
        d._handle_key(curses.KEY_SRIGHT)
        self.assertEqual(d._topbar_focus, 2)
        d._handle_key(curses.KEY_SLEFT)
        self.assertEqual(d._topbar_focus, 0)

    def test_shift_left_right_move_five_buttons_without_wrapping(self):
        d = _make_dash()
        n = 14
        d._topbar_items = tuple((i * 8, i * 8 + 7, "a") for i in range(n))
        d._view_items = d._topbar_items
        for attr in ("_topbar_focus", "_view_focus"):
            setattr(d, attr, 1)
            d._handle_key(curses.KEY_SRIGHT)
            self.assertEqual(getattr(d, attr), 6)
            d._handle_key(curses.KEY_SRIGHT)
            self.assertEqual(getattr(d, attr), 11)
            d._handle_key(curses.KEY_SRIGHT)
            self.assertEqual(getattr(d, attr), n - 1)
            d._handle_key(curses.KEY_SLEFT)
            self.assertEqual(getattr(d, attr), n - 6)
            setattr(d, attr, 3)
            d._handle_key(curses.KEY_SLEFT)
            self.assertEqual(getattr(d, attr), 0)
            setattr(d, attr, None)

    def test_shift_arrows_on_tabs_row_include_stay_awake_and_clamp(self):
        d = _make_dash()
        d._awake_span = (150, 160)
        d._awake_focus = True
        d._tab_focus = None
        cursor = d.cursor
        self.assertTrue(d._handle_key(curses.KEY_SLEFT))
        self.assertFalse(d._awake_focus)
        self.assertEqual(d._tab_focus, 0)  # 4 tabs + awake: 4 - 5 clamps to 0
        self.assertTrue(d._handle_key(curses.KEY_SRIGHT))
        self.assertTrue(d._awake_focus)  # 0 + 5 clamps to the Stay Awake stop
        self.assertTrue(d._handle_key(curses.KEY_SRIGHT))
        self.assertTrue(d._awake_focus)
        self.assertEqual(d.cursor, cursor)

    def test_raw_shift_arrow_escape_decodes(self):
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;2D"), curses.KEY_SLEFT)
        self.assertEqual(dash.Dashboard.decode_csi_arrow("[1;2C"), curses.KEY_SRIGHT)

    def test_tab_key_clears_focus_and_switches(self):
        d = _make_dash()
        d._view_focus = 1
        d._handle_key(ord("2"))
        self.assertIsNone(d._view_focus)
        d._switch_tab.assert_called_once_with(dash.TAB_PRS)

    def test_no_view_block_goes_to_topbar(self):
        d = _make_dash(view=False)
        d._handle_key(curses.KEY_UP)
        self.assertIsNone(d._view_focus)
        self.assertEqual(d._topbar_focus, 0)


class ColumnFocusTests(unittest.TestCase):
    """Up / Down move to the button directly above / below, by column."""

    def _right_aligned(self):
        # Models row: model pickers on the left, ⛓ Chains and ≡ at the right.
        # View row: sort / group on the left, save and load against the right
        # edge. These are the spans a 170-column terminal draws: load is
        # mostly under ⛓ Chains, yet it pairs with ≡ (both end the row).
        d = _make_dash()
        d._topbar_items = (
            (1, 8, "_action_pick_claude_model"),
            (155, 165, "_action_chain_launcher"),
            (166, 169, "_global_menu"),
        )
        d._view_items = (
            (1, 13, "_action_pick_sort_mode"),
            (15, 28, "_action_pick_group_mode"),
            (146, 157, "_action_save_view"),
            (158, 169, "_action_load_view"),
        )
        return d

    def test_up_from_load_reaches_menu_and_save_reaches_chains(self):
        d = self._right_aligned()
        d._view_focus = 3
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._topbar_items[d._topbar_focus][2], "_global_menu")
        d = self._right_aligned()
        d._view_focus = 2
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._topbar_items[d._topbar_focus][2], "_action_chain_launcher")

    def test_down_from_topbar_reaches_box_below(self):
        d = self._right_aligned()
        d._topbar_focus = 2
        d._handle_key(curses.KEY_DOWN)
        self.assertEqual(d._view_items[d._view_focus][2], "_action_load_view")
        d = self._right_aligned()
        d._topbar_focus = 1
        d._handle_key(curses.KEY_DOWN)
        self.assertEqual(d._view_items[d._view_focus][2], "_action_save_view")
        d = self._right_aligned()
        d._topbar_focus = 0
        d._handle_key(curses.KEY_DOWN)
        self.assertEqual(d._view_focus, 0)

    def test_up_down_between_tabs_row_and_topbar(self):
        d = self._right_aligned()
        d._tab_spans = [(i * 10, i * 10 + 8, t) for i, t in enumerate(dash.TABS)]
        d._awake_span = (150, 160)
        d._tab_focus = None
        d._awake_focus = False
        d._topbar_focus = 2
        d._handle_key(curses.KEY_UP)
        self.assertTrue(d._awake_focus)
        self.assertIsNone(d._tab_focus)
        d._handle_key(curses.KEY_DOWN)
        self.assertFalse(d._awake_focus)
        self.assertEqual(d._topbar_focus, 2)
        d._topbar_focus = 0
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, 0)
        d._handle_key(curses.KEY_DOWN)
        self.assertEqual(d._topbar_focus, 0)

    def test_match_stop_clamps_and_falls_back(self):
        m = dash.Dashboard._match_stop
        self.assertIsNone(m([(0, 5, False)], 0, []))
        self.assertEqual(m(None, None, [(0, 5, False), (6, 9, False)]), 0)
        # Three right-edge buttons above one: all of them land on it.
        src = [(0, 5, False), (10, 14, True), (15, 19, True), (20, 24, True)]
        dst = [(0, 5, False), (18, 24, True)]
        self.assertEqual([m(src, i, dst) for i in (1, 2, 3)], [1, 1, 1])
        # A right-edge button over a row with none picks by column.
        self.assertEqual(m(src, 3, [(0, 9, False), (18, 22, False)]), 1)

    def test_up_from_view_without_topbar_reaches_tab_above(self):
        d = self._right_aligned()
        d._topbar_items = ()
        d._tab_spans = [(i * 10, i * 10 + 8, t) for i, t in enumerate(dash.TABS)]
        d._tab_focus = None
        d._awake_focus = False
        d._view_focus = 1  # spans 15..28: mostly under the tab at 20..28
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, 2)


if __name__ == "__main__":
    unittest.main()
