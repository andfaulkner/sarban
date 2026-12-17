#!/usr/bin/env python3
"""Unit tests for dealing with `stuck` jobs.

A stuck job waits on a background command in which nothing has run for a
while. Nothing on the machine says whether that command is hung, only quiet,
or meant to keep running (a server), so a person answers:

- stop the command: the job is told it ended and carries on;
- keep waiting: the job shows `working` until the command ends;
- leave it running: the job shows `idle`, and a queue behind it goes on.

The last two are marks kept in the job's folder (set_bg_ack), so every
dashboard, the queue watcher and the CLI read the same answer, and they hold
only for the commands the job had when they were given.

Covers, in the helper: the marks, claude_turn_verdict / job_activity /
parent_status with a mark, bg_commands, bg_auto_stop_due, why_lines and
`sb agents-cli stuck`. In the dashboard: W and its dialog, the "N stuck" chip
(its focus stop on the tabs row, and the list of stuck jobs it opens), the
message for a job that has just become stuck, the Settings row that stops a
hung command by itself, the menu entry and the footer hint.

Run directly:  python3 tests/sb-agents/test_stuck_answers.py
"""

import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_bg_stuck as bs  # noqa: E402

dash, helper = bs.dash, bs.helper
NOW, LIMIT = bs.NOW, bs.LIMIT
ACTIVE, IDLE, STUCK = bs.ACTIVE, bs.IDLE, bs.STUCK
WAIT, LEAVE = helper.BG_ACK_WAIT, helper.BG_ACK_LEAVE
state_file, proc, table, hung_tree, record = (
    bs.state_file, bs.proc, bs.table, bs.hung_tree, bs.record)


def fan_state(*ids, **kw):
    """A state.json whose turn is over, with these background shells open."""
    state = state_file(tasks=len(ids) or 1, **kw)
    state["fan"] = [
        {"id": i, "kind": "shell", "label": f"run  {i}.sh",
         "startedAt": (NOW - 4000) * 1000}
        for i in ids
    ] + [{"id": "old", "kind": "shell", "label": "ls", "doneAt": 5}]
    return state


class Tmp(bs.Tmp):
    def ack(self, state, tree=None):
        procs, children = table(tree or hung_tree())
        return helper.bg_ack(self.jobdir, state, 50, procs, children)

    def mark(self, kind, state, tree=None, now=NOW):
        procs, children = table(tree or hung_tree())
        return helper.set_bg_ack(self.jobdir, kind, state, 50, procs, children,
                                 now)


# ── The marks ───────────────────────────────────────────────────────────────

class Marks(Tmp):
    def test_none_until_someone_says_so(self):
        self.assertIsNone(self.ack(fan_state("a")))

    def test_set_and_read_back(self):
        state = fan_state("a")
        for kind in (WAIT, LEAVE):
            self.assertTrue(self.mark(kind, state))
            self.assertEqual(self.ack(state), kind)

    def test_it_is_about_the_commands_the_job_has_now(self):
        self.mark(WAIT, fan_state("a", "b"))
        # one of them ended: the answer still stands for the other
        self.assertEqual(self.ack(fan_state("a")), WAIT)
        # a command the answer was not given for: checked again
        self.assertIsNone(self.ack(fan_state("a", "c")))
        self.assertIsNone(self.ack(fan_state("c")))

    def test_no_commands_no_mark(self):
        self.mark(LEAVE, fan_state("a"))
        self.assertIsNone(self.ack(fan_state(), {50: proc(1), 51: proc(50)}))

    def test_nothing_to_mark(self):
        self.assertFalse(self.mark(WAIT, fan_state(), {50: proc(1)}))
        self.assertFalse(self.mark("forever", fan_state("a")))
        self.assertEqual(helper.read_bg_watch(self.jobdir), {})

    def test_clearing_it(self):
        state = fan_state("a")
        self.mark(WAIT, state)
        self.assertTrue(helper.set_bg_ack(self.jobdir, None, None))
        self.assertIsNone(self.ack(state))
        self.assertTrue(helper.set_bg_ack(self.jobdir, None, None))  # twice is fine

    def test_without_fan_ids_the_shell_pids_stand_in(self):
        state = state_file()  # counts a shell, lists none
        self.assertEqual(
            helper.bg_ack_keys(state, 50, *table(hung_tree())), ["pid:60"])
        self.assertTrue(self.mark(LEAVE, state))
        self.assertEqual(self.ack(state), LEAVE)
        other = hung_tree()
        other[80] = proc(51, "zsh")
        self.assertIsNone(self.ack(state, other))

    def test_the_quiet_clock_keeps_the_mark_when_it_starts_again(self):
        state = fan_state("a")
        self.quiet(state, hung_tree())
        self.mark(WAIT, state)
        self.quiet(state, hung_tree(cpu=0.99), now=NOW + 60)  # the command ran
        data = helper.read_bg_watch(self.jobdir)
        self.assertEqual(data["since"], NOW + 60)
        self.assertEqual(data["ack"]["as"], WAIT)
        self.assertEqual(data["ack"]["shells"], ["a"])

    def test_a_broken_file_is_no_mark(self):
        (self.jobdir / helper.BG_WATCH_FILE).write_text("[1, 2")
        self.assertIsNone(self.ack(fan_state("a")))
        (self.jobdir / helper.BG_WATCH_FILE).write_text(
            json.dumps({"ack": {"as": "wait", "shells": "a"}}))
        self.assertIsNone(self.ack(fan_state("a")))

    def test_a_folder_that_cannot_be_written(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("ro")):
            self.assertFalse(self.mark(WAIT, fan_state("a")))


# ── What a mark does to the state shown ─────────────────────────────────────

class Verdict(unittest.TestCase):
    def verdict(self, hook, bg_quiet, ack, state=None):
        return helper.claude_turn_verdict(
            state_file() if state is None else state, hook, NOW - 3600, NOW,
            bg_quiet=bg_quiet, bg_ack=ack)

    def test_keep_waiting_is_working_however_long(self):
        for hook in (record(), record(bg=None), None):
            self.assertEqual(self.verdict(hook, 50 * LIMIT, WAIT)[0], ACTIVE)
            self.assertEqual(self.verdict(hook, 5, WAIT)[0], ACTIVE)

    def test_left_running_is_idle_at_once(self):
        for hook in (record(), record(bg=None), None):
            for quiet in (5, LIMIT + 5):
                level, why = self.verdict(hook, quiet, LEAVE)
                self.assertEqual(level, IDLE)
                self.assertIn("1 background shell left running on purpose", why)

    def test_a_mark_never_hides_a_running_turn_or_a_question(self):
        hook = record(state="working", age=30, event="PreToolUse")
        running = state_file("active", ended=30)
        for ack in (WAIT, LEAVE):
            self.assertEqual(self.verdict(hook, None, ack, running)[0], ACTIVE)
            self.assertEqual(self.verdict(None, None, ack, running)[0], ACTIVE)
            self.assertEqual(
                self.verdict(record(), LIMIT + 5, ack,
                             state_file("blocked", ended=10))[0],
                helper.ACTIVITY_BLOCKED)


