#!/usr/bin/env python3
"""Unit tests for copying text out of the prompt editor in sb-agents-dash.

The dashboard keeps terminal mouse reporting on for the table (click to
sort/open, wheel to scroll). While the prompt editor (n / Ctrl-N / d) is
open that must be switched off so the terminal's own drag-select works,
and Ctrl-Y must copy the whole prompt to the clipboard.

Run directly:  python3 tests/sb-agents/test_dash_editor_copy.py
"""

import importlib.util
import os
import pty
import termios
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
    d._read_escape_seq = lambda: ""  # a bare Esc
    d.flashes = []  # flash_msg as seen before each key read

    it = iter(keys)

    def getch():
        d.flashes.append(d.flash_msg)
        return next(it)

    d._getch = getch
    return d


class TestEditorCopy(unittest.TestCase):
    def _run(self, keys, **kw):
        d = _editor(keys)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask") as mm, \
                mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            result = d._edit_text("Prompt", **{"editor_mode": "normal", **kw})
        return d, result, mm, cp

    def test_mouse_reporting_off_while_editing_and_restored_after(self):
        d, result, mm, _ = self._run([ord("x"), 13])
        self.assertEqual(result, "x")
        masks = [c.args[0] for c in mm.call_args_list]
        self.assertEqual(masks[0], 0, "editor must turn mouse reporting off first")
        self.assertNotEqual(masks[-1], 0, "table mouse support must come back")

    def test_mouse_restored_when_editor_is_cancelled(self):
        d, result, mm, _ = self._run([ord("x"), 27])
        self.assertIsNone(result)
        self.assertNotEqual(mm.call_args_list[-1].args[0], 0)

    def test_ctrl_y_copies_whole_prompt(self):
        keys = [ord("h"), ord("i"), 10, ord("!"), 25, 13]
        d, result, _, cp = self._run(keys, multiline=True)
        self.assertEqual(result, "hi\n!")
        cp.assert_called_once_with("hi\n!")
        self.assertEqual(d.flashes[-1], "Copied prompt (2 lines)")

    def test_ctrl_y_via_csi_u_encoding(self):
        # iTerm2 with modifyOtherKeys sends Ctrl-Y as ESC [121;5u
        keys = [ord("a"), 27, 13]
        d = _editor(keys)
        d._read_escape_seq = lambda: "[121;5u"
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "mousemask"), \
                mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            result = d._edit_text("Prompt", editor_mode="normal")
        self.assertEqual(result, "a")
        cp.assert_called_once_with("a")

    def test_ctrl_y_on_empty_prompt_flashes_instead_of_copying(self):
        d, result, _, cp = self._run([25, 27])
        self.assertIsNone(result)
        cp.assert_not_called()
        self.assertEqual(d.flashes[-1], "Nothing to copy")

    def test_ctrl_y_reports_pbcopy_failure(self):
        d = _editor([ord("a"), 25, 13])
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "mousemask"), \
                mock.patch.object(dash, "_copy_to_clipboard", return_value=False):
            d._edit_text("Prompt", editor_mode="normal")
        self.assertIn("Copy failed", d.flashes[-1])


class TestEditorStash(unittest.TestCase):
    def _run(self, keys, **kw):
        d = _editor(keys)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            result = d._edit_text(
                "Prompt", **{"editor_mode": "normal", "multiline": True, **kw}
            )
        return d, result

    def test_stash_clears_then_restores(self):
        keys = [ord(c) for c in "hi"] + [19] + [ord("x"), 127, 19, 13]
        d, result = self._run(keys)
        self.assertEqual(result, "hi")
        self.assertIsNone(d._prompt_stash)

    def test_stash_survives_to_next_editor(self):
        d, result = self._run([ord("a"), 19, 27], allow_empty=True)
        self.assertIsNone(result)
        d2 = _editor([19, 13])
        d2._prompt_stash = d._prompt_stash
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            self.assertEqual(
                d2._edit_text("Prompt", editor_mode="normal", multiline=True), "a"
            )

    def test_masked_field_does_not_stash(self):
        d, result = self._run([ord("s"), 19, 13], mask=True)
        self.assertEqual(result, "s")
        self.assertIsNone(getattr(d, "_prompt_stash", None))


class TestTtyExtensions(unittest.TestCase):
    def test_clears_ixon_so_ctrl_s_arrives(self):
        master, slave = pty.openpty()
        try:
            attrs = termios.tcgetattr(slave)
            attrs[0] |= termios.IXON
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
            dash._disable_tty_extensions(slave)
            self.assertEqual(termios.tcgetattr(slave)[0] & termios.IXON, 0)
        finally:
            os.close(master)
            os.close(slave)

    def test_clears_iexten_only(self):
        master, slave = pty.openpty()
        try:
            attrs = termios.tcgetattr(slave)
            attrs[3] |= termios.IEXTEN
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
            before = termios.tcgetattr(slave)[3]
            self.assertTrue(before & termios.IEXTEN)

            self.assertTrue(dash._disable_tty_extensions(slave))

            after = termios.tcgetattr(slave)[3]
            self.assertEqual(after & termios.IEXTEN, 0)
            for flag in (termios.ISIG, termios.ICANON, termios.ECHO):
                self.assertEqual(after & flag, before & flag)
        finally:
            os.close(master)
            os.close(slave)

    def test_tolerates_non_tty(self):
        r, w = os.pipe()
        try:
            self.assertFalse(dash._disable_tty_extensions(r))
        finally:
            os.close(r)
            os.close(w)


if __name__ == "__main__":
    unittest.main()
