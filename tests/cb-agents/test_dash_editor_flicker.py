#!/usr/bin/env python3
"""Unit tests for flicker-free repaints of the cb-agents-dash prompt editor.

The editor repaints the dashboard underneath itself on every keystroke. If
that repaint flushed to the terminal, the job rows under the editor box
would flash before the box was painted over them. The dashboard repaint
must therefore be deferred so the editor issues the only refresh.

Run directly:  python3 tests/cb-agents/test_dash_editor_flicker.py
"""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _editor_shell():
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.MagicMock()
    d.scr.getmaxyx.return_value = (40, 120)
    d.draw = mock.Mock(side_effect=lambda flush=True: None)
    d._safe_addstr = lambda *a, **k: None
    d._editor_width = lambda: 100
    d._arg_hint_ghost = lambda buf: ""
    d._ac = None
    return d


class TestEditorRefreshCount(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(dash.curses, "color_pair", return_value=0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_draw_editor_refreshes_screen_once(self):
        d = _editor_shell()
        d._draw_editor("Prompt", "hello", 5, True, "hint")
        self.assertEqual(d.scr.refresh.call_count, 1)
        d.draw.assert_called_once_with(flush=False)

    def test_draw_editor_single_line_refreshes_screen_once(self):
        d = _editor_shell()
        d._draw_editor("Prompt", "hello", 5, False, "hint")
        self.assertEqual(d.scr.refresh.call_count, 1)
        d.draw.assert_called_once_with(flush=False)


class TestDrawFlush(unittest.TestCase):
    def test_draw_without_flush_does_not_refresh(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (5, 30)
        d._safe_addstr = lambda *a, **k: None
        d.draw(flush=False)
        d.scr.refresh.assert_not_called()
        d.draw()
        d.scr.refresh.assert_called_once()


if __name__ == "__main__":
    unittest.main()
