#!/usr/bin/env python3
"""Unit tests for vim mode in the sb-agents-dash prompt editor.

Covers the pure VimEditor engine, resolve_editor_mode()/vim_insert_remaps()
resolution, the Settings toggle and the _edit_text integration.

Run directly:  python3 tests/sb-agents/test_dash_editor_vim.py
"""

import importlib.util
import json
import tempfile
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


ESC = "\x1b"
UP, DOWN = dash.curses.KEY_UP, dash.curses.KEY_DOWN


def run(text, keys, cur=None, multiline=True, **kw):
    """Start in NORMAL at `cur` (default 0) and feed `keys`."""
    v = vim(text, keys, cur, multiline, **kw)
    return v.buf, v.cur, v.mode


def vim(text, keys, cur=None, multiline=True, **kw):
    v = dash.VimEditor(text, len(text) if cur is None else cur, multiline, **kw)
    v.mode = "normal"
    v.clamp_normal()
    if cur is not None:
        v.cur = cur
    for k in keys:
        v.feed(k)
    return v


class TestMotions(unittest.TestCase):
    def test_starts_in_insert_and_esc_moves_left(self):
        v = dash.VimEditor("", 0)
        self.assertEqual(v.mode, "insert")
        for c in "abc":
            v.feed(c)
        v.feed(ESC)
        self.assertEqual((v.buf, v.cur, v.mode), ("abc", 2, "normal"))

    def test_esc_at_line_start_stays(self):
        v = dash.VimEditor("ab\ncd", 3)
        v.feed(ESC)
        self.assertEqual(v.cur, 3)

    def test_insert_commands(self):
        self.assertEqual(run("abc", "iX", 1), ("aXbc", 2, "insert"))
        self.assertEqual(run("abc", "aX", 1), ("abXc", 3, "insert"))
        self.assertEqual(run("a b", "AX", 0), ("a bX", 4, "insert"))
        self.assertEqual(run("  ab", "IX", 3), ("  Xab", 3, "insert"))
        self.assertEqual(run("ab\ncd", "oX", 0), ("ab\nX\ncd", 4, "insert"))
        self.assertEqual(run("ab\ncd", "OX", 3), ("ab\nX\ncd", 4, "insert"))

    def test_hjkl_and_clamp(self):
        self.assertEqual(run("abc\nde", "lll", 0)[:2], ("abc\nde", 2))
        self.assertEqual(run("abc\nde", "hhh", 2)[1], 0)
        self.assertEqual(run("abc\nde", "j", 2)[1], 5)
        self.assertEqual(run("abc\nde", "jk", 2)[1], 2)
        self.assertEqual(run("ab", " ", 0)[1], 1)

    def test_words(self):
        t = "foo.bar baz"
        self.assertEqual(run(t, "w", 0)[1], 3)
        self.assertEqual(run(t, "ww", 0)[1], 4)
        self.assertEqual(run(t, "www", 0)[1], 8)
        self.assertEqual(run(t, "e", 0)[1], 2)
        self.assertEqual(run(t, "ee", 0)[1], 3)
        self.assertEqual(run(t, "b", 8)[1], 4)
        self.assertEqual(run(t, "bb", 8)[1], 3)
        self.assertEqual(run(t, "W", 0)[1], 8)
        self.assertEqual(run(t, "E", 0)[1], 6)
        self.assertEqual(run(t, "B", 10)[1], 8)

    def test_line_motions(self):
        self.assertEqual(run("  ab cd", "0", 4)[1], 0)
        self.assertEqual(run("  ab cd", "$", 0)[1], 6)
        self.assertEqual(run("  ab cd", "^", 5)[1], 2)

    def test_gg_and_G(self):
        t = "a\nbb\nccc"
        self.assertEqual(run(t, "G", 0)[1], 5)
        self.assertEqual(run(t, "gg", 7)[1], 0)
        self.assertEqual(run(t, "2G", 0)[1], 2)

    def test_find_and_repeat(self):
        t = "a,b,c,d"
        self.assertEqual(run(t, "f,", 0)[1], 1)
        self.assertEqual(run(t, "f,;", 0)[1], 3)
        self.assertEqual(run(t, "f,;,", 0)[1], 1)
        self.assertEqual(run(t, "t,", 0)[1], 0)
        self.assertEqual(run(t, "t,;", 0)[1], 2)
        self.assertEqual(run(t, "F,", 6)[1], 5)
        self.assertEqual(run(t, "T,", 6)[1], 6)
        self.assertEqual(run(t, "2f,", 0)[1], 3)

    def test_history_actions_at_boundaries(self):
        v = vim("one\ntwo", "")
        v.cur = 4
        self.assertEqual(v.feed("j"), "history_next")
        self.assertEqual(v.feed("k"), None)
        v.cur = 0
        self.assertEqual(v.feed("k"), "history_prev")
        self.assertEqual(v.buf, "one\ntwo")

    def test_help_search_cancel(self):
        v = vim("x", "")
        self.assertEqual(v.feed("?"), "help")
        self.assertEqual(v.feed("/"), "search")
        self.assertEqual(v.feed(ESC), "cancel")
        v.feed("d")
        self.assertEqual(v.feed(ESC), None)
        self.assertEqual(v.pending, "")


