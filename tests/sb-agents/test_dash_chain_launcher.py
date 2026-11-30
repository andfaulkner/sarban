#!/usr/bin/env python3
"""Unit tests for the chain launcher modal (H) in sb-agents-dash.

Covers the pure row helpers (chain_launcher_rows, chain_launcher_line) and
Dashboard._action_chain_launcher driven with a fake screen: rows render with
status and date, Enter expands a run chain or launches an unrun one, r runs
again, Enter on a job jumps to it, / filters, Esc closes, mouse, the idle
poll and a 40x10 screen.

Run directly:  python3 tests/sb-agents/test_dash_chain_launcher.py
"""

import curses
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

ESC = 27
ENTER = 10

JOBS = [
    {"_id": "a1", "name": "[C] Chain A [1/2] build it", "state": "done",
     "createdAt": "2026-11-20T10:00:00Z"},
    {"_id": "a2", "name": "[C] Chain A [2/2] check it", "state": "done",
     "createdAt": "2026-11-20T10:30:00Z"},
]


def make_repo(test):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    prompts = root / "docs" / "prompts"
    prompts.mkdir(parents=True)
    # Dated names sort newest first: Chain A, then Chain B.
    (prompts / "aaa-2026-02-01-prompt.md").write_text(
        "# Chain A\n\none\n-----[NEXT_PROMPT]-----\ntwo\n"
    )
    (prompts / "bbb-2026-01-01-prompt.md").write_text("# Chain B\n\nonly step\n")
    return root


def make(keys, h=40, w=100, jobs=JOBS):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (h, w)
    d.draw = lambda flush=True: None
    d._read_escape_seq = lambda: ""
    d._maybe_auto_refresh = mock.Mock(return_value=False)
    d.jobs = list(jobs)
    d.flash_msg = ""
    d.frames = []
    it = iter(keys)
    d._getch = lambda: next(it)

    def snap():
        d.frames.append([(c.args[0], c.args[1], c.args[2])
                         for c in d.scr.addnstr.call_args_list])
        d.scr.addnstr.reset_mock()

    d.scr.refresh.side_effect = snap
    return d


def frame_text(frame):
    """Text of one frame, one string per screen line, cells joined by x."""
    lines = {}
    for y, x, text in frame:
        lines.setdefault(y, []).append((x, text))
    return {y: "".join(t for _, t in sorted(parts)) for y, parts in lines.items()}


def frame_has(frame, needle):
    return any(needle in line for line in frame_text(frame).values())


def line_with(frame, needle):
    for line in frame_text(frame).values():
        if needle in line:
            return line
    return None


class LauncherBase(unittest.TestCase):
    def setUp(self):
        self.root = make_repo(self)
        for p in (
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(dash.os, "getcwd", return_value=str(self.root)),
        ):
            p.start()
            self.addCleanup(p.stop)


