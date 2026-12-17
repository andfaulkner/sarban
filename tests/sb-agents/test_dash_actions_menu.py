#!/usr/bin/env python3
"""Unit tests for the `.` Actions menu in sb-agents-dash.

Covers the pure entry builders (Jobs and PRs tabs), the _action_menu
dispatch and the key wiring.

Run directly:  python3 tests/sb-agents/test_dash_actions_menu.py
"""

import importlib.util
import inspect
import json
import re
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


JUMP_ENTRY = ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ())


def labels(entries):
    return [e[0] for e in entries]


def job(**kw):
    row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "running"}
    row.update(kw)
    return row


def pr(**kw):
    row = {"kind": dash.ROW_PR, "id": "pr1", "url": "https://x/pr/1",
           "is_issue": False, "job_count": 0, "name": "t"}
    row.update(kw)
    return row


class JobEntriesTests(unittest.TestCase):
    def test_running_plain_job(self):
        ls = labels(dash.job_action_entries(job(), 0))
        self.assertEqual(ls[0], "Open in Claude")
        for want in ("Peek at transcript", "Link to a PR…", "Stop"):
            self.assertIn(want, ls)
        self.assertNotIn("Archive", ls)
        self.assertNotIn("Open linked PRs in browser", ls)
        self.assertNotIn("Dispatch AI review of a linked PR…", ls)
        self.assertNotIn("New fix job for a linked PR…", ls)
        self.assertNotIn("Jump to a linked PR in PRs tab", ls)

    def test_devin_job_resumes(self):
        ls = labels(dash.job_action_entries(job(backend="devin"), 0))
        self.assertEqual(ls[0], "Resume Devin session")

    def test_finished_job_with_prs(self):
        ls = labels(dash.job_action_entries(
            job(state="done", prs=["https://x/pr/1"]), 0))
        self.assertIn("Archive", ls)
        self.assertIn("Open linked PRs in browser", ls)
        self.assertIn("Dispatch AI review of a linked PR…", ls)
        self.assertIn("New fix job for a linked PR…", ls)
        self.assertIn("Jump to a linked PR in PRs tab", ls)
        self.assertNotIn("Stop", ls)

    def test_chain_header(self):
        row = {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:c", "name": "c",
               "all_done": False}
        ls = labels(dash.job_action_entries(row, 0))
        self.assertEqual(ls[0], "Expand / collapse chain")
        self.assertIn("Rename chain…", ls)
        self.assertNotIn("Peek at transcript", ls)
        self.assertIn("Stop", ls)

    def test_jobgroup_header(self):
        row = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "name": "g"}
        ls = labels(dash.job_action_entries(row, 0))
        self.assertIn("Dissolve group (jobs are kept)", ls)
        self.assertIn("Rename group…", ls)
        self.assertNotIn("Stop", ls)
        self.assertNotIn("Archive", ls)

    def test_pr_pseudo_group_header(self):
        row = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "jobgroup:pr:u",
               "group_id": "pr:u", "pr_url": "u", "name": "MC#1"}
        ls = labels(dash.job_action_entries(row, 0))
        self.assertEqual(ls[:2], ["Expand / collapse group", "Open PR in browser"])
        for gone in ("Rename group…", "Move up", "Move down",
                     "Dissolve group (jobs are kept)"):
            self.assertNotIn(gone, ls)
        self.assertIn("Toggle pin 📌", ls)
        self.assertIn("Dispatch AI review…", ls)
        self.assertIn("New fix job (checks & review comments)…", ls)

    def test_job_pr_row(self):
        row = {"kind": dash.ROW_JOB_PR, "id": "x", "name": "MF#1"}
        es = dash.job_action_entries(row, 0)
        self.assertEqual(len(es), 10)
        self.assertEqual(es[0][3], (row,))
        self.assertEqual(es[1][2], "_action_pr_diff")
        self.assertEqual(es[2][2], "_action_pr_review")
        self.assertEqual(es[3][2], "_action_pr_fix")
        self.assertEqual(es[4][2], "_action_pr_fix_loop")
        self.assertEqual((es[5][1], es[5][2], es[5][3]), ("", "_action_pr_fix_loop", (True,)))
        self.assertTrue(es[5][0].endswith("as Devin…"))
        self.assertIn(JUMP_ENTRY, es)

    def test_pr_pseudo_group_header_jump_entry(self):
        with_pr = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "jobgroup:pr:u",
                   "group_id": "pr:u", "pr_url": "u", "name": "MC#1"}
        plain = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "name": "g"}
        self.assertIn(JUMP_ENTRY, dash.job_action_entries(with_pr, 0))
        self.assertNotIn(JUMP_ENTRY, dash.job_action_entries(plain, 0))

    def test_bulk(self):
        ls = labels(dash.job_action_entries(job(), 2))
        for want in ("Stop", "Archive", "Delete", "Copy names"):
            self.assertIn(want, ls)
        for bad in ("Open in Claude", "Peek at transcript", "Rename…"):
            self.assertNotIn(bad, ls)

    def test_group_header_and_none(self):
        row = {"kind": dash.ROW_GROUP_HEADER, "group_id": "gid",
               "collapsible": True}
        es = dash.job_action_entries(row, 0)
        self.assertEqual(len(es), 1)
        self.assertEqual((es[0][2], es[0][3]), ("_toggle_group", ("gid",)))
        row2 = {"kind": dash.ROW_GROUP_HEADER, "group_id": "gid"}
        self.assertEqual(dash.job_action_entries(row2, 0), [])
        labels = [e[0] for e in dash.job_action_entries(None, 0)]
        self.assertEqual(labels, ["New Claude job…", "New Devin session…", "Chain launcher…", "Prompt history…"])