class TestEditing(unittest.TestCase):
    def test_x_with_count(self):
        self.assertEqual(run("abcdef", "3x", 1)[:2], ("aef", 1))
        self.assertEqual(run("ab\ncd", "5x", 0)[0], "\ncd")

    def test_dd(self):
        self.assertEqual(run("a\nb\nc", "dd", 2)[:2], ("a\nc", 2))
        self.assertEqual(run("a\nb\nc", "dd", 4)[:2], ("a\nb", 2))
        self.assertEqual(run("only", "dd", 1)[:2], ("", 0))
        self.assertEqual(run("a\nb\nc", "2dd", 0)[0], "c")

    def test_word_deletes(self):
        self.assertEqual(run("foo bar baz", "dw", 0)[0], "bar baz")
        self.assertEqual(run("foo bar baz", "de", 0)[0], " bar baz")
        self.assertEqual(run("foo bar baz", "db", 8)[0], "foo baz")
        self.assertEqual(run("foo bar\nbaz", "dw", 4)[0], "foo \nbaz")
        self.assertEqual(run("a b c d", "d2w", 0)[0], "c d")

    def test_cw_is_ce(self):
        v = vim("foo bar", "cwX", 0)
        self.assertEqual((v.buf, v.mode), ("X bar", "insert"))
        v = vim("foo bar", "cwX", 2)
        self.assertEqual(v.buf, "foX bar")

    def test_D_and_C(self):
        self.assertEqual(run("abc def", "D", 2)[:2], ("ab", 1))
        v = vim("abc def", "CX", 3)
        self.assertEqual((v.buf, v.mode), ("abcX", "insert"))

    def test_yank_paste(self):
        self.assertEqual(run("a\nb", "yyp", 0)[:2], ("a\na\nb", 2))
        self.assertEqual(run("a\nb", "yyP", 2)[:2], ("a\nb\nb", 2))
        self.assertEqual(run("foo bar", "ywP", 0)[0], "foo foo bar")
        self.assertEqual(run("foo bar", "yw$p", 0)[0], "foo barfoo ")
        self.assertEqual(run("a\nb", "Yjp", 0)[0], "a\nb\na")

    def test_text_objects(self):
        self.assertEqual(run("foo bar baz", "diw", 5)[0], "foo  baz")
        self.assertEqual(run("foo bar baz", "daw", 5)[0], "foo baz")
        self.assertEqual(run("foo bar baz", "daw", 9)[0], "foo bar")
        self.assertEqual(run('say "hi there" ok', 'di"', 6)[0], 'say "" ok')
        self.assertEqual(run('say "hi there" ok', 'da"', 6)[0], "say ok")
        self.assertEqual(run("f(a, (b), c)", "da(", 2)[0], "f")
        self.assertEqual(run("f(a, (b), c)", "di(", 6)[0], "f(a, (), c)")
        self.assertEqual(run("x[1, 2]y", "di]", 3)[0], "x[]y")
        self.assertEqual(run("{ a }", "da}", 2)[0], "")
        self.assertEqual(run("a.b c", "diW", 1)[0], " c")
        v = vim("x[1, 2]y", "ci[Z", 3)
        self.assertEqual((v.buf, v.mode), ("x[Z]y", "insert"))

    def test_replace_and_substitute(self):
        self.assertEqual(run("abc", "rZ", 1)[:2], ("aZc", 1))
        self.assertEqual(run("abc", "2rZ", 0)[0], "ZZc")
        v = vim("abc", "sX", 1)
        self.assertEqual((v.buf, v.mode), ("aXc", "insert"))
        v = vim("ab\ncd", "SX", 3)
        self.assertEqual((v.buf, v.mode), ("ab\nX", "insert"))

    def test_join(self):
        self.assertEqual(run("ab\n   cd", "J", 0)[:2], ("ab cd", 2))
        self.assertEqual(run("a\nb\nc", "3J", 0)[0], "a b c")

    def test_indent(self):
        self.assertEqual(run("ab\ncd", ">>", 0)[0], "  ab\ncd")
        self.assertEqual(run("  ab\ncd", "<<", 3)[0], "ab\ncd")
        self.assertEqual(run("ab\ncd", "2>>", 0)[0], "  ab\n  cd")

    def test_tilde(self):
        self.assertEqual(run("abc", "~~", 0)[:2], ("ABc", 2))

    def test_undo_dd_and_insert_session(self):
        v = vim("a\nb", "dd", 0)
        self.assertEqual(v.buf, "b")
        self.assertEqual(v.feed("u"), None)
        self.assertEqual(v.buf, "a\nb")
        v = vim("ab", "A", 0)
        for c in "XYZ":
            v.feed(c)
        v.feed(ESC)
        self.assertEqual(v.buf, "abXYZ")
        v.feed("u")
        self.assertEqual(v.buf, "ab")
        self.assertEqual(v.feed("u"), "oldest")

    def test_redo_after_undo(self):
        v = vim("a\nb", "dd", 0)
        v.feed("u")
        self.assertEqual(v.buf, "a\nb")
        self.assertIsNone(v.feed("\x12"))
        self.assertEqual((v.buf, v.cur), ("b", 0))
        self.assertEqual(v.feed("\x12"), "newest")
        self.assertEqual(v.buf, "b")

    def test_redo_restores_insert_session(self):
        v = vim("ab", "A", 0)
        for c in "XYZ":
            v.feed(c)
        v.feed(ESC)
        v.feed("u")
        self.assertEqual(v.buf, "ab")
        v.feed("\x12")
        self.assertEqual(v.buf, "abXYZ")
        v.feed("u")
        self.assertEqual(v.buf, "ab")

    def test_new_edit_clears_redo(self):
        v = vim("abc", "x", 0)
        self.assertEqual(v.buf, "bc")
        v.feed("u")
        self.assertEqual(v.buf, "abc")
        v.feed("l")
        v.feed("x")
        self.assertEqual(v.buf, "ac")
        self.assertEqual(v.feed("\x12"), "newest")
        self.assertEqual(v.buf, "ac")

    def test_multi_undo_redo_order(self):
        v = vim("abcd", "xxx", 0)
        self.assertEqual(v.buf, "d")
        for _ in "uuu":
            v.feed("u")
        self.assertEqual(v.buf, "abcd")
        v.feed("\x12")
        v.feed("\x12")
        self.assertEqual(v.buf, "cd")

    def test_dot_after_cursor_move_mid_insert(self):
        v = vim("", "iab", 0)
        v.cur -= 1
        v.feed("\x7f")
        self.assertEqual(v.buf, "b")
        v.insert_text("c")
        v.feed(ESC)
        v.feed(".")
        self.assertEqual(v.buf, "ccb")

    def test_dot_repeats(self):
        self.assertEqual(run("a b c d", "dw.", 0)[0], "c d")
        self.assertEqual(run("a b c d", "2dw.", 0)[0], "")
        v = vim("foo bar baz", "cwX", 0)
        v.feed(ESC)
        v.feed("w")
        v.feed(".")
        self.assertEqual(v.buf, "X X baz")
        self.assertEqual(run("abcd", "x.", 0)[0], "cd")
        v = vim("a", "Aq", 0)
        v.feed(ESC)
        v.feed(".")
        self.assertEqual(v.buf, "aqq")

    def test_dot_with_nothing_is_noop(self):
        self.assertEqual(run("ab", ".", 0)[:2], ("ab", 0))

    def test_single_line_mode_has_no_newlines(self):
        v = vim("abc", "oX", 0, multiline=False)
        self.assertNotIn("\n", v.buf)
        self.assertNotIn("\n", run("a b", "yyp", 0, multiline=False)[0])


class TestVisual(unittest.TestCase):
    def test_vjd(self):
        self.assertEqual(run("ab\ncd", "vjd", 0)[:2], ("d", 0))

    def test_V_d(self):
        self.assertEqual(run("a\nb\nc", "Vd", 2)[0], "a\nc")
        self.assertEqual(run("a\nb\nc", "Vjd", 0)[0], "c")

    def test_viw_y_and_selection(self):
        v = vim("foo bar", "viw", 5)
        self.assertEqual(v.selection(), (4, 7))
        v.feed("y")
        self.assertEqual((v.register, v.mode, v.cur), ("bar", "normal", 4))

    def test_vU_and_vu(self):
        self.assertEqual(run("abc", "vlU", 0)[0], "ABc")
        self.assertEqual(run("ABC", "vlu", 0)[0], "abC")
        self.assertEqual(run("aBc", "v~", 1)[0], "abc")

    def test_vo_swaps(self):
        v = vim("abcd", "vll", 0)
        self.assertEqual((v.anchor, v.cur), (0, 2))
        v.feed("o")
        self.assertEqual((v.anchor, v.cur), (2, 0))

    def test_toggle_and_exit(self):
        v = vim("ab\ncd", "v")
        self.assertEqual(v.mode, "visual")
        v.feed("V")
        self.assertEqual(v.mode, "vline")
        v.feed("V")
        self.assertEqual(v.mode, "normal")
        v.feed("v")
        v.feed(ESC)
        self.assertEqual(v.mode, "normal")

    def test_visual_replace_change_paste_indent_join(self):
        self.assertEqual(run("abcd", "vllrx", 0)[0], "xxxd")
        v = vim("abcd", "vlcZ", 0)
        self.assertEqual((v.buf, v.mode), ("Zcd", "insert"))
        self.assertEqual(run("ab cd", "yiwwviwp", 0)[0], "ab ab")
        self.assertEqual(run("ab\ncd", "Vj>", 0)[0], "  ab\n  cd")
        self.assertEqual(run("ab\ncd\nef", "VjJ", 0)[0], "ab cd\nef")

    def test_no_selection_outside_visual(self):
        self.assertIsNone(vim("ab", "").selection())