class RowHelperTests(unittest.TestCase):
    def chain(self, **kw):
        base = {"path": "/r/a-prompt.md", "rel": "docs/prompts/a-prompt.md",
                "title": "Chain A", "steps": 2, "status": "done",
                "last_run": "2026-11-20 10:00", "jobs": []}
        base.update(kw)
        return base

    def test_rows_expand_only_expanded_chains(self):
        job = {"id": "j", "step": 1, "total": 2, "name": "one", "state": "done"}
        a = self.chain(jobs=[job])
        b = self.chain(path="/r/b-prompt.md", title="Chain B", status="never",
                       last_run="")
        rows = dash.chain_launcher_rows([a, b], set())
        self.assertEqual([r["kind"] for r in rows], ["chain", "chain"])
        rows = dash.chain_launcher_rows([a, b], {a["path"]})
        self.assertEqual([r["kind"] for r in rows], ["chain", "job", "chain"])

    def test_run_chain_with_no_jobs_left_gets_a_note(self):
        a = self.chain(status="partial")
        rows = dash.chain_launcher_rows([a], {a["path"]})
        self.assertEqual([r["kind"] for r in rows], ["chain", "note"])

    def test_filter_matches_title_or_path(self):
        a = self.chain()
        b = self.chain(path="/r/b.md", rel="docs/prompts/zzz-prompt.md", title="Other")
        self.assertEqual(len(dash.chain_launcher_rows([a, b], set(), "zzz")), 1)
        self.assertEqual(len(dash.chain_launcher_rows([a, b], set(), "nomatch")), 0)

    def test_line_fills_width_and_shows_status_and_date(self):
        row = {"kind": "chain", "chain": self.chain()}
        segs = dash.chain_launcher_line(row, set(), 90)
        text = "".join(t for t, _ in segs)
        self.assertEqual(dash.display_width(text), 90)
        self.assertIn("▸ ✓ Chain A", text)
        self.assertIn("2 steps", text)
        self.assertIn("done", text)
        self.assertIn("2026-11-20 10:00", text)

    def test_unrun_chain_has_no_arrow_and_says_not_run(self):
        row = {"kind": "chain", "chain": self.chain(status="never", last_run="")}
        text = "".join(t for t, _ in dash.chain_launcher_line(row, set(), 90))
        self.assertTrue(text.startswith("   ◦ Chain A"))
        self.assertIn("not run", text)

    def test_narrow_line_drops_date_then_steps(self):
        row = {"kind": "chain", "chain": self.chain(title="A long chain title here")}
        text = "".join(t for t, _ in dash.chain_launcher_line(row, set(), 38))
        self.assertEqual(dash.display_width(text), 38)
        self.assertNotIn("2026", text)
        self.assertIn("done", text)

    def test_job_line(self):
        job = {"id": "j", "step": 1, "total": 2, "name": "build it", "state": "failed"}
        row = {"kind": "job", "chain": self.chain(), "job": job}
        segs = dash.chain_launcher_line(row, set(), 60)
        text = "".join(t for t, _ in segs)
        self.assertEqual(dash.display_width(text), 60)
        self.assertIn("✗ 1/2  build it", text)
        self.assertTrue(text.rstrip().endswith("failed"))
        self.assertEqual(segs[0][1], "failed")


