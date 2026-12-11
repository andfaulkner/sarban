#!/usr/bin/env python3
"""Unit tests for the `stuck` job state.

A job whose turn is over counts as working while a background shell it
started still runs: Claude Code starts a new turn when the shell ends. A
shell that hangs never ends. The job then showed `working` for good, and a
queue behind it never moved (seen with a test script blocked in waitpid for
13 hours). Now, once nothing under the job's shells has run at all for
BG_QUIET_SECS after the turn ended, the job is `stuck` and a queue stops
waiting for it.

Covers bg_shells_only / bg_shell_pids / bg_mark / bg_quiet_secs,
claude_turn_verdict, job_activity, why_lines, is_zombie, parent_status and
stop_bg_shells in the helper, and the dashboard side: where `stuck` sorts,
its colour and legend line, and "Stop its background command" in the . menu.

Run directly:  python3 tests/sb-agents/test_bg_stuck.py
"""

import importlib.util
import json
import os
import signal
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

# No test may read the real hook records.
_TURNS_TMP = tempfile.TemporaryDirectory()
os.environ["SB_AGENTS_TURNS_DIR"] = _TURNS_TMP.name
os.environ.pop("SB_AGENTS_BG_QUIET_SECS", None)

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
helper = dash._helper

NOW = 1_800_000_000.0
LIMIT = helper.BG_QUIET_SECS
ACTIVE, IDLE, STUCK = (helper.ACTIVITY_ACTIVE, helper.ACTIVITY_IDLE,
                       helper.ACTIVITY_STUCK)


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z"
    )


def state_file(tempo="idle", ended=3600, tasks=1, kinds=("local_bash",),
               state="working", **inflight):
    """A state.json whose turn ended `ended` seconds ago."""
    flight = {"tasks": tasks, "queued": 0, "kinds": list(kinds),
              "drainableMonitors": 0}
    flight.update(inflight)
    return {"state": state, "tempo": tempo, "updatedAt": iso(NOW - ended),
            "inFlight": flight, "sessionId": "sess1"}


def proc(ppid, comm="claude", cpu=0.0):
    return {"ppid": ppid, "rss": 1000, "cpu": cpu, "comm": comm,
            "stopped": False}


def table(procs):
    children = {}
    for pid, p in procs.items():
        children.setdefault(p["ppid"], []).append(pid)
    return procs, children


def hung_tree(cpu=0.43):
    """50 the daemon's pty host (the roster pid), 51 Claude Code, 70 an MCP
    server, 60 the background shell, 61 the script, 62 its child."""
    return {50: proc(1), 51: proc(50), 70: proc(51, "node", cpu=9.0),
            60: proc(51, "/opt/homebrew/bin/bash", cpu=0.01),
            61: proc(60, "python3", cpu=cpu), 62: proc(61, "(bash)")}


def record(state="idle", age=3600, event="Stop", bg=1, pid=51):
    return {"v": 1, "state": state, "event": event, "at": NOW - age,
            "turn_at": NOW - age - 60, "bg": bg, "pid": pid, "job": "job1",
            "session_id": "sess1", "cwd": "/proj"}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.jobs = self.root / "jobs"
        self.jobdir = self.jobs / "job1"
        self.jobdir.mkdir(parents=True)
        self.turns = self.root / "turns"
        self.turns.mkdir()
        env = mock.patch.dict(os.environ, {"SB_AGENTS_TURNS_DIR": str(self.turns)})
        env.start()
        self.addCleanup(env.stop)
        # a process "ran" only when its ps cpu time says so
        pulse = mock.patch.object(helper, "process_pulse", return_value=None)
        pulse.start()
        self.addCleanup(pulse.stop)

    def job(self, on_disk):
        (self.jobdir / "state.json").write_text(json.dumps(on_disk))
        job = dict(on_disk)
        job.update({"_id": "job1", "_dir": str(self.jobdir)})
        return job

    def quiet(self, state, tree, now=NOW, **kw):
        procs, children = table(tree)
        return helper.bg_quiet_secs({"_dir": str(self.jobdir)}, state, 50,
                                    procs, children, now, **kw)


# ── What counts as "only background shells left" ────────────────────────────

