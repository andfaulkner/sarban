#!/usr/bin/env python3
"""Dashboard side of the side panel (docs/todos/todo-agents-job-panel.md):
routing opens to the panel inside the tmux host and to the legacy hand-off
outside it, swap in place, close and reselect, width restore / debounce /
save, focus reports in every key reader, O / o / ←, the narrow fallback, the
menus and the Settings rows. tmux is faked: the backend's functions are
patched on the dashboard's `_panel` module.

Run directly:  python3 tests/sb-agents/test_dash_panel.py
"""

import curses
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
P = dash._panel
PanelState = P.PanelState


def dash_source():
    """The dashboard's source: the entry file, then its parts in load order."""
    files = (SCRIPTS_DIR / "sb-agents-dash.py", *dash.PART_FILES)
    return "".join(Path(p).read_text() for p in files)

ESC = 27


def state(window=160, panel_cols=None, job="job-a", dash_active=False, zoomed=False):
    """A PanelState; panel_cols None = no panel."""
    if panel_cols is None:
        return PanelState(window, "%0", window, True, None, None, 0, False)
    return PanelState(window, "%0", window - panel_cols - 1, dash_active, "%3", job,
                      panel_cols, zoomed)


class FakePanel:
    """Stands in for the tmux calls of scripts/sb-agents-panel.py."""

    def __init__(self, st=None, open_ok=True):
        self.st = st if st is not None else state()
        self.open_ok = open_ok
        self.calls = []

    def _rec(self, name, *a, **k):
        self.calls.append((name, a, k))

    def names(self):
        return [c[0] for c in self.calls]

    def state(self, *a, **k):
        self._rec("state")
        return self.st

    def open_panel(self, cmd, cwd, job_id, title, width, full=False, **k):
        self._rec("open_panel", cmd, cwd, job_id, title, width, full=full)
        if not self.open_ok:
            return None
        cols = self.st.panel_cols or P.clamp_width(width, self.st.window_cols)
        self.st = state(self.st.window_cols, cols, job_id, zoomed=full)
        return "%3"

    def close_panel(self, *a, **k):
        self._rec("close_panel")
        had = self.st.panel_pane is not None
        self.st = state(self.st.window_cols)
        return had

    def focus(self, which, **k):
        self._rec("focus", which)
        return True

    def zoom(self, mode, **k):
        self._rec("zoom", mode)
        return True

    def zoom_active(self, **k):
        self._rec("zoom_active")
        return True

    def resize(self, delta, **k):
        self._rec("resize", delta)
        return True

    def reset_width(self, **k):
        self._rec("reset_width")
        return True

    def set_title(self, text, **k):
        self._rec("set_title", text)
        return True

    def set_shift_tab(self, enabled, **k):
        self._rec("set_shift_tab", enabled)
        return True

    def set_wheel_keys(self, enabled, **k):
        self._rec("set_wheel_keys", enabled)
        return True

    def refresh_conf(self, **k):
        self._rec("refresh_conf")
        return True

    def patches(self):
        names = ("state", "open_panel", "close_panel", "focus", "zoom", "zoom_active",
                 "resize", "reset_width", "set_title", "set_shift_tab", "set_wheel_keys",
                 "refresh_conf")
        return [mock.patch.object(P, n, getattr(self, n)) for n in names]


class PanelCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sb-dash-panel-"))
        self.prefs = self.tmp / "prefs.json"
        p = mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs)
        p.start()
        self.addCleanup(p.stop)
        self.fake = FakePanel()
        for p in self.fake.patches():
            p.start()
            self.addCleanup(p.stop)

    def use(self, fake):
        """Swap in another FakePanel for the rest of the test."""
        for p in fake.patches():
            p.start()
            self.addCleanup(p.stop)
        self.fake = fake
        return fake

    def write_prefs(self, data):
        self.prefs.write_text(json.dumps(data))

    def read_prefs(self):
        return json.loads(self.prefs.read_text()) if self.prefs.exists() else {}

    def make(self, hosted=True, rows=None, cursor=0):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 160)
        d.panel_hosted = hosted
        d.tab = dash.TAB_JOBS
        d.zombie_mode = False
        d.rows = rows if rows is not None else [
            {"id": "job-a", "kind": dash.ROW_JOB, "backend": "claude", "name": "fix login",
             "state": "working", "cwd": str(self.tmp)},
            {"id": "job-b", "kind": dash.ROW_JOB, "backend": "claude", "name": "add export",
             "state": "done", "cwd": str(self.tmp)},
            {"id": "dev-1", "kind": dash.ROW_JOB, "backend": "devin", "name": "devin thing",
             "state": "idle", "cwd": str(self.tmp)},
        ]
        d.jobs = [{"_id": r["id"], "backend": r.get("backend")} for r in d.rows]
        d.sidecar = {}
        d.cursor = cursor
        d.scroll = 0
        d.selected = set()
        d.search = ""
        d.searching = False
        d.flash_msg = ""
        d.resume_file = str(self.tmp / "resume")
        d.handoff_exit = False
        d.jobs_dir = self.tmp
        d.last_reload = 1.0
        d._keylog = lambda *a, **k: None
        d.reload = mock.Mock()
        d._clamp_scroll = mock.Mock()
        d._collapse_chain_at_cursor = mock.Mock()
        d._switch_tab = mock.Mock()
        d._view_items = ()
        d._topbar_items = ()
        d._topbar_focus = d._view_focus = d._tab_focus = None
        return d


# ─── Pure helpers ──────────────────────────────────────────────────────────


class FocusReportSplitTests(unittest.TestCase):
    def test_reports_only(self):
        self.assertEqual(dash.split_focus_reports([91, 79]), (False, [], 1))
        self.assertEqual(dash.split_focus_reports([91, 73]), (False, [], 1))
        self.assertEqual(dash.split_focus_reports([91, 79, 27, 91, 73]), (False, [], 2))

    def test_keys_after_a_report_are_kept(self):
        self.assertEqual(dash.split_focus_reports([91, 73, 106, 107]), (False, [106, 107], 1))

    def test_escape_sequence_after_a_report(self):
        # ESC[O then ESC[A (↑ not translated): the arrow survives.
        self.assertEqual(dash.split_focus_reports([91, 79, 27, 91, 65]), (True, [91, 65], 1))

    def test_lone_esc_next_to_a_report_stays_a_lone_esc(self):
        self.assertEqual(dash.split_focus_reports([27, 91, 79]), (True, [], 1))
        self.assertEqual(dash.split_focus_reports([91, 73, 27]), (True, [], 1))

    def test_nothing_to_take(self):
        self.assertEqual(dash.split_focus_reports([]), (True, [], 0))
        self.assertEqual(dash.split_focus_reports([91, 65]), (True, [91, 65], 0))
        self.assertEqual(dash.split_focus_reports([91, 49, 59, 50, 73]), (True, [91, 49, 59, 50, 73], 0))

    def test_paste_is_data(self):
        paste = [91, 50, 48, 48, 126, 27, 91, 79, 27, 91, 50, 48, 49, 126]
        self.assertEqual(dash.split_focus_reports(paste), (True, paste, 0))