class LauncherModalTests(LauncherBase):
    def test_no_chain_files(self):
        d = make([])
        with mock.patch.object(dash.os, "getcwd", return_value=str(self.root / "docs")):
            d._action_chain_launcher()
        self.assertEqual(d.flash_msg, "No chain files under docs/prompts/")
        self.assertEqual(d.frames, [])

    def test_rows_render_with_status_and_date(self):
        d = make([ESC])
        d._action_chain_launcher()
        self.assertEqual(len(d.frames), 1)
        frame = d.frames[0]
        self.assertTrue(frame_has(frame, "Chain launcher"))
        self.assertTrue(frame_has(frame, "2 chains"))
        a = line_with(frame, "Chain A")
        date = dash._chains.format_run_date(dash._chains.job_timestamp(JOBS[0]))
        self.assertIn("✓", a)
        self.assertIn("done", a)
        self.assertIn(date, a)
        b = line_with(frame, "Chain B")
        self.assertIn("not run", b)
        self.assertIn("1 step ", b)
        # Collapsed: no job rows yet.
        self.assertFalse(frame_has(frame, "build it"))

    def test_esc_closes(self):
        d = make([ESC])
        d._launch_chain_file = mock.Mock()
        d._action_chain_launcher()
        d._launch_chain_file.assert_not_called()
        self.assertEqual(d.flash_msg, "")

    def test_q_closes(self):
        d = make([ord("q")])
        d._action_chain_launcher()
        self.assertEqual(len(d.frames), 1)

    def test_enter_expands_a_run_chain_and_collapses_it_again(self):
        d = make([ENTER, ENTER, ESC])
        d._launch_chain_file = mock.Mock()
        d._action_chain_launcher()
        d._launch_chain_file.assert_not_called()
        self.assertTrue(frame_has(d.frames[1], "1/2  build it"))
        self.assertTrue(frame_has(d.frames[1], "2/2  check it"))
        self.assertIn("▾", line_with(d.frames[1], "Chain A"))
        self.assertFalse(frame_has(d.frames[2], "build it"))

    def test_right_and_left_expand_and_collapse(self):
        d = make([curses.KEY_RIGHT, curses.KEY_DOWN, curses.KEY_LEFT, ESC])
        d._action_chain_launcher()
        self.assertTrue(frame_has(d.frames[1], "build it"))
        self.assertFalse(frame_has(d.frames[3], "build it"))

    def test_enter_launches_an_unrun_chain(self):
        d = make([curses.KEY_DOWN, ENTER, ESC])

        def launched(item):
            d.flash_msg = f"Chain started: {item['title']}"
            return True

        d._launch_chain_file = mock.Mock(side_effect=launched)
        d._action_chain_launcher()
        d._launch_chain_file.assert_called_once()
        self.assertEqual(d._launch_chain_file.call_args.args[0]["title"], "Chain B")
        # The launcher stays open and shows the result.
        self.assertTrue(frame_has(d.frames[-1], "Chain started: Chain B"))

    def test_enter_on_unrun_chain_goes_through_confirm(self):
        d = make([curses.KEY_DOWN, ENTER, ESC])
        d._confirm = mock.Mock(return_value=False)
        with mock.patch.object(dash.subprocess, "Popen") as popen:
            d._action_chain_launcher()
        d._confirm.assert_called_once()
        self.assertEqual(d._confirm.call_args.args[0], "Run chain: Chain B")
        popen.assert_not_called()

    def test_r_runs_a_run_chain_again(self):
        d = make([ord("r"), ESC])
        d._launch_chain_file = mock.Mock(return_value=False)
        d._action_chain_launcher()
        item = d._launch_chain_file.call_args.args[0]
        self.assertEqual(item["title"], "Chain A")
        self.assertEqual(item["status"], "done")

    def test_r_on_a_job_row_runs_its_chain(self):
        d = make([ENTER, curses.KEY_DOWN, ord("r"), ESC])
        d._launch_chain_file = mock.Mock(return_value=False)
        d._action_chain_launcher()
        self.assertEqual(d._launch_chain_file.call_args.args[0]["title"], "Chain A")

    def test_enter_on_a_job_row_jumps_to_it(self):
        d = make([ENTER, curses.KEY_DOWN, curses.KEY_DOWN, ENTER])
        d._chain_launcher_jump = mock.Mock()
        d._action_chain_launcher()
        d._chain_launcher_jump.assert_called_once_with("a2")

    def test_jump_reveals_the_job_on_the_jobs_tab(self):
        d = make([])
        d.tab = dash.TAB_PRS
        d._switch_tab = mock.Mock()
        d._reveal_job = mock.Mock(return_value=False)
        d.search = ""
        d._chain_launcher_jump("a1")
        d._switch_tab.assert_called_once_with(dash.TAB_JOBS)
        d._reveal_job.assert_called_once_with("a1")
        self.assertIn("isn't in this list", d.flash_msg)

    def test_filter(self):
        d = make([ord("/"), ord("b"), ENTER, ESC])
        d._action_chain_launcher()
        typing = d.frames[2]
        self.assertTrue(frame_has(typing, "/ b_"))
        self.assertTrue(frame_has(typing, "Chain B"))
        self.assertFalse(frame_has(typing, "Chain A"))
        kept = d.frames[3]  # Enter keeps the filter and leaves typing
        self.assertTrue(frame_has(kept, "/ b"))
        self.assertFalse(frame_has(kept, "/ b_"))
        self.assertFalse(frame_has(kept, "Chain A"))

    def test_filter_letters_are_not_commands(self):
        d = make([ord("/"), ord("r"), ord("q"), ESC, ESC])
        d._launch_chain_file = mock.Mock()
        d._action_chain_launcher()
        d._launch_chain_file.assert_not_called()
        self.assertTrue(frame_has(d.frames[3], "/ rq_"))
        self.assertTrue(frame_has(d.frames[3], "No chains match 'rq'"))
        # The first Esc clears the filter, the second closes.
        self.assertEqual(len(d.frames), 5)
        self.assertTrue(frame_has(d.frames[4], "Chain A"))

    def test_o_copies_the_path(self):
        d = make([ord("o"), ESC])
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            d._action_chain_launcher()
        path = str(self.root / "docs" / "prompts" / "aaa-2026-02-01-prompt.md")
        cp.assert_called_once_with(path)
        self.assertEqual(d.flash_msg, f"Copied: {path}")

    def test_idle_tick_recollects_after_a_reload(self):
        d = make([-1, -1, ESC])
        d._maybe_auto_refresh = mock.Mock(side_effect=[True, False])
        real = dash._chains.collect_chains
        with mock.patch.object(dash._chains, "collect_chains", side_effect=real) as cc:
            d._action_chain_launcher()
        # Opening, then the tick that reloaded; the quiet tick reuses it.
        self.assertEqual(cc.call_count, 2)

    def test_running_updates_on_the_tick(self):
        running = [dict(JOBS[0], state="working")]
        d = make([-1, ESC])

        def reload_jobs():
            d.jobs = running
            return True

        d._maybe_auto_refresh = mock.Mock(side_effect=reload_jobs)
        d._action_chain_launcher()
        self.assertIn("done", line_with(d.frames[0], "Chain A"))
        self.assertIn("running", line_with(d.frames[1], "Chain A"))
        self.assertTrue(frame_has(d.frames[1], "1 running"))

    def test_small_screen_stays_inside_it(self):
        d = make([ENTER, curses.KEY_DOWN, ESC], h=10, w=40)
        d._action_chain_launcher()
        for frame in d.frames:
            for y, x, text in frame:
                self.assertLess(y, 10)
                self.assertLessEqual(x + dash.display_width(text), 40)
        self.assertTrue(frame_has(d.frames[0], "Chain A"))

    def test_opt_out_draws_full_screen(self):
        d = make([ESC])
        with mock.patch.object(dash.Dashboard, "MODAL_MENUS", False):
            d._action_chain_launcher()
        d.scr.erase.assert_called()
        self.assertTrue(frame_has(d.frames[0], "Chain A"))


