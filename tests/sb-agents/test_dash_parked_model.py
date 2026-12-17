#!/usr/bin/env python3
"""Unit tests for changing the model of a parked job: Ctrl-O on a parked
row saves a model / effort pick on its queue entry, and the helper applies
it when the job is resumed (stop the session, rewrite `respawnFlags` in its
state.json, wake it with no flags).

Why that way: flags on `claude --bg --resume` make Claude Code start a copy
under a new job id, and a running session cannot change its model. See the
"A parked job's model" comment in scripts/sb-agents-helper.py.

Run directly:  python3 tests/sb-agents/test_dash_parked_model.py

Nothing here signals a real process, runs `claude` or reads ~/.claude/jobs.
"""

import importlib.util
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The parked-row tests' dashboard over a temp jobs dir, and the very same
# dash and helper modules they loaded.
th = _load("test_dash_queue_hold", TESTS_DIR / "test_dash_queue_hold.py")
tq = th.tq
dash = tq.dash
helper = tq.helper
held = tq.held
write_state = tq.write_state
ok_run = tq.ok_run

HAIKU, SONNET, OPUS = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


def flags_of(jobs_dir, jid="j3"):
    state = json.loads((Path(jobs_dir) / jid / "state.json").read_text())
    return state.get("respawnFlags")


# ── Flags ────────────────────────────────────────────────────────────────

class RespawnFlagsTests(unittest.TestCase):
    def test_reads_model_and_effort(self):
        flags = ["--name", "Job", "--effort", "low", "--model", SONNET]
        self.assertEqual(helper.respawn_model_effort(flags), (SONNET, "low"))

    def test_missing_flags_are_empty(self):
        self.assertEqual(helper.respawn_model_effort(["--name", "Job"]), ("", ""))
        for junk in (None, "x", {}, [], ["--model"]):
            self.assertEqual(helper.respawn_model_effort(junk), ("", ""), junk)

    def test_a_name_that_reads_like_a_flag_is_skipped(self):
        flags = ["--name", "--model", "--model", HAIKU]
        self.assertEqual(helper.respawn_model_effort(flags), (HAIKU, ""))
        self.assertEqual(
            helper.respawn_flags_with(flags, model=SONNET),
            ["--name", "--model", "--model", SONNET],
        )

    def test_sets_a_flag_in_place(self):
        flags = ["--name", "Job", "--model", HAIKU, "--brief"]
        out = helper.respawn_flags_with(flags, model=SONNET)
        self.assertEqual(out, ["--name", "Job", "--model", SONNET, "--brief"])
        self.assertEqual(flags[3], HAIKU, "the list given is not changed")

    def test_adds_a_flag_that_is_not_there(self):
        self.assertEqual(
            helper.respawn_flags_with(["--name", "Job"], model=SONNET, effort="high"),
            ["--name", "Job", "--model", SONNET, "--effort", "high"],
        )
        self.assertEqual(helper.respawn_flags_with(None, effort="low"),
                         ["--effort", "low"])

    def test_an_empty_value_leaves_the_flag(self):
        flags = ["--model", HAIKU, "--effort", "low"]
        self.assertEqual(helper.respawn_flags_with(flags), flags)
        self.assertEqual(helper.respawn_flags_with(flags, effort="max"),
                         ["--model", HAIKU, "--effort", "max"])


class ParkedModelChangeTests(tq.TempDirCase):
    def setUp(self):
        super().setUp()
        write_state(self.jobs_dir, "j3", state="working",
                    respawnFlags=["--name", "Job j3", "--model", HAIKU])

    def change(self, **kw):
        return helper.parked_model_change(held("h3", after="j1", **kw), self.jobs_dir)

    def test_nothing_asked(self):
        self.assertEqual(self.change(), ("", ""))

    def test_another_model(self):
        self.assertEqual(self.change(model=SONNET), (SONNET, ""))

    def test_the_jobs_own_model_is_no_change(self):
        self.assertEqual(self.change(model=HAIKU), ("", ""))

    def test_effort_alone(self):
        self.assertEqual(self.change(model=HAIKU, effort="high"), ("", "high"))

    def test_devin_and_unknown_jobs_never_change(self):
        self.assertEqual(self.change(model=SONNET, backend="devin"), ("", ""))
        self.assertEqual(self.change(model=SONNET, job_id="nope"), ("", ""))

    def test_a_fresh_queue_step_is_not_a_parked_job(self):
        e = tq.entry("q9", after="j1", model=SONNET)
        self.assertEqual(helper.parked_model_change(e, self.jobs_dir), ("", ""))