class RevealAncestorTests(unittest.TestCase):
    ROWS = [
        {"kind": dash.ROW_GROUP_HEADER, "group_id": "date:today", "collapsible": True},
        {"kind": dash.ROW_JOB, "id": "top", "indent": 0},
        {"kind": dash.ROW_JOBGROUP_HEADER, "group_id": "g1", "indent": 0},
        {"kind": dash.ROW_CHAIN_HEADER, "name": "chain x", "indent": 1},
        {"kind": dash.ROW_CHAIN_STEP, "id": "step2", "indent": 2},
        {"kind": dash.ROW_JOBGROUP_MEMBER, "id": "member", "indent": 1},
        {"kind": dash.ROW_GROUP_HEADER, "group_id": "date:old", "collapsible": True},
        {"kind": dash.ROW_JOB, "id": "old", "indent": 0},
    ]

    def test_chain_step_in_group_in_section(self):
        self.assertEqual(dash.reveal_ancestors(self.ROWS, "step2"),
                         ({"chain x"}, {"g1", "date:today"}))

    def test_group_member(self):
        self.assertEqual(dash.reveal_ancestors(self.ROWS, "member"), (set(), {"g1", "date:today"}))

    def test_top_level_job_needs_only_its_section(self):
        self.assertEqual(dash.reveal_ancestors(self.ROWS, "old"), (set(), {"date:old"}))
        self.assertEqual(dash.reveal_ancestors(self.ROWS, "top"), (set(), {"date:today"}))

    def test_missing(self):
        self.assertEqual(dash.reveal_ancestors(self.ROWS, "nope"), (None, None))


class MenuEntryTests(unittest.TestCase):
    def test_global_menu_gains_panel_entries_before_settings(self):
        for tab in dash.TABS:
            plain = dash.global_action_entries(tab, False)
            with_panel = dash.global_action_entries(tab, False, panel={"shift_tab": True})
            panel_methods = [e[2] for e in dash.panel_menu_entries()]
            got = [e[2] for e in with_panel]
            self.assertEqual([m for m in got if m not in panel_methods], [e[2] for e in plain], tab)
            at = got.index("_action_settings")
            self.assertEqual(got[at - len(panel_methods):at], panel_methods, tab)

    def test_panel_entries_cover_the_plan(self):
        labels = [e[0] for e in dash.panel_menu_entries()]
        for want in ("Switch panel", "Full screen / back to side panel", "Find the open job",
                     "Close panel", "Panel wider", "Panel narrower", "Reset panel width"):
            self.assertIn(want, labels)
        keys = dict((e[0], e[1]) for e in dash.panel_menu_entries(shift_tab=False))
        self.assertNotIn("Tab", keys["Switch panel"])

    def test_switch_panel_names_tab_on_the_jobs_tab_only(self):
        def switch_key(tab, shift_tab):
            entries = dash.global_action_entries(tab, False, panel={"shift_tab": shift_tab})
            return next(e[1] for e in entries if e[2] == "_action_panel_switch")
        self.assertTrue(switch_key(dash.TAB_JOBS, False).startswith("Tab / Ctrl-Shift"))
        self.assertTrue(switch_key(dash.TAB_JOBS, True).startswith("Tab / Shift-Tab / "))
        for tab in dash.TABS:
            if tab != dash.TAB_JOBS:
                self.assertTrue(switch_key(tab, False).startswith("Ctrl-Shift"), tab)
                self.assertTrue(switch_key(tab, True).startswith("Shift-Tab / "), tab)

    def test_every_panel_method_exists(self):
        entries = (dash.panel_menu_entries() + dash.panel_job_entries()
                   + dash.panel_job_entries(is_open=True))
        for _label, _key, method, _args in entries:
            self.assertTrue(callable(getattr(dash.Dashboard, method, None)), method)

    def test_job_menu_swaps_the_open_entry(self):
        row = {"id": "a", "kind": dash.ROW_JOB, "name": "a", "state": "done"}
        plain = dash.job_action_entries(row, 0)
        got = dash.with_panel_job_entries(plain)
        methods = [e[2] for e in got]
        self.assertNotIn("_enter_job", methods)
        self.assertEqual(methods[:2], ["_action_open_panel", "_action_open_full"])
        self.assertEqual(len(got), len(plain) + 1)
        keys = {e[0]: e[1] for e in got}
        self.assertEqual(keys["Open in side panel"], "Enter")
        self.assertEqual(keys["Open full screen"], "O")
        full = {e[0]: e[1] for e in dash.with_panel_job_entries(plain, dash.OPEN_MODE_FULL)}
        self.assertEqual(full["Open full screen"], "Enter / O")
        open_ = [e[0] for e in dash.with_panel_job_entries(plain, is_open=True)]
        self.assertIn("Close the side panel", open_)


# ─── Opening ───────────────────────────────────────────────────────────────


class OpenRoutingTests(PanelCase):
    def test_hosted_opens_in_the_panel(self):
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.assertEqual(self.fake.names(), ["state", "open_panel"])
        _, (cmd, cwd, jid, title, width), kw = self.fake.calls[1]
        self.assertEqual(cmd[:2], ["/bin/sh", "-c"])
        self.assertIn("sb-agents-attach.py", cmd[2])
        self.assertIn("job-a", cmd[2])
        self.assertTrue(cmd[2].startswith("exec "))
        self.assertEqual((jid, title, width, kw["full"]), ("job-a", "fix login · working",
                                                           P.default_width(160), False))
        self.assertEqual(d.panel_job, "job-a")
        self.assertFalse(d.handoff_exit)
        self.assertFalse(Path(d.resume_file).exists())

    def test_not_hosted_uses_the_legacy_handoff(self):
        d = self.make(hosted=False)
        d._open_in_claude(d.rows[0])
        self.assertEqual(self.fake.calls, [])
        self.assertTrue(d.handoff_exit)
        self.assertIn("job-a", Path(d.resume_file).read_text())

    def test_devin_row_in_the_panel(self):
        d = self.make()
        d._open_in_claude(d.rows[2])
        cmd = self.fake.calls[1][1][0][2]
        self.assertIn("--devin-tmux", cmd)
        self.assertEqual(d.panel_job, "dev-1")

    def test_devin_row_not_hosted(self):
        d = self.make(hosted=False)
        d._open_in_claude(d.rows[2])
        self.assertTrue(d.handoff_exit)
        self.assertIn("--devin-tmux", Path(d.resume_file).read_text())

    def test_new_devin_session_hosted(self):
        d = self.make()
        d._handoff_or_run("devin-launch-cmd", dash.DEVIN_LATEST + ":FIX")
        self.assertEqual(self.fake.calls[1][1][2], "devin:latest:FIX")
        self.assertEqual(d.panel_job, "devin:latest:FIX")
        self.assertFalse(d.handoff_exit)
        self.assertEqual(d._panel_devin_before, frozenset({"dev-1"}))

    def test_new_devin_session_not_hosted(self):
        d = self.make(hosted=False)
        d._handoff_or_run("devin-launch-cmd", dash.DEVIN_LATEST)
        self.assertTrue(d.handoff_exit)
        self.assertEqual(Path(d.resume_file).read_text(), "devin-launch-cmd\ndevin:latest\n")

    def test_tmux_failure_falls_back_to_full_screen(self):
        self.use(FakePanel(open_ok=False))
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.assertTrue(d.handoff_exit)
        self.assertIsNone(d.panel_job)
        self.assertIn("full screen", d.flash_msg)

    def test_open_mode_pref_full(self):
        d = self.make()
        d.open_mode = dash.OPEN_MODE_FULL
        d._open_in_claude(d.rows[0])
        self.assertTrue(self.fake.calls[1][2]["full"])
        self.assertTrue(d.panel_zoomed)

    def test_narrow_window_opens_full_screen_and_says_why(self):
        self.use(FakePanel(state(window=100)))
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.assertTrue(self.fake.calls[1][2]["full"])
        self.assertEqual(d.flash_msg, dash.PANEL_NARROW_MSG)
        self.assertIn("121 columns", d.flash_msg)
        self.assertTrue(d._panel_auto_zoomed)

    def test_width_restored_from_pref(self):
        self.write_prefs({"panel_width": {"cols": 50, "of": 100}})
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.assertEqual(self.fake.calls[1][1][4], 80)  # same ratio at 160 columns
        self.assertEqual((d._panel_cols, d._panel_window_cols), (80, 160))

    def test_paused_job_is_resumed_first(self):
        d = self.make()
        d._resume_rows = mock.Mock()
        row = dict(d.rows[0], paused=True, pid=123)
        d._open_in_claude(row)
        d._resume_rows.assert_called_once_with([row])
        self.assertEqual(d.panel_job, "job-a")

    def test_pending_open_after_first_draw(self):
        d = self.make()
        d._panel_open_pending = "job-b"
        d._open_pending_in_panel()
        self.assertEqual(d._panel_open_pending, "")
        self.assertEqual(d.panel_job, "job-b")


