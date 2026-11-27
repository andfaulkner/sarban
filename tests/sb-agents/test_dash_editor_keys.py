#!/usr/bin/env python3
"""Unit tests for key encodings the sb-agents-dash prompt editor accepts
under the kitty keyboard protocol, modifyOtherKeys and legacy mappings.

Run directly:  python3 tests/sb-agents/test_dash_editor_keys.py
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

_flush_patch = mock.patch.object(dash.curses, "flushinp")


def setUpModule():
    _flush_patch.start()


def tearDownModule():
    _flush_patch.stop()


def K(text):
    return [ord(c) for c in text]


def _editor(keys, seqs=()):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d._paste_buf = None
    d._ac_expand = True
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 40
    d._read_escape_seq = lambda it=iter(seqs): next(it)
    d._skills = lambda: ["foo"]
    d._push_kitty_keys = mock.Mock()
    d._pop_kitty_keys = mock.Mock()
    it = iter(keys)
    d._getch = lambda: next(it)
    return d


class TestEditTextKeyEncodings(unittest.TestCase):
    def _run(self, keys, seqs=(), **kw):
        d = _editor(keys, seqs)
        kw.setdefault("editor_mode", "normal")
        kw.setdefault("multiline", True)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            result = d._edit_text("Prompt", **kw)
        return d, result

    def test_shift_enter_kitty(self):
        _, r = self._run(K("ab") + [27] + K("c") + [13], ["[13;2u"])
        self.assertEqual(r, "ab\nc")

    def test_shift_enter_modify_other_keys(self):
        _, r = self._run(K("ab") + [27] + K("c") + [13], ["[27;2;13~"])
        self.assertEqual(r, "ab\nc")

    def test_alt_enter_kitty(self):
        _, r = self._run(K("ab") + [27] + K("c") + [13], ["[13;3u"])
        self.assertEqual(r, "ab\nc")

    def test_legacy_bare_lf_newline(self):
        _, r = self._run(K("ab") + [10] + K("c") + [13])
        self.assertEqual(r, "ab\nc")

    def test_bare_csi_left_moves_cursor(self):
        _, r = self._run(K("abc") + [27] + K("x") + [13], ["[D"])
        self.assertEqual(r, "abxc")

    def test_bare_csi_right_moves_cursor(self):
        _, r = self._run(K("abc") + [27, 27, 27] + K("x") + [13], ["[D", "[D", "[C"])
        self.assertEqual(r, "abxc")

    def test_ss3_left_moves_cursor(self):
        _, r = self._run(K("abc") + [27] + K("x") + [13], ["OD"])
        self.assertEqual(r, "abxc")

    def test_bare_csi_home_and_end(self):
        _, r = self._run(K("abc") + [27] + K("x") + [27] + K("y") + [13], ["[H", "[F"])
        self.assertEqual(r, "xabcy")

    def test_bare_csi_delete(self):
        _, r = self._run(K("abc") + [27, 27] + [13], ["[D", "[3~"])
        self.assertEqual(r, "ab")

    def test_bare_arrow_is_not_flagged_unrecognised(self):
        d, _ = self._run(K("abc") + [27] + [13], ["[C"])
        self.assertEqual(d.flash_msg, "")

    def test_ctrl_w_csi_u(self):
        _, r = self._run(K("foo bar") + [27, 13], ["[119;5u"])
        self.assertEqual(r, "foo")

    def test_ctrl_a_csi_u(self):
        _, r = self._run(K("abc") + [27] + K("x") + [13], ["[97;5u"])
        self.assertEqual(r, "xabc")

    def test_shift_letter_csi_u_inserts_uppercase(self):
        _, r = self._run(K("ab") + [27] + K("c") + [13], ["[110;2u"])
        self.assertEqual(r, "abNc")

    def test_shift_letter_modify_other_keys_inserts_uppercase(self):
        _, r = self._run(K("ab") + [27] + K("c") + [13], ["[27;2;78~"])
        self.assertEqual(r, "abNc")

    def test_shift_letter_kitty_alternate(self):
        _, r = self._run(K("ab") + [27] + K("c") + [13], ["[110:78;2u"])
        self.assertEqual(r, "abNc")

    def test_alt_backspace_kitty(self):
        _, r = self._run(K("foo bar") + [27, 13], ["[127;3u"])
        self.assertEqual(r, "foo")

    def test_alt_b_kitty_moves_word_left(self):
        _, r = self._run(K("foo bar") + [27] + K("x") + [13], ["[98;3u"])
        self.assertEqual(r, "foo xbar")

    def test_ctrl_c_csi_u_raises_keyboard_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            self._run(K("a") + [27], ["[99;5u"])

    def test_multiline_pushes_and_pops_kitty_keys(self):
        d, _ = self._run(K("a") + [13])
        d._push_kitty_keys.assert_called_once()
        d._pop_kitty_keys.assert_called_once()

    def test_single_line_leaves_kitty_keys_alone(self):
        d, _ = self._run(K("a") + [10], multiline=False)
        d._push_kitty_keys.assert_not_called()
        d._pop_kitty_keys.assert_not_called()


class TestDecodeBareKey(unittest.TestCase):
    def test_normal_mode_left(self):
        self.assertEqual(dash.Dashboard.decode_bare_key("[D"), dash.curses.KEY_LEFT)

    def test_ss3_right(self):
        self.assertEqual(dash.Dashboard.decode_bare_key("OC"), dash.curses.KEY_RIGHT)

    def test_modified_arrow_is_left_to_existing_handlers(self):
        self.assertIsNone(dash.Dashboard.decode_bare_key("[1;3D"))


class TestReadEscapeSeq(unittest.TestCase):
    def _seq(self, codes):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getch.side_effect = codes
        return d._read_escape_seq()

    def test_kitty_lone_esc_is_empty(self):
        self.assertEqual(self._seq(K("[27u") + [-1]), "")

    def test_kitty_shift_enter_is_kept(self):
        self.assertEqual(self._seq(K("[13;2u") + [-1]), "[13;2u")


class TestSingleLinePrompt(unittest.TestCase):
    def test_tab_submits_like_enter(self):
        d = _editor(K("xy") + [9] + K("t"))
        with mock.patch.object(dash.curses, "curs_set"), mock.patch.object(dash.curses, "mousemask"):
            self.assertEqual(d._input_prompt("Name"), "xy")

    def test_prompt_blanks_the_full_bottom_row_first(self):
        d = _editor(K("a") + [10])
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (24, 80)
        d.draw = mock.Mock()
        d._draw_editor = dash.Dashboard._draw_editor.__get__(d)
        with mock.patch.object(dash.curses, "curs_set"), mock.patch.object(dash.curses, "mousemask"), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._input_prompt("Name")
        bottom = [c.args for c in d.scr.addnstr.call_args_list if c.args[0] == 23]
        self.assertEqual(bottom[0][2], " " * 80)


if __name__ == "__main__":
    unittest.main()