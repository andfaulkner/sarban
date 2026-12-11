#!/usr/bin/env python3
"""Unit tests for pausing / resuming jobs (Ctrl-P) in sb-agents-dash and the
`pause` / `resume` helper subcommands.

Run directly:  python3 tests/sb-agents/test_dash_pause.py
"""

import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
helper = dash._helper

PROCS = ({50: {"ppid": 1}}, {50: [51]})


class PauseDash:
    _action_pause = dash.Dashboard._action_pause
    _action_stop = dash.Dashboard._action_stop
    _action_kill = dash.Dashboard._action_kill
    _delete_job_rows = dash.Dashboard._delete_job_rows
    _open_in_claude = dash.Dashboard._open_in_claude
    _pause_eligible_rows = dash.Dashboard._pause_eligible_rows
    _resume_rows = dash.Dashboard._resume_rows
    _resolve_ids = dash.Dashboard._resolve_ids
    groups = ()

    def __init__(self, rows, ids=None, selected=()):
        self.rows = rows
        self.cursor = 0
        self._ids = ids if ids is not None else [rows[0]["id"]]
        self.selected = set(selected)
        self.flash_msg = ""
        self.reloads = []
        self.resume_file = ""
        self.handoff_exit = False
        self.run = []

    def _get_action_ids(self):
        return self._ids

    def _confirm(self, title, items):
        return True

    def reload(self, force_devin=False):
        self.reloads.append(force_devin)

    def _keylog(self, msg):
        pass

    def _run_foreground(self, cmd, token):
        self.run.append((cmd, token))

    def _handoff_or_run(self, cmd, token):
        self.run.append((cmd, token))

    def _prune_groups(self, ids):
        pass


def row(rid, state="working", pid=50, backend="claude", alive=True,
        kind=None, **kw):
    r = {
        "id": rid, "kind": kind or dash.ROW_JOB, "state": state, "pid": pid,
        "backend": backend, "alive": alive, "name": rid, "category": "",
        "date_display": "", "paused": state == "paused",
    }
    r.update(kw)
    return r


def patched(**results):
    pause = mock.Mock(side_effect=results.get("pause"), return_value=2)
    resume = mock.Mock(side_effect=results.get("resume"), return_value=2)
    return (
        mock.patch.object(helper, "read_process_table", return_value=PROCS),
        mock.patch.object(helper, "pause_tree", pause),
        mock.patch.object(helper, "resume_tree", resume),
        pause, resume,
    )