class JobActivity(Tmp):
    def act(self, job, tree=None, now=NOW):
        procs, children = table(tree or hung_tree())
        return helper.job_activity(job, {"job1": 50}, procs, children, None,
                                   now=now, cache={}, mono=1000.0)

    def stuck_job(self):
        job = self.job(fan_state("a"))
        (self.turns / "job1.json").write_text(json.dumps(record()))
        self.act(job)
        late = self.act(job, now=NOW + LIMIT + 30)
        self.assertEqual(helper.effective_state(job, late), "stuck")
        self.assertIsNone(late["bg_ack"])
        return job

    def test_keep_waiting_shows_working_again(self):
        job = self.stuck_job()
        self.mark(WAIT, job)
        late = self.act(job, now=NOW + 3 * LIMIT)
        self.assertEqual(helper.effective_state(job, late), "working")
        self.assertEqual(late["bg_ack"], WAIT)
        self.assertFalse(helper.is_zombie(job, late))

    def test_left_running_shows_idle(self):
        job = self.stuck_job()
        self.mark(LEAVE, job)
        late = self.act(job, now=NOW + 3 * LIMIT)
        self.assertEqual(helper.effective_state(job, late), "idle")
        self.assertEqual(late["bg_ack"], LEAVE)

    def test_a_new_command_is_checked_again(self):
        job = self.stuck_job()
        self.mark(WAIT, job)
        job = self.job(fan_state("a", "b"))
        tree = hung_tree()
        self.act(job, tree, now=NOW + 3 * LIMIT)
        late = self.act(job, tree, now=NOW + 5 * LIMIT)
        self.assertEqual(helper.effective_state(job, late), "stuck")
        self.assertIsNone(late["bg_ack"])

    def test_why_names_the_mark_and_how_to_take_it_away(self):
        job = self.stuck_job()
        self.mark(LEAVE, job)
        late = self.act(job, now=NOW + 3 * LIMIT)
        text = "\n".join(helper.why_lines(job, late, job, NOW + 3 * LIMIT))
        self.assertIn("job1  idle", text)
        self.assertIn("background shells: marked 'left running'", text)
        self.assertIn("sb agents-cli stuck clear job1", text)


class QueueParent(Tmp):
    def status(self, marks, now, tree=None):
        procs, children = table(tree or hung_tree())
        return helper.parent_status(
            "job1", self.jobs, self.root / "archive", marks, now,
            roster={"job1": 50}, procs=procs, children=children)

    def test_keep_waiting_holds_the_queue_however_long(self):
        state = fan_state("a")
        self.job(state)
        self.mark(WAIT, state)
        marks = {}
        for step in range(6):
            self.assertEqual(self.status(marks, NOW + step * 10 * LIMIT), "running")
        self.assertFalse((self.jobs / "queue-watch.log").exists())

    def test_left_running_lets_the_queue_go_on_without_waiting_for_stuck(self):
        state = fan_state("a")
        self.job(state)
        self.mark(LEAVE, state)
        marks = {}
        self.assertEqual(self.status(marks, NOW), "running")  # settle time
        self.assertEqual(
            self.status(marks, NOW + helper.QUEUE_SETTLE_SECS + 1), "finished")
        log = (self.jobs / "queue-watch.log").read_text()
        self.assertIn("job1: 1 background shell left running on purpose "
                      "(marked so); the queue goes on", log)
        self.assertNotIn("stuck", log)


# ── What the dialog and the CLI show ────────────────────────────────────────

class Commands(Tmp):
    def info(self, state, tree=None, now=NOW):
        procs, children = table(tree or hung_tree())
        return helper.bg_commands(self.jobdir, state, 50, procs, children, now)

    def test_a_stuck_job(self):
        state = fan_state("a")
        self.info(state)
        info = self.info(state, now=NOW + LIMIT + 60)
        self.assertEqual(info["commands"], [
            {"id": "a", "label": "run a.sh", "started": NOW - 4000}])
        self.assertEqual(info["pids"], [60, 61, 62])
        self.assertEqual(info["quiet"], LIMIT + 60)
        self.assertTrue(info["stuck"])
        self.assertIsNone(info["ack"])
        self.assertEqual(helper.bg_quiet_text(info),
                         "nothing under it has run for 16m")

    def test_not_stuck_yet_says_when(self):
        info = self.info(fan_state("a", ended=120))
        self.assertFalse(info["stuck"])
        self.assertIn("(stuck after 15m)", helper.bg_quiet_text(info))

    def test_a_mark_is_named(self):
        state = fan_state("a")
        self.mark(WAIT, state)
        info = self.info(state)
        self.assertEqual(info["ack"], WAIT)
        self.assertIn("(marked 'keep waiting')", helper.bg_quiet_text(info))

    def test_mid_turn_there_is_no_clock(self):
        info = self.info(fan_state("a", tempo="active"))
        self.assertIsNone(info["quiet"])
        self.assertFalse(info["stuck"])
        self.assertEqual(len(info["commands"]), 1)
        self.assertIn("mid-turn", helper.bg_quiet_text(info))