INDENTED = "  indented line\nsecond\n\nfourth line here"
THREE = "one\ntwo\nthree"
FOO = "foo bar baz"


class TestWordMotionsLikeVim(unittest.TestCase):
    def test_w_stops_on_empty_lines(self):
        self.assertEqual(run(INDENTED, "w", 20)[1], 23)
        self.assertEqual(run(INDENTED, "www", 20)[1], 31)

    def test_b_stops_on_empty_lines(self):
        self.assertEqual(run("\n\nx\n\n", "b", 2)[1], 1)
        self.assertEqual(run("\n\nx\n\n", "bb", 4)[1], 1)

    def test_e_runs_onto_empty_last_line(self):
        self.assertEqual(run("\n\nx\n\n", "e", 2)[1], 5)

    def test_ge_and_gE(self):
        self.assertEqual(run(FOO, "ge", 4)[1], 2)
        self.assertEqual(run("a.b c", "gE", 4)[1], 2)
        self.assertEqual(run(FOO, "dge", 4)[0], "foar baz")
        self.assertEqual(run(FOO, "ge", 0)[1], 0)

    def test_dw_on_last_word_keeps_newline(self):
        self.assertEqual(run("foo bar\nbaz", "dw", 4)[0], "foo \nbaz")
        self.assertEqual(run("foo bar\nbaz", "d2w", 4)[0], "foo ")

    def test_dw_on_empty_line_deletes_the_line(self):
        self.assertEqual(run("a\n\nb", "dw", 2)[0], "a\nb")

    def test_d2w_across_empty_line(self):
        self.assertEqual(
            run("second\n\nfourth line here", "d2w", 4)[0],
            "seco\nfourth line here")


class TestExclusiveLinewise(unittest.TestCase):
    def test_db_at_column_zero_is_linewise_in_indent(self):
        self.assertEqual(run("one\ntwo", "db", 4)[0], "two")

    def test_db_after_text_keeps_newline(self):
        self.assertEqual(run("x one\ntwo", "db", 6)[0], "x \ntwo")

    def test_d_brace_forward_and_back(self):
        self.assertEqual(run(FOO, "d}", 4)[:2], ("foo ", 3))
        self.assertEqual(run(FOO, "d{", 4)[0], "bar baz")

    def test_yw_at_line_end_stops_at_eol(self):
        v = vim("foo bar\nbaz", "yw", 4)
        self.assertEqual(v.register, "bar")


class TestDeleteBecomesLinewise(unittest.TestCase):
    def test_de_repeat_across_lines(self):
        self.assertEqual(run(THREE, "de.", 0)[0], "three")
        self.assertEqual(run("\n\nx\n\n", "de", 0)[0], "\n")

    def test_only_for_delete(self):
        v = vim(THREE, "yee", 0)
        self.assertEqual(v.register, "one")
        v = vim("one\ntwo\nthree", "ce", 0)
        self.assertEqual(v.buf, "\ntwo\nthree")

    def test_visual_delete_stays_charwise(self):
        self.assertEqual(run(THREE, "vjd", 0)[0], "wo\nthree")


class TestLandOnFirstNonBlank(unittest.TestCase):
    def test_G_and_gg(self):
        self.assertEqual(run("ab\n   cd", "G", 0)[1], 6)
        self.assertEqual(run(INDENTED, "gg", 20)[1], 2)

    def test_visual_G(self):
        self.assertEqual(run("ab\n   cd", "vG", 0)[1], 6)

    def test_operator_G_still_linewise(self):
        self.assertEqual(run("ab\n   cd", "dG", 0)[0], "")


class TestCountOverflow(unittest.TestCase):
    def test_counted_dollar(self):
        self.assertEqual(run(THREE, "2$", 0)[1], 6)
        self.assertEqual(run(THREE, "d2$", 1)[0], "o\nthree")
        self.assertEqual(run(THREE, "5$", 0)[1], 12)

    def test_counted_dollar_on_last_line_fails(self):
        self.assertEqual(run(THREE, "2$", 8)[1], 8)
        self.assertEqual(run(THREE, "d2$", 8)[0], THREE)

    def test_2dd_on_single_line_is_noop(self):
        self.assertEqual(run("only", "2dd", 1)[0], "only")
        self.assertEqual(run("only", "2yy", 1)[0], "only")
        self.assertEqual(run("only", "2cc", 1)[:3], ("only", 1, "normal"))
        self.assertEqual(run("only", "2>>", 1)[0], "only")

    def test_5dd_clamps_when_a_move_succeeds(self):
        self.assertEqual(run("a\nb\nc", "5dd", 0)[0], "")
        self.assertEqual(run("a\nb\nc", "5dd", 2)[0], "a")
        self.assertEqual(run("a\nb\nc", "5dd", 4)[0], "a\nb\nc")


class TestXBefore(unittest.TestCase):
    def test_X(self):
        self.assertEqual(run(FOO, "X", 4)[:2], ("foobar baz", 3))
        self.assertEqual(run(FOO, "$X", 0)[:2], ("foo bar bz", 9))
        self.assertEqual(run(FOO, "9X", 3)[:2], (" bar baz", 0))

    def test_X_at_line_start_is_noop(self):
        self.assertEqual(run("ab\ncd", "X", 3)[0], "ab\ncd")

    def test_X_registers_and_undoes(self):
        v = vim(FOO, "Xu", 4)
        self.assertEqual(v.buf, FOO)
        self.assertEqual(vim(FOO, "XP", 4).buf, FOO)


class TestVisualAdditions(unittest.TestCase):
    def test_D_X_delete_lines(self):
        self.assertEqual(run(THREE, "vD", 5)[0], "one\nthree")
        self.assertEqual(run(THREE, "vjX", 1)[0], "three")

    def test_Y_yanks_lines(self):
        v = vim(THREE, "vlY", 5)
        self.assertEqual((v.register, v.register_linewise), ("two\n", True))

    def test_C_S_R_change_lines(self):
        for key in "CSR":
            v = vim(THREE, "v" + key + "Z", 5)
            self.assertEqual((v.buf, v.mode), ("one\nZ\nthree", "insert"))

    def test_counted_shift_is_one_undo(self):
        v = vim("a\nb", "V2>", 0)
        self.assertEqual(v.buf, "    a\nb")
        v.feed("u")
        self.assertEqual(v.buf, "a\nb")

    def test_cursor_can_reach_the_newline(self):
        self.assertEqual(run(THREE, "vld", 6)[0], "one\ntwthree")
        self.assertEqual(run(INDENTED, "v$d", 0)[0], "second\n\nfourth line here")

    def test_vllyP_over_newline(self):
        self.assertEqual(
            run("second\n\nfourth", "vllyP", 4)[:2], ("second\nnd\n\nfourth", 4))

    def test_J_counts_lines_not_newlines(self):
        self.assertEqual(run("a\n\nb", "vJ", 0)[0], "a\nb")
        self.assertEqual(run("a\n\nb", "vjJ", 0)[0], "a\nb")

    def test_charwise_selection_pasting_a_line_splits_it(self):
        self.assertEqual(
            run(FOO, "yyvlp", 4)[:2], ("foo \nfoo bar baz\nr baz", 5))

    def test_linewise_selection_takes_charwise_text(self):
        self.assertEqual(run("ab\ncd", "ylVjp", 0)[0], "a")

    def test_ip_ap_switch_to_vline(self):
        v = vim(FOO, "vip", 4)
        self.assertEqual(v.mode, "vline")
        self.assertEqual(run(FOO, "vipd", 4)[0], "")