class ShellsOnly(unittest.TestCase):
    def test_turn_over_with_one_shell(self):
        self.assertEqual(helper.bg_shells_only(state_file()), 1)

    def test_a_running_turn_is_never_it(self):
        self.assertEqual(helper.bg_shells_only(state_file("active")), 0)
        self.assertEqual(helper.bg_shells_only(state_file("blocked")), 0)

    def test_a_subagent_has_no_process_to_watch(self):
        both = state_file(tasks=2, kinds=("local_bash", "local_agent"))
        self.assertEqual(helper.bg_shells_only(both), 0)
        self.assertEqual(
            helper.bg_shells_only(state_file(kinds=("local_agent",))), 0)

    def test_a_scheduled_wake_starts_the_job_again(self):
        self.assertEqual(
            helper.bg_shells_only(state_file(wake={"at": 1})), 0)
        cron = state_file(tasks=2, kinds=("local_bash", "session_cron"))
        self.assertEqual(helper.bg_shells_only(cron), 0)

    def test_nothing_in_flight(self):
        self.assertEqual(helper.bg_shells_only(state_file(tasks=0, kinds=())), 0)
        self.assertEqual(helper.bg_shells_only({"tempo": "idle"}), 0)
        self.assertEqual(helper.bg_shells_only(None), 0)

    def test_a_monitor_is_not_a_shell_to_wait_for(self):
        only_monitor = state_file(tasks=1, drainableMonitors=1)
        self.assertEqual(helper.bg_shells_only(only_monitor), 0)

    def test_an_open_fan_entry_that_is_not_a_shell(self):
        state = state_file()
        state["fan"] = [{"id": "a", "kind": "shell"},
                        {"id": "b", "kind": "agent"}]
        self.assertEqual(helper.bg_shells_only(state), 0)
        state["fan"][1]["doneAt"] = 5
        self.assertEqual(helper.bg_shells_only(state), 1)


# ── Which processes are watched, and the mark ───────────────────────────────

class ShellProcesses(unittest.TestCase):
    def test_everything_under_the_shell_and_nothing_else(self):
        procs, children = table(hung_tree())
        self.assertEqual(helper.bg_shell_pids(50, procs, children), [60, 61, 62])

    def test_no_shell_no_processes(self):
        procs, children = table({50: proc(1), 51: proc(50), 70: proc(51, "node")})
        self.assertEqual(helper.bg_shell_pids(50, procs, children), [])

    def mark(self, tree, pulse=lambda pid: None):
        procs, children = table(tree)
        return helper.bg_mark(50, procs, children, pulse)

    def test_mark_is_steady_while_nothing_runs(self):
        self.assertEqual(self.mark(hung_tree()), self.mark(hung_tree()))

    def test_mark_ignores_what_is_not_under_a_shell(self):
        busy_mcp = hung_tree()
        busy_mcp[70]["cpu"] = 99.0
        busy_mcp[51]["cpu"] = 50.0
        self.assertEqual(self.mark(hung_tree()), self.mark(busy_mcp))

    def test_cpu_time_changes_the_mark(self):
        self.assertNotEqual(self.mark(hung_tree()), self.mark(hung_tree(cpu=0.44)))

    def test_a_process_that_started_or_ended_changes_the_mark(self):
        more = hung_tree()
        more[63] = proc(61, "sleep")
        self.assertNotEqual(self.mark(hung_tree()), self.mark(more))
        fewer = hung_tree()
        del fewer[62]
        self.assertNotEqual(self.mark(hung_tree()), self.mark(fewer))

    def test_freezing_and_letting_go_change_the_mark(self):
        # an hour paused with Ctrl-P must not read as an hour hung
        frozen = hung_tree()
        for pid in (60, 61, 62):
            frozen[pid]["stopped"] = True
        self.assertNotEqual(self.mark(hung_tree()), self.mark(frozen))

    def test_a_process_that_ran_without_a_cpu_tick_changes_the_mark(self):
        # a script that wakes once a minute uses less than ps can show
        beats = {61: "10/5/7"}
        before = self.mark(hung_tree(), beats.get)
        beats[61] = "10/6/8"
        self.assertNotEqual(before, self.mark(hung_tree(), beats.get))