class ActionPause(unittest.TestCase):
    def run_action(self, d, **results):
        rp, pt, rt, pause, resume = patched(**results)
        with rp, pt, rt:
            d._action_pause()
        return pause, resume

    def test_pauses_live_claude_row(self):
        d = PauseDash([row("job1")], selected={"job1"})
        pause, resume = self.run_action(d)
        pause.assert_called_once_with("claude", 50, *PROCS)
        resume.assert_not_called()
        self.assertEqual(d.selected, set())
        self.assertEqual(d.reloads, [True])
        self.assertEqual(d.flash_msg, "Paused 1 job(s) — Ctrl-P resumes")

    def test_resumes_paused_row(self):
        d = PauseDash([row("job1", state="paused")])
        pause, resume = self.run_action(d)
        resume.assert_called_once_with("claude", 50, *PROCS)
        pause.assert_not_called()
        self.assertEqual(d.flash_msg, "Resumed 1 job(s)")
        self.assertEqual(d.reloads, [True])

    def test_mixed_selection_pauses_only_running(self):
        rows = [row("a", pid=50), row("b", state="paused", pid=60),
                row("c", pid=70)]
        d = PauseDash(rows, ids=["a", "b", "c"])
        pause, resume = self.run_action(d)
        self.assertEqual([c.args[1] for c in pause.call_args_list], [50, 70])
        resume.assert_not_called()

    def test_all_paused_selection_resumes_all(self):
        rows = [row("a", state="paused"), row("b", state="paused", pid=60)]
        d = PauseDash(rows, ids=["a", "b"])
        pause, resume = self.run_action(d)
        self.assertEqual(resume.call_count, 2)
        pause.assert_not_called()

    def test_no_live_rows_flashes(self):
        d = PauseDash([row("a", state="done", alive=False)])
        pause, resume = self.run_action(d)
        pause.assert_not_called()
        self.assertEqual(d.flash_msg, "No running jobs to pause")
        self.assertEqual(d.reloads, [])

    def test_queued_row_pauses_its_queue_step(self):
        # Not started, so no process: the step itself is paused, as p does.
        q = row("q", state="queued", kind=dash.ROW_QUEUED)
        d = PauseDash([q])
        d._pause_queued_rows = mock.Mock()
        pause, resume = self.run_action(d)
        d._pause_queued_rows.assert_called_once_with([q])
        pause.assert_not_called()
        resume.assert_not_called()

    def test_selection_of_queued_rows_pauses_their_steps(self):
        q1 = row("q1", state="queued", kind=dash.ROW_QUEUED)
        q2 = row("q2", state="queued", kind=dash.ROW_QUEUED)
        d = PauseDash([row("job1"), q1, q2], selected={"q1", "q2"})
        d._pause_queued_rows = mock.Mock()
        pause, resume = self.run_action(d)
        d._pause_queued_rows.assert_called_once_with([q1, q2])
        pause.assert_not_called()

    def test_mixed_selection_pauses_the_jobs_only(self):
        q1 = row("q1", state="queued", kind=dash.ROW_QUEUED)
        d = PauseDash([row("job1"), q1], ids=["job1", "q1"],
                      selected={"job1", "q1"})
        d._pause_queued_rows = mock.Mock()
        pause, resume = self.run_action(d)
        d._pause_queued_rows.assert_not_called()
        pause.assert_called_once_with("claude", 50, *PROCS)
        self.assertEqual(d.flash_msg, "Paused 1 job(s) — Ctrl-P resumes")

    def test_devin_row_needs_pid_not_alive(self):
        d = PauseDash([row("dv", backend="devin", alive=None, pid=77)])
        pause, _ = self.run_action(d)
        pause.assert_called_once_with("devin", 77, *PROCS)

    def test_failed_rows_reported(self):
        d = PauseDash([row("abcdefghij1"), row("klmnopqrst2", pid=60)],
                      ids=["abcdefghij1", "klmnopqrst2"])
        self.run_action(d, pause=[0, 3])
        self.assertEqual(
            d.flash_msg, "Paused 1 job(s) — Ctrl-P resumes — 1 not paused: abcdefgh")


class StopOpenResume(unittest.TestCase):
    def test_stop_resumes_paused_row_before_claude_stop(self):
        d = PauseDash([row("job1", state="paused")])
        calls = []
        rp, pt, rt, _, resume = patched()
        resume.side_effect = lambda *a: calls.append("resume") or 2
        with rp, pt, rt, mock.patch.object(
            dash.subprocess, "run",
            side_effect=lambda *a, **k: calls.append(a[0][:2]),
        ):
            d._action_stop()
        self.assertEqual(calls, ["resume", ["claude", "stop"]])

    def test_stop_leaves_running_rows_alone(self):
        d = PauseDash([row("job1")])
        rp, pt, rt, _, resume = patched()
        with rp, pt, rt, mock.patch.object(dash.subprocess, "run"):
            d._action_stop()
        resume.assert_not_called()

    def test_kill_resumes_paused_row_first(self):
        d = PauseDash([row("job1", state="paused")])
        calls = []
        rp, pt, rt, _, resume = patched()
        resume.side_effect = lambda *a: calls.append("resume") or 2
        with rp, pt, rt, mock.patch.object(
            dash.subprocess, "run",
            side_effect=lambda *a, **k: calls.append(a[0][:2]),
        ), mock.patch.object(helper, "prune_pr_links_cache"):
            d._action_kill()
        self.assertEqual(calls[0], "resume")
        self.assertEqual(calls[1], ["claude", "stop"])

    def test_open_in_claude_resumes_paused_row(self):
        d = PauseDash([row("job1", state="paused", cwd="/")])
        rp, pt, rt, _, resume = patched()
        with rp, pt, rt:
            d._open_in_claude(d.rows[0])
        resume.assert_called_once_with("claude", 50, *PROCS)
        self.assertEqual(len(d.run), 1)

    def test_open_in_claude_running_row_does_not_resume(self):
        d = PauseDash([row("job1", cwd="/")])
        rp, pt, rt, _, resume = patched()
        with rp, pt, rt:
            d._open_in_claude(d.rows[0])
        resume.assert_not_called()