class TestPasteDetails(unittest.TestCase):
    def test_linewise_register_keeps_empty_line(self):
        self.assertEqual(
            run(INDENTED, "VjyP", 20)[0],
            "  indented line\nsecond\n\nsecond\n\nfourth line here")

    def test_multiline_charwise_paste_cursor_at_start(self):
        self.assertEqual(run(THREE, "ye$p", 6)[1], 7)

    def test_yank_of_trailing_empty_lines(self):
        v = vim("x\n\n", "yj", 2)
        self.assertEqual(v.register, "\n\n")


class TestJoinDetails(unittest.TestCase):
    def test_no_space_after_trailing_whitespace(self):
        self.assertEqual(run("trail  \nnext", "J", 0)[:2], ("trail  next", 7))

    def test_no_space_before_close_paren(self):
        self.assertEqual(run("f(a\n)", "J", 0)[0], "f(a)")

    def test_counted_join_is_one_undo(self):
        v = vim("a\nb\nc", "3Ju", 0)
        self.assertEqual(v.buf, "a\nb\nc")

    def test_visual_join_is_one_undo(self):
        v = vim("a\nb\nc", "VjjJu", 0)
        self.assertEqual(v.buf, "a\nb\nc")

    def test_gJ_keeps_whitespace(self):
        self.assertEqual(run("ab\n  cd", "gJ", 0)[:2], ("ab  cd", 2))
        self.assertEqual(run("a\nb\nc", "3gJ", 0)[0], "abc")


class TestFindMemory(unittest.TestCase):
    def test_failed_find_is_remembered(self):
        self.assertEqual(run("a,b,c,d", "f,;,", 6)[1], 5)


class TestBracketForwardSearch(unittest.TestCase):
    def test_forward_pair_on_line(self):
        self.assertEqual(run("f(a, (b), c)", "di(", 0)[:2], ("f()", 2))
        self.assertEqual(run("f(a, (b), c)", "da(", 0)[0], "f")
        self.assertEqual(run("x[1, 2]y", "di[", 0)[0], "x[]y")


class TestParagraphs(unittest.TestCase):
    def test_brace_motions(self):
        t = "a\nb\n\nc\nd\n\ne"
        self.assertEqual(run(t, "}", 0)[1], 4)
        self.assertEqual(run(t, "2}", 0)[1], 9)
        self.assertEqual(run(t, "}", 6)[1], 9)
        self.assertEqual(run(t, "{", 10)[1], 9)
        self.assertEqual(run(t, "{", 6)[1], 4)
        self.assertEqual(run(t, "{", 1)[1], 0)

    def test_brace_to_last_line_is_inclusive(self):
        self.assertEqual(run(FOO, "}", 0)[1], 10)
        self.assertEqual(run("a\n\nbc", "d}", 0)[0], "\nbc")
        self.assertEqual(run("a\n\nbc", "2d}", 0)[0], "")

    def test_ip_ap(self):
        t = "a\nb\n\nc\nd\n\ne"
        self.assertEqual(run(t, "dip", 0)[0], "\nc\nd\n\ne")
        self.assertEqual(run(t, "dap", 0)[0], "c\nd\n\ne")
        self.assertEqual(run(t, "dap", 12)[0], "a\nb\n\nc\nd")
        self.assertEqual(run(t, "dip", 4)[0], "a\nb\nc\nd\n\ne")
        self.assertEqual(run(t, "yip", 3)[:2], (t, 0))

    def test_vip_selects_lines(self):
        t = "a\nb\n\nc"
        v = vim(t, "vip", 0)
        self.assertEqual(v.selection(), (0, 3))

    def test_text_object_returns_linewise_flag(self):
        self.assertEqual(dash.vim_text_object("ab cd", 0, False, "w"), (0, 2, False))
        self.assertEqual(dash.vim_text_object("a\n\nb", 0, False, "p"), (0, 1, True))