class Pulse(unittest.TestCase):
    def test_this_process_has_one_and_it_moves(self):
        first = helper.process_pulse(os.getpid())
        if first is None:
            self.skipTest("no per-process counters here (sandbox, or not macOS / Linux)")
        sum(range(200_000))
        os.stat(".")
        self.assertNotEqual(first, helper.process_pulse(os.getpid()))

    def test_a_process_that_is_not_there(self):
        self.assertIsNone(helper.process_pulse(2 ** 30))


# ── The quiet clock ─────────────────────────────────────────────────────────

class QuietClock(Tmp):
    def test_first_sight_starts_the_clock(self):
        self.assertEqual(self.quiet(state_file(), hung_tree()), 0)

    def test_it_runs_while_nothing_under_the_shell_runs(self):
        self.quiet(state_file(), hung_tree(), now=NOW)
        self.assertEqual(
            self.quiet(state_file(), hung_tree(), now=NOW + 700), 700)

    def test_any_sign_of_life_starts_it_again(self):
        self.quiet(state_file(), hung_tree(), now=NOW)
        self.assertEqual(
            self.quiet(state_file(), hung_tree(cpu=0.5), now=NOW + 700), 0)
        self.assertEqual(
            self.quiet(state_file(), hung_tree(cpu=0.5), now=NOW + 800), 100)

    def test_it_never_starts_before_the_turn_ended(self):
        # the shell hung during a turn that then ran on for an hour
        self.quiet(state_file(ended=5000), hung_tree(), now=NOW - 4000)
        self.assertEqual(
            self.quiet(state_file(ended=100), hung_tree(), now=NOW), 100)

    def test_the_clock_is_kept_in_the_job_folder_for_every_reader(self):
        self.quiet(state_file(), hung_tree(), now=NOW)
        saved = json.loads((self.jobdir / helper.BG_WATCH_FILE).read_text())
        self.assertEqual(saved["since"], NOW)
        self.assertTrue(saved["mark"])

    def test_no_clock_when_more_than_shells_is_in_flight(self):
        self.assertIsNone(self.quiet(state_file("active"), hung_tree()))
        self.assertIsNone(
            self.quiet(state_file(kinds=("local_agent",)), hung_tree()))
        self.assertFalse((self.jobdir / helper.BG_WATCH_FILE).exists())

    def test_no_clock_without_a_job_folder(self):
        procs, children = table(hung_tree())
        self.assertIsNone(helper.bg_quiet_secs(
            {}, state_file(), 50, procs, children, NOW))

    def test_a_folder_that_cannot_be_written_never_gets_stuck(self):
        gone = {"_dir": str(self.root / "no-such-folder")}
        procs, children = table(hung_tree())
        for now in (NOW, NOW + 5000):
            self.assertEqual(helper.bg_quiet_secs(
                gone, state_file(), 50, procs, children, now), 0)

    def test_a_counted_shell_with_no_process_left_is_quiet_too(self):
        bare = {50: proc(1), 51: proc(50)}
        self.quiet(state_file(), bare, now=NOW)
        self.assertEqual(self.quiet(state_file(), bare, now=NOW + 1000), 1000)


