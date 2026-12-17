#!/usr/bin/env python3
"""Unit tests for the "new code: restart" notice in sb-agents-dash: a
dashboard keeps the code it started with, so it says when its files changed
on disk and can relaunch itself through the wrapper's hand-off.

Run directly:  python3 tests/sb-agents/test_dash_restart.py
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


class TempDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def file(self, name, text="x = 1\n"):
        path = self.dir / name
        path.write_text(text)
        return path


class CodeFilesTests(unittest.TestCase):
    def test_code_files_are_the_dash_and_the_modules_it_loads(self):
        top = {p.name for p in dash.CODE_FILES if p.parent == SCRIPTS_DIR}
        self.assertEqual(top, {
            "sb-agents-dash.py", "sb-agents-helper.py", "sb-agents-jira.py",
            "sb-agents-docker.py", "sb-agents-chains.py", "sb-agents-views.py",
            "sb-agents-branches.py", "sb-agents-awake.py", "sb-agents-panel.py", "sb-agents-turns.py",
            "sb-agents-sidekick.py", "sb-agents-setup.py",
        })
        for path in dash.CODE_FILES:
            self.assertTrue(path.is_file(), path)

    def test_every_dash_part_is_a_code_file(self):
        parts = {p.resolve() for p in (SCRIPTS_DIR / "sb-agents-dash").glob("*.py")}
        self.assertTrue(parts)
        self.assertLessEqual(parts, set(dash.CODE_FILES))
        # Nothing else: the twelve files above plus the parts.
        self.assertEqual(len(dash.CODE_FILES), 12 + len(parts))

    def test_nothing_is_stale_right_after_start(self):
        self.assertEqual(dash.stale_code_files(), [])

    def test_the_code_on_disk_compiles(self):
        self.assertEqual(dash.broken_code_files(), [])


class StaleTests(TempDir):
    def test_a_touched_file_is_stale_and_named(self):
        a, b = self.file("a.py"), self.file("b.py")
        start = dash.code_stamp([a, b])
        self.assertEqual(dash.stale_code_files(start), [])
        st = os.stat(b)
        os.utime(b, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
        self.assertEqual(dash.stale_code_files(start), ["b.py"])

    def test_a_deleted_file_is_stale(self):
        a = self.file("a.py")
        start = dash.code_stamp([a])
        a.unlink()
        self.assertEqual(dash.stale_code_files(start), ["a.py"])

    def test_broken_files_are_the_ones_that_do_not_compile(self):
        good, bad = self.file("good.py"), self.file("bad.py", "def (:\n")
        missing = self.dir / "gone.py"
        self.assertEqual(dash.broken_code_files([good, bad, missing]), ["bad.py", "gone.py"])


class PartNameTests(TempDir):
    """A part is named by its path below SCRIPT_DIR (sb-agents-dash/x.py), so
    code_edit_in_progress asks git about a file that exists."""

    def part(self):
        return next(p for p in dash.CODE_FILES if p.parent.name == "sb-agents-dash")

    def test_a_changed_part_is_named_by_its_path_below_the_scripts_dir(self):
        part = self.part()
        start = dash.code_stamp()
        now = dict(start)
        now[str(part)] = (start[str(part)] or 0) + 1
        self.assertEqual(dash.stale_code_files(start, now), ["sb-agents-dash/" + part.name])

    def test_a_changed_entry_file_keeps_its_bare_name(self):
        entry = (SCRIPTS_DIR / "sb-agents-dash.py").resolve()
        start = dash.code_stamp()
        now = dict(start)
        now[str(entry)] = (start[str(entry)] or 0) + 1
        self.assertEqual(dash.stale_code_files(start, now), ["sb-agents-dash.py"])

    def test_in_progress_is_asked_about_the_part_file_itself(self):
        part = self.part()
        start = dash.code_stamp()
        now = dict(start)
        now[str(part)] = (start[str(part)] or 0) + 1
        names = dash.stale_code_files(start, now)
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return mock.Mock(returncode=0)

        dash.code_edit_in_progress(names, run=run)
        asked = Path(calls[-1][-1])
        self.assertEqual(asked, dash.SCRIPT_DIR / "sb-agents-dash" / part.name)
        self.assertTrue(asked.is_file(), asked)

    def test_a_broken_part_is_named_by_its_path_below_the_scripts_dir(self):
        (self.dir / "sb-agents-dash").mkdir()
        bad = self.file("sb-agents-dash/bad.py", "def (:\n")
        good = self.file("good.py")
        with mock.patch.object(dash, "SCRIPT_DIR", self.dir):
            self.assertEqual(dash.broken_code_files([good, bad]), ["sb-agents-dash/bad.py"])


def make(resume_file=None):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.resume_file = resume_file
    d.handoff_exit = False
    d.flash_msg = ""
    d.rows = [{"id": "aaaa0001"}, {"id": "bbbb0002"}]
    d.cursor = 1
    d.zombie_mode = False
    d.tab = dash.TAB_JOBS
    return d


class InProgressTests(unittest.TestCase):
    """A changed file that differs from HEAD is a job's edit in progress."""

    def run_git(self, *codes, error=None):
        """A stand-in for subprocess.run: one exit code per git call."""
        calls, left = [], list(codes)

        def run(argv, **kw):
            calls.append(argv)
            if error:
                raise error
            return mock.Mock(returncode=left.pop(0))

        return run, calls

    def test_differs_from_head_is_in_progress(self):
        run, calls = self.run_git(0, 1)
        self.assertTrue(dash.code_edit_in_progress(["sb-agents-dash.py"], run=run))
        git = ["git", "--no-optional-locks", "-C", str(dash.SCRIPT_DIR)]
        self.assertEqual(calls[0], git + ["rev-parse", "--is-inside-work-tree"])
        self.assertEqual(calls[1], git + ["diff", "--quiet", "HEAD", "--",
                                          str(dash.SCRIPT_DIR / "sb-agents-dash.py")])

    def test_matches_head_is_not(self):
        run, _ = self.run_git(0, 0)
        self.assertFalse(dash.code_edit_in_progress(["sb-agents-dash.py"], run=run))

    def test_outside_a_checkout_is_not_and_diff_is_never_asked(self):
        # There `git diff HEAD -- file` exits 1 too (it compares two paths).
        run, calls = self.run_git(128)
        self.assertFalse(dash.code_edit_in_progress(["a.py"], run=run))
        self.assertEqual(len(calls), 1)

    def test_no_git_or_a_hung_git_is_not(self):
        for error in (OSError("no git"), dash.subprocess.TimeoutExpired("git", 5)):
            run, _ = self.run_git(error=error)
            self.assertFalse(dash.code_edit_in_progress(["a.py"], run=run), error)

    def test_real_git_outside_a_checkout(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(dash, "SCRIPT_DIR", Path(tmp)):
            (Path(tmp) / "a.py").write_text("x = 1\n")
            self.assertFalse(dash.code_edit_in_progress(["a.py"]))

    def test_real_git_on_the_checkout(self):
        # Whatever state the checkout is in, a file that matches HEAD reads
        # as not in progress and the answer agrees with git itself.
        for name in ("sb-agents-views.py", "sb-agents-dash.py", "sb-agents-dash/prefs.py"):
            rc = dash.subprocess.run(
                ["git", "-C", str(dash.SCRIPT_DIR), "diff", "--quiet", "HEAD", "--",
                 str(dash.SCRIPT_DIR / name)], capture_output=True).returncode
            if rc in (0, 1):
                self.assertEqual(dash.code_edit_in_progress([name]), rc == 1, name)


class StaleCacheTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(dash, "code_edit_in_progress", return_value=False)
        self.in_progress = patch.start()
        self.addCleanup(patch.stop)

    def test_a_file_a_job_is_still_editing_does_not_count_yet(self):
        d = make()
        self.in_progress.return_value = True
        with mock.patch.object(dash, "stale_code_files", return_value=["x.py"]), \
                mock.patch.object(dash.time, "monotonic", return_value=100.0):
            self.assertEqual(d._stale_code(), ())
        self.in_progress.return_value = False  # committed
        with mock.patch.object(dash, "stale_code_files", return_value=["x.py"]), \
                mock.patch.object(dash.time, "monotonic",
                                  return_value=100.0 + dash.CODE_CHECK_SECS):
            self.assertEqual(d._stale_code(), ("x.py",))

    def test_disk_is_read_at_most_once_per_interval(self):
        d = make()
        with mock.patch.object(dash, "stale_code_files", return_value=["x.py"]) as read, \
                mock.patch.object(dash.time, "monotonic", return_value=100.0):
            self.assertEqual(d._stale_code(), ("x.py",))
            self.assertEqual(d._stale_code(), ("x.py",))
        self.assertEqual(read.call_count, 1)
        with mock.patch.object(dash, "stale_code_files", return_value=[]) as read, \
                mock.patch.object(dash.time, "monotonic",
                                  return_value=100.0 + dash.CODE_CHECK_SECS):
            self.assertEqual(d._stale_code(), ())
        self.assertEqual(read.call_count, 1)

    def test_a_failed_check_reads_as_not_stale(self):
        d = make()
        with mock.patch.object(dash, "stale_code_files", side_effect=OSError("boom")):
            self.assertEqual(d._stale_code(), ())


class RestartTests(TempDir):
    def test_restart_hands_off_to_the_wrapper_on_the_same_row(self):
        resume = self.dir / "resume"
        d = make(str(resume))
        d._action_restart_dashboard()
        self.assertTrue(d.handoff_exit)
        # Line 1: the command the wrapper runs before relaunching (nothing).
        # Line 2: the row to select when the dashboard is back.
        self.assertEqual(resume.read_text(), ":\nbbbb0002\n")

    def test_restart_with_no_rows(self):
        resume = self.dir / "resume"
        d = make(str(resume))
        d.rows = []
        d._action_restart_dashboard()
        self.assertEqual(resume.read_text(), ":\n\n")
        self.assertTrue(d.handoff_exit)

    def test_no_restart_while_a_code_file_does_not_compile(self):
        resume = self.dir / "resume"
        d = make(str(resume))
        with mock.patch.object(dash, "broken_code_files", return_value=["sb-agents-dash.py"]):
            d._action_restart_dashboard()
        self.assertFalse(d.handoff_exit)
        self.assertFalse(resume.exists())
        self.assertIn("sb-agents-dash.py does not compile", d.flash_msg)

    def test_no_restart_without_the_wrapper(self):
        d = make(None)
        d._action_restart_dashboard()
        self.assertFalse(d.handoff_exit)
        self.assertIn("quit (q) and run ./sb agents again", d.flash_msg)


class EntryPointTests(unittest.TestCase):
    def test_the_actions_menu_offers_restart_on_every_tab(self):
        for tab in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            entries = dash.global_action_entries(tab, False)
            methods = [e[2] for e in entries]
            self.assertIn("_action_restart_dashboard", methods, tab)
            self.assertTrue(callable(getattr(dash.Dashboard, "_action_restart_dashboard")))

    def test_a_click_on_the_chip_restarts(self):
        d = make()
        d._restart_span = (40, 62)
        d._awake_span = None
        d._tab_spans = []
        d._action_restart_dashboard = mock.Mock()
        d._on_mouse(41, dash.TABS_Y, curses.BUTTON1_CLICKED)
        d._action_restart_dashboard.assert_called_once_with()

    def test_a_click_beside_the_chip_does_not(self):
        d = make()
        d._restart_span = (40, 62)
        d._awake_span = None
        d._tab_spans = []
        d._action_restart_dashboard = mock.Mock()
        d._on_mouse(62, dash.TABS_Y, curses.BUTTON1_CLICKED)
        d._on_mouse(41, dash.TABS_TOP_Y, curses.BUTTON1_CLICKED)
        d._action_restart_dashboard.assert_not_called()


if __name__ == "__main__":
    unittest.main()