class SwapAndFocusTests(PanelCase):
    def test_opening_another_job_swaps_in_place(self):
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.fake.calls.clear()
        d._open_in_claude(d.rows[1])
        self.assertEqual(self.fake.names(), ["state", "open_panel"])
        # Width passed is the panel's current one (the backend respawns in place).
        self.assertEqual(self.fake.calls[1][1][4], self.fake.st.panel_cols)
        self.assertEqual(d.panel_job, "job-b")

    def test_enter_on_the_open_row_only_focuses_the_panel(self):
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.fake.calls.clear()
        d._handle_key(10)
        self.assertEqual(self.fake.calls, [("focus", ("panel",), {})])
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(self.fake.names(), ["focus", "focus"])

    def test_tab_on_the_jobs_tab_moves_to_the_job(self):
        d = self.make(cursor=1)
        d._open_in_claude(d.rows[0])
        d.sort_idx = 0
        self.fake.calls.clear()
        d._handle_key(9)  # on any row, not only the open job's
        self.assertEqual(self.fake.calls, [("focus", ("other",), {})])
        self.assertEqual(d.sort_idx, 0)
        self.assertEqual(d.flash_msg, "")

    def test_tab_with_no_panel_open_only_says_so(self):
        for hosted in (True, False):
            d = self.make(hosted=hosted)
            d.sort_idx = 0
            d._handle_key(9)
            self.assertEqual(self.fake.calls, [], hosted)
            self.assertEqual(d.flash_msg, dash.TAB_NO_PANEL_MSG, hosted)
            self.assertEqual(d.sort_idx, 0, hosted)

    def test_O_opens_full_screen_and_toggles_on_the_open_row(self):
        d = self.make()
        d._handle_key(ord("O"))
        self.assertTrue(self.fake.calls[1][2]["full"])
        self.fake.calls.clear()
        d._handle_key(ord("O"))
        self.assertEqual(self.fake.calls, [("zoom", ("toggle",), {})])

    def test_O_on_the_open_row_in_a_narrow_window_shows_the_job(self):
        # Review fix: toggling the zoom there split the window into a sliver
        # until the auto-zoom put it back. One pane shows at a time, so O
        # just moves to the job.
        d = self.make()
        d._open_in_claude(d.rows[0])
        d._panel_auto_zoomed = True
        self.fake.calls.clear()
        d._handle_key(ord("O"))
        self.assertEqual(self.fake.calls, [("focus", ("panel",), {})])

    def test_O_and_o_do_nothing_outside_the_host(self):
        d = self.make(hosted=False)
        d._handle_key(ord("O"))
        d._handle_key(ord("o"))
        self.assertFalse(d.handoff_exit)
        self.assertEqual(self.fake.calls, [])


# ─── State refresh, close, width ───────────────────────────────────────────


class PollTests(PanelCase):
    def test_no_tmux_call_on_a_quiet_tick(self):
        d = self.make()
        d._poll_panel(now=100.0)
        self.assertEqual(self.fake.calls, [])

    def test_dirty_queries_once(self):
        d = self.make()
        d._panel_dirty = True
        d._poll_panel(now=100.0)
        d._poll_panel(now=100.1)
        self.assertEqual(self.fake.names(), ["state"])

    def test_safety_net_every_two_seconds_while_open(self):
        d = self.make()
        d._open_in_claude(d.rows[0])
        d._poll_panel(now=100.0)  # dirty from the open
        self.fake.calls.clear()
        d._poll_panel(now=101.0)
        self.assertEqual(self.fake.calls, [])
        d._poll_panel(now=102.1)
        self.assertEqual(self.fake.names(), ["state"])

    def test_not_hosted_never_polls(self):
        d = self.make(hosted=False)
        d._panel_dirty = True
        d._poll_panel(now=100.0)
        self.assertEqual(self.fake.calls, [])

    def test_resize_and_focus_report_mark_dirty(self):
        d = self.make()
        d.scr.getch.side_effect = [curses.KEY_RESIZE]
        self.assertEqual(d._getch(), curses.KEY_RESIZE)
        self.assertTrue(d._panel_dirty)

    def test_resize_in_the_host_repaints_the_whole_pane(self):
        # Review fix: after a narrow-window open the dashboard pane went
        # 58 -> 60 columns and ncurses' stale idea of the new cells left
        # stray rule characters; clearok makes the next refresh repaint.
        d = self.make()
        d.scr.getch.side_effect = [curses.KEY_RESIZE]
        d._getch()
        d.scr.clearok.assert_called_once_with(True)
        d = self.make(hosted=False)
        d.scr.getch.side_effect = [curses.KEY_RESIZE]
        d._getch()
        d.scr.clearok.assert_not_called()

    def test_active_and_zoom_follow_the_state(self):
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.fake.st = state(panel_cols=96, dash_active=True)
        d._panel_dirty = True
        d._poll_panel(now=100.0)
        self.assertFalse(d.panel_active)
        self.fake.st = state(panel_cols=96, zoomed=True)
        d._panel_dirty = True
        d._poll_panel(now=100.1)
        self.assertTrue(d.panel_active)
        self.assertTrue(d.panel_zoomed)

    def test_adopts_a_panel_left_open(self):
        self.use(FakePanel(state(panel_cols=70, job="job-b")))
        d = self.make()
        d._panel_dirty = True
        d._poll_panel(now=100.0)
        self.assertEqual(d.panel_job, "job-b")


class CloseTests(PanelCase):
    def _opened(self):
        d = self.make()
        d._select_by_id = mock.Mock()
        d._reveal_job = mock.Mock()
        d._open_in_claude(d.rows[0])
        d._poll_panel(now=100.0)
        return d

    def test_closing_unfolds_a_job_hidden_in_a_collapsed_chain(self):
        # Found in step 5 with a real job inside a collapsed chain: the
        # cursor stayed on the first row, so Enter opened some other job.
        d = self._opened()
        d._cursor_on = mock.Mock(return_value=False)
        self.fake.st = state()
        d._panel_dirty = True
        d._poll_panel(now=100.2)
        d._reveal_job.assert_called_once_with("job-a")

    def test_closing_does_not_unfold_when_the_cursor_is_on_the_job(self):
        d = self._opened()
        d._cursor_on = mock.Mock(return_value=True)
        self.fake.st = state()
        d._panel_dirty = True
        d._poll_panel(now=100.2)
        d._reveal_job.assert_not_called()

    def test_panel_gone_reloads_and_reselects(self):
        d = self._opened()
        self.fake.st = state()  # the job's view exited
        d._panel_dirty = True
        d._poll_panel(now=100.2)
        d.reload.assert_called_once_with(force_devin=True)
        d._select_by_id.assert_called_once_with("job-a")
        self.assertIsNone(d.panel_job)
        self.assertIsNone(d.panel_pane)
        self.assertFalse(d.panel_active)

    def test_left_on_the_open_row_closes(self):
        d = self._opened()
        d._handle_key(curses.KEY_LEFT)
        self.assertIn("close_panel", self.fake.names())
        d._select_by_id.assert_called_once_with("job-a")
        self.assertIsNone(d.panel_job)
        d._collapse_chain_at_cursor.assert_not_called()
        d._handle_key(curses.KEY_LEFT)  # second ←: what ← did before
        d._collapse_chain_at_cursor.assert_called_once()

    def test_left_on_another_row_collapses_as_before(self):
        d = self._opened()
        d.cursor = 1
        d._handle_key(curses.KEY_LEFT)
        self.assertNotIn("close_panel", self.fake.names())
        d._collapse_chain_at_cursor.assert_called_once()

    def test_close_panel_menu_entry(self):
        d = self._opened()
        d._action_close_panel()
        self.assertIsNone(d.panel_job)
        d._select_by_id.assert_called_once_with("job-a")

    def test_closing_on_another_tab_does_not_move_its_cursor(self):
        d = self._opened()
        d.tab = dash.TAB_PRS
        self.fake.st = state()
        d._panel_dirty = True
        d._poll_panel(now=100.2)
        d._select_by_id.assert_not_called()
        self.assertIsNone(d.panel_job)

    def test_quit_prompt_mentions_and_closes_the_panel(self):
        d = self._opened()
        d._confirm = mock.Mock(return_value=True)
        self.assertFalse(d._confirm_quit())
        self.assertIn("side panel", d._confirm.call_args[0][0])
        self.assertIn("close_panel", self.fake.names())

    def test_quit_prompt_without_a_panel_is_unchanged(self):
        d = self.make()
        d._confirm = mock.Mock(return_value=False)
        self.assertTrue(d._confirm_quit())
        d._confirm.assert_called_once_with("Quit the dashboard?", [])


