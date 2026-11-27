#!/usr/bin/env python3
"""Unit tests for non-ASCII text in the sb-agents-dash prompt editor.

The terminal hands curses UTF-8 one byte at a time. The editor must put
those bytes back together so pasted or typed emoji, accents and curly
quotes survive, and lay them out by display column (emoji are two
columns wide) so the cursor stays on the right character.

Run directly:  python3 tests/sb-agents/test_dash_editor_unicode.py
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


def _editor(keys):
    """A Dashboard shell whose _getch replays `keys` (no real curses)."""
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d._paste_buf = None
    d._ac_expand = True
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 40
    d._read_escape_seq = lambda: ""
    it = iter(keys)
    d._getch = lambda: next(it)
    return d


def _run(d, **kw):
    with mock.patch.object(dash.curses, "curs_set"), \
            mock.patch.object(dash.curses, "nonl"), \
            mock.patch.object(dash.curses, "nl"), \
            mock.patch.object(dash.curses, "mousemask"):
        return d._edit_text("Prompt", **{"editor_mode": "normal", **kw})


class FakeScreen:
    """Replays bytes through getch the way a real tty burst would."""

    def __init__(self, data):
        self.bytes = list(data)

    def getch(self):
        return self.bytes.pop(0) if self.bytes else -1

    def nodelay(self, flag):
        pass

    def timeout(self, ms):
        pass


class TestPasteDecoding(unittest.TestCase):
    def _paste(self, text, keys_after=(13,), **kw):
        d = _editor([27, *keys_after])
        d._read_escape_seq = lambda: dash._PASTE_SEQ
        d._paste_buf = text
        return _run(d, **kw)

    def test_pasted_emoji_is_kept(self):
        self.assertEqual(self._paste("ship it 🚀"), "ship it 🚀")

    def test_pasted_accents_and_curly_quotes_are_kept(self):
        self.assertEqual(self._paste("café “quoted” – dash"), "café “quoted” – dash")

    def test_zwj_emoji_sequence_is_kept_intact(self):
        family = "👨‍👩‍👧"
        self.assertEqual(self._paste(family), family)

    def test_control_characters_are_still_dropped(self):
        self.assertEqual(self._paste("a\x07b\x1bc\td"), "abcd")

    def test_multiline_paste_keeps_newlines_and_emoji(self):
        d = _editor([27, 13])
        d._read_escape_seq = lambda: dash._PASTE_SEQ
        d._paste_buf = "one 🚀\r\ntwo ✅"
        self.assertEqual(_run(d, multiline=True), "one 🚀\ntwo ✅")

    def test_read_escape_seq_reassembles_utf8_bytes(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d._paste_buf = None
        d.scr = FakeScreen(b"[200~hi \xf0\x9f\x9a\x80\x1b[201~")
        self.assertEqual(d._read_escape_seq(), dash._PASTE_SEQ)
        self.assertEqual(d._paste_buf, "hi 🚀")

    def test_drain_paste_reassembles_utf8_split_across_reads(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d._paste_buf = None
        # Only the first two bytes of the rocket arrive in the first burst.
        d.scr = FakeScreen(b"[200~\xf0\x9f")
        drain_bytes = list(b"\x9a\x80 ok\x1b[201~")
        orig_drain = d._drain_paste

        def drain():
            d.scr.bytes = drain_bytes
            orig_drain()

        d._drain_paste = drain
        self.assertEqual(d._read_escape_seq(), dash._PASTE_SEQ)
        self.assertEqual(d._paste_buf, "🚀 ok")


class TestTypedUnicode(unittest.TestCase):
    def test_typed_emoji_bytes_become_one_character(self):
        keys = [ord("a"), *b"\xf0\x9f\x9a\x80", ord("b"), 13]
        self.assertEqual(_run(_editor(keys)), "a🚀b")

    def test_typed_accent_bytes_become_one_character(self):
        keys = [*b"caf\xc3\xa9", 13]
        self.assertEqual(_run(_editor(keys)), "café")

    def test_backspace_removes_whole_emoji(self):
        keys = [ord("a"), *b"\xf0\x9f\x9a\x80", 127, 13]
        self.assertEqual(_run(_editor(keys)), "a")

    def test_incomplete_sequence_is_dropped(self):
        keys = [ord("a"), 0xF0, -1, ord("b"), 13]
        self.assertEqual(_run(_editor(keys)), "ab")


class TestDisplayWidth(unittest.TestCase):
    def test_widths(self):
        self.assertEqual(dash.display_width("abc"), 3)
        self.assertEqual(dash.display_width("🚀"), 2)
        self.assertEqual(dash.display_width("café"), 4)
        self.assertEqual(dash.display_width("👨‍👩‍👧"), 6)
        self.assertEqual(dash.display_width("✅️"), 2)

    def test_wrap_cuts_by_columns_not_characters(self):
        # 🚀🚀🚀 is 6 columns; width 5 fits two.
        segs = dash.wrap_segments("🚀🚀🚀", 5)
        self.assertEqual(segs, [(0, 2, False), (2, 3, True)])

    def test_wrap_ascii_unchanged(self):
        self.assertEqual(
            dash.wrap_segments("hello world", 6),
            [(0, 6, False), (6, 11, True)],
        )

    def test_cursor_col_counts_columns(self):
        segs_buf = "🚀a"
        segs = dash.wrap_segments(segs_buf, 40)
        self.assertEqual(dash.cursor_rowcol(segs_buf, segs, 1), (0, 2))
        self.assertEqual(dash.cursor_rowcol(segs_buf, segs, 2), (0, 3))

    def test_visual_down_keeps_display_column(self):
        buf = "🚀🚀x\nabcdef"
        # cursor after the two rockets (offset 2, column 4); line 2 starts at 4
        self.assertEqual(dash.visual_down(buf, 2, 40), 4 + 4)


if __name__ == "__main__":
    unittest.main()