class Limit(unittest.TestCase):
    def test_default(self):
        self.assertFalse(helper.bg_stuck(None))
        self.assertFalse(helper.bg_stuck(LIMIT - 1))
        self.assertTrue(helper.bg_stuck(LIMIT))

    def test_env_changes_it_and_zero_turns_it_off(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_BG_QUIET_SECS": "60"}):
            self.assertTrue(helper.bg_stuck(61))
        with mock.patch.dict(os.environ, {"SB_AGENTS_BG_QUIET_SECS": "0"}):
            self.assertFalse(helper.bg_stuck(10 ** 6))
        with mock.patch.dict(os.environ, {"SB_AGENTS_BG_QUIET_SECS": "soon"}):
            self.assertTrue(helper.bg_stuck(LIMIT))


# ── The verdict ─────────────────────────────────────────────────────────────

class Verdict(unittest.TestCase):
    def verdict(self, hook, bg_quiet, state=None):
        return helper.claude_turn_verdict(
            state_file() if state is None else state, hook, NOW - 3600, NOW,
            bg_quiet=bg_quiet)

    def test_a_shell_that_still_runs_is_working(self):
        for hook in (record(), record(bg=None), None):
            self.assertEqual(self.verdict(hook, LIMIT - 1)[0], ACTIVE)
            self.assertEqual(self.verdict(hook, None)[0], ACTIVE)

    def test_a_shell_that_has_not_run_for_the_limit_is_stuck(self):
        for hook in (record(), record(bg=None), None):
            level, why = self.verdict(hook, LIMIT + 5)
            self.assertEqual(level, STUCK)
            self.assertIn("turn over", why)
            self.assertIn("has not run for 15m", why)

    def test_hours_later_it_says_how_long(self):
        self.assertIn("for 12h", self.verdict(record(), 12 * 3600 + 5)[1])

    def test_a_missed_turn_end_can_be_stuck_too(self):
        hook = record(state="working", age=7200, event="PreToolUse")
        self.assertEqual(self.verdict(hook, LIMIT + 5)[0], STUCK)

    def test_a_running_turn_is_never_stuck(self):
        hook = record(state="working", age=30, event="PreToolUse")
        state = state_file("active", ended=30)
        self.assertEqual(self.verdict(hook, LIMIT + 5, state)[0], ACTIVE)
        self.assertEqual(self.verdict(None, LIMIT + 5, state)[0], ACTIVE)

    def test_a_question_on_screen_wins(self):
        state = state_file("blocked", ended=10)
        self.assertEqual(self.verdict(record(), LIMIT + 5, state)[0],
                         helper.ACTIVITY_BLOCKED)


# ── job_activity, the state shown, why ──────────────────────────────────────

class JobActivity(Tmp):
    def act(self, job, tree, now=NOW):
        procs, children = table(tree)
        return helper.job_activity(job, {"job1": 50}, procs, children, None,
                                   now=now, cache={}, mono=1000.0)

    def hook(self, **fields):
        (self.turns / "job1.json").write_text(json.dumps(record(**fields)))

    def test_a_hung_shell_is_working_then_stuck(self):
        job = self.job(state_file())
        self.hook()
        first = self.act(job, hung_tree())
        self.assertEqual(helper.effective_state(job, first), "working")
        almost = self.act(job, hung_tree(), now=NOW + LIMIT - 30)
        self.assertEqual(helper.effective_state(job, almost), "working")
        late = self.act(job, hung_tree(), now=NOW + LIMIT + 30)
        self.assertEqual(late["level"], STUCK)
        self.assertEqual(helper.effective_state(job, late), "stuck")
        self.assertEqual(late["bg_quiet"], LIMIT + 30)
        self.assertFalse(late["turn_over"])

    def test_without_the_hook_the_state_file_is_enough(self):
        job = self.job(state_file())
        self.act(job, hung_tree())
        late = self.act(job, hung_tree(), now=NOW + LIMIT + 30)
        self.assertEqual(helper.effective_state(job, late), "stuck")

    def test_a_shell_that_does_anything_stays_working(self):
        job = self.job(state_file())
        self.hook()
        self.act(job, hung_tree())
        for step in range(1, 8):
            a = self.act(job, hung_tree(cpu=0.43 + step / 100),
                         now=NOW + step * 600)
            self.assertEqual(helper.effective_state(job, a), "working", step)

    def test_a_job_that_carries_on_is_working_again(self):
        job = self.job(state_file())
        self.hook()
        self.act(job, hung_tree())
        self.assertEqual(
            self.act(job, hung_tree(), now=NOW + LIMIT + 30)["level"], STUCK)
        # the shell was killed, Claude Code started a new turn
        job = self.job(state_file("active", ended=-LIMIT - 60, tasks=0, kinds=()))
        self.hook(state="working", age=-LIMIT - 60, event="UserPromptSubmit")
        a = self.act(job, {50: proc(1), 51: proc(50)}, now=NOW + LIMIT + 90)
        self.assertEqual(helper.effective_state(job, a), "working")

    def test_a_subagent_is_never_called_stuck(self):
        job = self.job(state_file(kinds=("local_agent",)))
        self.hook()
        self.act(job, hung_tree())
        late = self.act(job, hung_tree(), now=NOW + 10 * LIMIT)
        self.assertEqual(helper.effective_state(job, late), "working")
        self.assertIsNone(late["bg_quiet"])

    def test_stuck_is_in_the_zombie_view(self):
        job = self.job(state_file())
        self.act(job, hung_tree())
        late = self.act(job, hung_tree(), now=NOW + LIMIT + 30)
        self.assertTrue(helper.is_zombie(job, late))

    def test_why_names_the_shells_and_the_limit(self):
        job = self.job(state_file())
        self.hook()
        self.act(job, hung_tree())
        late = self.act(job, hung_tree(), now=NOW + 2 * 3600)
        text = "\n".join(helper.why_lines(job, late, job, NOW + 2 * 3600))
        self.assertIn("job1  stuck", text)
        self.assertIn("because: hook: turn over (Stop); 1 background shell has "
                      "not run for 2h00", text)
        self.assertIn("background shells: nothing under them has run for 2h00 "
                      "(stuck after 15m)", text)


# ── The queue ───────────────────────────────────────────────────────────────

class QueueParent(Tmp):
    def status(self, marks, now, tree):
        procs, children = table(tree)
        return helper.parent_status(
            "job1", self.jobs, self.root / "archive", marks, now,
            roster={"job1": 50}, procs=procs, children=children)

    def test_a_running_shell_is_waited_for(self):
        self.job(state_file())
        marks = {}
        for step in range(8):
            self.assertEqual(
                self.status(marks, NOW + step * 600,
                            hung_tree(cpu=0.43 + step / 100)), "running")

    def test_a_stuck_parent_stops_holding_the_queue(self):
        self.job(state_file())
        marks = {}
        self.assertEqual(self.status(marks, NOW, hung_tree()), "running")
        self.assertEqual(
            self.status(marks, NOW + LIMIT - 30, hung_tree()), "running")
        # stuck now; the usual settle time still applies
        late = NOW + LIMIT + 30
        self.assertEqual(self.status(marks, late, hung_tree()), "running")
        self.assertEqual(
            self.status(marks, late + helper.QUEUE_SETTLE_SECS + 1, hung_tree()),
            "finished")
        # a step that also waits on something else asks again every pass
        self.assertEqual(
            self.status(marks, late + helper.QUEUE_SETTLE_SECS + 6, hung_tree()),
            "finished")
        log = (self.jobs / "queue-watch.log").read_text()
        self.assertIn("job1 stuck: 1 background shell has not run for 17m; "
                      "the queue goes on", log)
        self.assertEqual(log.count("\n"), 1)

    def test_a_paused_parent_is_waited_for(self):
        self.job(state_file())
        marks = {}
        frozen = hung_tree()
        for pid in frozen:
            if pid != 50:  # the pty host keeps running
                frozen[pid]["stopped"] = True
        for step in range(5):
            self.assertEqual(
                self.status(marks, NOW + step * 10 * LIMIT, frozen), "running")

    def test_a_subagent_is_waited_for_however_long(self):
        self.job(state_file(kinds=("local_agent",)))
        marks = {}
        for step in range(5):
            self.assertEqual(
                self.status(marks, NOW + step * 10 * LIMIT, hung_tree()),
                "running")

    def test_the_limit_can_be_turned_off(self):
        self.job(state_file())
        marks = {}
        with mock.patch.dict(os.environ, {"SB_AGENTS_BG_QUIET_SECS": "0"}):
            for step in range(5):
                self.assertEqual(
                    self.status(marks, NOW + step * 10 * LIMIT, hung_tree()),
                    "running")


# ── Stopping the shells by hand ─────────────────────────────────────────────

class StopShells(unittest.TestCase):
    def test_kills_everything_under_the_shells_and_nothing_else(self):
        procs, children = table(hung_tree())
        sent = []
        with mock.patch.object(helper.os, "kill",
                               side_effect=lambda pid, sig: sent.append((pid, sig))):
            count = helper.stop_bg_shells(50, procs, children)
        self.assertEqual(count, 3)
        self.assertEqual(sorted(sent), [(60, signal.SIGKILL), (61, signal.SIGKILL),
                                        (62, signal.SIGKILL)])

    def test_nothing_to_stop(self):
        procs, children = table({50: proc(1), 51: proc(50)})
        with mock.patch.object(helper.os, "kill") as kill:
            self.assertEqual(helper.stop_bg_shells(50, procs, children), 0)
        kill.assert_not_called()


# ── The dashboard ───────────────────────────────────────────────────────────

class DashTables(unittest.TestCase):
    def test_stuck_sorts_after_blocked_and_before_working(self):
        for rank in (dash.state_rank, dash.attention_rank):
            self.assertLess(rank("blocked"), rank("stuck"))
            self.assertLess(rank("stuck"), rank("working"))

    def test_stuck_has_its_own_colour(self):
        self.assertEqual(dash.STATE_COLORS["stuck"], dash.C_RED)
        self.assertTrue(helper.state_color("stuck"))

    def test_the_legend_explains_it(self):
        states = dict(dict(dash.Dashboard._LEGEND_SECTIONS)[
            "State (colour-coded in the State column)"])
        self.assertIn("background command", states["stuck"])

    def test_a_stuck_chain_step_is_flagged(self):
        self.assertEqual(dash.CHAIN_JOB_GLYPHS["stuck"], "!")


STOP_BG = ("Stop its background command…", "", "_action_stop_bg", ())


def row(state="stuck", **kw):
    r = {"kind": dash.ROW_JOB, "id": "job1", "name": "My job", "state": state,
         "pid": 50, "backend": "claude", "alive": True}
    r.update(kw)
    return r


class MenuEntry(unittest.TestCase):
    def test_offered_on_a_stuck_job_only(self):
        self.assertIn(STOP_BG, dash.job_action_entries(row(), 0))
        for state in ("working", "idle", "blocked", "done"):
            self.assertNotIn(STOP_BG, dash.job_action_entries(row(state), 0), state)

    def test_not_offered_for_a_selection(self):
        self.assertNotIn(STOP_BG, dash.job_action_entries(row(), 2))


class StopBgDash:
    _action_stop_bg = dash.Dashboard._action_stop_bg
    _resume_rows = dash.Dashboard._resume_rows

    def __init__(self, rows, jobs_dir, confirm=True):
        self.rows, self.cursor, self.jobs_dir = rows, 0, jobs_dir
        self.confirm, self.asked, self.reloads, self.flash_msg = confirm, [], 0, ""

    def _confirm(self, title, items):
        self.asked.append((title, items))
        return self.confirm

    def reload(self, force_devin=False):
        self.reloads += 1


class StopBgAction(Tmp):
    def run_action(self, d, tree=None):
        sent = []
        with mock.patch.object(helper, "read_process_table",
                               return_value=table(tree or hung_tree())), \
             mock.patch.object(helper.os, "kill",
                               side_effect=lambda pid, sig: sent.append(pid)):
            d._action_stop_bg()
        return sorted(sent)

    def stuck_job(self):
        state = state_file()
        state["fan"] = [
            {"id": "a", "kind": "shell", "label": "python3 tests/x.py  >  log"},
            {"id": "b", "kind": "shell", "label": "ls", "doneAt": 5},
        ]
        self.job(state)

    def test_kills_the_command_after_asking_and_names_it(self):
        self.stuck_job()
        d = StopBgDash([row()], self.jobs)
        self.assertEqual(self.run_action(d), [60, 61, 62])
        title, items = d.asked[0]
        self.assertIn("job1", title)
        self.assertEqual(items, ["python3 tests/x.py > log"])
        self.assertEqual(d.reloads, 1)
        self.assertIn("Stopped the background command (3 process(es))", d.flash_msg)

    def test_no_kill_when_the_answer_is_no(self):
        self.stuck_job()
        d = StopBgDash([row()], self.jobs, confirm=False)
        self.assertEqual(self.run_action(d), [])
        self.assertEqual(d.reloads, 0)

    def test_a_job_with_no_background_command(self):
        d = StopBgDash([row()], self.jobs)
        self.assertEqual(
            self.run_action(d, {50: proc(1), 51: proc(50)}), [])
        self.assertEqual(d.flash_msg, dash.STOP_BG_NONE_MSG)
        self.assertEqual(d.asked, [])

    def test_only_a_running_claude_job(self):
        for bad in (row(backend="devin"), row(pid=None),
                    row(kind=dash.ROW_QUEUED)):
            d = StopBgDash([bad], self.jobs)
            self.assertEqual(self.run_action(d), [])
            self.assertEqual(d.flash_msg, dash.STOP_BG_ROW_MSG)
        d = StopBgDash([], self.jobs)
        self.assertEqual(self.run_action(d), [])


if __name__ == "__main__":
    unittest.main()
