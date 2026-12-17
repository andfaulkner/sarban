"""`y` in the project-path modal copies the path."""
import curses
import importlib.util
import os
import sys
import unittest
from unittest import mock

from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


class ProjectPathCopy(unittest.TestCase):
    def run_modal(self, keys, ok=True):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.MENU_MAX_COLS = 80
        d._project_dir = lambda: "/x/ai-tools/sarban"
        puts = []
        d._menu_frame = lambda rows, cols: (
            7, 60, lambda y, x, t, a=0: puts.append(t))
        it = iter(keys)
        d._getch = lambda: next(it)
        with mock.patch.object(curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_copy_to_clipboard",
                                  return_value=ok) as cp:
            d._show_project_path()
        return cp, puts

    def test_y_copies_and_stays_open(self):
        cp, puts = self.run_modal([ord("y"), ord("q")])
        cp.assert_called_once_with("/x/ai-tools/sarban")
        self.assertIn(" Copied", puts)

    def test_failure_is_shown(self):
        _cp, puts = self.run_modal([ord("y"), ord("q")], ok=False)
        self.assertTrue(any("Copy failed" in p for p in puts))


if __name__ == "__main__":
    unittest.main()