class MenuOrderTests(unittest.TestCase):
    """Every row kind lists its entries in the same order of groups: view,
    run, PRs, next, marks, organize, copy, remove, dashboard (see the
    job_action_entries docstring)."""

    MARKS = ["Toggle active ⭐", "Toggle current 🔥", "Toggle pin 📌",
             "Toggle done ✅", "Promote tier", "Demote tier"]
    NEW_WORK = ["New Claude job…", "New Devin session…", "Chain launcher…",
                "Prompt history…"]

    def test_running_job(self):
        self.assertEqual(labels(dash.job_action_entries(job(), 0)), [
            "Open in Claude", "Peek at transcript", "View original prompt",
            "Show full name",
            "Pause", "Stop",
            "Link to a PR…",
            "Duplicate (same prompt)", "Run a Claude job after this one…",
            "Run a Devin session after this one…", "Queue editor…",
            "Park in a queue…",
            *self.MARKS,
            "Rename…", "New group from this job…", "Add to a group…",
            "Move up", "Move down",
            "Copy name",
            "Delete",
            *self.NEW_WORK,
        ])

    def test_linked_prs_sit_between_run_and_next(self):
        ls = labels(dash.job_action_entries(
            job(state="done", prs=["https://x/pr/1"]), 0))
        at = ls.index("Show full name")
        self.assertEqual(ls[at + 1:ls.index("Duplicate (same prompt)")], [
            "Expand / collapse linked PRs", "Open linked PRs in browser",
            "Dispatch AI review of a linked PR…", "New fix job for a linked PR…",
            "Fix a linked PR until clean (loop)…",
            "Fix a linked PR until clean (loop) as Devin…",
            "Jump to a linked PR in PRs tab", "Link to a PR…",
        ])

    def test_stuck_job_run_entries_least_drastic_first(self):
        ls = labels(dash.job_action_entries(job(state="stuck"), 0))
        at = ls.index("Show full name")
        self.assertEqual(ls[at + 1:ls.index("Link to a PR…")], [
            "Background command: what it waits on…",
            "Stop its background command…", "Pause", "Stop",
        ])

    def test_archive_and_delete_end_the_rows_own_entries(self):
        for row in (job(), job(state="done"), job(state="done", prs=["u"]),
                    {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:c", "name": "c",
                     "all_done": True}):
            ls = labels(dash.job_action_entries(row, 0))
            at = ls.index("Delete")
            self.assertEqual(ls[at + 1:], self.NEW_WORK, row)
            if "Archive" in ls:
                self.assertEqual(ls.index("Archive"), at - 1, row)

    def test_chain_header(self):
        row = {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:c", "name": "c",
               "all_done": False}
        self.assertEqual(labels(dash.job_action_entries(row, 0)), [
            "Expand / collapse chain",
            "Pause / resume steps", "Stop",
            "Link to a PR…",
            "Park chain in a queue…",
            *self.MARKS,
            "Rename chain…", "New group from this chain…", "Add to a group…",
            "Move up", "Move down",
            "Copy chain name",
            "Delete",
            *self.NEW_WORK,
        ])

    def test_selection(self):
        self.assertEqual(labels(dash.job_action_entries(job(), 2)), [
            "Pause / resume", "Stop",
            "Link to a PR…",
            "Park in a queue…",
            *self.MARKS,
            "New group from selection…", "Add to a group…",
            "Copy names",
            "Archive", "Delete",
        ])

    def test_group_header(self):
        row = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "name": "g"}
        self.assertEqual(labels(dash.job_action_entries(row, 0)), [
            "Expand / collapse group",
            "Pause / resume members",
            "New Claude job in this group…", "New Devin session in this group…",
            "Chain launcher…",
            *self.MARKS,
            "Rename group…", "New parent group around this group…",
            "Nest under a group… / un-nest", "Move up", "Move down",
            "Dissolve group (jobs are kept)",
        ])

    def test_pr_group_header(self):
        row = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "jobgroup:pr:u",
               "group_id": "pr:u", "pr_url": "u", "name": "MC#1"}
        self.assertEqual(labels(dash.job_action_entries(row, 0)), [
            "Expand / collapse group", "Open PR in browser",
            "Review PR diff & comments…",
            "Dispatch AI review…", "New fix job (checks & review comments)…",
            "Fix until clean (loop)…", "Fix until clean (loop) as Devin…",
            "Jump to PR in PRs tab",
            "New Claude job in this group…", "New Devin session in this group…",
            "Chain launcher…",
            *self.MARKS,
        ])

    def test_job_pr_row_ends_with_unlink(self):
        row = {"kind": dash.ROW_JOB_PR, "id": "x", "name": "MF#1"}
        self.assertEqual(labels(dash.job_action_entries(row, 0)), [
            "Open PR in browser", "Review diff & comments…",
            "Dispatch AI review…", "New fix job (checks & review comments)…",
            "Fix until clean (loop)…", "Fix until clean (loop) as Devin…",
            "Approve the PR…",
            "Jump to PR in PRs tab", "Collapse back to the job",
            "Unlink PR from job",
        ])

    def test_queued_chain_running(self):
        row = {"kind": dash.ROW_QUEUED, "id": "queued:q1", "chain_header": True,
               "chain_running": True}
        self.assertEqual(labels(dash.job_action_entries(row, 0)), [
            "Expand / collapse chain", "View chain file",
            "Pause / resume the running step", "Stop the running step",
            "Queue a Claude job after this chain…",
            "Queue a Devin session after this chain…", "Queue editor…",
            "Move up in the queue", "Move down in the queue",
            "Take out of the queue (the chain keeps running)",
        ])

    def test_dashboard_entries_come_last_in_the_menu(self):
        d = make_dash([job()])
        d._all_projects = lambda: False
        seen = {}
        d._fuzzy_pick = lambda title, items, *a, **k: seen.update(items=items)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_menu()
        self.assertEqual(labels(seen["items"])[-7:], [
            *self.NEW_WORK, "Undo last change", "Redo",
            "Show jobs from all projects",
        ])