class WriteParkedModelTests(tq.TempDirCase):
    def test_rewrites_only_the_flags(self):
        write_state(self.jobs_dir, "j3", state="stopped", sessionId="s",
                    name="Jöb", respawnFlags=["--name", "Jöb", "--model", HAIKU])
        before = json.loads((self.jobs_dir / "j3" / "state.json").read_text())
        self.assertEqual(
            helper.write_parked_model(self.jobs_dir, "j3", SONNET, "low"), "")
        after = json.loads((self.jobs_dir / "j3" / "state.json").read_text())
        self.assertEqual(after.pop("respawnFlags"),
                         ["--name", "Jöb", "--model", SONNET, "--effort", "low"])
        before.pop("respawnFlags")
        self.assertEqual(after, before)
        self.assertEqual(os.listdir(self.jobs_dir / "j3"), ["state.json"])

    def test_missing_job(self):
        self.assertEqual(helper.write_parked_model(self.jobs_dir, "j3", SONNET, ""),
                         "parked job not found")

    def test_a_write_that_fails_says_so_and_leaves_no_temp_file(self):
        write_state(self.jobs_dir, "j3", respawnFlags=["--model", HAIKU])
        with mock.patch.object(helper.os, "replace", side_effect=OSError("disk full")):
            error = helper.write_parked_model(self.jobs_dir, "j3", SONNET, "")
        self.assertEqual(error, "could not save the new model: disk full")
        self.assertEqual(os.listdir(self.jobs_dir / "j3"), ["state.json"])
        self.assertEqual(flags_of(self.jobs_dir), ["--model", HAIKU])


# ── Resume ───────────────────────────────────────────────────────────────

