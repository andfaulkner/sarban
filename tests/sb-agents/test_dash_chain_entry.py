#!/usr/bin/env python3
"""Unit tests for the chain launcher entry points in sb-agents-dash: the H key,
the "Chain launcher…" menu entry (. menu on every row kind, the ≡ menu and the
empty-space right-click menu), the ⛓ Chains button beside ≡ on the Models row
and its click path, the ⛓ chains filter chip above the table, and the Help text.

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


class ButtonTests(unittest.TestCase):
    """The ⛓ Chains button (chain launcher) sits left of ≡ on the Models row."""

    def test_button_in_topbar_items(self):
        d = draw_jobs()
        x0, x1, _ = next(
            i for i in d._topbar_items if i[2] == "_action_chain_launcher")
        self.assertEqual((x0, x1), d._chains_span)
        self.assertEqual(x1 - x0, dash.display_width(dash.Dashboard.CHAINS_LABEL))

    def test_button_is_drawn_on_the_models_row(self):
        d = draw_jobs()
        drawn = [(c.args[0], c.args[1], c.args[2])
                 for c in d.scr.addnstr.call_args_list]
        self.assertIn(
            (dash.MODELS_Y, d._chains_span[0], dash.Dashboard.CHAINS_LABEL), drawn)

    def test_button_sits_just_left_of_the_menu(self):
        d = draw_jobs()
        self.assertEqual(d._chains_span[1] + 1, d._menu_span[0])
        actions = [a for _, _, a in d._topbar_items]
        self.assertEqual(actions[-2:], ["_action_chain_launcher", "_global_menu"])

    def test_click_opens_the_launcher(self):
        d = draw_jobs()
        d._action_chain_launcher = mock.Mock()
        d._on_mouse(d._chains_span[0] + 1, dash.MODELS_Y, curses.BUTTON1_CLICKED)
        d._action_chain_launcher.assert_called_once_with()

    def test_keyboard_enter_on_the_button_opens_it(self):
        d = draw_jobs()
        d._action_chain_launcher = mock.Mock()
        d._topbar_focus = [a for _, _, a in d._topbar_items].index(
            "_action_chain_launcher")
        d._handle_key(10)
        d._action_chain_launcher.assert_called_once_with()

    def test_focused_buttons_redraw_their_whole_label_filled(self):
        # The focus highlight used to read the label back with instr(), which
        # counts bytes, so labels with ⛓ / ≡ came back short and unfilled.
        for action, label in (
            ("_action_chain_launcher", dash.Dashboard.CHAINS_LABEL),
            ("_global_menu", dash.Dashboard.MENU_LABEL),
        ):
            with self.subTest(action=action):
                d = draw_jobs()
                d._topbar_focus = [a for _, _, a in d._topbar_items].index(action)
                d.scr.addnstr.reset_mock()
                d.scr.instr.reset_mock()
                with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                        mock.patch.object(dash, "_get_effort", return_value=[]), \
                        mock.patch.object(dash, "_get_rate_limits", return_value=[]):
                    d.draw()
                x0 = next(i[0] for i in d._topbar_items if i[2] == action)
                filled = curses.A_REVERSE | curses.A_BOLD
                drawn = [(c.args[0], c.args[1], c.args[2], c.args[-1])
                         for c in d.scr.addnstr.call_args_list]
                self.assertIn((dash.MODELS_Y, x0, label, filled), drawn)
                d.scr.instr.assert_not_called()

    def test_button_dropped_on_a_narrow_row(self):
        d = draw_jobs(w=30)
        self.assertNotIn(
            "_action_chain_launcher", [a for _, _, a in d._topbar_items])
        self.assertIsNone(d._chains_span)

    def test_other_tabs_have_no_button(self):
        d = tj.make_dash(tab=dash.TAB_PRS)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d.draw()
        self.assertIsNone(d._chains_span)


class ChainsFilterChipTests(unittest.TestCase):
    """The ⛓ chains chip above the table turns the chains-only view on/off."""

    def test_chip_is_the_filter_not_the_launcher(self):
        d = draw_jobs()
        actions = [a for _, _, a in d._view_items]
        self.assertIn("_action_toggle_only_chains", actions)
        self.assertNotIn("_action_chain_launcher", actions)

    def test_click_on_chip_toggles_the_filter(self):
        d = draw_jobs()
        d._action_toggle_only_chains = mock.Mock()
        d._action_chain_launcher = mock.Mock()
        x0, _, _ = next(
            i for i in d._view_items if i[2] == "_action_toggle_only_chains")
        d._on_mouse(x0 + 1, dash.VIEW_Y, curses.BUTTON1_CLICKED)
        d._action_toggle_only_chains.assert_called_once_with()
        d._action_chain_launcher.assert_not_called()

    def test_keyboard_enter_on_chip_toggles_it(self):
        d = draw_jobs()
        d._action_toggle_only_chains = mock.Mock()
        d._view_focus = [a for _, _, a in d._view_items].index(
            "_action_toggle_only_chains")
        d._handle_key(10)
        d._action_toggle_only_chains.assert_called_once_with()

    def test_chip_is_lit_while_on(self):
        def chip_attrs(d):
            # At 120 columns the chip is folded to its emoji, which curses
            # holds as blank cells: read every write inside the box.
            x0, x1, _ = next(
                i for i in d._view_items if i[2] == "_action_toggle_only_chains")
            return [c.args[4] for c in d.scr.addnstr.call_args_list
                    if c.args[0] == dash.VIEW_Y and x0 < c.args[1] < x1 - 1]
        off = draw_jobs()
        self.assertTrue(chip_attrs(off))
        self.assertFalse(any(a & curses.A_REVERSE for a in chip_attrs(off)))
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.only_chains = True
        d.scr.getmaxyx.return_value = (40, 120)
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        self.assertTrue(any(a & curses.A_REVERSE for a in chip_attrs(d)))

    def test_filter_keeps_only_chain_jobs_and_their_parents(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.only_chains = True
        d.sidecar = {"s1": {dash._helper.LAUNCHED_BY_KEY: "parent"}}
        jobs = [
            {"_id": "plain", "name": "fix the thing"},
            {"_id": "parent", "name": "plan and run"},
            {"_id": "s1", "name": "[C] My chain [1/2] build"},
            {"_id": "s2", "name": "[C] My chain [2/2] test"},
        ]
        kept = [j["_id"] for j in d._only_chain_jobs(jobs)]
        self.assertEqual(kept, ["parent", "s1", "s2"])
        d.only_chains = False
        self.assertEqual(d._only_chain_jobs(jobs), jobs)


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
        self.assertIn("Chains button", h[0])
        self.assertNotIn("Run a chain file", "".join(t for _, t in rows))



class QueuesFilterChipTests(unittest.TestCase):
    """The queues chip sits right after flat/grouped and filters to queues."""

    def test_chip_follows_flat(self):
        d = draw_jobs(140)
        actions = [a for _, _, a in d._view_items]
        i = actions.index("_toggle_flat_view")
        self.assertEqual(actions[i + 1], "_action_toggle_only_queues")

    def test_click_on_chip_toggles_the_filter(self):
        d = draw_jobs(140)
        d._action_toggle_only_queues = mock.Mock()
        x0, _, _ = next(
            i for i in d._view_items if i[2] == "_action_toggle_only_queues")
        d._on_mouse(x0 + 1, dash.VIEW_Y, curses.BUTTON1_CLICKED)
        d._action_toggle_only_queues.assert_called_once_with()

    def test_queue_base_ids_follow_chains_of_queued_steps(self):
        queue = [
            {"id": "a", "after": ["job1"]},
            {"id": "b", "after": ["queued:a"]},
            {"id": "c", "after": ["job2"]},
        ]
        self.assertEqual(dash.queue_base_ids(queue), {"job1", "job2"})

    def test_filter_keeps_only_queue_roots(self):
        d = tj.make_dash()
        d.only_queues = True
        d.queue = [{"id": "a", "after": ["j1"]}]
        d._scoped_queue = lambda: d.queue
        jobs = [{"_id": "j1"}, {"_id": "j2"}]
        self.assertEqual(d._only_queue_jobs(jobs), [{"_id": "j1"}])
        d.only_queues = False
        self.assertEqual(d._only_queue_jobs(jobs), jobs)

    def test_turning_on_clears_the_other_filters(self):
        d = tj.make_dash()
        d.only_chains = True
        d.only_queues = False
        d._cursor_row_id = lambda: None
        d._rebuild_rows = lambda: None
        d.selected = set()
        with mock.patch.object(dash, "_load_dash_prefs", return_value={}), \
                mock.patch.object(dash, "_save_dash_prefs"):
            d._action_toggle_only_queues()
        self.assertTrue(d.only_queues)
        self.assertFalse(d.only_chains)

if __name__ == "__main__":
    unittest.main()