class Entries(unittest.TestCase):
    def labels(self, r, n=0):
        return [(e[0], e[1], e[2]) for e in dash.job_action_entries(r, n)]

    def test_running_job_offers_pause(self):
        r = row("j", mem_kb=100)
        self.assertIn(("Pause", "Ctrl-P", "_action_pause"), self.labels(r))

    def test_paused_job_offers_resume(self):
        r = row("j", state="paused")
        es = self.labels(r)
        self.assertIn(("Resume", "Ctrl-P", "_action_pause"), es)
        self.assertNotIn(("Pause", "Ctrl-P", "_action_pause"), es)

    def test_selection_menu(self):
        es = self.labels(row("j"), 2)
        names = [e[0] for e in es]
        self.assertEqual(names.index("Pause / resume"), names.index("Stop") + 1)

    def test_headers(self):
        chain = {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:x", "name": "x",
                 "state": "working"}
        self.assertIn(("Pause / resume steps", "Ctrl-P", "_action_pause"),
                      self.labels(chain))
        group = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "jobgroup:g",
                 "name": "g", "state": "working"}
        self.assertIn(("Pause / resume members", "Ctrl-P", "_action_pause"),
                      self.labels(group))


class Wiring(unittest.TestCase):
    def test_help_lists_ctrl_p_and_not_z(self):
        keys = [k for _, items in dash.Dashboard.HELP_SECTIONS for k, _ in items]
        self.assertIn("Ctrl-P", keys)
        self.assertNotIn("Z", keys)
        text = " ".join(d for _, items in dash.Dashboard.HELP_SECTIONS
                        for _, d in items)
        self.assertIn("paused = frozen with Ctrl-P", text)

    def test_state_tables(self):
        self.assertIn("paused", dash.STATE_ORDER)
        self.assertLess(dash.STATE_ORDER.index("running"),
                        dash.STATE_ORDER.index("paused"))
        self.assertLess(dash.STATE_ORDER.index("paused"),
                        dash.STATE_ORDER.index("stale"))
        self.assertEqual(dash.STATE_COLORS["paused"], dash.C_BLUE)
        self.assertNotIn("paused", dash.ATTENTION_ORDER)

    def test_enrich_exposes_pid_alive_paused(self):
        job = {"_id": "job1", "state": "working", "name": "n",
               "createdAt": "", "updatedAt": ""}
        act = {"level": "paused", "alive": True, "paused": True, "pid": 50,
               "last_output": None, "bg_active": 0}
        e = dash.enrich_job(job, {}, set(), activity_map={"job1": act})
        self.assertEqual((e["pid"], e["alive"], e["paused"]), (50, True, True))
        self.assertEqual(e["state"], "paused")
        r = dash._make_job_row(e)
        self.assertEqual((r["pid"], r["alive"], r["paused"]), (50, True, True))


class ParkedState(unittest.TestCase):
    """listed_state / job_mid_turn / state_color for jobs parked in a queue."""

    def test_job_mid_turn(self):
        settled = {"state": "idle", "tempo": "idle", "inFlight": {"tasks": 0},
                   "fan": [{"doneAt": "2026-11-30T00:00:00Z"}]}
        self.assertTrue(helper.job_mid_turn({**settled, "state": "working"}))
        self.assertFalse(helper.job_mid_turn(settled))
        self.assertTrue(helper.job_mid_turn(
            {**settled, "fan": [{"doneAt": None, "name": "Bash"}]}))
        self.assertTrue(helper.job_mid_turn({**settled, "inFlight": {"tasks": 1}}))

    def test_listed_state_is_parked_whatever_the_process_does(self):
        cases = (
            ({"_id": "j3", "state": "working"}, {"level": helper.ACTIVITY_PAUSED}),
            ({"_id": "j3", "state": "stopped"}, None),
            ({"_id": "j3", "state": "working"}, {"level": helper.ACTIVITY_STALE}),
        )
        for job, act in cases:
            self.assertEqual(helper.listed_state(job, act, {"j3"}), "parked")
        self.assertEqual(
            helper.listed_state(cases[0][0], cases[0][1], set()), "paused")
        self.assertEqual(helper.listed_state(cases[1][0], None, ()), "stopped")
        self.assertEqual(
            helper.listed_state(cases[2][0], cases[2][1], {"other"}), "stale")

    def test_parked_constant_and_colour(self):
        self.assertEqual(helper.STATE_PARKED, "parked")
        self.assertEqual(helper.state_color("parked"), helper.MAGENTA)
        self.assertNotEqual(helper.state_color("parked"),
                            helper.state_color("paused"))