class TestWordObjects(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(run(FOO, "d2aw", 5)[0], "foo")
        self.assertEqual(run(FOO, "d2iw", 0)[0], "bar baz")
        self.assertEqual(run(FOO, "d3iw", 0)[0], " baz")

    def test_unsatisfiable_count_is_noop(self):
        self.assertEqual(run(FOO, "d2iw", 10)[0], FOO)
        self.assertEqual(run(FOO, "d9aw", 0)[0], FOO)

    def test_aw_uses_leading_space_at_end(self):
        self.assertEqual(run(FOO, "daw", 9)[0], "foo bar")

    def test_aw_keeps_indent(self):
        self.assertEqual(run("ab\n   cd", "daw", 7)[:2], ("ab\n   ", 5))


class TestGPrefix(unittest.TestCase):
    def test_case_operators(self):
        self.assertEqual(run("Foo Bar", "guiw", 0)[0], "foo Bar")
        self.assertEqual(run("foo bar", "gUiw", 4)[0], "foo BAR")
        self.assertEqual(run("Foo bar", "g~w", 0)[0], "fOO bar")
        self.assertEqual(run("a\nb\nc", "gUU", 2)[0], "a\nB\nc")
        self.assertEqual(run("a\nb\nc", "2g~~", 0)[0], "A\nB\nc")
        self.assertEqual(run("Ab\ncd", "guu", 1)[:2], ("ab\ncd", 0))

    def test_case_operator_with_motion_and_dot(self):
        v = vim("foo bar", "gUw", 0)
        self.assertEqual((v.buf, v.cur), ("FOO bar", 0))
        v.feed("w")
        v.feed(".")
        self.assertEqual(v.buf, "FOO BAR")

    def test_case_operator_undoes(self):
        self.assertEqual(run("abc", "gUiwu", 0)[0], "abc")

    def test_unknown_g_swallowed(self):
        self.assertEqual(run("abc", "gx", 0)[:3], ("abc", 0, "normal"))
        self.assertEqual(run("abc", "gxw", 0)[:2], ("abc", 2))
        self.assertEqual(vim("abc", "gq", 0).pending, "")

    def test_pending_waits_for_full_operator(self):
        v = vim("foo bar", "gui", 0)
        self.assertEqual(v.pending, "gui")
        v.feed("w")
        self.assertEqual((v.buf, v.pending), ("foo bar", ""))

    def test_visual_aliases(self):
        self.assertEqual(run("abc", "vlgU", 0)[0], "ABc")
        self.assertEqual(run("ABC", "vlgu", 0)[0], "abC")
        self.assertEqual(run("abc", "vlg~", 0)[0], "ABc")
        self.assertEqual(run("abc", "vlgq", 0)[:3], ("abc", 1, "visual"))


class TestSwallowedPrefixes(unittest.TestCase):
    def test_register_select_is_ignored(self):
        self.assertEqual(run("a\nb", '"ayy"ap', 0)[0], "a\na\nb")

    def test_black_hole_register(self):
        v = vim("a\nb\nc", 'yy"_ddp', 0)
        self.assertEqual(v.buf, "b\na\nc")

    def test_black_hole_only_applies_to_one_command(self):
        v = vim("ab", '"_xx', 0)
        self.assertEqual((v.buf, v.register), ("", "b"))

    def test_marks_macros_and_friends_do_nothing(self):
        for keys in ("qaq", "maq", "ma`ad", "@a", "zt", "ZZ", "[p", "]p", "'a"):
            v = vim("abc", keys, 0)
            self.assertEqual(v.buf, "abc", keys)
        self.assertEqual(vim("abc", "ma`ax", 0).buf, "bc")

    def test_visual_prefixes(self):
        self.assertEqual(run("abc", 'vl"ayy', 0)[2], "normal")
        self.assertEqual(run("abc", "vlmaz", 0)[2], "visual")
        self.assertEqual(run("abc", 'vl"_d', 0)[0], "c")

    def test_single_char_unknowns_still_noop(self):
        for k in "%nN*#HMLK()&:|":
            self.assertEqual(run("abc", k, 1)[:2], ("abc", 1), k)


class TestCountedInserts(unittest.TestCase):
    def test_i_a_I_A(self):
        self.assertEqual(run(FOO, "3ix\x1b", 0)[:2], ("xxxfoo bar baz", 2))
        self.assertEqual(run(FOO, "3Ax\x1b", 0)[:2], ("foo bar bazxxx", 13))
        self.assertEqual(run("  a", "2Ix\x1b", 0)[0], "  xxa")
        self.assertEqual(run("ab", "2ax\x1b", 0)[0], "axxb")

    def test_o_O(self):
        self.assertEqual(run(FOO, "2Ox\x1b", 0)[:2], ("x\nx\nfoo bar baz", 2))
        self.assertEqual(run("a\nb", "3ox\x1b", 0)[0], "a\nx\nx\nx\nb")

    def test_nothing_typed_nothing_repeated(self):
        self.assertEqual(run(FOO, "3i\x1b", 0)[0], FOO)

    def test_whole_session_is_one_undo(self):
        v = vim(FOO, "3ix\x1bu", 0)
        self.assertEqual(v.buf, FOO)

    def test_backspace_trims_the_repeated_text(self):
        v = vim("ab", "2Axy", 0)
        v.feed("\x7f")
        v.feed(ESC)
        self.assertEqual(v.buf, "abxx")

    def test_single_line_o_repeats_inline(self):
        self.assertEqual(run("ab", "2ox\x1b", 0, multiline=False)[0], "abxx")

    def test_dot_repeats_counted_insert(self):
        v = vim("a", "2Ax\x1b", 0)
        v.feed(".")
        self.assertEqual(v.buf, "axxxx")


class TestDotWithCount(unittest.TestCase):
    def test_count_replaces(self):
        self.assertEqual(run(FOO, "x3.", 0)[0], "bar baz")
        self.assertEqual(run("abcdef", "2x3.", 0)[0], "f")

    def test_count_with_change(self):
        v = vim(FOO, "cwX\x1b", 0)
        v.feed("2")
        v.feed(".")
        self.assertEqual(v.buf, "X baz")

    def test_count_is_remembered(self):
        self.assertEqual(run("abcdefgh", "x2..", 0)[0], "fgh")


class TestDotRepeatsVisual(unittest.TestCase):
    def test_charwise_same_line(self):
        self.assertEqual(run(FOO, "vld.", 4)[0], "foo baz")
        self.assertEqual(run(FOO, "viwd.", 4)[0], "foo z")

    def test_change(self):
        self.assertEqual(run(FOO, "vlc\x1b.", 4)[0], "foo baz")
        v = vim("abcd efgh", "vlcZ\x1bw.", 0)
        self.assertEqual(v.buf, "Zcd Zgh")

    def test_linewise(self):
        self.assertEqual(run("a\nb\nc\nd", "Vd.", 0)[0], "c\nd")
        self.assertEqual(run("a\nb\nc\nd", "Vjd.", 0)[0], "")
        self.assertEqual(run("a\nb\nc\nd\ne", "VjJj.", 0)[0], "a b\nc d\ne")
        self.assertEqual(run(FOO, "V>.", 0)[0], "    foo bar baz")

    def test_case_and_replace(self):
        self.assertEqual(run(FOO, "v~.", 0)[0], FOO)
        self.assertEqual(run("abcd", "vlrx.", 0)[0], "xxcd")
        self.assertEqual(run("abcd", "vlrxl.", 0)[0], "xxxd")

    def test_multi_line_charwise(self):
        self.assertEqual(run("abc\nde\nfg\nhij", "vjd.", 1)[0], "\nhij")

    def test_yank_is_not_recorded(self):
        v = vim(FOO, "xvly.", 0)
        self.assertEqual(v.buf, "o bar baz")

    def test_count_to_dot_is_ignored(self):
        self.assertEqual(run("a\nb\nc\nd", "Vd2.", 0)[0], "c\nd")


class TestCurswant(unittest.TestCase):
    def test_column_survives_short_line(self):
        self.assertEqual(run(INDENTED, "jj", 20)[1], 28)
        self.assertEqual(run(INDENTED, "jk", 20)[1], 20)

    def test_dollar_sticks_to_line_end(self):
        self.assertEqual(run("abcd\nab\nabcdef", "$jj", 0)[1], 13)

    def test_other_motions_reset(self):
        self.assertEqual(run("abcd\nab\nabcdef", "jlhj", 3)[1], 8)

    def test_host_cursor_move_resets(self):
        v = vim("abcd\nab\nabcdef", "j", 3)
        v.cur = 5
        v.feed("j")
        self.assertEqual(v.cur, 8)

    def test_visual_and_operator_use_want(self):
        self.assertEqual(run(INDENTED, "vjjd", 20)[0], "  indented line\nsecoh line here")

    def test_D_does_not_pin_to_eol(self):
        self.assertEqual(run("word1 word2\nword3 word4\nword5", "Dj", 14)[1], 16)


class TestInsertBackspace(unittest.TestCase):
    def test_backspace_in_insert(self):
        v = vim("ab", "A", 0)
        for c in "xy":
            v.feed(c)
        v.feed("\x7f")
        self.assertEqual(v.buf, "abx")
        v.feed(ESC)
        v.feed(".")
        self.assertEqual(v.buf, "abxx")

    def test_backspace_across_newline(self):
        v = vim("a\nb", "jI", 0)
        v.feed("\x7f")
        self.assertEqual((v.buf, v.cur), ("ab", 1))

    def test_backspace_at_start_is_noop(self):
        v = vim("ab", "i", 0)
        v.feed("\x7f")
        self.assertEqual((v.buf, v.cur), ("ab", 0))

    def test_ctrl_w_deletes_word(self):
        v = vim("foo bar", "A", 0)
        v.feed("\x17")
        self.assertEqual(v.buf, "foo ")
        v.feed(ESC)
        self.assertEqual(v.cur, 3)

    def test_backspace_is_undoable_as_part_of_session(self):
        v = vim("ab", "A", 0)
        v.feed("x")
        v.feed("\x7f")
        v.feed(ESC)
        v.feed("u")
        self.assertEqual(v.buf, "ab")

    def test_backspace_without_prior_typing_snapshots(self):
        v = vim("abc", "A", 0)
        v.feed("\x7f")
        v.feed(ESC)
        self.assertEqual(v.buf, "ab")
        v.feed("u")
        self.assertEqual(v.buf, "abc")

    def test_normal_mode_x7f_is_still_h(self):
        self.assertEqual(run("abc", "\x7f", 2)[1], 1)

    def test_ctrl_w_in_normal_is_noop(self):
        self.assertEqual(run("abc def", "\x17", 6)[0], "abc def")


class TestSingleLineDefensive(unittest.TestCase):
    def test_insert_text_drops_newline(self):
        v = dash.VimEditor("ab", 2, multiline=False)
        v.insert_text("x\ny")
        self.assertEqual(v.buf, "abxy")
        v.insert_text("\n")
        self.assertEqual(v.buf, "abxy")

    def test_replace_with_newline_is_noop(self):
        self.assertEqual(run("abc", "r\n", 0, multiline=False)[0], "abc")
        self.assertEqual(run("abc", "vlr\n", 0, multiline=False)[0], "abc")


class TestShiftWithMotion(unittest.TestCase):
    def test_shift_down_lines(self):
        self.assertEqual(run("a\nb\nc", ">j", 0)[0], "  a\n  b\nc")
        self.assertEqual(run("  a\n  b\nc", "<j", 0)[0], "a\nb\nc")
        self.assertEqual(run("a\nb\nc", ">G", 0)[0], "  a\n  b\n  c")


class TestDollarWantAndFailures(unittest.TestCase):
    def test_yw_on_empty_line_keeps_cursor(self):
        self.assertEqual(run("\n\nx\n\n", "yw", 4)[1], 4)
        self.assertEqual(run("\n\nx\n\n", "ywP", 4)[:2], ("\n\nx\n\n\n", 4))

    def test_yb_from_column_zero_lands_on_target(self):
        v = vim("one\ntwo", "yb", 4)
        self.assertEqual((v.cur, v.register, v.register_linewise), (0, "one\n", True))

    def test_sb_at_buffer_start_fails(self):
        v = vim("foo", "cB", 0)
        self.assertEqual((v.buf, v.mode), ("foo", "normal"))

    def test_dh_at_line_start_fails(self):
        self.assertEqual(run("ab", "dh", 0)[0], "ab")

    def test_S_with_count(self):
        v = vim("a\nb\nc", "2SZ", 0)
        self.assertEqual((v.buf, v.mode), ("Z\nc", "insert"))
        v = vim("only", "2S", 0)
        self.assertEqual((v.buf, v.mode), ("only", "normal"))

    def test_ygg_moves_to_first_line(self):
        self.assertEqual(run("  a\nb", "yggj", 4)[1], 4)
        self.assertEqual(run("  a\nb", "ygg", 4)[1], 2)


class TestRemaps(unittest.TestCase):
    def _typed(self, gap):
        v = dash.VimEditor("", 0, True, remaps={"jj": "<Esc>"})
        with mock.patch.object(dash.time, "monotonic") as mono:
            mono.return_value = 100.0
            v.feed("a")
            v.feed("j")
            mono.return_value = 100.0 + gap
            v.feed("j")
        return v

    def test_jj_within_window(self):
        v = self._typed(0.4)
        self.assertEqual((v.buf, v.mode), ("a", "normal"))

    def test_jj_after_window_is_literal(self):
        v = self._typed(1.5)
        self.assertEqual((v.buf, v.mode), ("ajj", "insert"))

    def test_other_key_between(self):
        v = dash.VimEditor("", 0, True, remaps={"jj": "<Esc>"})
        for c in "jxj":
            v.feed(c)
        self.assertEqual((v.buf, v.mode), ("jxj", "insert"))


class TestEditorMode(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.prefs = tmp / "prefs.json"
        self.claude = tmp / "settings.json"
        for name, p in (("DASH_PREFS_FILE", self.prefs),
                        ("CLAUDE_USER_SETTINGS", self.claude)):
            patcher = mock.patch.object(dash, name, p)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_default_normal(self):
        self.assertEqual(dash.resolve_editor_mode(), "normal")

    def test_claude_settings_fallback(self):
        self.claude.write_text(json.dumps({"editorMode": "vim"}))
        self.assertEqual(dash.resolve_editor_mode(), "vim")

    def test_pref_wins(self):
        self.claude.write_text(json.dumps({"editorMode": "vim"}))
        self.prefs.write_text(json.dumps({"editor_mode": "normal"}))
        self.assertEqual(dash.resolve_editor_mode(), "normal")

    def test_bad_values_ignored(self):
        self.claude.write_text("{not json")
        self.prefs.write_text(json.dumps({"editor_mode": "emacs"}))
        self.assertEqual(dash.resolve_editor_mode(), "normal")

    def test_remaps_filtered(self):
        self.claude.write_text(json.dumps({"vimInsertModeRemaps": {
            "jj": "<Esc>", "jjj": "<Esc>", "k": "<Esc>", "kk": "x", "\t\t": "<Esc>",
            "ab": "<Esc>",
        }}))
        self.assertEqual(dash.vim_insert_remaps(), {"jj": "<Esc>", "ab": "<Esc>"})

    def test_remaps_missing(self):
        self.assertEqual(dash.vim_insert_remaps(), {})

    def test_settings_toggle(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        self.claude.write_text(json.dumps({"editorMode": "vim"}))
        d._settings_editor_mode()
        self.assertEqual(d.flash_msg, "Editor mode: normal")
        self.assertEqual(json.loads(self.prefs.read_text())["editor_mode"], "normal")
        d._settings_editor_mode()
        self.assertEqual(d.flash_msg, "Editor mode: vim")
        self.assertEqual(json.loads(self.prefs.read_text())["editor_mode"], "vim")

    def test_settings_value_label(self):
        value = dash.Dashboard._settings_editor_mode_value
        self.assertEqual(value(), "normal (default)")
        self.claude.write_text(json.dumps({"editorMode": "vim"}))
        self.assertEqual(value(), "vim (from Claude Code settings)")
        self.prefs.write_text(json.dumps({"editor_mode": "normal"}))
        self.assertEqual(value(), "normal")
        self.prefs.write_text(json.dumps({"editor_mode": "vim"}))
        self.assertEqual(value(), "vim")


def _editor(keys):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d._paste_buf = None
    d._ac_expand = True
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 40
    d._read_escape_seq = lambda: ""
    d._skills = lambda: ["foo"]
    d.flashes = []
    it = iter(keys)

    def getch():
        d.flashes.append(d.flash_msg)
        return next(it)

    d._getch = getch
    return d


def K(text):
    return [ord(c) for c in text]


class TestEditTextVim(unittest.TestCase):
    def _run(self, keys, **kw):
        d = _editor(keys)
        kw.setdefault("editor_mode", "vim")
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            result = d._edit_text("Prompt", **kw)
        return d, result

    def test_esc_x_enter(self):
        _, r = self._run(K("abc") + [27, ord("x"), 13], multiline=True)
        self.assertEqual(r, "ab")

    def test_esc_esc_cancels(self):
        _, r = self._run(K("abc") + [27, 27], multiline=True)
        self.assertIsNone(r)

    def test_single_esc_does_not_cancel(self):
        _, r = self._run(K("abc") + [27, ord("i"), ord("Z"), 13], multiline=True)
        self.assertEqual(r, "abZc")

    def test_esc_esc_confirm_cancel(self):
        d = _editor(K("abc") + [27, 27])
        d._confirm = mock.Mock(return_value=True)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            r = d._edit_text("P", multiline=True, confirm_cancel=True,
                             editor_mode="vim")
        self.assertIsNone(r)
        d._confirm.assert_called_once()

    def test_single_line_dd_clears(self):
        _, r = self._run(K("abc") + [27] + K("ddiz") + [10], multiline=False)
        self.assertEqual(r, "z")
        _, r = self._run(K("abc") + [27] + K("dd") + [10],
                         multiline=False, allow_empty=True)
        self.assertEqual(r, "")

    def test_enter_submits_in_normal(self):
        _, r = self._run(K("abc") + [27, 13], multiline=True)
        self.assertEqual(r, "abc")

    def test_normal_editor_mode_esc_cancels(self):
        _, r = self._run([ord("a"), 27], multiline=True, editor_mode="normal")
        self.assertIsNone(r)

    def test_ctrl_j_newline_in_both_modes(self):
        _, r = self._run(K("a") + [10] + K("b") + [13], multiline=True)
        self.assertEqual(r, "a\nb")
        _, r = self._run(K("ab") + [27, 10, 13], multiline=True)
        self.assertEqual(r, "a\nb")

    def test_o_opens_line(self):
        _, r = self._run(K("ab") + [27] + K("oX") + [13], multiline=True)
        self.assertEqual(r, "ab\nX")

    def test_undo_through_loop(self):
        _, r = self._run(K("abc") + [27] + K("xu") + [13], multiline=True)
        self.assertEqual(r, "abc")
        d, _ = self._run(K("a") + [27] + K("uu") + K("i") + [13],
                         multiline=True)
        self.assertEqual(d.flashes[-2], "Already at oldest change")

    def test_redo_through_loop(self):
        _, r = self._run(K("abc") + [27, ord("x"), ord("u"), 18, 13],
                         multiline=True)
        self.assertEqual(r, "ab")

    def test_ctrl_r_in_insert_is_noop(self):
        with mock.patch.object(dash.curses, "keyname", return_value=b""):
            _, r = self._run(K("ab") + [18] + K("c") + [13], multiline=True)
        self.assertEqual(r, "abc")

    def test_redo_flash_at_newest(self):
        d, _ = self._run(K("a") + [27, 18] + K("i") + [13], multiline=True)
        self.assertEqual(d.flashes[-2], "Already at newest change")

    def test_jk_recall_history(self):
        _, r = self._run([27, ord("k"), 13], multiline=True,
                         history=["one", "two"])
        self.assertEqual(r, "two")
        _, r = self._run([27, ord("k"), ord("k"), 13], multiline=True,
                         history=["one", "two"])
        self.assertEqual(r, "one")
        _, r = self._run([27, ord("k"), ord("j"), ord("i"), ord("x"), 13],
                         multiline=True, history=["one", "two"])
        self.assertEqual(r, "x")

    def test_jk_with_text_does_not_recall(self):
        _, r = self._run(K("hi") + [27, ord("k"), 13], multiline=True,
                         history=["one"])
        self.assertEqual(r, "hi")

    def test_arrows_in_normal_mode(self):
        left = dash.curses.KEY_LEFT
        _, r = self._run(K("abc") + [27, left, ord("x"), 13], multiline=True)
        self.assertEqual(r, "ac")

    def test_delete_key_in_normal_is_undoable_x(self):
        _, r = self._run(
            K("abc") + [27, ord("0"), dash.curses.KEY_DC, ord("u"), 13],
            multiline=True,
        )
        self.assertEqual(r, "abc")

    def test_slash_popup_hidden_in_normal(self):
        d = _editor(K("/fo"))
        seen = []
        d._draw_editor = lambda *a, **k: seen.append(d._ac)
        d._getch = lambda it=iter(K("/fo") + [27, 13]): next(it)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            d._edit_text("P", multiline=True, complete_slash=True,
                         editor_mode="vim")
        self.assertIsNotNone(seen[3])
        self.assertIsNone(seen[4])

    def test_esc_plus_char_is_esc_then_char(self):
        d = _editor(K("abc") + [27, 13])
        d._read_escape_seq = lambda it=iter(["", "x"]): next(it)
        d._getch = lambda it=iter(K("abc") + [27, 13]): next(it)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            r = d._edit_text("P", multiline=True, editor_mode="vim")
        self.assertEqual(r, "abc")

    def test_redo_via_csi_u(self):
        d = _editor(K("abc") + [27, ord("x"), ord("u"), 27, 13])
        d._read_escape_seq = lambda it=iter(["", "[114;5u"]): next(it)
        d._getch = lambda it=iter(K("abc") + [27, ord("x"), ord("u"), 27, 13]): next(it)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            r = d._edit_text("P", multiline=True, editor_mode="vim")
        self.assertEqual(r, "ab")

    def test_normal_mode_ignores_unknown_and_flashes_help(self):
        d, r = self._run(K("a") + [27, ord("?"), 13], multiline=True)
        self.assertTrue(d.flashes[-1].startswith("Vim NORMAL mode"))

    def test_mode_tag_and_selection_passed_to_draw(self):
        d = _editor(K("abc") + [27] + K("v") + [13])
        calls = []
        d._draw_editor = lambda *a, **k: calls.append(k)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            d._edit_text("P", multiline=True, editor_mode="vim")
        self.assertEqual(calls[0]["mode_tag"], "INSERT")
        self.assertEqual(calls[-1]["mode_tag"], "VISUAL")
        self.assertEqual(calls[-1]["selection"], (2, 3))


class TestEditTextVimNormalModeSafety(unittest.TestCase):
    def _run(self, keys, seqs=(), **kw):
        d = _editor(keys)
        it = iter(seqs)
        d._read_escape_seq = lambda: next(it, "")
        kw.setdefault("editor_mode", "vim")
        kw.setdefault("multiline", True)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            return d._edit_text("P", **kw)

    def test_ctrl_w_in_normal_ignored(self):
        r = self._run([27, 23, ord("u"), 13], [""], initial="abc def")
        self.assertEqual(r, "abc def")

    def test_alt_backspace_in_normal_ignored(self):
        for seq in ("\x7f", "\x08", "<KEY_BACKSPACE>", "[27;2;127~", "[127;2u"):
            r = self._run([27, 27, ord("u"), 13], ["", seq], initial="abc def")
            self.assertEqual(r, "abc def", seq)

    def test_alt_backspace_in_insert_still_deletes_word(self):
        r = self._run([27, 13], ["\x7f"], initial="abc def")
        self.assertEqual(r, "abc")

    def test_shift_space_in_normal_is_l(self):
        r = self._run(K("abc") + [27, ord("0"), 27, ord("x"), 13], ["", "[32;2u"])
        self.assertEqual(r, "ac")

    def test_bare_csi_left_in_normal_is_h(self):
        keys = K("abc") + [27, 27, ord("x"), 13]
        via_arrow = self._run(keys, ["", "[D"])
        via_h = self._run(K("abc") + [27, ord("h"), ord("x"), 13], [""])
        self.assertEqual(via_arrow, "ac")
        self.assertEqual(via_arrow, via_h)

    def test_shift_space_in_insert_types_space(self):
        r = self._run(K("ab") + [27, 13], ["[32;2u"])
        self.assertEqual(r, "ab")

    def test_arrow_history_recall_is_undoable_in_normal(self):
        r = self._run([27, UP, ord("u"), 13], [""], history=["one"],
                      allow_empty=True)
        self.assertEqual(r, "")
        r = self._run([27, UP, DOWN, ord("u"), 13], [""], history=["one"],
                      allow_empty=True)
        self.assertEqual(r, "one")

    def test_insert_backspace_goes_through_engine(self):
        for bs in (127, dash.curses.KEY_BACKSPACE, 8):
            r = self._run(K("ab") + [27] + K("Axy") + [bs, 27] + K("j.") + [13])
            self.assertEqual(r, "abxx")

    def test_insert_backspace_session_is_one_undo(self):
        r = self._run([127, 27] + K("u") + [13], initial="xy")
        self.assertEqual(r, "xy")

    def test_insert_ctrl_w_goes_through_engine(self):
        r = self._run([23, 27] + K("u") + [13], initial="foo bar")
        self.assertEqual(r, "foo bar")
        r = self._run([23, 13], initial="foo bar")
        self.assertEqual(r, "foo")

    def test_enter_still_submits_in_every_mode(self):
        self.assertEqual(self._run(K("abc") + [13]), "abc")
        self.assertEqual(self._run(K("abc") + [27, 13]), "abc")
        self.assertEqual(self._run(K("abc") + [27, ord("v"), 13]), "abc")

    def test_visual_dot_through_loop(self):
        r = self._run(K("foo bar baz") + [27] + K("0wvld.") + [13])
        self.assertEqual(r, "foo baz")


class TestBatchedEscape(unittest.TestCase):
    def _run(self, keys, escapes, **kw):
        d = _editor([])
        queue = list(keys)
        esc = iter(escapes)

        def getch():
            return queue.pop(0)

        def read_seq():
            seq, codes = next(esc)
            d._esc_codes = list(codes)
            return seq

        d._getch = getch
        d._read_escape_seq = read_seq
        d.ungetch = mock.Mock(side_effect=lambda c: queue.insert(0, c))
        d.flush = mock.Mock()
        kw.setdefault("editor_mode", "vim")
        kw.setdefault("multiline", True)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"), \
                mock.patch.object(dash.curses, "ungetch", d.ungetch), \
                mock.patch.object(dash.curses, "flushinp", d.flush):
            return d, d._edit_text("P", **kw)

    def test_batched_normal_commands_after_esc(self):
        _, r = self._run([27, 13], [("0dw", [48, 100, 119])], initial="abc def")
        self.assertEqual(r, "def")

    def test_batched_double_esc_cancels_and_flushes(self):
        d, r = self._run([27], [("\x1b", [27]), ("", [])], initial="abc")
        self.assertIsNone(r)
        d.flush.assert_called()

    def test_batched_double_esc_with_confirm(self):
        d = None
        with mock.patch.object(dash.Dashboard, "_confirm", create=True,
                               return_value=True):
            d, r = self._run([27], [("\x1b", [27]), ("", [])], initial="abc",
                             confirm_cancel=True)
        self.assertIsNone(r)
        d.flush.assert_called()

    def test_normal_editor_double_esc_cancels(self):
        d, r = self._run(K("a") + [27], [("\x1b", [27])], editor_mode="normal")
        self.assertIsNone(r)
        d.flush.assert_called()

    def test_alt_left_sequence_unchanged(self):
        _, r = self._run([27, ord("X"), 13], [("[1;3D", [])], initial="abc def")
        self.assertEqual(r, "abc Xdef")

    def test_alt_backspace_sequence_unchanged(self):
        _, r = self._run([27, 13], [("\x7f", [127])], initial="abc def")
        self.assertEqual(r, "abc")

    def test_meta_b_is_alt_left_not_escape(self):
        # ⌥← as "ESC b" moves a word left and stays in INSERT
        _, r = self._run([27, ord("X"), 13], [("b", [98])], initial="abc def")
        self.assertEqual(r, "abc Xdef")

    def test_meta_f_is_alt_right_not_escape(self):
        # ⌥→ as "ESC f" moves a word right; a stray `f` would eat the next key
        _, r = self._run([27, 27, ord("X"), 13], [("b", [98]), ("f", [102])],
                         initial="abc def")
        self.assertEqual(r, "abc defX")

    def test_meta_b_in_normal_moves_instead_of_cancelling(self):
        d, r = self._run([27, 27, ord("i"), ord("X"), 13], [("", []), ("b", [98])],
                         initial="abc def")
        self.assertEqual(r, "abc Xdef")
        d.flush.assert_not_called()


class TestInputPromptIgnoresVim(unittest.TestCase):
    def _curses_patches(self):
        return (
            mock.patch.object(dash.curses, "curs_set"),
            mock.patch.object(dash.curses, "nonl"),
            mock.patch.object(dash.curses, "nl"),
            mock.patch.object(dash.curses, "mousemask"),
        )

    def _call(self, keys, fn):
        d = _editor(keys)
        p = self._curses_patches()
        with mock.patch.object(dash, "resolve_editor_mode", return_value="vim"), \
                p[0], p[1], p[2], p[3]:
            return fn(d)

    def test_input_prompt_uses_normal_editing_when_vim_pref_set(self):
        r = self._call(
            [27] + K("x") + [10],
            lambda d: d._input_prompt("Rename group", initial="abc"),
        )
        self.assertIsNone(r)

    def test_input_prompt_passes_editor_mode_normal(self):
        d = _editor([])
        d._edit_text = mock.Mock(return_value="ok")
        self.assertEqual(
            d._input_prompt("Rename", allow_empty=True, initial="z"), "ok")
        kwargs = d._edit_text.call_args.kwargs
        self.assertEqual(kwargs["editor_mode"], "normal")
        self.assertTrue(kwargs["allow_empty"])
        self.assertEqual(kwargs["initial"], "z")

    def test_multiline_editor_still_honours_vim_pref(self):
        r = self._call(
            K("abc") + [27, ord("x"), 13],
            lambda d: d._edit_text("P", multiline=True),
        )
        self.assertEqual(r, "ab")


if __name__ == "__main__":
    unittest.main()
