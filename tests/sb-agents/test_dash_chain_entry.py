#!/usr/bin/env python3
"""Unit tests for the chain launcher entry points in sb-agents-dash: the H key,
the "Chain launcher…" menu entry (. menu on every row kind, the ≡ menu and the
empty-space right-click menu), the ⛓ chains chip on the view block and its
click path, and the Help text.

Run directly:  python3 tests/sb-agents/test_dash_chain_entry.py
"""

import curses
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_jira as tj  # noqa: E402

dash = tj.dash
LABEL = "Chain launcher…"


def entry(entries):
    return [e for e in entries if e[0] == LABEL]


class MenuEntryTests(unittest.TestCase):
    def check(self, entries):
        found = entry(entries)
        self.assertEqual(len(found), 1, [e[0] for e in entries])
        self.assertEqual(found[0][1:], ("H", "_action_chain_launcher", ()))
        self.assertTrue(callable(getattr(dash.Dashboard, found[0][2])))

    def test_no_row(self):
        self.check(dash.job_action_entries(None, 0))

    def test_job_row(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "running"}
        self.check(dash.job_action_entries(row, 0))

    def test_group_header_rows(self):
        plain = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "name": "g"}
        with_pr = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "jobgroup:pr:u",
                   "group_id": "pr:u", "pr_url": "u", "name": "MC#1"}
        self.check(dash.job_action_entries(plain, 0))
        self.check(dash.job_action_entries(with_pr, 0))

    def test_global_entries_on_jobs_tab(self):
        self.check(dash.global_action_entries(dash.TAB_JOBS, False))
        self.check(dash.global_action_entries(
            dash.TAB_JOBS, False, panel={"shift_tab": True}))

    def test_no_old_label_left(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "running"}
        for entries in (dash.job_action_entries(None, 0),
                        dash.job_action_entries(row, 0),
                        dash.global_action_entries(dash.TAB_JOBS, False)):
            self.assertNotIn("Run a chain file…", [e[0] for e in entries])


class GlobalMenuTests(unittest.TestCase):
    def picked(self, d, trigger):
        d._fuzzy_pick = mock.Mock(return_value=None)
        d._all_projects = lambda: False
        trigger(d)
        d._fuzzy_pick.assert_called_once()
        return d._fuzzy_pick.call_args.args[1]

    def test_burger_menu_lists_it(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        entries = self.picked(d, lambda d: d._global_menu())
        self.assertEqual(len(entry(entries)), 1)

    def test_empty_space_right_click_lists_it(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.rows = []
        entries = self.picked(
            d, lambda d: d._right_click(5, d._layout().rows_y + 1))
        self.assertEqual(len(entry(entries)), 1)

    def test_chosen_entry_runs_the_launcher(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._all_projects = lambda: False
        d._action_chain_launcher = mock.Mock()
        d._fuzzy_pick = mock.Mock(
            side_effect=lambda title, entries, *a, **k: entry(entries)[0])
        d._global_menu()
        d._action_chain_launcher.assert_called_once_with()


def draw_jobs(w=120):
    d = tj.make_dash(tab=dash.TAB_JOBS)
    d.scr.getmaxyx.return_value = (40, w)
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return d


class ChipTests(unittest.TestCase):
    """The ⛓ chains chip lives in the view block (beside prioritized)."""

    def test_chip_in_view_items(self):
        d = draw_jobs()
        actions = [a for _, _, a in d._view_items]
        self.assertIn("_action_chain_launcher", actions)

    def test_chip_not_in_topbar(self):
        d = draw_jobs()
        actions = [a for _, _, a in d._topbar_items]
        self.assertNotIn("_action_chain_launcher", actions)

    def test_click_on_chip_opens_the_launcher(self):
        d = draw_jobs()
        d._action_chain_launcher = mock.Mock()
        x0, x1, _ = next(i for i in d._view_items if i[2] == "_action_chain_launcher")
        d._on_mouse(x0 + 1, dash.VIEW_Y, curses.BUTTON1_CLICKED)
        d._action_chain_launcher.assert_called_once_with()

    def test_keyboard_enter_on_chip_opens_it(self):
        d = draw_jobs()
        d._action_chain_launcher = mock.Mock()
        d._view_focus = [a for _, _, a in d._view_items].index("_action_chain_launcher")
        d._handle_key(10)
        d._action_chain_launcher.assert_called_once_with()

    def test_chip_dropped_on_a_narrow_row(self):
        d = draw_jobs(w=60)
        actions = [a for _, _, a in d._view_items]
        self.assertNotIn("_action_chain_launcher", actions)

    def test_chains_span_always_none(self):
        d = draw_jobs()
        self.assertIsNone(d._chains_span)

    def test_flat_span_always_none(self):
        d = draw_jobs()
        self.assertIsNone(d._flat_span)


class KeyAndHelpTests(unittest.TestCase):
    def test_H_opens_the_launcher(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._action_chain_launcher = mock.Mock()
        d._action_run_chain = mock.Mock()
        d._handle_key(ord("H"))
        d._action_chain_launcher.assert_called_once_with()
        d._action_run_chain.assert_not_called()

    def test_old_alias_still_opens_it(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._action_chain_launcher = mock.Mock()
        d._action_run_chain()
        d._action_chain_launcher.assert_called_once_with()

    def test_help_text_describes_the_launcher(self):
        rows = [(k, t) for _, items in dash.Dashboard.HELP_SECTIONS for k, t in items]
        h = [t for k, t in rows if k == "H"]
        self.assertEqual(len(h), 1)
        self.assertIn("Chain launcher", h[0])
        self.assertIn("chains chip", h[0])
        self.assertNotIn("Run a chain file", "".join(t for _, t in rows))


if __name__ == "__main__":
    unittest.main()