class AutoStop(unittest.TestCase):
    def test_never_unless_asked(self):
        self.assertFalse(helper.bg_auto_stop_due(50 * LIMIT, None))

    def test_only_a_stuck_job_and_only_after_the_extra_time(self):
        self.assertFalse(helper.bg_auto_stop_due(LIMIT - 1, 0))
        self.assertTrue(helper.bg_auto_stop_due(LIMIT, 0))
        self.assertFalse(helper.bg_auto_stop_due(LIMIT + 899, 900))
        self.assertTrue(helper.bg_auto_stop_due(LIMIT + 900, 900))
        self.assertFalse(helper.bg_auto_stop_due(None, 0))

    def test_not_when_the_check_is_off(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_BG_QUIET_SECS": "0"}):
            self.assertFalse(helper.bg_auto_stop_due(50 * LIMIT, 0))


class Cli(Tmp):
    def run_cli(self, *argv, tree=None, activity=None):
        args = helper.build_parser().parse_args(
            ["--jobs-dir", str(self.jobs), "stuck", *argv])
        sent, out, err = [], io.StringIO(), io.StringIO()
        amap = {"job1": {"alive": True, "pid": 50, "level": STUCK,
                         "bg_ack": None, **(activity or {})}}
        code = 0
        with mock.patch.object(helper, "read_roster", return_value={"job1": 50}), \
             mock.patch.object(helper, "read_process_table",
                               return_value=table(tree or hung_tree())), \
             mock.patch.object(helper, "build_activity_map",
                               return_value=(amap, {}, {})), \
             mock.patch.object(helper.os, "kill",
                               side_effect=lambda pid, sig: sent.append(pid)), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                helper.cmd_stuck(args)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + err.getvalue(), sorted(sent)

    def setUp(self):
        super().setUp()
        self.job(dict(fan_state("a"), name="Fix the tests"))

    def test_list_names_the_job_and_its_command(self):
        code, text, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("job1", text)
        self.assertIn("Fix the tests", text)
        self.assertIn("run a.sh", text)
        self.assertIn("stuck stop <id>", text)

    def test_list_as_json(self):
        rows = json.loads(self.run_cli("--json")[1])
        self.assertEqual(rows[0]["id"], "job1")
        self.assertEqual(rows[0]["state"], "stuck")
        self.assertEqual(rows[0]["commands"][0]["label"], "run a.sh")

    def test_nothing_stuck(self):
        code, text, _ = self.run_cli(activity={"level": ACTIVE})
        self.assertEqual(code, 0)
        self.assertIn("No stuck jobs", text)

    def test_stop_kills_the_command_only(self):
        code, text, sent = self.run_cli("stop", "job1")
        self.assertEqual((code, sent), (0, [60, 61, 62]))
        self.assertIn("the job is told and carries on", text)

    def test_stop_with_no_command_fails(self):
        code, text, sent = self.run_cli(
            "stop", "job1", tree={50: proc(1), 51: proc(50)})
        self.assertEqual((code, sent), (1, []))
        self.assertIn("no background command", text)

    def test_wait_leave_and_clear_write_the_mark(self):
        for action, kind in (("wait", WAIT), ("leave", LEAVE)):
            code, text, sent = self.run_cli(action, "job1")
            self.assertEqual((code, sent), (0, []))
            self.assertIn(f"marked '{helper.BG_ACK_TEXT[kind]}'", text)
            self.assertEqual(self.ack(fan_state("a")), kind)
        self.assertEqual(self.run_cli("clear", "job1")[0], 0)
        self.assertIsNone(self.ack(fan_state("a")))

    def test_a_job_that_is_not_running(self):
        with mock.patch.object(helper, "read_roster", return_value={}):
            args = helper.build_parser().parse_args(
                ["--jobs-dir", str(self.jobs), "stuck", "wait", "job1"])
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                helper.cmd_stuck(args)
        self.assertIn("job1: not running", out.getvalue())

    def test_an_action_needs_a_job(self):
        code, text, _ = self.run_cli("stop")
        self.assertEqual(code, 1)
        self.assertIn("needs at least one job id", text)
        code, text, _ = self.run_cli("stop", "nope")
        self.assertEqual(code, 1)
        self.assertIn("no single job matches 'nope'", text)


# ── The dashboard ───────────────────────────────────────────────────────────

def row(state="stuck", jid="job1", **kw):
    r = {"kind": dash.ROW_JOB, "id": jid, "name": "My job", "state": state,
         "pid": 50, "backend": "claude", "alive": True, "bg_ack": None}
    r.update(kw)
    return r


def target(state="stuck", pids=(60, 61), ack=None, quiet=1000.0, jid="job1"):
    return {"row": row(state, jid), "info": {
        "commands": [{"id": "a", "label": "run a.sh", "started": NOW - 4000}],
        "pids": list(pids), "quiet": quiet, "limit": float(LIMIT),
        "stuck": state == "stuck", "ack": ack}}


class DialogText(unittest.TestCase):
    def actions(self, *targets):
        return [c[0] for c in dash.bg_dialog_choices(list(targets))]

    def test_a_stuck_job_gets_the_three_answers_first(self):
        self.assertEqual(self.actions(target()), [
            dash.BG_STOP, dash.BG_WAIT, dash.BG_LEAVE, dash.BG_STOP_JOB,
            dash.BG_OPEN])

    def test_no_process_left_means_nothing_to_stop(self):
        self.assertNotIn(dash.BG_STOP, self.actions(target(pids=())))

    def test_a_marked_job_can_have_its_mark_cleared(self):
        self.assertIn(dash.BG_CLEAR, self.actions(target("working", ack=WAIT)))
        self.assertNotIn(dash.BG_CLEAR, self.actions(target()))

    def test_several_jobs_get_the_answers_only(self):
        got = self.actions(target(), target(jid="job2"))
        self.assertEqual(got, [dash.BG_STOP, dash.BG_WAIT, dash.BG_LEAVE])
        labels = [c[1] for c in dash.bg_dialog_choices([target(), target(jid="job2")])]
        self.assertEqual(labels[0], "Stop the commands")

    def test_one_job_lists_what_it_waits_on(self):
        lines = dash.bg_dialog_lines([target()], now=NOW)
        self.assertEqual(lines[0], "stuck: nothing under it has run for 16m")
        self.assertEqual(lines[1], "  run a.sh  (started 1h06 ago)")
        gone = dash.bg_dialog_lines([target(pids=())], now=NOW)
        self.assertIn("no process is left under it", gone[-1])

    def test_a_job_the_table_hides_has_no_row_to_stop_or_open(self):
        hidden = dict(target(), hidden=True)
        self.assertEqual(self.actions(hidden),
                         [dash.BG_STOP, dash.BG_WAIT, dash.BG_LEAVE])
        self.assertEqual(dash.bg_dialog_lines([hidden], now=NOW)[-1],
                         dash.BG_HIDDEN_LINE)
        self.assertNotIn(dash.BG_HIDDEN_LINE,
                         dash.bg_dialog_lines([target()], now=NOW))

    def test_several_jobs_get_a_line_each(self):
        lines = dash.bg_dialog_lines(
            [target(), target("working", ack=WAIT, jid="job2")], now=NOW)
        self.assertEqual(lines[0], "job1  stuck 16m  run a.sh")
        self.assertEqual(lines[1], "job2  working 16m [keep waiting]  run a.sh")


class DialogKeys(unittest.TestCase):
    class D:
        _bg_dialog = dash.Dashboard._bg_dialog
        decode_escape_key = staticmethod(lambda seq: None)

        def __init__(self, keys, esc=""):
            self.scr, self.drawn, self.esc = mock.Mock(), [], esc
            self._getch = iter(keys).__next__

        def _menu_frame(self, rows=None, cols=None):
            return 20, 76, lambda y, x, text, attr=0: self.drawn.append(text)

        def _read_escape_seq(self):
            return self.esc

    def pick(self, keys, targets=None):
        d = self.D(keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            got = d._bg_dialog(targets or [target()])
        return got, d

    def test_a_digit_picks(self):
        self.assertEqual(self.pick([ord("1")])[0], dash.BG_STOP)
        self.assertEqual(self.pick([ord("3")])[0], dash.BG_LEAVE)

    def test_arrows_and_enter(self):
        self.assertEqual(self.pick([dash.curses.KEY_DOWN, 10])[0], dash.BG_WAIT)
        self.assertEqual(self.pick([10])[0], dash.BG_STOP)

    def test_esc_and_q_change_nothing(self):
        self.assertIsNone(self.pick([27])[0])
        self.assertIsNone(self.pick([-1, ord("q")])[0])
        self.assertIsNone(self.pick([ord("9"), ord("q")])[0])  # no such row

    def test_it_shows_the_job_the_command_and_the_choices(self):
        _, d = self.pick([ord("q")])
        text = "\n".join(d.drawn)
        self.assertIn("Background command — job1 My job", text)
        self.assertIn("stuck: nothing under it has run for 16m", text)
        self.assertIn("run a.sh", text)
        for label in ("Stop the command", "Keep waiting", "Leave it running",
                      "Stop the job", "Open the job"):
            self.assertIn(label, text)


class StuckDash:
    _action_bg_command = dash.Dashboard._action_bg_command
    _action_next_stuck = dash.Dashboard._action_next_stuck
    _stuck_watch = dash.Dashboard._stuck_watch
    _draw_stuck_chip = dash.Dashboard._draw_stuck_chip
    _resume_rows = dash.Dashboard._resume_rows
    zombie_mode, tab = False, dash.TAB_JOBS

    def __init__(self, rows, jobs_dir, pick=None, selected=(), stuck_ids=()):
        self.rows, self.cursor, self.jobs_dir = rows, 0, jobs_dir
        self.pick, self.selected, self.stuck_ids = pick, set(selected), stuck_ids
        self.dialogs, self.reloads, self.flash_msg = [], 0, ""
        self.opened = self.stops = 0
        self.drawn, self.attrs = [], []

    def _bg_dialog(self, targets):
        self.dialogs.append(targets)
        return self.pick

    def reload(self, force_devin=False):
        self.reloads += 1

    def _clamp_scroll(self):
        pass

    def _enter_job(self):
        self.opened += 1

    def _action_stop(self):
        self.stops += 1

    def _safe_addstr(self, y, x, text, attr=0):
        self.drawn.append((y, x, text))
        self.attrs.append(attr)


class WAction(Tmp):
    def setUp(self):
        super().setUp()
        self.state = fan_state("a")
        self.job(self.state)

    def run_w(self, d, tree=None):
        sent = []
        with mock.patch.object(helper, "read_process_table",
                               return_value=table(tree or hung_tree())), \
             mock.patch.object(helper.os, "kill",
                               side_effect=lambda pid, sig: sent.append(pid)):
            d._action_bg_command()
        return sorted(sent)

    def test_it_shows_the_command_of_the_job_under_the_cursor(self):
        d = StuckDash([row()], self.jobs)
        self.assertEqual(self.run_w(d), [])
        info = d.dialogs[0][0]["info"]
        self.assertEqual(info["commands"][0]["label"], "run a.sh")
        self.assertEqual(info["pids"], [60, 61, 62])
        self.assertEqual((d.reloads, d.flash_msg), (0, ""))  # Esc: nothing done

    def test_stop_kills_the_command_and_drops_the_mark(self):
        self.mark(WAIT, self.state)
        d = StuckDash([row()], self.jobs, pick=dash.BG_STOP)
        self.assertEqual(self.run_w(d), [60, 61, 62])
        self.assertIsNone(self.ack(self.state))
        self.assertEqual(d.reloads, 1)
        self.assertIn("Stopped the background command of job1 (3 process(es))",
                      d.flash_msg)

    def test_keep_waiting_and_leave_running_write_the_mark(self):
        for pick, kind, said in ((dash.BG_WAIT, WAIT, "Keep waiting: job1 shows working"),
                                 (dash.BG_LEAVE, LEAVE, "Left running: job1 shows idle")):
            d = StuckDash([row()], self.jobs, pick=pick)
            self.assertEqual(self.run_w(d), [])
            self.assertEqual(self.ack(self.state), kind)
            self.assertEqual(d.reloads, 1)
            self.assertIn(said, d.flash_msg)

    def test_clear_takes_the_mark_away(self):
        self.mark(LEAVE, self.state)
        d = StuckDash([row("idle", bg_ack=LEAVE)], self.jobs, pick=dash.BG_CLEAR)
        self.run_w(d)
        self.assertIsNone(self.ack(self.state))
        self.assertIn("Mark cleared on job1", d.flash_msg)

    def test_stop_the_job_and_open_the_job_use_the_usual_actions(self):
        d = StuckDash([row()], self.jobs, pick=dash.BG_STOP_JOB)
        self.assertEqual(self.run_w(d), [])
        self.assertEqual((d.stops, d.opened), (1, 0))
        d = StuckDash([row()], self.jobs, pick=dash.BG_OPEN)
        self.run_w(d)
        self.assertEqual((d.stops, d.opened), (0, 1))

    def test_a_working_job_with_a_background_command_can_be_answered_too(self):
        d = StuckDash([row("working")], self.jobs, pick=dash.BG_LEAVE)
        self.run_w(d)
        self.assertEqual(self.ack(self.state), LEAVE)

    def test_a_selection_answers_for_its_stuck_jobs_only(self):
        (self.jobs / "job2").mkdir()
        (self.jobs / "job2" / "state.json").write_text(json.dumps(fan_state("b")))
        tree = hung_tree()
        tree.update({150: proc(1), 151: proc(150), 160: proc(151, "bash"),
                     161: proc(160, "sleep")})
        rows = [row(), row(jid="job2", pid=150), row("working", jid="job3")]
        d = StuckDash(rows, self.jobs, pick=dash.BG_STOP,
                      selected={"job1", "job2", "job3"})
        self.assertEqual(self.run_w(d, tree), [60, 61, 62, 160, 161])
        self.assertEqual([t["row"]["id"] for t in d.dialogs[0]], ["job1", "job2"])
        self.assertEqual(d.selected, set())

    def test_a_selection_with_no_stuck_job(self):
        d = StuckDash([row("working")], self.jobs, selected={"job1"})
        self.run_w(d)
        self.assertEqual((d.dialogs, d.flash_msg), ([], dash.BG_SELECTION_MSG))

    def test_a_job_with_no_background_command(self):
        (self.jobdir / "state.json").write_text(json.dumps(state_file("active")))
        d = StuckDash([row("working")], self.jobs)
        self.run_w(d, {50: proc(1), 51: proc(50)})
        self.assertEqual((d.dialogs, d.flash_msg), ([], dash.STOP_BG_NONE_MSG))

    def test_not_a_running_claude_job(self):
        for bad in (row(backend="devin"), row(pid=None), row(kind=dash.ROW_QUEUED)):
            d = StuckDash([bad], self.jobs)
            self.run_w(d)
            self.assertEqual((d.dialogs, d.flash_msg), ([], dash.STOP_BG_ROW_MSG))

    def test_elsewhere_it_moves_to_the_next_stuck_job(self):
        rows = [row("done", jid="other", pid=None), row()]
        d = StuckDash(rows, self.jobs, stuck_ids=("job1",))
        self.run_w(d)
        self.assertEqual((d.cursor, d.dialogs), (1, []))
        self.assertIn("Stuck job 1 of 1", d.flash_msg)

    def test_a_stuck_job_whose_command_is_gone_still_opens(self):
        (self.jobdir / "state.json").write_text(json.dumps(state_file()))
        d = StuckDash([row()], self.jobs, stuck_ids=("job1",))
        self.run_w(d, {50: proc(1), 51: proc(50)})
        self.assertEqual(len(d.dialogs), 1)
        self.assertEqual(d.dialogs[0][0]["info"]["pids"], [])


class Seeing(Tmp):
    def test_stuck_ids_come_from_the_live_activity(self):
        jobs = [{"_id": "a"}, {"_id": "b"}, {"_id": "c"}]
        amap = {"a": {"level": STUCK}, "b": {"level": ACTIVE}, "c": {"level": STUCK}}
        self.assertEqual(dash.stuck_job_ids(jobs, amap), ("a", "c"))
        self.assertEqual(dash.stuck_job_ids(jobs, None), ())

    def test_a_row_carries_the_mark(self):
        job = {"_id": "job1", "name": "My job", "state": "working"}
        amap = {"job1": {"level": ACTIVE, "bg_active": 0, "last_output": None,
                         "alive": True, "pid": 50, "bg_ack": WAIT}}
        enriched = dash.enrich_job(job, {}, set(), activity_map=amap)
        self.assertEqual(enriched["bg_ack"], WAIT)
        self.assertEqual(dash._make_job_row(enriched)["bg_ack"], WAIT)
        self.assertIsNone(dash._make_job_row(
            dash.enrich_job(job, {}, set()))["bg_ack"])
        # a mark set or cleared is a change the table has to redraw for
        other = {"job1": dict(amap["job1"], bg_ack=None)}
        self.assertNotEqual(dash._activity_view(amap), dash._activity_view(other))

    def test_the_chip(self):
        self.assertEqual(dash.stuck_chip_text(0), "")
        self.assertEqual(dash.stuck_chip_text(2), " 2 stuck: W ")
        d = StuckDash([], self.jobs, stuck_ids=("a", "b"))
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.assertEqual(d._draw_stuck_chip(30, 120), 30 + 12 + 2)
            self.assertEqual(d._stuck_span, (30, 42))
            self.assertEqual(d.drawn[-1][2], " 2 stuck: W ")
            # no room, no stuck jobs, another tab: nothing drawn
            self.assertEqual(d._draw_stuck_chip(30, 40), 30)
            self.assertIsNone(d._stuck_span)
            d.stuck_ids = ()
            self.assertEqual(d._draw_stuck_chip(30, 120), 30)
            d.stuck_ids, d.tab = ("a",), dash.TAB_PRS
            self.assertEqual(d._draw_stuck_chip(30, 120), 30)

    def test_the_focused_chip_is_filled_cyan_with_a_pointer_on_each_side(self):
        d = StuckDash([], self.jobs, stuck_ids=("a", "b"))
        fill = dash.curses.A_BOLD | dash.curses.A_REVERSE
        with mock.patch.object(dash.curses, "color_pair",
                               side_effect=lambda n: n << 8):
            d._draw_stuck_chip(30, 120)
            plain = (d._stuck_span, list(d.drawn), list(d.attrs))
            d.drawn, d.attrs = [], []
            d._stuck_focus = True
            after = d._draw_stuck_chip(30, 120)
        # not focused: one write, red; the chip is where it was either way
        self.assertEqual(plain[1], [(dash.TABS_Y, 30, " 2 stuck: W ")])
        self.assertEqual(plain[2], [(dash.C_RED << 8) | fill])
        self.assertEqual((d._stuck_span, after), (plain[0], 44))
        self.assertEqual(d.drawn, [(dash.TABS_Y, 29, "▸"), (dash.TABS_Y, 42, "◂"),
                                   (dash.TABS_Y, 30, " 2 stuck: W ")])
        cyan = dash.C_CYAN << 8
        self.assertEqual(d.attrs, [cyan | dash.curses.A_BOLD] * 2 + [cyan | fill])
        self.assertTrue(d._stuck_focus)

    def test_the_focus_is_dropped_when_the_chip_is_not_drawn(self):
        for change in ({"stuck_ids": ()}, {"tab": dash.TAB_PRS},
                       {"zombie_mode": True}):
            d = StuckDash([], self.jobs, stuck_ids=("a",))
            d._stuck_focus = True
            for name, value in change.items():
                setattr(d, name, value)
            with mock.patch.object(dash.curses, "color_pair", return_value=0):
                d._draw_stuck_chip(30, 120)
            self.assertFalse(d._stuck_focus, change)
        d = StuckDash([], self.jobs, stuck_ids=("a",))
        d._stuck_focus = True
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_stuck_chip(30, 40)  # no room
        self.assertFalse(d._stuck_focus)

    def test_w_on_another_row_walks_the_stuck_jobs(self):
        rows = [row("working", jid="w"), row(jid="s1"), row("idle", jid="i"),
                row(jid="s2")]
        d = StuckDash(rows, self.jobs, stuck_ids=("s1", "s2"))
        seen = []
        for _ in range(3):
            self.assertTrue(d._action_next_stuck())
            seen.append(d.cursor)
        self.assertEqual(seen, [1, 3, 1])
        self.assertIn("Stuck job 1 of 2", d.flash_msg)

    def test_stuck_jobs_the_view_hides(self):
        d = StuckDash([row("working")], self.jobs, stuck_ids=("s1",))
        self.assertFalse(d._action_next_stuck())
        self.assertEqual(d.flash_msg, dash.STUCK_HIDDEN_MSG.format(n=1))

    def test_a_job_that_has_just_become_stuck_is_named(self):
        d = StuckDash([], self.jobs, stuck_ids=("job1",))
        calm = {"job1": {"level": ACTIVE}}
        hung = {"job1": {"level": STUCK, "bg_quiet": LIMIT + 5, "pid": 50}}
        self.assertFalse(d._stuck_watch(hung))     # already stuck at start
        self.assertFalse(d._stuck_watch(calm))
        self.assertTrue(d._stuck_watch(hung))
        self.assertEqual(d.flash_msg, "job1 stuck: W shows what it waits on")
        d.flash_msg = ""
        self.assertFalse(d._stuck_watch(hung))     # said once
        self.assertEqual(d.flash_msg, "")

    def test_a_job_from_another_project_is_not_announced(self):
        d = StuckDash([], self.jobs, stuck_ids=())
        d._stuck_watch({})
        self.assertFalse(d._stuck_watch({"x": {"level": STUCK, "bg_quiet": LIMIT}}))

    def test_the_footer_leads_with_w_on_a_stuck_row(self):
        d = mock.Mock(searching=False, zombie_mode=False, tab=dash.TAB_JOBS,
                      cursor=0, panel_hosted=False)
        d.rows = [row()]
        self.assertTrue(dash.Dashboard._footer_text(d, 200).startswith(
            " W=stuck: what it waits on"))
        d.rows = [row("working")]
        self.assertNotIn("W=stuck", dash.Dashboard._footer_text(d, 200))

    def test_the_menu_offers_it_on_stuck_and_marked_jobs(self):
        entry = ("Background command: what it waits on…", "W",
                 "_action_bg_command", ())
        self.assertIn(entry, dash.job_action_entries(row(), 0))
        self.assertIn(entry, dash.job_action_entries(row("idle", bg_ack=LEAVE), 0))
        self.assertNotIn(entry, dash.job_action_entries(row("working"), 0))


class ListDash(StuckDash):
    """StuckDash with the list the chip opens: `picks` are the job ids
    picked in the list in turn (Esc once they run out), `answers` what the
    W dialog returns each time it opens (None = Esc)."""
    _action_stuck_list = dash.Dashboard._action_stuck_list
    _topbar_focus = _view_focus = _tab_focus = None

    def __init__(self, rows, jobs_dir, picks=(), answers=(), on_screen=True,
                 **kw):
        super().__init__(rows, jobs_dir, **kw)
        self.picks, self.answers = list(picks), list(answers)
        self.on_screen, self.lists, self.revealed = on_screen, [], []
        self.jobs, self.sidecar, self.pin_set, self.activity_map = [], {}, set(), {}

    def _fuzzy_pick(self, title, items, label, haystack, footer=None,
                    start=None):
        self.lists.append({
            "title": title, "footer": footer,
            "ids": [t["row"]["id"] for t in items],
            "text": ["".join(text for text, _ in label(t)) for t in items],
            "start": start and start["row"]["id"],
        })
        pick = self.picks.pop(0) if self.picks else None
        return next((t for t in items if t["row"]["id"] == pick), None)

    def _reveal_job(self, jid):
        self.revealed.append(jid)
        at = [r["id"] for r in self.rows]
        if self.on_screen and jid in at:
            self.cursor = at.index(jid)
            return True
        return False

    def _bg_dialog(self, targets):
        self.dialogs.append(targets)
        return self.answers.pop(0) if self.answers else None


class StuckList(Tmp):
    """The modal a click or Enter on the chip opens: every stuck job."""

    QUIET = {"job1": 1000.0, "job2": 5000.0, "job3": 2000.0}

    def setUp(self):
        super().setUp()
        for jid in ("job1", "job2", "job3"):
            (self.jobs / jid).mkdir(exist_ok=True)
            (self.jobs / jid / "state.json").write_text(
                json.dumps(fan_state(jid)))

    def info(self, job_dir, state, pid, procs, children, now=None):
        jid = Path(job_dir).name
        return {"commands": [{"id": jid, "label": f"run {jid}.sh",
                              "started": NOW - 4000}],
                "pids": [60, 61, 62] if pid == 50 else [], "quiet": self.QUIET[jid],
                "limit": float(LIMIT), "stuck": True, "ack": None}

    def run_list(self, d):
        sent = []
        with mock.patch.object(helper, "read_process_table",
                               return_value=table(hung_tree())), \
             mock.patch.object(helper, "bg_commands", side_effect=self.info), \
             mock.patch.object(helper.os, "kill",
                               side_effect=lambda pid, sig: sent.append(pid)), \
             mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_stuck_list()
        return sorted(sent)

    def dash_with(self, **kw):
        """job1 and job2 are rows of the table; job3 is folded or filtered
        away, so only the job list has it."""
        rows = [row("working", jid="w"), row(jid="job1"),
                row(jid="job2", pid=150)]
        d = ListDash(rows, self.jobs, stuck_ids=("job1", "job2", "job3"), **kw)
        d.jobs = [{"_id": "job3", "name": "Third job", "state": "working"}]
        d.activity_map = {"job3": {
            "level": STUCK, "bg_active": 1, "last_output": None, "alive": True,
            "pid": 250}}
        return d

    def test_it_lists_every_stuck_job_longest_first(self):
        d = self.dash_with()
        self.assertEqual(self.run_list(d), [])
        self.assertEqual(len(d.lists), 1)
        shown = d.lists[0]
        self.assertEqual(shown["ids"], ["job2", "job3", "job1"])
        self.assertIn("Stuck jobs (3)", shown["title"])
        self.assertEqual(shown["footer"], dash.STUCK_LIST_FOOTER)
        self.assertRegex(shown["text"][0], r"^job2 +My job +1h23 +run job2\.sh$")
        # the job the table hides is listed too, under its own name
        self.assertRegex(shown["text"][1], r"^job3 +Third job +33m +run job3\.sh$")
        self.assertEqual((d.dialogs, d.revealed, d.flash_msg), ([], [], ""))

    def test_enter_on_a_job_moves_to_it_and_asks_what_to_do(self):
        d = self.dash_with(picks=["job1"], answers=[dash.BG_STOP])
        d._stuck_focus = True
        self.assertEqual(self.run_list(d), [60, 61, 62])
        self.assertEqual((d.revealed, d.cursor), (["job1"], 1))
        self.assertEqual([t["row"]["id"] for t in d.dialogs[0]], ["job1"])
        self.assertFalse(d.dialogs[0][0]["hidden"])
        self.assertIn("Stopped the background command of job1", d.flash_msg)
        # the answer is given: one list, and keys go to the table again
        self.assertEqual((len(d.lists), d.reloads, d._stuck_focus), (1, 1, False))

    def test_esc_in_the_dialog_comes_back_to_the_list_on_that_job(self):
        d = self.dash_with(picks=["job3", "job1"], answers=[None, dash.BG_WAIT])
        d._stuck_focus = True
        self.run_list(d)
        self.assertEqual([l["start"] for l in d.lists], [None, "job3"])
        self.assertEqual([t[0]["row"]["id"] for t in d.dialogs], ["job3", "job1"])
        self.assertIn("Keep waiting: job1", d.flash_msg)

    def test_esc_in_the_list_changes_nothing_and_keeps_the_focus(self):
        d = self.dash_with()
        d._stuck_focus, d.cursor = True, 2
        self.run_list(d)
        self.assertEqual((d.cursor, d.reloads, d.flash_msg, d._stuck_focus),
                         (2, 0, "", True))

    def test_a_job_the_table_cannot_show_is_answered_without_a_row(self):
        d = self.dash_with(picks=["job3"], answers=[dash.BG_LEAVE])
        self.run_list(d)
        picked = d.dialogs[0][0]
        self.assertTrue(picked["hidden"])
        self.assertEqual((picked["row"]["id"], picked["row"]["pid"]),
                         ("job3", 250))
        self.assertNotIn(dash.BG_OPEN,
                         [c[0] for c in dash.bg_dialog_choices([picked])])
        self.assertIn("Left running: job3", d.flash_msg)
        self.assertEqual(d.cursor, 0)  # nowhere to move to

    def test_no_stuck_job_left(self):
        d = ListDash([row("working")], self.jobs, stuck_ids=())
        self.run_list(d)
        self.assertEqual((d.lists, d.flash_msg), ([], "No stuck jobs"))

    def test_a_row_of_the_list(self):
        t = target(quiet=4000.0)
        t["row"]["name"] = "A name that is far too long for its column"
        t["info"]["commands"].append({"id": "b", "label": "", "started": None})
        parts = dash.stuck_list_label(t, ("id", "quiet", "cmd"))
        self.assertEqual([attr for _text, attr in parts],
                         ["id", 0, "quiet", "cmd"])
        self.assertEqual(parts[0][0], "job1  ")
        self.assertEqual(parts[1][0], "A name that is far …  ")
        self.assertEqual(dash.display_width(parts[1][0]),
                         dash.STUCK_LIST_NAME_CELLS + 2)
        self.assertEqual(parts[2][0], "  1h06  ")
        self.assertEqual(parts[3][0], "run a.sh  (+1 more)")
        self.assertIn("run a.sh", dash.stuck_list_haystack(t))
        self.assertIn("A name", dash.stuck_list_haystack(t))


class AutoStopSetting(Tmp):
    def watch(self, extra, quiet, tree=None):
        d = StuckDash([], self.jobs, stuck_ids=("job1",))
        d.stuck_auto_stop = extra
        d._stuck_seen = {"job1"}
        sent = []
        with mock.patch.object(helper, "read_process_table",
                               return_value=table(tree or hung_tree())), \
             mock.patch.object(helper.os, "kill",
                               side_effect=lambda pid, sig: sent.append(pid)):
            said = d._stuck_watch(
                {"job1": {"level": STUCK, "bg_quiet": quiet, "pid": 50}})
        return said, sorted(sent), d

    def test_off_by_default_nothing_is_stopped(self):
        self.assertIsNone(dash.Dashboard.stuck_auto_stop)
        said, sent, _ = self.watch(None, 50 * LIMIT)
        self.assertEqual((said, sent), (False, []))

    def test_at_once_stops_the_command_and_logs_it(self):
        said, sent, d = self.watch(0, LIMIT + 5)
        self.assertEqual((said, sent), (True, [60, 61, 62]))
        self.assertIn("Stopped the hung background command of job1", d.flash_msg)
        log = (self.jobs / "queue-watch.log").read_text()
        self.assertIn("job1: nothing under its background command had run for "
                      "15m; the dashboard stopped the command", log)

    def test_later_waits_for_the_extra_time(self):
        self.assertEqual(self.watch(900, LIMIT + 600)[:2], (False, []))
        self.assertEqual(self.watch(900, LIMIT + 900)[1], [60, 61, 62])

    def test_nothing_to_stop_is_not_reported(self):
        said, sent, d = self.watch(0, LIMIT + 5, {50: proc(1), 51: proc(50)})
        self.assertEqual((said, sent, d.flash_msg), (False, [], ""))
        self.assertFalse((self.jobs / "queue-watch.log").exists())

    def test_the_pref(self):
        prefs_file = self.root / "prefs.json"
        with mock.patch.object(dash, "DASH_PREFS_FILE", prefs_file):
            self.assertIsNone(dash._load_stuck_auto())
            dash._save_stuck_auto(900)
            self.assertEqual(dash._load_stuck_auto(), 900)
            dash._save_stuck_auto(0)
            self.assertEqual(dash._load_stuck_auto(), 0)
            dash._save_stuck_auto(None)
            self.assertIsNone(dash._load_stuck_auto())
            self.assertNotIn(dash.STUCK_AUTO_PREF, json.loads(prefs_file.read_text()))
        for bad in (True, "soon", -5, [1]):
            self.assertIsNone(dash._load_stuck_auto({dash.STUCK_AUTO_PREF: bad}))

    def test_the_settings_text(self):
        self.assertEqual(dash.stuck_auto_label(None), "never")
        self.assertEqual(dash.stuck_auto_label(0), "at once")
        self.assertEqual(dash.stuck_auto_label(900), "after 15 more min")
        self.assertEqual(dash.stuck_auto_label(7200), "after 2h00 more")

    def test_picking_a_value_saves_it(self):
        class D:
            _action_pick_stuck_auto = dash.Dashboard._action_pick_stuck_auto
            stuck_auto_stop, flash_msg = None, ""

            def _fuzzy_pick(self, title, items, label, haystack, **kw):
                self.listed = ["".join(t for t, _ in label(e)) for e in items]
                return items[2]

        d, prefs_file = D(), self.root / "prefs.json"
        with mock.patch.object(dash, "DASH_PREFS_FILE", prefs_file), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_pick_stuck_auto()
            self.assertEqual(dash._load_stuck_auto(), 900)
        self.assertEqual(d.stuck_auto_stop, 900)
        self.assertIn("never", d.listed[0])
        self.assertTrue(d.listed[0].rstrip().endswith("◂"))  # the one set
        self.assertIn("after 15 more min", d.flash_msg)


class Keys(unittest.TestCase):
    """W on the Jobs tab and in the zombie view; the chip: its click, and
    its place among the focus stops of the tabs row."""

    LAST_TAB = len(dash.TABS) - 1

    def make(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg, d.rows, d.cursor = "", [row()], 0
        d.zombie_mode, d.tab, d.searching = False, dash.TAB_JOBS, False
        d._action_bg_command = mock.Mock()
        d._action_next_stuck = mock.Mock()
        d._action_stuck_list = mock.Mock()
        d._show_top_memory = mock.Mock()
        d._read_escape_seq = lambda: ""
        d._switch_tab = mock.Mock()
        return d

    def on_tabs_row(self, stuck=(60, 72), ram=(74, 90), awake=(150, 165)):
        """The tabs row as draw() leaves it: four tabs, then the chip, RAM
        and Stay Awake; under it a Models row with a button below the chip."""
        d = self.make()
        d._tab_spans = [(1 + i * 11, 10 + i * 11, t)
                        for i, t in enumerate(dash.TABS)]
        d._stuck_span, d._ram_span, d._awake_span = stuck, ram, awake
        d._topbar_items = ((1, 20, "_action_pick_claude_model"),
                           (58, 70, "_action_pick_job_mode"),
                           (166, 169, "_global_menu"))
        d._view_items = ()
        return d

    def focus(self, d):
        return (d._tab_focus, d._stuck_focus, d._ram_focus, d._awake_focus)

    def test_w_on_the_jobs_tab(self):
        d = self.make()
        self.assertTrue(d._handle_key(ord("W")))
        d._action_bg_command.assert_called_once_with()

    def test_w_in_the_zombie_view(self):
        d = self.make()
        self.assertTrue(d._handle_zombie_key(ord("W")))
        d._action_bg_command.assert_called_once_with()

    def test_a_click_on_the_chip_lists_the_stuck_jobs(self):
        d = self.make()
        d._stuck_span, d._restart_span, d._awake_span = (40, 52), None, None
        d._tab_spans = []
        d._on_mouse(41, dash.TABS_Y, dash.curses.BUTTON1_CLICKED)
        d._action_stuck_list.assert_called_once_with()
        d._on_mouse(52, dash.TABS_Y, dash.curses.BUTTON1_CLICKED)   # beside it
        d._on_mouse(41, dash.TABS_TOP_Y, dash.curses.BUTTON1_CLICKED)
        d._action_stuck_list.assert_called_once_with()
        d._action_next_stuck.assert_not_called()

    def test_right_of_the_last_tab_is_the_chip_then_ram_then_stay_awake(self):
        d = self.on_tabs_row()
        d._tab_focus = self.LAST_TAB
        seen = []
        for _ in range(4):
            self.assertTrue(d._handle_key(dash.curses.KEY_RIGHT))
            seen.append(self.focus(d))
        self.assertEqual(seen, [(None, True, False, False),
                                (None, False, True, False),
                                (None, False, False, True),
                                (0, False, False, False)])
        for _ in range(3):
            d._handle_key(dash.curses.KEY_LEFT)
        self.assertEqual(self.focus(d), (None, True, False, False))
        d._handle_key(dash.curses.KEY_LEFT)
        self.assertEqual(self.focus(d), (self.LAST_TAB, False, False, False))

    def test_with_no_chip_the_stops_are_as_before(self):
        d = self.on_tabs_row(stuck=None)
        d._tab_focus = self.LAST_TAB
        d._handle_key(dash.curses.KEY_RIGHT)
        self.assertEqual(self.focus(d), (None, False, True, False))
        d = self.on_tabs_row(stuck=None, ram=None, awake=None)
        d._tab_focus = self.LAST_TAB
        d._handle_key(dash.curses.KEY_RIGHT)
        self.assertEqual(self.focus(d), (0, False, False, False))

    def test_enter_and_space_on_the_focused_chip_list_the_stuck_jobs(self):
        for key in (10, dash.curses.KEY_ENTER, ord(" ")):
            d = self.on_tabs_row()
            d._stuck_focus = True
            self.assertTrue(d._handle_key(key))
            d._action_stuck_list.assert_called_once_with()
            self.assertTrue(d._stuck_focus)  # still there once the list closes
            d._show_top_memory.assert_not_called()

    def test_esc_and_q_leave_the_chip(self):
        for key in (27, ord("q")):
            d = self.on_tabs_row()
            d._confirm_quit = mock.Mock()
            d._stuck_focus = True
            self.assertTrue(d._handle_key(key))
            self.assertEqual(self.focus(d), (None, False, False, False))
            d._confirm_quit.assert_not_called()

    def test_esc_leaves_the_ram_button_too(self):
        d = self.on_tabs_row()
        d._confirm_quit = mock.Mock()
        d._ram_focus = True
        self.assertTrue(d._handle_key(27))
        self.assertFalse(d._ram_focus)
        d._confirm_quit.assert_not_called()

    def test_down_from_the_chip_and_up_to_it_go_by_column(self):
        d = self.on_tabs_row()
        d._stuck_focus = True
        self.assertTrue(d._handle_key(dash.curses.KEY_DOWN))
        self.assertEqual(self.focus(d), (None, False, False, False))
        self.assertEqual(d._topbar_focus, 1)  # the button under the chip
        self.assertTrue(d._handle_key(dash.curses.KEY_UP))
        self.assertEqual(self.focus(d), (None, True, False, False))
        self.assertIsNone(d._topbar_focus)
        # the buttons at the right edge still pair up with each other
        d._handle_key(dash.curses.KEY_RIGHT)
        d._handle_key(dash.curses.KEY_RIGHT)
        d._handle_key(dash.curses.KEY_DOWN)
        self.assertEqual(d._topbar_focus, 2)
        d._handle_key(dash.curses.KEY_UP)
        self.assertEqual(self.focus(d), (None, False, False, True))

    def test_shift_arrows_count_the_chip_as_a_stop(self):
        d = self.on_tabs_row()
        d._tab_focus = 0
        d._handle_key(dash.curses.KEY_SRIGHT)   # 0 + 5: past 4 tabs and the chip
        self.assertEqual(self.focus(d), (None, False, True, False))
        d._handle_key(dash.curses.KEY_SLEFT)
        self.assertEqual(self.focus(d), (0, False, False, False))

    def test_another_key_leaves_the_chip_and_does_its_own_work(self):
        d = self.on_tabs_row()
        d._stuck_focus = True
        self.assertTrue(d._handle_key(ord("W")))
        self.assertFalse(d._stuck_focus)
        d._action_bg_command.assert_called_once_with()
        d._stuck_focus = True
        d._handle_key(ord("2"))
        self.assertFalse(d._stuck_focus)
        d._switch_tab.assert_called_once_with(dash.TAB_PRS)

    def test_a_click_on_a_button_takes_the_focus_off_the_chip(self):
        d = self.on_tabs_row()
        d._stuck_focus = True
        dash.Dashboard._clear_button_focus(d)
        self.assertEqual(self.focus(d), (None, False, False, False))

    def test_the_tooltip_of_the_focused_chip(self):
        d = self.on_tabs_row()
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 180)
        d._stuck_focus = True
        self.assertIn("Enter to list them", d._tooltip_text())
        self.assertEqual(d._tooltip_anchor(), (dash.TABS_Y, 60, 72))


class FolderKeys(unittest.TestCase):
    """The folder name on the title line under the tabs row: ↑ reaches the
    chip or RAM drawn above it, ↓ from them comes back, and → skips them."""

    make = Keys.make
    LAST_TAB = Keys.LAST_TAB

    def on_screen(self, stuck=None, ram=(62, 86), awake=(137, 150), ram_y=None):
        """As the real Jobs tab draws it: RAM over the folder name."""
        d = Keys.on_tabs_row(self, stuck=stuck, ram=ram, awake=awake)
        d._scope_span = (64, 80)
        d._ram_y = dash.TABS_Y if ram_y is None else ram_y
        return d

    def focus(self, d):
        return (d._tab_focus, d._scope_focus, d._stuck_focus,
                d._ram_focus, d._awake_focus)

    def test_up_from_the_folder_is_ram_and_down_comes_back(self):
        d = self.on_screen()
        d._scope_focus = True
        self.assertTrue(d._handle_key(dash.curses.KEY_UP))
        self.assertEqual(self.focus(d), (None, False, False, True, False))
        self.assertTrue(d._handle_key(dash.curses.KEY_DOWN))
        self.assertEqual(self.focus(d), (None, True, False, False, False))

    def test_right_from_the_folder_skips_ram(self):
        d = self.on_screen()
        d._scope_focus = True
        self.assertTrue(d._handle_key(dash.curses.KEY_RIGHT))
        self.assertEqual(self.focus(d), (None, False, False, False, True))
        d = self.on_screen(awake=None)
        d._scope_focus = True
        d._handle_key(dash.curses.KEY_RIGHT)   # nothing else: round to the first tab
        self.assertEqual(self.focus(d), (0, False, False, False, False))

    def test_left_from_the_folder_and_down_to_the_models_row_are_unchanged(self):
        d = self.on_screen()
        d._scope_focus = True
        d._handle_key(dash.curses.KEY_LEFT)
        self.assertEqual(self.focus(d), (self.LAST_TAB, False, False, False, False))
        d = self.on_screen()
        d._scope_focus = True
        d._handle_key(dash.curses.KEY_DOWN)
        self.assertEqual(self.focus(d), (None, False, False, False, False))
        self.assertIsNotNone(d._topbar_focus)

    def test_with_the_chip_up_goes_to_whichever_sits_over_the_folder(self):
        d = self.on_screen(stuck=(60, 72), ram=(74, 98))
        d._scope_focus = True
        d._handle_key(dash.curses.KEY_UP)
        self.assertEqual(self.focus(d), (None, False, True, False, False))
        d._handle_key(dash.curses.KEY_RIGHT)
        d._handle_key(dash.curses.KEY_DOWN)   # RAM overlaps the folder too
        self.assertEqual(self.focus(d), (None, True, False, False, False))
        d._handle_key(dash.curses.KEY_RIGHT)   # past the chip and RAM
        self.assertEqual(self.focus(d), (None, False, False, False, True))

    def test_down_from_ram_not_over_the_folder_goes_to_the_models_row(self):
        d = self.on_screen(ram=(120, 144))
        d._ram_focus = True
        d._handle_key(dash.curses.KEY_DOWN)
        self.assertFalse(d._scope_focus)
        self.assertEqual(d._topbar_focus, 2)

    def test_ram_wrapped_onto_the_folder_line_is_to_its_right(self):
        d = self.on_screen(ram=(140, 165), awake=(166, 180), ram_y=dash.TABS_BASE_Y)
        d._scope_focus = True
        d._handle_key(dash.curses.KEY_RIGHT)
        self.assertEqual(self.focus(d), (None, False, False, True, False))
        d = self.on_screen(ram=(140, 165), ram_y=dash.TABS_BASE_Y)
        d._scope_focus = True
        d._handle_key(dash.curses.KEY_UP)      # nothing above: the current tab
        self.assertEqual(self.focus(d), (0, False, False, False, False))


if __name__ == "__main__":
    unittest.main()