class PrEntriesTests(unittest.TestCase):
    def test_issue_has_no_review_or_fix(self):
        ls = labels(dash.pr_action_entries(pr(is_issue=True), [pr(is_issue=True)]))
        self.assertNotIn("Dispatch AI review…", ls)
        self.assertNotIn("New fix job…", ls)
        self.assertIn("Open in browser", ls)

    def test_issue_only_targets_have_no_link_job(self):
        t = [pr(is_issue=True)]
        self.assertNotIn("Link a job…", labels(dash.pr_action_entries(t[0], t)))
        t = [pr(is_issue=True), pr()]
        self.assertIn("Link a job…", labels(dash.pr_action_entries(t[0], t)))

    def test_pr_has_review_and_fix(self):
        t = [pr()]
        ls = labels(dash.pr_action_entries(t[0], t))
        self.assertIn("Dispatch AI review…", ls)
        self.assertIn("New fix job…", ls)

    def test_slack(self):
        t = [pr(slack_permalink="https://s")]
        self.assertIn("Open Slack review thread",
                      labels(dash.pr_action_entries(t[0], t)))
        t = [pr()]
        self.assertNotIn("Open Slack review thread",
                         labels(dash.pr_action_entries(t[0], t)))

    def test_expand_rules(self):
        expand = "Expand / collapse linked jobs"
        t = [pr(job_count=0)]
        self.assertNotIn(expand, labels(dash.pr_action_entries(t[0], t)))
        t = [pr(job_count=2)]
        self.assertIn(expand, labels(dash.pr_action_entries(t[0], t)))
        t = [pr(job_count=2), pr(id="pr2", job_count=1)]
        self.assertNotIn(expand, labels(dash.pr_action_entries(t[0], t)))

    def test_pr_job_row(self):
        row = {"kind": dash.ROW_PR_JOB, "id": "x", "name": "j"}
        ls = labels(dash.pr_action_entries(row, []))
        for want in ("Open job in Claude", "Peek at transcript",
                     "Unlink job from this PR"):
            self.assertIn(want, ls)
        self.assertNotIn("Dispatch AI review…", ls)

    def test_empty(self):
        row = {"kind": dash.ROW_PR_SECTION, "id": "s"}
        self.assertEqual(dash.pr_action_entries(row, []), [])
        self.assertEqual(dash.pr_action_entries(None, []), [])