class WidthTests(PanelCase):
    def _opened(self):
        d = self.make()
        d._open_in_claude(d.rows[0])  # 96 of 160
        d._poll_panel(now=100.0)
        return d

    def test_unchanged_width_is_not_saved(self):
        d = self._opened()
        d._poll_panel(now=105.0)
        self.assertNotIn("panel_width", self.read_prefs())

    def test_moved_divider_saved_after_the_debounce(self):
        d = self._opened()
        self.fake.st = state(panel_cols=80)
        d._panel_dirty = True
        d._poll_panel(now=101.0)
        d._poll_panel(now=101.2)
        self.assertNotIn("panel_width", self.read_prefs(), "saved before the debounce")
        # Still moving: the save waits for the last move.
        self.fake.st = state(panel_cols=76)
        d._panel_dirty = True
        d._poll_panel(now=101.3)
        d._poll_panel(now=101.5)
        self.assertNotIn("panel_width", self.read_prefs())
        d._poll_panel(now=101.8)
        self.assertEqual(self.read_prefs()["panel_width"], {"cols": 76, "of": 160})

    def test_other_prefs_are_kept(self):
        self.write_prefs({"sort_mode": "name"})
        d = self._opened()
        self.fake.st = state(panel_cols=80)
        d._panel_dirty = True
        d._poll_panel(now=101.0)
        d._poll_panel(now=102.0)
        self.assertEqual(self.read_prefs(), {"sort_mode": "name",
                                             "panel_width": {"cols": 80, "of": 160}})

    def test_never_saved_while_zoomed(self):
        d = self._opened()
        self.fake.st = state(panel_cols=160, zoomed=True)
        d._panel_dirty = True
        d._poll_panel(now=101.0)
        d._poll_panel(now=102.0)
        self.assertNotIn("panel_width", self.read_prefs())

    def test_never_saved_once_the_panel_is_gone(self):
        d = self._opened()
        self.fake.st = state(panel_cols=80)
        d._panel_dirty = True
        d._poll_panel(now=101.0)
        self.fake.st = state()
        d._panel_dirty = True
        d._poll_panel(now=101.1)
        d._poll_panel(now=102.0)
        self.assertNotIn("panel_width", self.read_prefs())

    def test_saved_width_restored_on_the_next_open(self):
        d = self._opened()
        self.fake.st = state(panel_cols=70)
        d._panel_dirty = True
        d._poll_panel(now=101.0)
        d._poll_panel(now=102.0)
        d._action_close_panel()
        self.fake.calls.clear()
        d._open_in_claude(d.rows[1])
        self.assertEqual(self.fake.calls[1][1][4], 70)

    def test_shrinking_below_the_split_zooms_the_active_pane(self):
        d = self._opened()
        self.fake.st = state(window=100, panel_cols=60)
        d._panel_dirty = True
        d._poll_panel(now=101.0)
        self.assertIn("zoom_active", self.fake.names())
        self.assertTrue(d._panel_auto_zoomed)
        # Wide again: back to side by side.
        self.fake.st = state(window=160, panel_cols=96, zoomed=True)
        d._panel_dirty = True
        d._poll_panel(now=102.0)
        self.assertEqual(self.fake.calls[-1], ("zoom", ("off",), {}))
        self.assertFalse(d._panel_auto_zoomed)

    def test_keyboard_resize_and_reset_from_the_menu(self):
        d = self._opened()
        d._action_panel_resize(dash.PANEL_RESIZE_STEP)
        d._action_panel_reset_width()
        self.assertIn(("resize", (4,), {}), self.fake.calls)
        self.assertIn("reset_width", self.fake.names())


class TitleTests(PanelCase):
    def test_title_follows_name_and_state_after_a_reload(self):
        d = self.make()
        d._open_in_claude(d.rows[0])
        self.fake.calls.clear()
        d._poll_panel(now=100.0)
        self.assertNotIn("set_title", self.fake.names(), "same reload: nothing to do")
        d.rows[0] = dict(d.rows[0], state="done")
        d.last_reload = 2.0
        d._poll_panel(now=100.1)
        self.assertIn(("set_title", ("fix login · done",), {}), self.fake.calls)
        self.fake.calls.clear()
        d.last_reload = 3.0
        d._poll_panel(now=100.2)
        self.assertNotIn("set_title", self.fake.names(), "unchanged title")

    def test_new_devin_session_gets_its_id_once_listed(self):
        d = self.make()
        d._handoff_or_run("cmd", dash.DEVIN_LATEST)
        d._resolve_latest_devin = mock.Mock(return_value="dev-2")
        d.last_reload = 2.0
        d._poll_panel(now=100.0)
        d._resolve_latest_devin.assert_not_called()  # nothing new listed yet
        d.jobs.append({"_id": "dev-2", "backend": "devin"})
        d.last_reload = 3.0
        d._poll_panel(now=100.1)
        d._resolve_latest_devin.assert_called_once_with(dash.DEVIN_LATEST)
        self.assertEqual(d.panel_job, "dev-2")


# ─── o: find the open job ──────────────────────────────────────────────────


class FindOpenJobTests(PanelCase):
    def test_no_panel(self):
        d = self.make()
        d._handle_key(ord("o"))
        self.assertIn("No job is open", d.flash_msg)

    def test_moves_the_cursor_to_the_open_job(self):
        d = self.make(cursor=2)
        d.panel_job = "job-b"
        d._handle_key(ord("o"))
        self.assertEqual(d.cursor, 1)

    def test_unfolds_what_hides_it(self):
        d = self.make()
        d.panel_job = "step"
        d.expanded_chains, d.expanded_groups = set(), set()
        d.collapsed_sections, d.collapsed_pr_groups = frozenset(), frozenset()
        d.groups = []
        d._known_chain_names = lambda: {"c"}
        d._persist_expanded = mock.Mock()
        folded = [{"id": "chain:c", "kind": dash.ROW_CHAIN_HEADER, "name": "c", "indent": 0}]
        unfolded = folded + [{"id": "step", "kind": dash.ROW_CHAIN_STEP, "indent": 1}]

        def rebuild():
            d.rows = unfolded if "c" in d.expanded_chains else folded
        d._rebuild_rows = rebuild
        d._handle_key(ord("o"))
        self.assertEqual(d.expanded_chains, {"c"})
        d._persist_expanded.assert_called_once()
        self.assertEqual(d.rows[d.cursor]["id"], "step")

    def test_hidden_by_a_filter(self):
        d = self.make()
        d.panel_job = "gone"
        d.search = "export"
        d._reveal_job = mock.Mock(return_value=False)
        d._handle_key(ord("o"))
        self.assertIn("hidden by the filter 'export'", d.flash_msg)

    def test_switches_to_the_jobs_tab_from_the_menu(self):
        d = self.make()
        d.tab = dash.TAB_PRS
        d.panel_job = "job-b"
        d._reveal_job = mock.Mock(return_value=True)
        d._action_find_open_job()
        d._switch_tab.assert_called_once_with(dash.TAB_JOBS)


