#!/usr/bin/env python3
"""Unit tests for the Jobs tab "active" button (hides done jobs) in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_hide_done.py
"""

import importlib.util
import os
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

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.object(
    dash, "DASH_PREFS_FILE", Path(_tmp.name) / "prefs.json"
)


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp.cleanup()


def job(jid, state):
    return {"_id": jid, "state": state, "createdAt": "", "updatedAt": ""}


class Fake:
    _without_done = dash.Dashboard._without_done
    activity_map = {}
    sidecar = {"c": {"done": True}}
    hide_done = False


class HideDoneTests(unittest.TestCase):
    jobs = [job("a", "done"), job("b", "failed"), job("c", "failed")]

    def test_off_keeps_everything(self):
        f = Fake()
        self.assertEqual(f._without_done(self.jobs), self.jobs)

    def test_on_drops_only_jobs_marked_done(self):
        f = Fake()
        f.hide_done = True
        self.assertEqual([j["_id"] for j in f._without_done(self.jobs)], ["a", "b"])

    def test_on_hides_parent_of_done_chain(self):
        f = Fake()
        f.hide_done = True
        L = dash._helper.LAUNCHED_BY_KEY
        f.sidecar = {"s1": {"done": True, L: "p"}, "s2": {"done": True, L: "p"}}
        jobs = [job("p", "done"), {**job("s1", "done"), "name": "x Chain [1/2]"},
                {**job("s2", "done"), "name": "x Chain [2/2]"}]
        jobs[0]["name"] = "parent"
        self.assertEqual(f._without_done(jobs), [])
        f.sidecar["s2"] = {L: "p"}
        self.assertEqual([j["_id"] for j in f._without_done(jobs)], ["p", "s2"])

    def test_toggle_flash_says_what_is_listed(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.hide_done = False
        d._cursor_row_id = lambda: None
        d._rebuild_rows = lambda: None
        d._action_toggle_hide_done()
        self.assertEqual(d.flash_msg, "Active jobs only (done hidden)")
        d._action_toggle_hide_done()
        self.assertEqual(d.flash_msg, "All jobs (done shown)")

    def test_pref_round_trip(self):
        self.assertFalse(dash._load_hide_done())
        dash._save_hide_done(True)
        self.assertTrue(dash._load_hide_done())
        dash._save_hide_done(False)
        self.assertFalse(dash._load_hide_done())


class ButtonLabelTests(unittest.TestCase):
    """A short chip, "active", lit while done jobs are hidden."""

    def view_row(self, hide_done, focus=None):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.hide_done = hide_done
        d.prioritize = False  # its chip fits too, folded: keep it unlit
        d._view_focus = focus
        cells = []
        d._safe_addstr = lambda y, x, text, attr=0: cells.append((y, x, text, attr))
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_view_block(100, "date", "none")
        row = [" "] * 100
        for y, x, text, _ in cells:
            if y == dash.VIEW_Y:
                row[x:x + len(text)] = text
        return "".join(row), cells, d

    def test_label_is_short_and_fixed(self):
        for hide_done in (False, True):
            row = self.view_row(hide_done)[0]
            self.assertIn("│ group: none g │ │ active │", row)
            self.assertNotIn("done", row)

    def test_highlighted_only_while_hiding(self):
        on = dash.curses.A_REVERSE | dash.curses.A_BOLD
        _, cells, _ = self.view_row(True)
        self.assertIn((dash.VIEW_Y, " active ", on),
                      [(y, t, a) for y, _, t, a in cells])
        _, cells, _ = self.view_row(False)
        self.assertFalse([c for c in cells if c[0] == dash.VIEW_Y and c[3] == on])

    def test_click_span_covers_the_whole_box(self):
        row, _, d = self.view_row(True)
        x0, x1, action = d._view_items[2]
        self.assertEqual(action, "_action_toggle_hide_done")
        self.assertEqual(row[x0:x1], "│ active │")


if __name__ == "__main__":
    unittest.main()
