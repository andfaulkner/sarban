#!/usr/bin/env python3
"""Unit tests for prompt templates: storage, job-name replacement, Ctrl-T
insertion in the prompt editor, and the Settings wizard.

Run directly:  python3 tests/sb-agents/test_dash_prompt_templates.py
"""

import curses
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

TPL = {"name": "Review", "text": "Review the PR and fix every comment: ",
       "replacement": "Review PR"}


def _editor(keys):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d._paste_buf = None
    d._ac_expand = True
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 40
    d._read_escape_seq = lambda: ""
    d._pop_kitty_keys = lambda: None
    d._push_kitty_keys = lambda: None
    d._disable_mouse = lambda: None
    it = iter(keys)
    d._getch = lambda: next(it)
    return d


class TestTemplates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "t.json"
        patcher = mock.patch.dict(os.environ, {"SB_AGENTS_PROMPT_TEMPLATES": str(self.path)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_roundtrip_and_corrupt(self):
        self.assertEqual(dash.load_prompt_templates(), [])
        dash.save_prompt_templates([TPL])
        self.assertEqual(dash.load_prompt_templates(), [TPL])
        self.path.write_text("{nope")
        self.assertEqual(dash.load_prompt_templates(), [])

    def test_name_replacement(self):
        p = TPL["text"] + "https://x/pull/1"
        out = dash.apply_template_name(p, [TPL])
        self.assertEqual(dash.name_from_prompt(out), "Review PR https://x/pull/1")

    def test_name_replacement_keeps_category(self):
        out = dash.apply_template_name("[FIX] " + TPL["text"] + "abc", [TPL])
        self.assertEqual(dash.split_category(dash.name_from_prompt(out)),
                         ("FIX", "Review PR abc"))

    def test_no_match_or_no_replacement(self):
        self.assertEqual(dash.apply_template_name("hello", [TPL]), "hello")
        t = dict(TPL, replacement="")
        p = TPL["text"] + "x"
        self.assertEqual(dash.apply_template_name(p, [t]), p)

    def test_ctrl_t_inserts_template(self):
        d = _editor([20, ord("x"), 13])
        d._pick_prompt_template = lambda: TPL
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            out = d._edit_text("P", multiline=True, allow_templates=True,
                               editor_mode="normal")
        self.assertEqual(out, TPL["text"] + "x")

    def test_picker_shows_every_template(self):
        dash.save_prompt_templates([TPL, dict(TPL, name="Fix", text="Fix: ")])
        # Arrow down once past the "+ New template…" sentinel, then Enter
        d = _editor([curses.KEY_DOWN, 10])
        d.MODAL_MENUS = True
        d._paint_backdrop = lambda: None
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._pick_fetch_thread = None
        drawn = []
        d._safe_addstr = lambda y, x, t, a=0: drawn.append(t)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            got = d._pick_prompt_template()
        self.assertEqual(got["name"], "Review")
        self.assertTrue(any("Review" in t for t in drawn))
        self.assertTrue(any("Fix" in t for t in drawn))
        self.assertTrue(any("New template" in t for t in drawn))

    def test_picker_new_template_adds_and_inserts(self):
        """Picking '+ New template…' runs the wizard, saves, and returns it."""
        dash.save_prompt_templates([])
        new_tpl = {"name": "Bug", "text": "Fix this bug: ", "replacement": "Bug"}
        d = _editor([10])  # Enter on the sentinel (first row)
        d.MODAL_MENUS = True
        d._paint_backdrop = lambda: None
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._pick_fetch_thread = None
        d._safe_addstr = lambda y, x, t, a=0: None
        d._template_wizard = lambda tpl=None: new_tpl
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            got = d._pick_prompt_template()
        self.assertEqual(got, new_tpl)
        self.assertEqual(dash.load_prompt_templates(), [new_tpl])
        self.assertIn("Saved template", d.flash_msg)

    def test_picker_new_template_cancel_reopens(self):
        """Cancelling the wizard reopens the picker; Esc then exits."""
        dash.save_prompt_templates([TPL])
        wizard_calls = []
        d = _editor([10, 27])  # Enter on sentinel, then Esc to leave picker
        d.MODAL_MENUS = True
        d._paint_backdrop = lambda: None
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._pick_fetch_thread = None
        d._safe_addstr = lambda y, x, t, a=0: None
        d._read_escape_seq = lambda: ""

        def wizard(tpl=None):
            wizard_calls.append(1)
            return None

        d._template_wizard = wizard
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            got = d._pick_prompt_template()
        self.assertIsNone(got)
        self.assertEqual(len(wizard_calls), 1)

    def test_wizard_back_and_finish(self):
        d = _editor([])
        answers = iter(["Review", None, "Review", "text", "Rep"])
        d._edit_text = lambda *a, **k: next(answers)
        # step1 name, step2 Esc (back), step1 again, step2 text, step3 rep
        self.assertEqual(d._template_wizard(),
                         {"name": "Review", "text": "text", "replacement": "Rep"})

    def test_wizard_cancel_on_first_step(self):
        d = _editor([])
        d._edit_text = lambda *a, **k: None
        self.assertIsNone(d._template_wizard())


if __name__ == "__main__":
    unittest.main()