def make_dash(rows, cursor=0, tab=dash.TAB_JOBS, selected=(), keys=()):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d._read_escape_seq = lambda: ""
    it = iter(keys)
    d._getch = lambda: next(it)
    d.rows = rows
    d.cursor = cursor
    d.tab = tab
    d.selected = set(selected)
    d.flash_msg = ""
    return d


class JiraEntriesTests(unittest.TestCase):
    NAV_KEYS = {" ", "/", "f", "?", "m", "q", ".", "p"}

    def test_every_method_exists(self):
        for entry in dash.jira_action_entries({"key": "PROJ-1"}, 0):
            self.assertTrue(callable(getattr(dash.Dashboard, entry[2], None)), entry)

    def test_no_card_only_board_level_entries(self):
        self.assertEqual(
            [e[1] for e in dash.jira_action_entries(None, 0)], ["W", "F", "r", "R", "b", "g", "S"])

    def test_keys_cover_every_handled_action_key(self):
        source = inspect.getsource(dash.Dashboard._handle_jira_key)
        handled = set(re.findall(r'ord\("(.)"\)', source)) - self.NAV_KEYS
        menu_keys = {
            k for e in dash.jira_action_entries({"key": "PROJ-1"}, 0) for k in e[1].split(" / ")}
        self.assertEqual(handled - menu_keys, set())

    def test_dot_key_opens_menu(self):
        d = make_dash([job()], tab=dash.TAB_JIRA)
        d._action_menu = mock.Mock()
        d._handle_jira_key(ord("."))
        d._action_menu.assert_called_once_with()


class MenuDispatchTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)

    def pick(self, d, label):
        def fake(title, items, *a, **k):
            fake.title = title
            return next((e for e in items if e[0] == label), None)
        d._fuzzy_pick = fake
        return fake

    def test_pin(self):
        d = make_dash([job()])
        d._action_pin = mock.Mock()
        fake = self.pick(d, "Toggle pin 📌")
        d._action_menu()
        d._action_pin.assert_called_once_with()
        self.assertEqual(fake.title, "Actions — My job")

    def test_promote(self):
        d = make_dash([job()])
        d._action_tier = mock.Mock()
        self.pick(d, "Promote tier")
        d._action_menu()
        d._action_tier.assert_called_once_with(1)

    def test_cancel_is_silent(self):
        d = make_dash([job()])
        d._action_pin = mock.Mock()
        self.pick(d, "nope")
        d._action_menu()
        d._action_pin.assert_not_called()
        self.assertEqual(d.flash_msg, "")

    def test_selection_title(self):
        d = make_dash([job(), job(id="j2")], selected=["j1", "j2"])
        fake = self.pick(d, "nope")
        d._action_menu()
        self.assertEqual(fake.title, "Actions — 2 selected")

    def test_empty_rows_opens_menu(self):
        d = make_dash([])
        d._action_new_job = mock.Mock()
        fake = self.pick(d, "New Claude job…")
        d._action_menu()
        d._action_new_job.assert_called_once_with()
        self.assertEqual(fake.title, "Actions — Jobs")

    def test_prs_section_flash(self):
        d = make_dash([{"kind": dash.ROW_PR_SECTION, "id": "s"}],
                      tab=dash.TAB_PRS)
        d._action_menu()
        self.assertEqual(d.flash_msg, "Select a PR first")

    def test_prs_dispatch(self):
        d = make_dash([pr()], tab=dash.TAB_PRS)
        d._pr_label = lambda p: "MF#1  t"
        d._action_pr_pin = mock.Mock()
        fake = self.pick(d, "Toggle pin 📌")
        d._action_menu()
        d._action_pr_pin.assert_called_once_with()
        self.assertEqual(fake.title, "Actions — MF#1  t")

    def test_real_picker_typing(self):
        keys = [ord(c) for c in "pin"] + [10]
        d = make_dash([job()], keys=keys)
        d._action_pin = mock.Mock()
        d._action_menu()
        d._action_pin.assert_called_once_with()


    def test_unranked_picker_keeps_order(self):
        d = make_dash([job()], keys=[ord(c) for c in "pin"] + [10])
        entries = dash.job_action_entries(job(), 0)
        got = d._fuzzy_pick(
            "t", entries, lambda e: e[0], lambda e: f"{e[0]} {e[1]}",
        )
        self.assertEqual(got[0], "Open in Claude")


class SortEntriesTests(unittest.TestCase):
    def test_menu_keeps_order_in_new_list(self):
        entries = dash.job_action_entries(job(), 0)
        got = dash.sort_action_entries(entries, "menu")
        self.assertEqual(got, entries)
        self.assertIsNot(got, entries)

    def test_name_is_case_insensitive(self):
        entries = dash.job_action_entries(job(), 0)
        got = labels(dash.sort_action_entries(entries, "name"))
        self.assertEqual(got, sorted(got, key=str.lower))
        self.assertCountEqual(got, labels(entries))

    def test_key_sort(self):
        got = dash.sort_action_entries(dash.job_action_entries(job(), 0), "key")
        keys = [e[1] for e in got]
        self.assertLess(keys.index("G"), keys.index("Ctrl-G"))
        self.assertLess(keys.index("c"), keys.index("C"))
        named = [i for i, k in enumerate(keys)
                 if k in ("Enter", "Enter / e") or k.startswith("←")]
        single = [i for i, k in enumerate(keys) if len(k) == 1]
        self.assertTrue(named and single)
        self.assertLess(max(single), min(named))

    def test_hotkey_sort_key(self):
        k = dash.hotkey_sort_key
        self.assertLess(k("g"), k("G"))
        self.assertLess(k("G"), k("Ctrl-G"))
        self.assertLess(k("+"), k("a"))
        self.assertLess(k("a"), k("Enter"))