# ─── Focus reports in every key reader ─────────────────────────────────────


def feed(d, codes):
    """Make d.scr.getch return `codes`, then -1; curses.ungetch pushes back
    onto the same queue. A reader still asking after 200 idle reads is stuck
    (it took the input as something else): fail instead of hanging."""
    import collections

    queue = collections.deque(codes)
    idle = [0]

    def getch():
        if queue:
            return queue.popleft()
        idle[0] += 1
        if idle[0] > 200:
            raise AssertionError("key reader never got the keys")
        return -1

    d.scr.getch.side_effect = getch
    return mock.patch.object(dash.curses, "ungetch", side_effect=queue.appendleft)


class FocusReportReaderTests(PanelCase):
    def test_getch_takes_a_report_as_no_key(self):
        d = self.make()
        with feed(d, [ESC, 91, 79]):
            self.assertEqual(d._getch(), -1)
        self.assertTrue(d._panel_dirty)

    def test_getch_pushes_back_keys_typed_after_a_report(self):
        d = self.make()
        with feed(d, [ESC, 91, 73, ord("j"), ord("k")]):
            self.assertEqual(d._getch(), -1)
            self.assertEqual([d._getch(), d._getch()], [ord("j"), ord("k")])

    def test_getch_keeps_a_lone_esc(self):
        d = self.make()
        with feed(d, [ESC, ESC, 91, 79]):
            self.assertEqual(d._getch(), ESC)
            self.assertEqual(d._read_escape_seq(), "")

    def _main_keys(self, d, codes):
        with feed(d, codes):
            for _ in range(len(codes) + 2):
                ch = d._getch()
                if ch != -1:
                    d._handle_key(ch)

    def test_main_key_path_report_alone_is_not_esc(self):
        d = self.make()
        d._confirm_quit = mock.Mock(return_value=True)
        self._main_keys(d, [ESC, 91, 79])
        d._confirm_quit.assert_not_called()

    def test_main_key_path_esc_next_to_a_report_still_asks_to_quit(self):
        d = self.make()
        d._confirm_quit = mock.Mock(return_value=True)
        self._main_keys(d, [ESC, 91, 73, ESC])
        d._confirm_quit.assert_called_once()

    def test_main_key_path_key_typed_with_a_report_still_acts(self):
        d = self.make()
        d._move_cursor = mock.Mock()
        self._main_keys(d, [ESC, 91, 79, curses.KEY_DOWN])
        d._move_cursor.assert_called_once_with(1)

    def test_run_loop_treats_it_as_an_idle_tick(self):
        d = self.make()
        d.draw = mock.Mock()
        for name in ("_poll_prs_fetch", "_poll_jira_sync", "_poll_docker_sync", "_poll_mem_map",
                     "_poll_devin_launch", "_poll_pr_link_scan", "_poll_awake",
                     "_maybe_auto_refresh", "_disable_bracketed_paste", "_disable_mouse"):
            setattr(d, name, mock.Mock())
        d._handle_key = mock.Mock(return_value=False)
        d._handle_search_key = mock.Mock(return_value=False)
        d.searching = True
        with feed(d, [ESC, 91, 79, ord("x")]), mock.patch("sys.stdout", new=io.StringIO()):
            d.run()
        d._handle_search_key.assert_called_once_with(ord("x"))
        self.assertEqual(self.fake.names(), ["state"], "the report triggered one re-query")

    def test_confirm_prompt_is_not_cancelled(self):
        d = self.make()
        d._paint_backdrop = mock.Mock()
        d._safe_addstr = mock.Mock()
        with feed(d, [ESC, 91, 79, ord("y")]), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.assertTrue(d._confirm("Sure?", []))

    def test_fuzzy_menu_is_not_cancelled(self):
        d = self.make()
        d._menu_frame = mock.Mock(return_value=(40, 100, lambda *a, **k: None))
        d._safe_addstr = mock.Mock()
        d._paste_buf = None
        entries = [("Alpha", "a"), ("Beta", "b")]
        with feed(d, [ESC, 91, 73, 10]), \
                mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash.curses, "curs_set"):
            got = d._fuzzy_pick("Pick", entries, lambda e: [(e[0], 0)], lambda e: e[0])
        self.assertEqual(got, entries[0])

    def test_editor_is_not_cancelled_or_typed_into(self):
        d = self.make()
        d._paste_buf = None
        d._ac_expand = True
        d._draw_editor = lambda *a, **k: None
        d._editor_width = lambda: 40
        d._skills = lambda: []
        d._push_kitty_keys = mock.Mock()
        d._pop_kitty_keys = mock.Mock()
        with feed(d, [ord("a"), ESC, 91, 79, ord("b"), ESC, 91, 73, 13]), \
                mock.patch("sys.stdout", new=io.StringIO()), \
                mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"), \
                mock.patch.object(dash.curses, "flushinp"):
            got = d._edit_text("Prompt", editor_mode="normal", multiline=True)
        self.assertEqual(got, "ab")

    def test_every_key_reader_goes_through_getch(self):
        """Focus reports are decoded in _getch only, so nothing else may read
        the screen directly."""
        src = dash_source()
        allowed = {"_getch", "_deliver_sgr_mouse", "_burst_codes"}
        func = None
        offenders = []
        readers = set()
        for line in src.splitlines():
            m = re.match(r"\s*def (\w+)\(", line)
            if m:
                func = m.group(1)
            if re.search(r"\bscr\.getch\(\)", line):
                readers.add(func)
                if func not in allowed:
                    offenders.append(func)
        self.assertEqual(offenders, [])
        # The scan must reach the code: a source with no reader proves nothing.
        self.assertEqual(readers, allowed)

    def test_focus_reports_asked_for_only_in_the_host(self):
        for hosted, want in ((True, "\x1b[?1004h\x1b[?1004l"), (False, "")):
            d = self.make(hosted=hosted)
            out = io.StringIO()
            with mock.patch("sys.stdout", new=out):
                d._enable_focus_reports()
                d._disable_focus_reports()
            self.assertEqual(out.getvalue(), want, hosted)