class ResumeWithModelTests(tq.TempDirCase):
    """resume_held_job when the entry asks for another model: always a stop
    (if there is a process) and a wake, with the flags saved in between."""

    def setUp(self):
        super().setUp()
        write_state(self.jobs_dir, "j3", state="working", sessionId="sess-j3",
                    cwd=str(self.base),
                    respawnFlags=["--name", "Job j3", "--model", HAIKU])
        self.calls = mock.Mock()
        self.roster = mock.Mock(return_value={"j3": 50})
        self.roster_after_stop = {}
        self.paused = mock.Mock(return_value=True)
        self.flags_seen = {}
        self.calls.attach_mock(mock.Mock(return_value=2), "resume_tree")
        self.calls.attach_mock(mock.Mock(side_effect=self.fake_run), "run")
        for target, value in (
            ("read_roster", self.roster),
            ("read_process_table", mock.Mock(return_value=tq.HELD_PROCS)),
            ("devin_lock_pid", mock.Mock(return_value=None)),
            ("job_paused", self.paused),
            ("resume_tree", self.calls.resume_tree),
            ("QUEUE_STOP_WAIT_SECS", 0.2),
        ):
            p = mock.patch.object(helper, target, value)
            p.start()
            self.addCleanup(p.stop)
        for target, value in ((helper.subprocess, self.calls.run),
                              (helper.time, mock.Mock())):
            name = "run" if target is helper.subprocess else "sleep"
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def fake_run(self, argv, **kw):
        stop = argv[:2] == ["claude", "stop"]
        self.flags_seen["stop" if stop else "wake"] = flags_of(self.jobs_dir)
        if stop:
            self.roster.return_value = self.roster_after_stop
            return ok_run()
        return ok_run("note: woke session j3 with its saved options (--name, "
                      "--model).\nbackgrounded · j3 · Job j3\n")

    def resume(self, hold=None, **entry_kw):
        e = held("h3", after="j1", **{"model": SONNET, **entry_kw})
        if hold is not None:
            e["hold"] = hold
        return helper.resume_held_job(e, self.jobs_dir)

    def argvs(self):
        return [c.args[0] for c in self.calls.run.call_args_list]

    def log(self):
        path = self.jobs_dir / "queue-watch.log"
        return path.read_text() if path.exists() else ""

    def test_frozen_mid_turn_is_stopped_then_woken_on_the_new_model(self):
        self.assertEqual(self.resume({"pid": 50, "mid_turn": True}), ("j3", ""))
        self.assertEqual([c[0] for c in self.calls.mock_calls],
                         ["resume_tree", "run", "run"])
        stop, wake = self.argvs()
        self.assertEqual(stop, ["claude", "stop", "j3"])
        # No --model on the command line: that would start a copy.
        self.assertEqual(wake, ["claude", "--bg", "--resume", "sess-j3",
                                helper.QUEUE_WAKE_PROMPT])
        self.assertEqual(self.flags_seen["stop"], ["--name", "Job j3", "--model", HAIKU],
                         "nothing is written while the daemon still has the job")
        self.assertEqual(self.flags_seen["wake"], ["--name", "Job j3", "--model", SONNET])
        log = self.log()
        self.assertIn(f"h3 model of j3 set to {SONNET}", log)
        self.assertIn("h3 woke j3 (model changed)", log)
        self.assertNotIn("did not take", log)

    def test_frozen_idle_comes_back_idle(self):
        self.assertEqual(self.resume({"pid": 50, "mid_turn": False}), ("j3", ""))
        stop, wake = self.argvs()
        self.assertEqual(stop, ["claude", "stop", "j3"])
        self.assertEqual(wake, ["claude", "--bg", "--resume", "sess-j3"])
        self.assertIs(self.calls.run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_a_process_that_is_not_frozen_is_stopped_without_a_signal(self):
        self.paused.return_value = False
        self.assertEqual(self.resume({"pid": 50, "mid_turn": True}), ("j3", ""))
        self.calls.resume_tree.assert_not_called()
        self.assertEqual(len(self.argvs()), 2)

    def test_gone_mid_turn_is_woken_with_no_stop(self):
        self.roster.return_value = {}
        self.assertEqual(self.resume({"pid": 50, "mid_turn": True}), ("j3", ""))
        self.calls.resume_tree.assert_not_called()
        self.assertEqual(self.argvs(), [["claude", "--bg", "--resume", "sess-j3",
                                         helper.QUEUE_WAKE_PROMPT]])
        self.assertEqual(self.flags_seen["wake"], ["--name", "Job j3", "--model", SONNET])

    def test_gone_idle_gets_the_flags_and_stays_stopped(self):
        self.roster.return_value = {}
        self.assertEqual(self.resume({"pid": 0, "mid_turn": False}), ("j3", ""))
        self.assertEqual(self.argvs(), [])
        self.assertEqual(flags_of(self.jobs_dir), ["--name", "Job j3", "--model", SONNET])
        self.assertNotIn("woke", self.log())

    def test_a_stop_that_does_not_take_changes_nothing(self):
        self.roster_after_stop = {"j3": 50}
        self.assertEqual(
            self.resume({"pid": 50, "mid_turn": True}),
            ("", "could not stop the parked job before waking it"))
        self.assertEqual(self.argvs(), [["claude", "stop", "j3"]])
        self.assertEqual(flags_of(self.jobs_dir), ["--name", "Job j3", "--model", HAIKU])

    def test_effort_too(self):
        self.resume({"pid": 50, "mid_turn": True}, effort="high")
        self.assertEqual(flags_of(self.jobs_dir),
                         ["--name", "Job j3", "--model", SONNET, "--effort", "high"])
        self.assertIn(f"h3 model of j3 set to {SONNET} high", self.log())

    def test_the_jobs_own_model_takes_the_plain_path(self):
        self.assertEqual(self.resume({"pid": 50, "mid_turn": True}, model=HAIKU),
                         ("j3", ""))
        self.calls.resume_tree.assert_called_once()
        self.assertEqual(self.argvs(), [])

    def test_a_wake_that_starts_a_copy_is_followed(self):
        self.calls.run.side_effect = lambda argv, **kw: (
            self.fake_run(argv, **kw) if argv[1] == "stop"
            else ok_run("backgrounded · c0ffee12 · Job j3\n"))
        self.assertEqual(self.resume({"pid": 50, "mid_turn": True}),
                         ("c0ffee12", ""))

    def test_flags_put_back_by_claude_code_are_logged(self):
        def run(argv, **kw):
            out = self.fake_run(argv, **kw)
            if argv[1] != "stop":
                helper.write_parked_model(self.jobs_dir, "j3", HAIKU, "")
            return out
        self.calls.run.side_effect = run
        self.assertEqual(self.resume({"pid": 50, "mid_turn": True}), ("j3", ""))
        self.assertIn("h3 model change of j3 did not take", self.log())

    def test_launch_queued_goes_through_it(self):
        e = held("h3", after="j1", model=SONNET,
                 hold={"pid": 50, "mid_turn": True})
        self.assertEqual(helper.launch_queued(e, self.jobs_dir, self.sidecar),
                         ("j3", ""))
        self.assertEqual(flags_of(self.jobs_dir), ["--name", "Job j3", "--model", SONNET])


# ── Dashboard ────────────────────────────────────────────────────────────

class ParkedModelDashTests(th.HeldDashBase):
    def setUp(self):
        super().setUp()
        self.set_flags("--name", "Job j3", "--model", HAIKU, "--effort", "low")
        self.goto_held()

    def set_flags(self, *flags):
        path = self.jobs_dir / "j3" / "state.json"
        state = json.loads(path.read_text())
        state["respawnFlags"] = list(flags)
        path.write_text(json.dumps(state))
        self.d.reload()

    def entry(self, qid="h3"):
        return next(e for e in self.queue() if e["id"] == qid)

    def pick(self, model, effort):
        """Run Ctrl-O with a picker that answers (model, effort) -> what the
        picker was opened with."""
        d, seen = self.d, {}

        def picker(title=None, keep=None):
            seen.update(model=d._job_model_override, effort=d._job_effort_override,
                        title=title, keep=keep)
            return model, effort
        d._action_pick_job_model_effort = picker
        self.goto_held()
        d._handle_key(15)
        return seen

    def test_pick_is_saved_on_the_entry_and_nothing_else_changes(self):
        seen = self.pick(SONNET, "")
        self.assertEqual(seen, {
            "model": "", "effort": "", "title": dash.PARKED_MODEL_TITLE,
            "keep": ("keep haiku 5.5", "keep low"),
        })
        e = self.entry()
        self.assertEqual((e.get("model"), e.get("effort")), (SONNET, None))
        self.assertEqual(flags_of(self.jobs_dir),
                         ["--name", "Job j3", "--model", HAIKU, "--effort", "low"])
        for signal in (self.pause_tree, self.resume_tree):
            signal.assert_not_called()
        self.assertEqual(
            self.d.flash_msg,
            "Parked job carries on with Sonnet 5.5 — "
            "its session restarts at its turn",
        )
        row = self.d.rows[self.d.cursor]
        self.assertEqual((row["qid"], row["state"]), ("h3", "parked"))

    def test_row_shows_the_picked_model(self):
        self.assertEqual(dash.queued_model_cell(self.goto_held()), "haiku 5.5")
        self.pick(SONNET, "high")
        row = self.goto_held()
        self.assertEqual((dash.queued_model_cell(row), row["effort"]),
                         ("sonnet 5.5", "high"))
        self.assertTrue(row["model_pending"])

    def test_effort_alone(self):
        self.pick("", "max")
        e = self.entry()
        self.assertEqual((e.get("model"), e.get("effort")), (None, "max"))
        row = self.goto_held()
        self.assertEqual((dash.queued_model_cell(row), row["effort"]),
                         ("haiku 5.5", "max"))
        self.assertEqual(
            self.d.flash_msg,
            "Parked job carries on with max — its session restarts at its turn")

    def test_a_second_pick_starts_from_the_first(self):
        self.pick(SONNET, "high")
        seen = self.pick(OPUS, "high")
        self.assertEqual((seen["model"], seen["effort"]), (SONNET, "high"))
        e = self.entry()
        self.assertEqual((e["model"], e["effort"]), (OPUS, "high"))

    def test_the_keep_rows_clear_an_earlier_pick(self):
        self.pick(SONNET, "high")
        self.pick("", "")
        e = self.entry()
        self.assertNotIn("model", e)
        self.assertNotIn("effort", e)
        self.assertEqual(self.d.flash_msg,
                         "Parked job keeps its own model and effort")
        self.assertFalse(self.goto_held().get("model_pending"))

    def test_picking_the_jobs_own_model_by_name_is_no_change(self):
        self.pick(HAIKU, "low")
        e = self.entry()
        self.assertNotIn("model", e)
        self.assertNotIn("effort", e)

    def test_the_pickers_seed_does_not_outlive_it(self):
        self.pick(SONNET, "high")
        for answer in ((OPUS, "max"), (None, None)):
            self.pick(*answer)
            self.assertEqual(
                (self.d._job_model_override, self.d._job_effort_override), ("", ""))

    def test_cancel_changes_nothing(self):
        self.pick(SONNET, "high")
        self.d.flash_msg = ""
        self.pick(None, None)
        e = self.entry()
        self.assertEqual((e["model"], e["effort"]), (SONNET, "high"))
        self.assertEqual(self.d.flash_msg, "")

    def test_a_job_started_with_no_flags(self):
        self.set_flags("--name", "Job j3")
        seen = self.pick("", "")
        self.assertEqual(seen["keep"], ("keep its own", "keep its own"))
        self.assertNotIn("model", self.entry())
        self.pick(SONNET, "")
        e = self.entry()
        self.assertEqual((e.get("model"), e.get("effort")), (SONNET, None))

    def test_a_model_the_picker_does_not_list_is_kept_by_default(self):
        self.set_flags("--name", "Job j3", "--model", "opus")
        seen = self.pick("", "")
        self.assertEqual(seen["keep"], ("keep opus", "keep its own"))
        self.assertNotIn("model", self.entry())

    def test_a_parked_devin_session_is_refused(self):
        helper.update_queue_entry(self.jobs_dir, "h3", backend="devin")
        self.d.reload()
        d = self.d
        d._action_pick_job_model_effort = mock.Mock()
        d._action_pick_job_devin_model = mock.Mock()
        self.goto_held()
        d._handle_key(15)
        self.assertEqual(d.flash_msg, dash.PARKED_DEVIN_MODEL_MSG)
        d._action_pick_job_model_effort.assert_not_called()
        d._action_pick_job_devin_model.assert_not_called()
        self.assertNotIn("model", self.entry())

    def test_a_job_whose_state_file_is_gone(self):
        (self.jobs_dir / "j3" / "state.json").unlink()
        d = self.d
        d._action_pick_job_model_effort = mock.Mock()
        d._action_queued_model_effort()
        self.assertEqual(d.flash_msg, "Parked job not found")
        d._action_pick_job_model_effort.assert_not_called()

    def test_menu_entry_for_a_claude_job_only(self):
        row = self.goto_held()
        wanted = ("Model & effort (from its turn on)…", "Ctrl-O",
                  "_action_queued_model_effort", ())
        self.assertIn(wanted, dash.job_action_entries(row, 0))
        methods = [m for _, _, m, _ in
                   dash.job_action_entries({**row, "backend": "devin"}, 0)]
        self.assertNotIn("_action_queued_model_effort", methods)

    def test_shift_x_says_the_pick_is_dropped(self):
        self.pick(SONNET, "high")
        asked = []
        self.d._confirm = lambda title, items, **kw: asked.append(items) or False
        self.goto_held()
        self.d._action_unqueue_paused()
        [items] = asked
        self.assertEqual(items[1:], ["The model picked for it is dropped."])
        self.assertEqual(self.entry()["model"], SONNET, "declined: still there")

    def test_shift_x_without_a_pick_says_nothing_more(self):
        asked = []
        self.d._confirm = lambda title, items, **kw: asked.append(items) or False
        self.d._action_unqueue_paused()
        self.assertEqual(len(asked[0]), 1)

    def test_a_fresh_queued_row_is_untouched_by_all_this(self):
        d = self.d
        d._action_pick_job_model_effort = mock.Mock(
            return_value=(SONNET, "high", ""))
        d.goto(dash.ROW_QUEUED, qid="q2")
        d._handle_key(15)
        # A queued Claude row's picker has its mode list too
        d._action_pick_job_model_effort.assert_called_once_with(mode="")
        e = self.entry("q2")
        self.assertEqual((e["model"], e["effort"]), (SONNET, "high"))
        self.assertNotIn("model_pending", d.rows[d.cursor])


class PickerKeepRowTests(unittest.TestCase):
    """The model picker itself, drawn into a list and fed keys."""

    def run_picker(self, keys, model="", effort="", **kw):
        d = dash.Dashboard.__new__(dash.Dashboard)
        self.puts = []
        d._menu_frame = lambda: (
            24, 80, lambda y, x, text, attr=0: self.puts.append((y, x, text)))
        d.scr = mock.MagicMock()
        it = iter(keys)
        d._getch = lambda: next(it)
        d._job_model_override, d._job_effort_override = model, effort
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_model", return_value=OPUS), \
                mock.patch.object(dash, "_get_effort_level", return_value="medium"):
            return d._action_pick_job_model_effort(**kw)

    def rows(self):
        """The last frame's list rows: text at column 4."""
        title = self.puts[0][2]
        last = max(i for i, put in enumerate(self.puts) if put[2] == title)
        return [t.strip() for _, x, t in self.puts[last:] if x == 4]

    KEEP = ("keep haiku 5.5", "keep its own")
    DOWN, TAB, ENTER = dash.curses.KEY_DOWN, 9, 10

    def test_enter_at_once_keeps_both(self):
        self.assertEqual(self.run_picker([self.ENTER], keep=self.KEEP), ("", ""))
        rows = self.rows()
        self.assertEqual(rows[0], "keep haiku 5.5")
        self.assertEqual(rows[1 + len(dash.CLAUDE_MODELS)], "keep its own")
        self.assertEqual(len(rows), len(dash.CLAUDE_MODELS) + len(dash.EFFORT_LEVELS) + 2)

    def test_pick_a_model_and_keep_the_effort(self):
        out = self.run_picker([self.DOWN, self.ENTER], keep=self.KEEP)
        self.assertEqual(out, (dash.CLAUDE_MODELS[0][0], ""))

    def test_pick_an_effort_and_keep_the_model(self):
        out = self.run_picker([self.TAB, self.DOWN, self.DOWN, self.ENTER],
                              keep=self.KEEP)
        self.assertEqual(out, ("", dash.EFFORT_LEVELS[1]))

    def test_starts_on_a_pick_made_earlier(self):
        out = self.run_picker([self.ENTER], model=SONNET, effort="high",
                              keep=self.KEEP)
        self.assertEqual(out, (SONNET, "high"))

    def test_a_long_keep_label_keeps_the_marker_clear_of_it(self):
        self.run_picker([ord("q")], keep=("keep claude-opus-4-6[1m]", "keep medium"))
        marks = [(x, t) for _, x, t in self.puts if t == " ◂"]
        self.assertEqual(marks, [(6 + len("keep claude-opus-4-6[1m]"), " ◂"),
                                 (6 + len("keep medium"), " ◂")])

    def test_without_keep_nothing_changed(self):
        out = self.run_picker([self.ENTER])
        self.assertEqual(out, (OPUS, "medium"), "starts on the defaults")
        rows = self.rows()
        self.assertEqual(rows[0], dash.CLAUDE_MODELS[0][1])
        self.assertEqual(len(rows), len(dash.CLAUDE_MODELS) + len(dash.EFFORT_LEVELS))
        # Same columns as before the keep rows existed.
        self.assertIn((22, " ◂"), [(x, t) for _, x, t in self.puts])
        self.assertIn((14, " ◂"), [(x, t) for _, x, t in self.puts])
        self.assertEqual(self.puts[0][2], " Job model & effort (one-time override)")

    def test_title(self):
        self.run_picker([ord("q")], title=dash.PARKED_MODEL_TITLE, keep=self.KEEP)
        self.assertEqual(self.puts[0][2], dash.PARKED_MODEL_TITLE)


class ParkedModelTextTests(unittest.TestCase):
    def test_help_line(self):
        parked = dict(dash.Dashboard.HELP_JOBS_SECTIONS)["On a parked row"]
        text = dict(parked)["Ctrl-O"]
        self.assertIn("same job and history", text)
        self.assertIn("X drops the pick", text)

    def test_refusal_names_the_way_to_change_the_model(self):
        self.assertIn("Ctrl-O changes its model", dash.HELD_EDIT_MSG)


if __name__ == "__main__":
    unittest.main()