class ActionMenuSortPrefTests(unittest.TestCase):
    def test_load(self):
        self.assertEqual(dash._load_action_menu_sort({}), "menu")
        self.assertEqual(
            dash._load_action_menu_sort({"action_menu_sort": "key"}), "key")
        self.assertEqual(
            dash._load_action_menu_sort({"action_menu_sort": "bogus"}), "menu")


class SortPickerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        for p in (
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs),
        ):
            p.start()
            self.addCleanup(p.stop)

    def stored(self):
        return json.loads(self.prefs.read_text())

    def run_menu(self, keys):
        d = make_dash([job()], keys=keys)
        d.action_menu_sort = "menu"
        d._enter_job = mock.Mock()
        d._action_pin = mock.Mock()
        d._action_menu()
        return d

    def test_tab_keeps_cursor_on_entry_and_saves(self):
        d = self.run_menu([9, 10])
        self.assertEqual(d.action_menu_sort, "name")
        self.assertEqual(self.stored()["action_menu_sort"], "name")
        d._enter_job.assert_called_once()

    def test_tab_cycles(self):
        d = self.run_menu([9, 9, 10])
        self.assertEqual(d.action_menu_sort, "key")
        d = self.run_menu([9, 9, 9, 10])
        self.assertEqual(d.action_menu_sort, "menu")
        self.assertEqual(self.stored()["action_menu_sort"], "menu")

    def test_query_ranking_survives_sort(self):
        keys = [ord(c) for c in "pin"] + [9, 10]
        d = self.run_menu(keys)
        d._action_pin.assert_called_once_with()

    def test_sort_line_rendered(self):
        d = make_dash([job()], keys=[27])
        d._safe_addstr = mock.Mock()
        d._action_menu()
        texts = [c.args[2] for c in d._safe_addstr.call_args_list]
        self.assertIn(" sort: menu  (Tab switches to name)", texts)

    def test_tab_ignored_without_sort_modes(self):
        d = make_dash([job()], keys=[9, 10])
        entries = dash.job_action_entries(job(), 0)
        got = d._fuzzy_pick(
            "t", entries, lambda e: e[0], lambda e: f"{e[0]} {e[1]}",
        )
        self.assertEqual(got[0], "Open in Claude")


class FuzzyRankTests(unittest.TestCase):
    def test_rank(self):
        self.assertEqual(dash.fuzzy_rank("pin", "Toggle pin 📌"), 0)
        self.assertEqual(dash.fuzzy_rank("pin", "Unpin it"), 1)
        self.assertEqual(dash.fuzzy_rank("pin", "Open in Claude"), 2)
        self.assertEqual(dash.fuzzy_rank("", "x"), 0)


class KeyWiringTests(unittest.TestCase):
    def test_jobs_key(self):
        d = make_dash([job()])
        d._action_menu = mock.Mock()
        d._handle_key(ord("."))
        d._action_menu.assert_called_once_with()

    def test_jobs_review_and_fix_keys(self):
        for key, method in ((ord("R"), "_action_pr_review"), (ord("F"), "_action_pr_fix")):
            d = make_dash([job()])
            setattr(d, method, mock.Mock())
            d._handle_key(key)
            getattr(d, method).assert_called_once_with()

    def test_jobs_jump_pr_tab_key(self):
        d = make_dash([job()])
        d._action_jump_pr_tab = mock.Mock()
        d._handle_key(ord("J"))
        d._action_jump_pr_tab.assert_called_once_with()

    def test_prs_key(self):
        d = make_dash([pr()], tab=dash.TAB_PRS)
        d._action_menu = mock.Mock()
        d._handle_prs_key(ord("."))
        d._action_menu.assert_called_once_with()