class MouseReleaseTests(unittest.TestCase):
    def test_bare_release_is_ignored(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.rows, d.scroll, d.cursor, d.searching = [], 0, 0, False
        d._keylog = lambda *a, **k: None
        d._on_mouse = mock.Mock()
        with mock.patch.object(dash.curses, "getmouse",
                               return_value=(0, 5, 9, 0, curses.BUTTON1_RELEASED)):
            d._handle_mouse()
        d._on_mouse.assert_not_called()
        with mock.patch.object(dash.curses, "getmouse",
                               return_value=(0, 5, 9, 0, curses.BUTTON1_CLICKED)):
            d._handle_mouse()
        d._on_mouse.assert_called_once()

    def test_sgr_release_never_becomes_a_click(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        self.assertEqual(d._sgr_bstate(0, 5, 9, False), 0)


# ─── Settings ──────────────────────────────────────────────────────────────


class SettingsTests(PanelCase):
    def test_rows_only_in_the_host(self):
        self.assertEqual(self.make(hosted=False)._settings_panel_rows(), [])
        rows = self.make()._settings_panel_rows()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0][0].startswith("Open jobs in"))
        self.assertTrue(rows[1][0].startswith("Shift-Tab switches panels"))

    def test_open_mode_toggle_saves_the_pref(self):
        d = self.make()
        self.assertEqual(d._settings_open_mode_value(), "side panel")
        d._settings_open_mode()
        self.assertEqual(d.open_mode, dash.OPEN_MODE_FULL)
        self.assertEqual(self.read_prefs()["open_mode"], "full")
        self.assertEqual(d._settings_open_mode_value(), "full screen")

    def test_shift_tab_toggle_saves_and_applies(self):
        d = self.make()
        self.assertFalse(d.panel_shift_tab)  # off by default: Claude uses Shift-Tab
        self.assertEqual(d._settings_panel_shift_tab_value(), "off")
        d._settings_panel_shift_tab()
        self.assertTrue(self.read_prefs()["panel_shift_tab"])
        self.assertIn(("set_shift_tab", (True,), {}), self.fake.calls)
        self.assertEqual(d._settings_panel_shift_tab_value(), "on")

    def test_prefs_loaded_at_start(self):
        self.write_prefs({"open_mode": "full", "panel_shift_tab": False})
        d = self.make(hosted=False)
        with mock.patch.object(P, "in_host", return_value=True), \
                mock.patch("sys.stdout", new=io.StringIO()):
            d._init_panel("job-a")
        self.assertTrue(d.panel_hosted)
        self.assertEqual(d.open_mode, "full")
        self.assertFalse(d.panel_shift_tab)
        self.assertEqual(d._panel_open_pending, "job-a")
        self.assertIn(("set_shift_tab", (False,), {}), self.fake.calls)
        # A restart in place gets the conf's current bindings, and a run that
        # died inside the ? help does not leave the wheel typing arrows.
        self.assertIn(("refresh_conf", (), {}), self.fake.calls)

    def test_help_wheel_keys_use_the_pane_option_when_hosted(self):
        d = self.make()
        out = io.StringIO()
        out.isatty = lambda: True
        with mock.patch("sys.stdout", new=out), \
                mock.patch.dict("os.environ", {"LC_TERMINAL": "iTerm2"}):
            d._wheel_keys(True)
            d._wheel_keys(False)
        self.assertEqual(
            [c for c in self.fake.calls if c[0] == "set_wheel_keys"],
            [("set_wheel_keys", (True,), {}), ("set_wheel_keys", (False,), {})],
        )
        self.assertEqual(out.getvalue(), "")  # tmux would drop the escape

    def test_bad_prefs_fall_back(self):
        self.assertEqual(dash.load_open_mode({"open_mode": "sideways"}), dash.OPEN_MODE_PANEL)
        self.assertFalse(dash.load_panel_shift_tab({"panel_shift_tab": "yes"}))
        self.assertFalse(dash.load_panel_shift_tab({}))

    def test_not_hosted_init_does_nothing(self):
        d = self.make(hosted=False)
        out = io.StringIO()
        with mock.patch.object(P, "in_host", return_value=False), \
                mock.patch("sys.stdout", new=out):
            d._init_panel("job-a")
        self.assertFalse(d.panel_hosted)
        self.assertEqual(d._panel_open_pending, "")
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(self.fake.calls, [])



# ─── Step 3: visuals ───────────────────────────────────────────────────────


def frame_rows(n=6, **extra):
    jobs = [
        {"_id": f"j{i}", "name": f"job number {i}", "state": "done",
         "createdAt": f"2026-01-01T0{i}:00:00Z", "updatedAt": f"2026-01-01T0{i}:00:00Z",
         **extra}
        for i in range(n)
    ]
    return dash.prepare_rows(jobs, {}, set(), groups=[], expanded_groups=set(),
                             sort_key="date", group_mode="none")


class Screen:
    """A cell grid filled from the dashboard's addnstr calls."""

    def __init__(self, h, w):
        self.h, self.w = h, w
        self.text = [[" "] * w for _ in range(h)]
        self.attr = [[0] * w for _ in range(h)]

    def put(self, y, x, text, n, attr=0):
        for ch in text:
            cw = dash.char_width(ch)
            if cw == 0 or x >= self.w:
                continue
            self.text[y][x] = ch
            self.attr[y][x] = attr
            if cw == 2 and x + 1 < self.w:
                self.text[y][x + 1] = ""
                self.attr[y][x + 1] = attr
            x += cw

    def line(self, y):
        return "".join(self.text[y])


def frame_dash(h=20, w=100, rows=None, hosted=True, panel_job=None, active=False,
               cursor=0, scroll=0):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (h, w)
    d.screen = Screen(h, w)
    d.scr.addnstr.side_effect = d.screen.put
    d.expanded_names = set()
    d.hidden_columns = set()
    d.show_full_name = False
    d.rows = rows if rows is not None else frame_rows()
    d.cursor, d.scroll = cursor, scroll
    d.selected = set()
    d.flash_msg = ""
    d.sort_idx = d.group_idx = 0
    d.searching = False
    d.search = ""
    d.tab = dash.TAB_JOBS
    d.zombie_mode = False
    d.total_jobs = len(d.rows)
    d.panel_hosted = hosted
    d.panel_job = panel_job
    d.panel_active = active
    return d


def draw_frame(d):
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_system_ram", return_value=""), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return d.screen


def row_y(d, ri):
    # _layout() follows the Devin row's shift when Devin is shown and wraps.
    return d._layout().rows_y + ri - d.scroll


class AutoHiddenColumnsTests(unittest.TestCase):
    def name_cells(self, width, hidden=frozenset(), group=False):
        eff = dash.auto_hidden_columns(width, set(hidden), group)
        fixed = sum(dash.display_width(lbl) for lbl, _k, _c in
                    dash.visible_segments(eff, group) if lbl != "Name")
        return eff, width - fixed

    def test_wide_window_hides_nothing(self):
        hidden = set()
        self.assertIs(dash.auto_hidden_columns(200, hidden, False), hidden)

    def test_drops_in_order_until_the_name_fits(self):
        eff, name = self.name_cells(100)
        self.assertEqual(eff, {"id", "mem", "effort", "model", "opened", "datetime"})
        self.assertGreaterEqual(name, dash.NAME_MIN_CELLS)
        eff, name = self.name_cells(60)
        self.assertEqual(eff, {"id", "mem", "effort", "model", "opened", "datetime", "run", "category", "prs"})
        self.assertGreaterEqual(name, dash.NAME_MIN_CELLS)

    def test_group_goes_before_category(self):
        eff, _ = self.name_cells(80, group=True)
        self.assertIn("group", eff)
        self.assertNotIn("prs", eff)
        order = dash.AUTO_HIDE_ORDER
        self.assertLess(order.index("group"), order.index("category"))

    def test_done_icon_state_name_always_stay(self):
        eff, _ = self.name_cells(20)
        self.assertEqual(eff, set(dash.AUTO_HIDE_ORDER) - {"group"})
        for col in ("done", "icon", "state"):
            self.assertNotIn(col, eff)

    def test_user_hidden_set_is_not_changed(self):
        hidden = {"category"}
        eff = dash.auto_hidden_columns(60, hidden, False)
        self.assertEqual(hidden, {"category"})
        self.assertTrue(hidden < eff)
        # A column the user already hid frees its room without another drop.
        self.assertIn("category", dash.auto_hidden_columns(72, set(), False))
        self.assertNotIn("prs", dash.auto_hidden_columns(72, {"category"}, False))

    def test_dashboard_uses_it_only_in_the_host(self):
        d = frame_dash(w=60, hosted=False)
        self.assertEqual(d._hidden_cols(), set())
        d.panel_hosted = True
        self.assertIn("id", d._hidden_cols())
        self.assertEqual(d.hidden_columns, set())

    def test_rows_header_and_clicks_share_the_set(self):
        d = frame_dash(w=60)
        scr = draw_frame(d)
        # The header row follows the Devin row's shift (Devin wraps at 60
        # columns when it is shown).
        header_y = d._layout().header_y
        header = scr.line(header_y)
        self.assertNotIn("ID", header)
        self.assertNotIn("Date/Time", header)
        self.assertIn("State", header)
        self.assertIn("Age", header)
        self.assertIn("job number", scr.line(row_y(d, 0)))
        # The header click map follows what is drawn: x of "Age" sorts by age.
        x = header.index("Age")
        self.assertEqual(dash.sort_key_at_x(x, d._hidden_cols(), False), "age")
        with mock.patch.object(d, "_set_sort_mode") as sm:
            d._on_mouse(x, header_y, dash.curses.BUTTON1_CLICKED)
        sm.assert_called_once_with("age")

    def test_prs_cell_hit_test_uses_the_effective_set(self):
        d = frame_dash(w=60)
        self.assertFalse(d._x_in_prs_cell(d.rows[0], 40))
        d = frame_dash(w=200)
        x0 = dash.column_x("prs")
        self.assertTrue(d._x_in_prs_cell(d.rows[0], x0))
        self.assertTrue(d._x_in_prs_cell(d.rows[0], x0 + dash.PRS_COL_CELLS - 1))
        # Not the gap after the cell, and not a later column (Effort).
        self.assertFalse(d._x_in_prs_cell(d.rows[0], x0 + dash.PRS_COL_CELLS))
        self.assertFalse(d._x_in_prs_cell(d.rows[0], dash.column_x("effort")))


