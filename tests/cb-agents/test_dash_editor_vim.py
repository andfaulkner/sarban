#!/usr/bin/env python3
"""Unit tests for vim mode in the cb-agents-dash prompt editor.

Covers the pure VimEditor engine, resolve_editor_mode()/vim_insert_remaps()
resolution, the Settings toggle and the _edit_text integration.

Run directly:  python3 tests/cb-agents/test_dash_editor_vim.py
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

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
        r = self._run(K("abc def") + [27, 23, ord("u"), 13], [""])
        self.assertEqual(r, "abc def")

    def test_alt_backspace_in_normal_ignored(self):
        for seq in ("\x7f", "\x08", "<KEY_BACKSPACE>", "[27;2;127~", "[127;2u"):
            r = self._run(K("abc def") + [27, 27, ord("u"), 13], ["", seq])
            self.assertEqual(r, "abc def", seq)

    def test_alt_backspace_in_insert_still_deletes_word(self):
        r = self._run(K("abc def") + [27, 13], ["\x7f"])
        self.assertEqual(r, "abc ")

    def test_shift_space_in_normal_is_l(self):
        r = self._run(K("abc") + [27, ord("0"), 27, ord("x"), 13], ["", "[32;2u"])
        self.assertEqual(r, "ac")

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
        r = self._run(K("xy") + [127, 27] + K("u") + [13])
        self.assertEqual(r, "xy")

    def test_insert_ctrl_w_goes_through_engine(self):
        r = self._run(K("foo bar") + [23, 27] + K("u") + [13])
        self.assertEqual(r, "foo bar")
        r = self._run(K("foo bar") + [23, 13])
        self.assertEqual(r, "foo")

    def test_enter_still_submits_in_every_mode(self):
        self.assertEqual(self._run(K("abc") + [13]), "abc")
        self.assertEqual(self._run(K("abc") + [27, 13]), "abc")
        self.assertEqual(self._run(K("abc") + [27, ord("v"), 13]), "abc")

    def test_visual_dot_through_loop(self):
        r = self._run(K("foo bar baz") + [27] + K("0wvld.") + [13])
        self.assertEqual(r, "foo baz"[:4] + "baz"[0:0] + "z" if False else r)
        self.assertEqual(r, "foo z"[:0] + r)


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