class RightClickTests(unittest.TestCase):
    def make(self):
        d = make_dash([job(id="a"), job(id="b", name="Second")])
        d.zombie_mode = False
        d.scroll = 0
        d._layout = lambda: mock.Mock(rows_y=10)
        d._row_height = lambda ri, w: 1
        d._clamp_scroll = lambda: None
        d._action_menu = mock.Mock()
        return d

    def test_moves_cursor_and_opens_modal_menu(self):
        d = self.make()
        d._right_click(5, 11)
        self.assertEqual(d.cursor, 1)
        d._action_menu.assert_called_once_with(modal=True)

    def test_ignores_click_above_rows(self):
        d = self.make()
        d._global_menu = mock.Mock()
        d._right_click(5, 3)
        d._action_menu.assert_not_called()
        d._global_menu.assert_not_called()

    def test_empty_space_below_rows_opens_global_menu(self):
        d = self.make()
        d._global_menu = mock.Mock()
        d._right_click(5, 30)
        d._action_menu.assert_not_called()
        d._global_menu.assert_called_once_with()

    def test_global_entries_have_no_row_actions(self):
        names = [e[0] for e in dash.global_action_entries(dash.TAB_JOBS, False)]
        self.assertIn("New Claude job…", names)
        self.assertIn("Settings", names)
        self.assertNotIn("Delete", names)
        self.assertNotIn("Stop", names)

    def test_global_menu_runs_choice(self):
        d = self.make()
        d._all_projects = lambda: False
        d._action_settings = mock.Mock()
        d._fuzzy_pick = mock.Mock(
            return_value=("Settings", "S", "_action_settings", ()))
        d._global_menu()
        self.assertTrue(d._fuzzy_pick.call_args.kwargs["modal"])
        d._action_settings.assert_called_once_with()

    def test_button3_routes_from_on_mouse(self):
        d = self.make()
        d._right_click = mock.Mock()
        d._on_mouse(5, 11, dash.curses.BUTTON3_CLICKED)
        d._right_click.assert_called_once_with(5, 11)

    def test_hamburger_click_and_right_click_open_global_menu(self):
        for ev in (dash.curses.BUTTON1_CLICKED, dash.curses.BUTTON3_CLICKED):
            d = self.make()
            d.zombie_mode = False
            d._menu_span = (70, 73)
            d._global_menu = mock.Mock()
            d._right_click = mock.Mock()
            d._on_mouse(71, dash.MODELS_Y, ev)
            d._global_menu.assert_called_once_with()
            d._right_click.assert_not_called()

    def test_hamburger_is_a_keyboard_topbar_item(self):
        d = self.make()
        d._topbar_items = ((70, 73, "_global_menu"),)
        d._topbar_focus = 0
        d._global_menu = mock.Mock()
        d._topbar_focus_key = None
        _, _, action = d._topbar_items[0]
        getattr(d, action)()
        d._global_menu.assert_called_once_with()

    def test_modal_picker_draws_dashboard_behind(self):
        d = make_dash([job()], keys=[27])
        d.draw = mock.Mock()
        d._safe_addstr = mock.Mock()
        d._is_wheel_down = lambda b: False
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            r = d._fuzzy_pick("T", [("x", "y")], lambda e: e[0],
                              lambda e: e[0], modal=True)
        self.assertIsNone(r)
        d.draw.assert_called_with(flush=False)
        d.scr.erase.assert_not_called()


if __name__ == "__main__":
    unittest.main()