class PauseResumeIds(unittest.TestCase):
    def run_cmd(self, ids, action, roster, lock=None, count=2):
        out = io.StringIO()
        rp, pt, rt, pause, resume = patched()
        pause.return_value = resume.return_value = count
        with rp, pt, rt, mock.patch.object(
            helper, "read_roster", return_value=roster
        ), mock.patch.object(
            helper, "devin_lock_pid", side_effect=lambda i: (lock or {}).get(i)
        ), redirect_stdout(out):
            ok = helper.pause_resume_ids(ids, action)
        return ok, out.getvalue(), pause, resume

    def test_claude_and_devin_ids(self):
        ok, out, pause, _ = self.run_cmd(
            ["abc", "dev"], "pause", {"abc": 50}, {"dev": 77})
        self.assertTrue(ok)
        self.assertEqual(
            [c.args[:2] for c in pause.call_args_list],
            [("claude", 50), ("devin", 77)])
        self.assertIn("paused abc (2 processes)", out)
        self.assertIn("paused dev (2 processes)", out)

    def test_resume(self):
        ok, out, _, resume = self.run_cmd(["abc"], "resume", {"abc": 50})
        self.assertTrue(ok)
        resume.assert_called_once()
        self.assertIn("resumed abc (2 processes)", out)

    def test_unknown_id_fails(self):
        ok, out, pause, _ = self.run_cmd(["nope"], "pause", {})
        self.assertFalse(ok)
        self.assertIn("nope: not running", out)
        pause.assert_not_called()

    def test_zero_processes_fails(self):
        ok, out, _, _ = self.run_cmd(["abc"], "pause", {"abc": 50}, count=0)
        self.assertFalse(ok)
        self.assertIn("abc: nothing to pause", out)

    def test_resume_refuses_a_held_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper.write_queue(tmp, [{
                "id": "h3", "after": ["j1"], "job_id": "abc", "prompt": "p",
                "name": "n", "backend": "claude",
            }])
            out = io.StringIO()
            rp, pt, rt, _, resume = patched()
            with rp, pt, rt, mock.patch.object(
                helper, "read_roster", return_value={"abc": 50, "other": 60}
            ), redirect_stdout(out):
                ok = helper.pause_resume_ids(["abc", "other"], "resume", tmp)
                paused_ok = helper.pause_resume_ids(["abc"], "pause", tmp)
        self.assertFalse(ok)
        self.assertIn("abc: parked in a queue (step h3) — "
                      "sb agents-cli queue --rm h3 takes it out first",
                      out.getvalue())
        self.assertIn("resumed other", out.getvalue())
        self.assertEqual([c.args[:2] for c in resume.call_args_list],
                         [("claude", 60)])
        self.assertTrue(paused_ok)

    def test_cli_passes_the_jobs_dir(self):
        args = helper.build_parser().parse_args(
            ["--jobs-dir", "/x/jobs", "resume", "a"])
        with mock.patch.object(helper, "pause_resume_ids",
                               return_value=True) as prid:
            helper.cmd_pause_resume(args)
        self.assertEqual(str(prid.call_args.args[2]), "/x/jobs")

    def test_cli_exit_code(self):
        args = helper.build_parser().parse_args(["pause", "a", "b"])
        self.assertEqual((args.command, args.job_id), ("pause", ["a", "b"]))
        with mock.patch.object(helper, "pause_resume_ids", return_value=False):
            with self.assertRaises(SystemExit) as cm:
                helper.cmd_pause_resume(args)
        self.assertEqual(cm.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