class StickyAndFooterPureTests(unittest.TestCase):
    def test_sticky_needed(self):
        self.assertTrue(dash.sticky_open_needed(None, 0, 10))
        self.assertFalse(dash.sticky_open_needed(3, 0, 10))
        self.assertTrue(dash.sticky_open_needed(10, 0, 10))
        self.assertTrue(dash.sticky_open_needed(2, 3, 10))

    def test_sticky_text(self):
        t = dash.sticky_open_text("working", "fix login race", 80)
        self.assertEqual(t, " ▶ open: working fix login race   o = go to it")
        t = dash.sticky_open_text("working", "x" * 200, 60)
        self.assertEqual(dash.display_width(t), 60)
        self.assertTrue(t.endswith("o = go to it"))
        self.assertIn("…", t)
        t = dash.sticky_open_text("working", "a long job name here", 30)
        self.assertNotIn("go to it", t)
        self.assertLessEqual(dash.display_width(t), 30)

    def test_footer_hints(self):
        # The Jobs table: Tab, whatever Shift-Tab is set to.
        self.assertEqual(dash.panel_footer_hints(True, shift_tab=True),
                         " Tab=panel  o=find open job  O=full  │")
        self.assertEqual(dash.panel_footer_hints(True),
                         " Tab=panel  o=find open job  O=full  │")
        self.assertEqual(dash.panel_footer_hints(False),
                         " ^⇧→=panel  ^⇧↑=full  │")
        self.assertEqual(dash.panel_footer_hints(False, shift_tab=True),
                         " ⇧Tab=panel  ^⇧↑=full  │")
        # Zoomed with the dashboard showing = a window too narrow to split.
        self.assertEqual(dash.panel_footer_hints(False, shift_tab=True, zoomed=True),
                         " ⇧Tab=panel  │")
        self.assertEqual(dash.panel_footer_hints(True, zoomed=True),
                         " Tab=panel  o=find open job  O=full  │")
        # A 60-column dashboard pane keeps room for the tab's own hints.
        self.assertLessEqual(dash.display_width(dash.panel_footer_hints(True)), 40)

    def test_footer_leads_with_the_hints_only_while_a_panel_is_open(self):
        d = frame_dash(hosted=True)
        plain = d._footer_text(100)
        self.assertNotIn("=panel", plain)
        d.panel_job = "j1"
        self.assertTrue(d._footer_text(100).startswith(" Tab=panel  o=find open job"))
        self.assertTrue(d._footer_text(100).endswith(plain))
        d.tab = dash.TAB_PRS
        self.assertTrue(d._footer_text(100).startswith(" ^⇧→=panel  ^⇧↑=full"))
        d.tab = dash.TAB_JOBS
        d.searching = True
        self.assertNotIn("=panel", d._footer_text(100))

    def test_footer_unchanged_outside_the_host(self):
        d = frame_dash(hosted=False, panel_job="j1")
        self.assertNotIn("=panel", d._footer_text(100))

    def test_hollow_x_is_a_blank_cell_on_every_row_kind(self):
        def cell(text, x):
            cells = "".join(ch + "\0" * (dash.char_width(ch) - 1)
                            for ch in text if dash.char_width(ch))
            return cells[x]
        for extra in ({}, {"done": True, "backend": "devin", "indent": 1}):
            row = dict(frame_rows(1)[0], **extra)
            for hidden in (set(), {"done", "icon", "id"}):
                prefix = dash.job_row_parts(row, 120, hidden)[0]
                self.assertEqual(cell(prefix, dash.hollow_cursor_x(row, hidden)), " ")
        for kind, parts in (
            (dash.ROW_QUEUED, lambda r: dash.queued_row_parts(r, 120)[0]),
            (dash.ROW_PR_JOB, lambda r: dash.pr_job_row_parts(r, 120)[0]),
        ):
            r = {"kind": kind, "indent": 1, "state": "queued", "name": "n", "id": "q",
                 "prompt": "p", "label": "l", "after": ["j1"], "after_primary": "j1"}
            try:
                pre = parts(r)
            except (KeyError, TypeError):
                continue
            self.assertEqual(pre[dash.hollow_cursor_x(r, set())], " ")


class SelectorDrawTests(unittest.TestCase):
    def cursor_line_attrs(self, scr, y, x0=10, x1=40):
        return {scr.attr[y][x] for x in range(x0, x1)}

    def test_dashboard_active_cursor_row_is_reversed(self):
        d = frame_dash(panel_job="j1", active=False, cursor=2)
        scr = draw_frame(d)
        y = row_y(d, 2)
        self.assertTrue(all(a & dash.curses.A_REVERSE for a in self.cursor_line_attrs(scr, y)))
        self.assertNotIn(dash.HOLLOW_CURSOR_GLYPH, "".join(scr.line(r) for r in range(scr.h)))

    def test_job_active_cursor_row_is_hollow(self):
        d = frame_dash(panel_job="j1", active=True, cursor=2)
        scr = draw_frame(d)
        y = row_y(d, 2)
        self.assertFalse(any(a & dash.curses.A_REVERSE for a in self.cursor_line_attrs(scr, y)))
        x = dash.hollow_cursor_x(d.rows[2], d._hidden_cols())
        self.assertEqual(scr.text[y][x], dash.HOLLOW_CURSOR_GLYPH)
        # Only one marker on screen, on the cursor row.
        self.assertEqual(sum(scr.line(r).count(dash.HOLLOW_CURSOR_GLYPH) for r in range(scr.h)), 1)

    def test_no_panel_keeps_todays_cursor(self):
        d = frame_dash(panel_job=None, active=True, cursor=1)
        scr = draw_frame(d)
        y = row_y(d, 1)
        self.assertTrue(all(a & dash.curses.A_REVERSE for a in self.cursor_line_attrs(scr, y)))

    def test_hollow_on_the_prs_tab_row(self):
        d = frame_dash(panel_job="j1", active=True)
        row = {"kind": dash.ROW_PR, "id": "pr1", "tier": 0}
        self.assertEqual(dash.hollow_cursor_x(row, set()), 2)