class LauncherMouseTests(LauncherBase):
    def click(self, d, row, bstate):
        """getmouse() result for list row `row` of the last drawn box."""
        oy, ox, _, _ = d._modal_box
        return (0, ox + 1 + 5, oy + 1 + 2 + row, 0, bstate)

    def test_click_selects_and_double_click_acts(self):
        d = make([curses.KEY_MOUSE, curses.KEY_MOUSE, ESC])
        d._launch_chain_file = mock.Mock(return_value=False)
        events = []

        def getmouse():
            return events.pop(0)(d)

        events.append(lambda d: self.click(d, 1, curses.BUTTON1_CLICKED))
        events.append(lambda d: self.click(d, 1, curses.BUTTON1_DOUBLE_CLICKED))
        with mock.patch.object(dash.curses, "getmouse", side_effect=getmouse):
            d._action_chain_launcher()
        d._launch_chain_file.assert_called_once()
        self.assertEqual(d._launch_chain_file.call_args.args[0]["title"], "Chain B")

    def test_click_outside_the_box_closes(self):
        d = make([curses.KEY_MOUSE])
        with mock.patch.object(dash.curses, "getmouse",
                               return_value=(0, 0, 0, 0, curses.BUTTON1_CLICKED)):
            d._action_chain_launcher()
        self.assertEqual(len(d.frames), 1)


if __name__ == "__main__":
    unittest.main()
