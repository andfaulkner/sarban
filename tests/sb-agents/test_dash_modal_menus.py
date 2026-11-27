#!/usr/bin/env python3
"""Submenus open as a framed box over the live dashboard (not full screen).

Covers _menu_frame / _menu_mouse, a converted picker (_pick_mode), the
fuzzy picker default and the confirm dialog, plus the
SB_AGENTS_MODAL_MENUS=0 opt-out.

Run directly:  python3 tests/sb-agents/test_dash_modal_menus.py
"""

import curses
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

H, W = 40, 100


def make(keys):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (H, W)
    d.draws = 0

    def draw(flush=True):
        d.draws += 1

    d.draw = draw
    d._read_escape_seq = lambda: ""
    it = iter(keys)
    d._getch = lambda: next(it)
    d.flash_msg = ""
    return d


def texts(d):
    return [(c.args[0], c.args[1], c.args[2]) for c in d.scr.addnstr.call_args_list]


class FrameTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)

    def test_box_is_centred_and_dashboard_is_painted_first(self):
        d = make([])
        h, w, put = d._menu_frame(rows=10, cols=60)
        self.assertEqual(d.draws, 1)
        d.scr.erase.assert_not_called()
        oy, ox, bh, bw = d._modal_box
        self.assertEqual((bh, bw), (10, 60))
        self.assertEqual((oy, ox), ((H - 10) // 2, (W - 60) // 2))
        self.assertEqual((h, w), (8, 58))

    def test_put_is_offset_and_clipped_to_the_box(self):
        d = make([])
        _, w, put = d._menu_frame(rows=10, cols=60)
        d.scr.addnstr.reset_mock()
        put(0, 0, "x" * 200)
        put(99, 0, "below the box")
        (y, x, text), = texts(d)
        oy, ox, _, _ = d._modal_box
        self.assertEqual((y, x), (oy + 1, ox + 1))
        self.assertEqual(len(text), w)

    def test_mouse_is_relative_to_the_box(self):
        d = make([])
        d._menu_frame(rows=10, cols=60)
        oy, ox, _, _ = d._modal_box
        click = (0, ox + 1 + 3, oy + 1 + 2, 0, curses.BUTTON1_CLICKED)
        with mock.patch.object(dash.curses, "getmouse", return_value=click):
            _, mx, my, _, _ = d._menu_mouse()
        self.assertEqual((mx, my), (3, 2))

    def test_opt_out_is_full_screen(self):
        d = make([])
        with mock.patch.object(dash.Dashboard, "MODAL_MENUS", False):
            h, w, put = d._menu_frame(rows=10, cols=60)
        self.assertEqual((h, w), (H, W))
        d.scr.erase.assert_called()
        self.assertEqual(d.draws, 0)
        self.assertIsNone(d._modal_box)


class MenuTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)

    def test_pick_mode_draws_inside_the_box_and_keeps_the_dashboard(self):
        d = make([10])
        picked = []
        d._pick_mode(
            " Pick", [("a", False), ("b", False)], {"a": "first", "b": "second"},
            "a", picked.append, lambda m: None, "hint",
        )
        self.assertEqual(picked, ["a"])
        self.assertGreaterEqual(d.draws, 1)
        d.scr.erase.assert_not_called()
        oy, ox, bh, bw = d._modal_box
        for y, x, t in texts(d):
            if t.strip() and not set(t) <= set("┌┐└┘─│ "):
                self.assertTrue(oy < y < oy + bh - 1 and ox < x < ox + bw - 1, (y, x, t))

    def test_pick_mode_click_uses_box_coordinates(self):
        d = make([curses.KEY_MOUSE])
        picked = []
        # first draw to learn where the box is, then click the second row
        d._menu_frame()
        oy, ox, _, _ = d._modal_box
        events = iter([(0, ox + 5, oy + 1 + 4, 0, curses.BUTTON1_CLICKED)])
        with mock.patch.object(dash.curses, "getmouse", side_effect=lambda: next(events)):
            d._pick_mode(
                " Pick", [("a", False), ("b", False)], {"a": "x", "b": "y"},
                "a", picked.append, lambda m: None, "hint",
            )
        self.assertEqual(picked, ["b"])

    def test_fuzzy_pick_is_modal_by_default(self):
        d = make([10])
        d._is_wheel_down = lambda b: False
        choice = d._fuzzy_pick("T", ["one", "two"], lambda i: i, lambda i: i)
        self.assertEqual(choice, "one")
        self.assertIsNotNone(d._modal_box)
        d.scr.erase.assert_not_called()

    def test_confirm_keeps_the_dashboard(self):
        d = make([ord("y")])
        self.assertTrue(d._confirm("Sure?", ["a thing"]))
        self.assertGreaterEqual(d.draws, 1)
        d.scr.erase.assert_not_called()

    def test_backdrop_failure_falls_back_to_blank(self):
        d = make([ord("n")])

        def boom(flush=True):
            raise RuntimeError("half built")

        d.draw = boom
        self.assertFalse(d._confirm("Sure?", ["x"]))
        d.scr.erase.assert_called()


if __name__ == "__main__":
    unittest.main()