class OpenRowDrawTests(unittest.TestCase):
    def test_open_row_is_underlined_and_points_at_the_panel(self):
        d = frame_dash(w=120, panel_job="j3", cursor=0)
        ri = next(i for i, r in enumerate(d.rows) if r["id"] == "j3")
        scr = draw_frame(d)
        y = row_y(d, ri)
        self.assertEqual(scr.text[y][119], dash.OPEN_ROW_GLYPH)
        self.assertTrue(scr.attr[y][119] & dash.curses.A_BOLD)
        name_x = scr.line(y).index("job number 3")
        self.assertTrue(scr.attr[y][name_x] & dash.curses.A_UNDERLINE)
        # Other rows carry no marker.
        others = [scr.line(row_y(d, i)) for i in range(len(d.rows)) if i != ri]
        self.assertFalse(any(dash.OPEN_ROW_GLYPH in t for t in others))
        # Visible row: no sticky line.
        self.assertFalse(any("open:" in scr.line(r) for r in range(scr.h)))

    def test_marker_does_not_collide_with_the_expand_button(self):
        long = frame_rows(3)
        for r in long:
            r["name"] = r["full_name"] = "x" * 300
        d = frame_dash(w=120, rows=long, panel_job=long[1]["id"])
        scr = draw_frame(d)
        y = row_y(d, 1)
        self.assertEqual(scr.line(y)[-5:], "[+] " + dash.OPEN_ROW_GLYPH)
        self.assertEqual(scr.line(row_y(d, 0))[-3:], "[+]")
        # The [+] of the open row is clicked where it is drawn.
        with mock.patch.object(d, "_toggle_name_expand") as tog:
            d._on_mouse(116, y, dash.curses.BUTTON1_CLICKED)
        tog.assert_called_once()

    def test_combines_with_the_cursor(self):
        d = frame_dash(w=120, panel_job="j3")
        ri = next(i for i, r in enumerate(d.rows) if r["id"] == "j3")
        d.cursor = ri
        scr = draw_frame(d)
        y = row_y(d, ri)
        name_x = scr.line(y).index("job number 3")
        a = scr.attr[y][name_x]
        self.assertTrue(a & dash.curses.A_REVERSE and a & dash.curses.A_UNDERLINE)

    def test_no_marker_outside_the_host(self):
        d = frame_dash(w=120, hosted=False, panel_job="j3")
        scr = draw_frame(d)
        self.assertFalse(any(dash.OPEN_ROW_GLYPH in scr.line(r) for r in range(scr.h)))


class StickyDrawTests(unittest.TestCase):
    H = 14  # table lines: H - ROWS_Y - 1

    def avail(self):
        return self.H - dash.ROWS_Y - 1

    def test_sticky_when_the_open_row_is_scrolled_away(self):
        rows = frame_rows(9)
        rows += [dict(r, id=f"k{i}", name=f"more {i}") for i, r in enumerate(frame_rows(9))]
        d = frame_dash(h=self.H, w=100, rows=rows, panel_job=rows[-1]["id"])
        scr = draw_frame(d)
        y = dash.ROWS_Y + self.avail() - 1
        self.assertEqual(d._sticky_y, y)
        self.assertIn("▶ open: done more 8", scr.line(y))
        self.assertIn("o = go to it", scr.line(y))
        self.assertTrue(scr.attr[y][4] & dash.curses.A_UNDERLINE)
        # Never both: the row itself is not drawn with a marker.
        self.assertEqual(sum(scr.line(r).count(dash.OPEN_ROW_GLYPH) for r in range(scr.h)), 1)

    def test_sticky_when_a_filter_hides_the_row(self):
        d = frame_dash(h=self.H, panel_job="gone")
        d.jobs = [{"_id": "gone", "name": "hidden job", "state": "idle"}]
        d.sidecar = {}
        d.activity_map = {}
        with mock.patch.object(dash._helper, "display_name", return_value="hidden job"), \
                mock.patch.object(dash._helper, "effective_state", return_value="idle"):
            scr = draw_frame(d)
        self.assertIn("▶ open: idle hidden job", scr.line(d._sticky_y))

    def test_no_sticky_off_the_jobs_tab_or_for_an_unresolved_devin(self):
        d = frame_dash(h=self.H, panel_job="gone")
        d.tab = dash.TAB_PRS
        self.assertFalse(d._sticky_wanted())
        d.tab = dash.TAB_JOBS
        d.panel_job = dash.DEVIN_LATEST + "x"
        self.assertFalse(d._sticky_wanted())

    def test_cursor_on_the_last_line_scrolls_past_the_sticky_line(self):
        rows = frame_rows(9) + [dict(r, id=f"k{i}") for i, r in enumerate(frame_rows(9))]
        d = frame_dash(h=self.H, w=100, rows=rows, panel_job=rows[-1]["id"])
        d.cursor = self.avail() - 1  # last table line without the sticky line
        d._clamp_scroll()
        self.assertEqual(d.scroll, 1)
        scr = draw_frame(d)
        self.assertLess(row_y(d, d.cursor), d._sticky_y)

    def test_click_on_the_sticky_line_goes_to_the_job(self):
        rows = frame_rows(9) + [dict(r, id=f"k{i}") for i, r in enumerate(frame_rows(9))]
        d = frame_dash(h=self.H, w=100, rows=rows, panel_job=rows[-1]["id"])
        draw_frame(d)
        with mock.patch.object(d, "_action_find_open_job") as find:
            d._on_mouse(5, d._sticky_y, dash.curses.BUTTON1_CLICKED)
        find.assert_called_once()


class PanelHelpTests(unittest.TestCase):
    def keys(self, sections):
        return {k for _t, rows in sections for k, _ in rows}

    def test_side_panel_section_in_the_jobs_help(self):
        titles = [t for t, _ in dash.Dashboard.HELP_JOBS_SECTIONS]
        self.assertIn("Side panel", titles)
        self.assertEqual(titles.index("Side panel"), titles.index("Open a job") + 1)
        keys = self.keys([dash.Dashboard.HELP_PANEL_SECTION])
        for k in ("O", "o / click ▶ open:", "Shift-Tab", "Ctrl-Shift-← / →", "Ctrl-Alt-← / →",
                  "Ctrl-Shift-↑ / ↓",
                  "Alt-Shift-← / →", "← on the open row", "drag the divider",
                  "double-click divider"):
            self.assertIn(k, keys)

    def test_keys_fit_the_help_key_column(self):
        # The help draws a key in a 22-cell field and the text at column 26, so a
        # longer key is overwritten and reads as cut off (found in step 5).
        for k, _ in dash.Dashboard.HELP_PANEL_SECTION[1]:
            self.assertLessEqual(dash.display_width(k), 22, k)

    def test_open_a_job_rows_mention_the_panel(self):
        rows = dict(dash.Dashboard.HELP_JOBS_SECTIONS)["Open a job"]
        self.assertIn("side panel", dict(rows)["Enter / → / click"])
        self.assertIn("O / o", dict(rows))

    def test_other_tabs_reach_the_panel_keys(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            d.tab = tab
            self.assertIn("Side panel", [t for t, _ in d._help_sections()])
        d.tab = dash.TAB_JOBS
        self.assertEqual(
            [t for t, _ in d._help_sections()].count("Side panel"), 1)


class CrashNoteTests(unittest.TestCase):
    """Review fix: a crash inside the host lost its traceback, because the
    pane closes as soon as the dashboard exits. main() writes it to
    SB_AGENTS_PANEL_NOTE and scripts/sb-agents prints it afterwards."""

    def test_writes_the_traceback(self):
        note = Path(tempfile.mkdtemp(prefix="sb-dash-note-")) / "note"
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            dash.write_panel_note(str(note))
        text = note.read_text()
        self.assertIn("crashed", text)
        self.assertIn("RuntimeError: boom", text)

    def test_no_path_writes_nothing(self):
        dash.write_panel_note("")  # must not raise

    def test_main_writes_it_only_in_the_host(self):
        src = dash_source()
        body = src[src.index("def main():"):]
        self.assertIn("if hosted:\n            write_panel_note(", body)


if __name__ == "__main__":
    unittest.main()
