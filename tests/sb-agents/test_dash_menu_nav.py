#!/usr/bin/env python3
"""Unit tests for the shared menu navigation keys in sb-agents-dash
(menu_nav, Dashboard.decode_escape_key / _escape_key and the modal menus that
use them).

Run directly:  python3 tests/sb-agents/test_dash_menu_nav.py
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


class MenuNavTests(unittest.TestCase):
    def test_down_clamps_at_last(self):
        self.assertEqual(dash.menu_nav(curses.KEY_DOWN, 9, 10, 4), 9)

    def test_up_clamps_at_zero(self):
        self.assertEqual(dash.menu_nav(curses.KEY_UP, 0, 10, 4), 0)

    def test_shift_down(self):
        self.assertEqual(dash.menu_nav(curses.KEY_SF, 0, 10, 4), 5)
        self.assertEqual(dash.menu_nav(curses.KEY_SF, 7, 10, 4), 9)

    def test_shift_up(self):
        self.assertEqual(dash.menu_nav(curses.KEY_SR, 7, 10, 4), 2)
        self.assertEqual(dash.menu_nav(curses.KEY_SR, 3, 10, 4), 0)

    def test_page_down_up(self):
        self.assertEqual(dash.menu_nav(curses.KEY_NPAGE, 0, 10, 4), 4)
        self.assertEqual(dash.menu_nav(curses.KEY_NPAGE, 0, 10, 0), 1)
        self.assertEqual(dash.menu_nav(curses.KEY_PPAGE, 9, 10, 4), 5)

    def test_home_end(self):
        self.assertEqual(dash.menu_nav(curses.KEY_HOME, 6, 10, 4), 0)
        self.assertEqual(dash.menu_nav(curses.KEY_END, 2, 10, 4), 9)

    def test_vi_keys_only_when_enabled(self):
        self.assertIsNone(dash.menu_nav(ord("j"), 3, 10, 4))
        self.assertIsNone(dash.menu_nav(ord("k"), 3, 10, 4))
        self.assertEqual(dash.menu_nav(ord("j"), 3, 10, 4, vi=True), 4)
        self.assertEqual(dash.menu_nav(ord("k"), 3, 10, 4, vi=True), 2)

    def test_other_key_is_none(self):
        self.assertIsNone(dash.menu_nav(ord("x"), 3, 10, 4))

    def test_empty_menu(self):
        self.assertEqual(dash.menu_nav(curses.KEY_DOWN, 0, 0, 4), 0)


class DecodeEscapeKeyTests(unittest.TestCase):
    def decode(self, seq):
        return dash.Dashboard.decode_escape_key(seq)

    def test_shift_arrows(self):
        self.assertEqual(self.decode("[1;2B"), curses.KEY_SF)
        self.assertEqual(self.decode("[1;2A"), curses.KEY_SR)

    def test_ctrl_arrow(self):
        self.assertEqual(self.decode("[1;5A"), dash.KEY_MOVE_UP)

    def test_bare_keys(self):
        self.assertEqual(self.decode("[H"), curses.KEY_HOME)
        self.assertEqual(self.decode("OF"), curses.KEY_END)
        self.assertEqual(self.decode("[5~"), curses.KEY_PPAGE)
        self.assertEqual(self.decode("[6~"), curses.KEY_NPAGE)

    def test_ctrl_letter(self):
        self.assertEqual(self.decode("[114;5u"), 18)

    def test_unknown(self):
        self.assertIsNone(self.decode("zzz"))


class EscapeKeyTests(unittest.TestCase):
    def make(self, seq):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d._read_escape_seq = lambda: seq
        return d

    def test_lone_escape(self):
        self.assertEqual(self.make("")._escape_key(), 27)

    def test_shift_down(self):
        self.assertEqual(self.make("[1;2B")._escape_key(), curses.KEY_SF)

    def test_undecodable_is_ignored(self):
        self.assertEqual(self.make("[1;3D")._escape_key(), -1)

    def test_paste_is_ignored_and_dropped(self):
        d = self.make(dash._PASTE_SEQ)
        d._paste_buf = "abc"
        self.assertEqual(d._escape_key(), -1)
        self.assertIsNone(d._paste_buf)


def _modal_dash(keys, esc=""):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d._read_escape_seq = lambda: esc
    it = iter(keys)
    d._getch = lambda: next(it)
    d.flash_msg = ""
    return d


class ColorPairPatched(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)


class GroupModePickerNavTests(ColorPairPatched):
    def pick(self, keys, esc="", group_idx=0):
        d = _modal_dash(keys, esc)
        d.pinned_group_modes = []
        d.pinned_sort_modes = []
        d.group_idx = group_idx
        chosen = []
        d._set_group_mode = chosen.append
        d._action_pick_group_mode()
        return chosen[-1]

    def test_end_enter(self):
        self.assertEqual(self.pick([curses.KEY_END, 10]), "state")

    def test_home_enter(self):
        self.assertEqual(self.pick([curses.KEY_HOME, 10], group_idx=5), "none")

    def test_shift_down(self):
        self.assertEqual(self.pick([curses.KEY_SF, 10]), "state")

    def test_shift_down_then_up(self):
        self.assertEqual(self.pick([curses.KEY_SF, curses.KEY_SR, 10]), "none")

    def test_page_down(self):
        self.assertEqual(self.pick([curses.KEY_NPAGE, 10]), "state")

    def test_escape_prefixed_shift_down(self):
        self.assertEqual(self.pick([27, 10], esc="[1;2B"), "state")

    def test_escape_prefixed_end(self):
        self.assertEqual(self.pick([27, 10], esc="[F"), "state")


class StatusMenuNavTests(ColorPairPatched):
    DESTS = list("ABCDEFG")

    def pick(self, keys, esc=""):
        d = _modal_dash(keys, esc)
        d.jira = mock.Mock()
        d.jira.cache = {"issues": {"K-1": {"status": "elsewhere"}}}
        per_key = {"K-1": [{"to": t, "via": ""} for t in self.DESTS]}
        return d._jira_status_menu(["K-1"], per_key, self.DESTS)

    def test_shift_down(self):
        self.assertEqual(self.pick([curses.KEY_SF, 10]), "F")

    def test_end(self):
        self.assertEqual(self.pick([curses.KEY_END, 10]), "G")

    def test_page_down(self):
        self.assertEqual(self.pick([curses.KEY_NPAGE, 10]), "G")

    def test_end_then_page_up(self):
        self.assertEqual(self.pick([curses.KEY_END, curses.KEY_PPAGE, 10]), "A")

    def test_escape_prefixed_shift_down(self):
        self.assertEqual(self.pick([27, 10], esc="[1;2B"), "F")

    def test_lone_escape_cancels(self):
        self.assertIsNone(self.pick([27]))


class SettingsColumnsNavTests(ColorPairPatched):
    def run_columns(self, keys):
        d = _modal_dash(keys)
        d.hidden_columns = set()
        d.sort_idx = 0
        d._rebuild_rows = lambda: None
        d._show_group_column = lambda: True
        with mock.patch.object(dash, "_load_dash_prefs", return_value={}), \
                mock.patch.object(dash, "_save_dash_prefs", mock.Mock()):
            d._settings_columns()
        return d

    def test_end_toggles_last(self):
        d = self.run_columns([curses.KEY_END, ord(" "), 27])
        self.assertIn(dash.HIDEABLE_COLUMNS[-1][0], d.hidden_columns)

    def test_home_toggles_first(self):
        d = self.run_columns([curses.KEY_END, curses.KEY_HOME, ord(" "), 27])
        self.assertIn(dash.HIDEABLE_COLUMNS[0][0], d.hidden_columns)


class ZombieKeyTests(unittest.TestCase):
    def make(self, esc=""):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d.rows = [
            {"id": f"j{i}", "kind": dash.ROW_JOB, "name": f"job {i}"}
            for i in range(12)
        ]
        d.cursor = 0
        d.scroll = 0
        d._read_escape_seq = lambda: esc
        return d

    def test_shift_down(self):
        d = self.make()
        self.assertTrue(d._handle_zombie_key(curses.KEY_SF))
        self.assertEqual(d.cursor, 5)

    def test_end(self):
        d = self.make()
        self.assertTrue(d._handle_zombie_key(curses.KEY_END))
        self.assertEqual(d.cursor, 11)

    def test_escape_prefixed_shift_up(self):
        d = self.make("[1;2A")
        d.cursor = 11
        self.assertTrue(d._handle_zombie_key(27))
        self.assertEqual(d.cursor, 6)

    def test_lone_escape_leaves(self):
        self.assertFalse(self.make("")._handle_zombie_key(27))

    def test_undecodable_sequence_ignored(self):
        d = self.make("[1;3D")
        self.assertTrue(d._handle_zombie_key(27))
        self.assertEqual(d.cursor, 0)


if __name__ == "__main__":
    unittest.main()
