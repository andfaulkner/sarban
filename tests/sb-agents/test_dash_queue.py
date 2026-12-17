#!/usr/bin/env python3
"""Unit tests for "run a job after this one finishes": the queue.json storage,
parent-status rule, launcher and watcher in scripts/sb-agents-helper.py and
the ↳ queued rows / A / N keys in scripts/sb-agents-dash.py.

Run directly:  python3 tests/sb-agents/test_dash_queue.py
"""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dash = _load("dash", "sb-agents-dash.py")
helper = dash._helper

# The folder these tests run in counts as trusted by Claude Code, whatever the
# machine's ~/.claude.json says: no test here opens its trust prompt
# (test_trust.py covers that).
dash._helper.dir_trusted = lambda cwd, config_path=None: True

SETTLE = helper.QUEUE_SETTLE_SECS

_tmp_links = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_links.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp_links.name) / "prompt-history.json"),
})
real_ensure_queue_watcher = helper.ensure_queue_watcher
_watcher_patch = mock.patch.object(helper, "ensure_queue_watcher")
ensure_watcher = None


def setUpModule():
    global ensure_watcher
    _env_patch.start()
    ensure_watcher = _watcher_patch.start()
    dash._devin_available_cache = True


def tearDownModule():
    _watcher_patch.stop()
    _env_patch.stop()
    _tmp_links.cleanup()
    dash._devin_available_cache = None


def write_state(jobs_dir, jid, **fields):
    d = Path(jobs_dir) / jid
    d.mkdir(parents=True, exist_ok=True)
    state = {
        "name": jid, "state": "done", "createdAt": "2026-01-01T01:00:00Z",
        "updatedAt": "2026-01-01T01:00:00Z", **fields,
    }
    (d / "state.json").write_text(json.dumps(state))


def entry(qid="q1", after="j1", **kw):
    return {
        "id": qid, "after": [after] if isinstance(after, str) else list(after),
        "backend": "claude", "category": "",
        "name": f"name {qid}", "prompt": f"prompt {qid}", "cwd": "/tmp",
        "group_id": "", "created": "2026-01-01T00:00:00.000Z", **kw,
    }


class TempDirCase(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.base = base
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        self.archive_dir = base / "archive"
        self.archive_dir.mkdir()
        self.sidecar = base / "sidecar.json"

    def queue(self):
        return helper.read_queue(self.jobs_dir)


class StorageTests(TempDirCase):
    def test_round_trip(self):
        entries = [entry("a"), entry("b", error="boom")]
        helper.write_queue(self.jobs_dir, entries)
        self.assertEqual(self.queue(), entries)
        self.assertFalse((self.jobs_dir / "queue.json.tmp").exists())

    def test_save_sidecar_round_trips_and_leaves_no_tmp(self):
        data = {"j1": {"category": "FOO", "name": "naïve"}}
        helper.save_sidecar(self.sidecar, data)
        self.assertEqual(json.loads(self.sidecar.read_text()), data)
        self.assertTrue(self.sidecar.read_text().endswith("}\n"))
        self.assertEqual(list(self.base.glob("*.tmp")), [])

    def test_write_groups_round_trips_and_leaves_no_tmp(self):
        groups = [{"id": "g1", "name": "G", "created": "t", "jobs": ["j1"]}]
        helper.write_groups(self.jobs_dir, groups)
        self.assertEqual(
            json.loads((self.jobs_dir / "groups.json").read_text()), groups
        )
        self.assertEqual(list(self.jobs_dir.glob("*.tmp")), [])

    def test_missing_corrupt_and_non_list(self):
        self.assertEqual(self.queue(), [])
        (self.jobs_dir / "queue.json").write_text("{not json")
        self.assertEqual(self.queue(), [])
        (self.jobs_dir / "queue.json").write_text('{"a": 1}')
        self.assertEqual(self.queue(), [])

    def test_invalid_items_dropped(self):
        good = entry("g")
        (self.jobs_dir / "queue.json").write_text(json.dumps([
            good, "str", 3, None,
            {"id": "x", "after": "j1"},
            {"id": 5, "after": "j1", "prompt": "p"},
            {"id": "y", "after": "", "prompt": "p"},
        ]))
        self.assertEqual(self.queue(), [good])

    def test_new_queue_entry_shape(self):
        now = datetime(2026, 2, 3, 4, 5, 6, 789000, tzinfo=timezone.utc)
        e = helper.new_queue_entry(
            "j1", "devin", "FOO", "Name", "do it", "/x", "g1", now=now
        )
        self.assertRegex(e["id"], r"^[0-9a-f]{8}$")
        self.assertEqual(e["created"], "2026-02-03T04:05:06.789Z")
        self.assertEqual(
            {k: e[k] for k in e if k != "id"},
            {"after": ["j1"], "backend": "devin", "category": "FOO",
             "name": "Name", "prompt": "do it", "cwd": "/x",
             "group_id": "g1", "created": "2026-02-03T04:05:06.789Z"},
        )
        plain = helper.new_queue_entry("j1", "claude", None, "N", "p", "/x")
        self.assertEqual((plain["category"], plain["group_id"]), ("", ""))

    def test_enqueue_appends(self):
        helper.enqueue(self.jobs_dir, entry("a"))
        helper.enqueue(self.jobs_dir, entry("b"))
        self.assertEqual([e["id"] for e in self.queue()], ["a", "b"])

    def test_claim_pops_once(self):
        helper.write_queue(self.jobs_dir, [entry("a"), entry("b")])
        claimed = helper.claim_queue_entry(self.jobs_dir, "a")
        self.assertEqual(claimed["id"], "a")
        self.assertEqual([e["id"] for e in self.queue()], ["b"])
        self.assertIsNone(helper.claim_queue_entry(self.jobs_dir, "a"))

    def test_remove_returns_bool(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        self.assertTrue(helper.remove_queue_entry(self.jobs_dir, "a"))
        self.assertFalse(helper.remove_queue_entry(self.jobs_dir, "a"))
        self.assertEqual(self.queue(), [])

    def launch_paused(self, qid, launch, pause):
        return helper.launch_queued_paused(
            self.jobs_dir, qid, self.jobs_dir / "sidecar.json",
            launch=launch, pause=pause,
        )

    def test_launch_paused_takes_the_step_out_and_pauses_the_job(self):
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("b", after="queued:a"), entry("c", after="queued:b"),
        ])
        seen = {}

        def launch(claimed, jobs_dir, sidecar_path):
            # While it launches it is out of the queue, and the step behind
            # it still names it, so the watcher waits.
            seen["queue"] = [(e["id"], e["after"]) for e in self.queue()]
            return "job-b", ""

        pause = mock.Mock(return_value=True)
        self.assertEqual(self.launch_paused("b", launch, pause),
                         ("paused", "job-b", ""))
        pause.assert_called_once_with("job-b", "claude")
        self.assertEqual(seen["queue"], [("a", ["j1"]), ("c", ["queued:b"])])
        # The step behind it goes on without it, not behind the new job.
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("a", ["j1"]), ("c", ["queued:a"])])
        # A step taken out is no heir of the queue.
        self.assertEqual(
            helper.queue_heirs(helper.read_queue_gone(self.jobs_dir)), {})

    def test_launch_paused_outcomes(self):
        ok = lambda *a: ("job-a", "")
        for launch, pause, want in (
            (ok, lambda *a: False, ("running", "job-a", "")),
            (lambda *a: ("", ""), None, ("lost", "", "")),
        ):
            helper.write_queue(self.jobs_dir, [entry("a", backend="devin")])
            self.assertEqual(self.launch_paused("a", launch, pause), want)
            self.assertEqual(self.queue(), [])
        self.assertEqual(self.launch_paused("a", ok, None), ("gone", "", ""))

    def test_launch_paused_pauses_a_devin_session_as_devin(self):
        helper.write_queue(self.jobs_dir, [entry("a", backend="devin")])
        pause = mock.Mock(return_value=True)
        self.launch_paused("a", lambda *a: ("sess-1", ""), pause)
        pause.assert_called_once_with("sess-1", "devin")

    def test_launch_paused_failure_puts_the_step_back_in_place(self):
        helper.write_queue(self.jobs_dir, [entry("a"), entry("b", after="queued:a")])

        def boom(*a):
            raise RuntimeError("no claude")

        for launch, text in ((lambda *a: ("", "bad flag"), "bad flag"),
                             (boom, "launch error: no claude")):
            pause = mock.Mock()
            self.assertEqual(self.launch_paused("a", launch, pause),
                             ("error", "", text))
            pause.assert_not_called()
            by_id = {e["id"]: e for e in self.queue()}
            self.assertEqual(by_id["a"]["error"], text)
            self.assertEqual((by_id["a"]["after"], by_id["b"]["after"]),
                             (["j1"], ["queued:a"]))
            helper.update_queue_entry(self.jobs_dir, "a", after=["j1"])

    def test_launch_paused_refuses_a_parked_job_and_a_chain(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", job_id="j2"),
            entry("b", after="queued:a", prompt="", backend="chain",
                  chain_path="/tmp/x-prompt.md"),
        ])
        launch = mock.Mock()
        for qid in ("a", "b"):
            self.assertEqual(self.launch_paused(qid, launch, None)[0], "refused")
        launch.assert_not_called()
        self.assertEqual([e["id"] for e in self.queue()], ["a", "b"])

    def test_pause_launched_job_waits_for_the_session_process(self):
        # No roster entry yet, then a host with no session under it, then
        # the session: paused on the third look.
        rosters = iter([{}, {"j9": 50}, {"j9": 50}])
        stopped = {"on": False}

        def table():
            if not children:
                return {50: {}}, {}
            return {50: {}, 51: {"stopped": stopped["on"]}}, {50: [51]}

        children = []

        def read_roster():
            roster = next(rosters)
            if roster and looks["n"] >= 2:
                children.append(51)
            looks["n"] += 1
            return roster

        looks = {"n": 0}

        def pause_tree(backend, pid, procs, kids):
            stopped["on"] = True
            return 1

        naps = []
        with mock.patch.object(helper, "read_roster", side_effect=read_roster), \
                mock.patch.object(helper, "read_process_table", side_effect=table), \
                mock.patch.object(helper, "pause_tree", side_effect=pause_tree) as pt:
            self.assertTrue(helper.pause_launched_job("j9", "claude", wait=30,
                                                      sleep=naps.append))
        self.assertEqual(naps, [0.5, 0.5])
        pt.assert_called_once()
        self.assertEqual(pt.call_args[0][:2], ("claude", 50))

    def test_pause_launched_job_gives_up(self):
        with mock.patch.object(helper, "read_roster", return_value={}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=({}, {})), \
                mock.patch.object(helper, "pause_tree") as pt:
            self.assertFalse(helper.pause_launched_job("j9", "claude", wait=0,
                                                       sleep=lambda s: None))
        pt.assert_not_called()

    def test_set_error(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        helper.set_queue_error(self.jobs_dir, "a", "bad")
        self.assertEqual(self.queue()[0]["error"], "bad")

    def test_rewrite_after(self):
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("b", after="queued:a"), entry("c", after="queued:z"),
        ])
        helper.rewrite_queue_after(self.jobs_dir, "queued:a", "new1")
        self.assertEqual(
            [e["after"] for e in self.queue()],
            [["j1"], ["new1"], ["queued:z"]],
        )

    def test_queue_pending_skips_errors(self):
        pending = helper.queue_pending([entry("a"), entry("b", error="x")])
        self.assertEqual([e["id"] for e in pending], ["a"])


class ParentStatusClaudeTests(TempDirCase):
    def status(self, marks, now, roster=None, after="p1"):
        return helper.parent_status(
            after, self.jobs_dir, self.archive_dir, marks, now,
            roster={"p1": 1} if roster is None else roster, procs={}, children={},
        )

    def test_terminal_states_finished(self):
        for st in ("done", "stopped"):
            write_state(self.jobs_dir, "p1", state=st)
            self.assertEqual(self.status({}, 0), "finished", st)

    def test_failed_state_is_failed(self):
        write_state(self.jobs_dir, "p1", state="failed", output="oops")
        self.assertEqual(self.status({}, 0), "failed")

    def test_output_with_working_state_finished(self):
        write_state(self.jobs_dir, "p1", state="working", output="all done")
        self.assertEqual(self.status({}, 0), "finished")

    def test_blocked_is_running(self):
        write_state(self.jobs_dir, "p1", state="blocked")
        marks = {}
        self.assertEqual(self.status(marks, 0), "running")
        self.assertEqual(self.status(marks, SETTLE * 5), "running")

    def test_active_tempo_is_running(self):
        write_state(self.jobs_dir, "p1", state="working", tempo="active")
        marks = {}
        self.assertEqual(self.status(marks, 0), "running")
        self.assertEqual(self.status(marks, SETTLE * 5), "running")

    def test_work_in_flight_is_running(self):
        marks = {}
        for inflight in (
            {"queued": 1}, {"tasks": 2, "drainableMonitors": 1},
            {"wake": {"at": 5}},
        ):
            write_state(self.jobs_dir, "p1", state="working", inFlight=inflight)
            self.assertEqual(self.status(marks, SETTLE * 5), "running", inflight)
        write_state(self.jobs_dir, "p1", state="working", fan=[{"doneAt": None}])
        self.assertEqual(self.status(marks, SETTLE * 5), "running")

    def test_settled_finishes_after_unchanged_window(self):
        write_state(self.jobs_dir, "p1", state="working", tempo="idle",
                    inFlight={"queued": 0, "tasks": 1, "drainableMonitors": 1})
        marks = {}
        self.assertEqual(self.status(marks, 1000), "running")
        self.assertEqual(self.status(marks, 1000 + SETTLE - 1), "running")
        self.assertEqual(self.status(marks, 1000 + SETTLE), "finished")

    def test_changed_updated_at_resets_window(self):
        write_state(self.jobs_dir, "p1", state="working", tempo="idle",
                    updatedAt="t1")
        marks = {}
        self.assertEqual(self.status(marks, 1000), "running")
        write_state(self.jobs_dir, "p1", state="working", tempo="idle",
                    updatedAt="t2")
        self.assertEqual(self.status(marks, 1000 + SETTLE), "running")
        self.assertEqual(self.status(marks, 1000 + SETTLE * 2), "finished")

    def test_worker_gone_from_roster_counts_as_settled(self):
        write_state(self.jobs_dir, "p1", state="working", tempo="active")
        marks = {}
        self.assertEqual(self.status(marks, 1000, roster={}), "running")
        self.assertEqual(self.status(marks, 1000 + SETTLE, roster={}), "finished")

    def test_paused_parent_is_running_and_clears_mark(self):
        write_state(self.jobs_dir, "p1", state="working", tempo="idle")
        marks = {}
        self.assertEqual(self.status(marks, 1000), "running")
        self.assertIn("p1", marks)
        procs = {
            1: {"ppid": 0, "stopped": False, "comm": "claude bg-pty-host"},
            2: {"ppid": 1, "stopped": True, "comm": "claude bg-spare"},
        }
        status = helper.parent_status(
            "p1", self.jobs_dir, self.archive_dir, marks, 1000 + SETTLE * 5,
            roster={"p1": 1}, procs=procs, children={1: [2]},
        )
        self.assertEqual(status, "running")
        self.assertNotIn("p1", marks)

    def test_archived_parent_finished(self):
        write_state(self.archive_dir, "p1", state="done")
        self.assertEqual(self.status({}, 0), "finished")

    def test_missing_everywhere_treated_as_finished(self):
        with mock.patch.object(helper, "devin_session_by_id", return_value=None):
            self.assertEqual(self.status({}, 0), "finished")

    def test_queued_parent_is_running(self):
        self.assertEqual(self.status({}, 0, after="queued:x"), "running")


class ParentStatusDevinTests(TempDirCase):
    SESSION = {
        "id": "dv1", "title": "T", "working_directory": "/x",
        "last_activity_at": "1700000000", "acu": None,
    }

    def status(self, marks, now, pid=123, signals=(set(), set()),
               activity=None):
        activity = activity or {"level": helper.ACTIVITY_IDLE, "last_output": 5}
        with mock.patch.object(helper, "devin_session_by_id",
                               return_value=self.SESSION), \
                mock.patch.object(helper, "devin_session_signals",
                                  return_value=signals), \
                mock.patch.object(helper, "devin_lock_pid", return_value=pid), \
                mock.patch.object(helper, "job_activity", return_value=activity):
            return helper.parent_status(
                "dv1", self.jobs_dir, self.archive_dir, marks, now,
                roster={}, procs={}, children={},
            )

    def test_no_lock_pid_finished(self):
        self.assertEqual(self.status({}, 0, pid=None), "finished")

    def test_pending_question_running(self):
        self.assertEqual(self.status({}, 0, signals=({"dv1"}, set())), "running")

    def test_active_running(self):
        act = {"level": helper.ACTIVITY_ACTIVE, "last_output": 5}
        marks = {}
        self.assertEqual(self.status(marks, 0, activity=act), "running")
        self.assertEqual(self.status(marks, SETTLE * 3, activity=act), "running")

    def test_paused_running_and_clears_mark(self):
        marks = {}
        self.assertEqual(self.status(marks, 1000), "running")
        self.assertIn("dv1", marks)
        act = {"level": helper.ACTIVITY_PAUSED, "last_output": 5}
        self.assertEqual(self.status(marks, 1000 + SETTLE * 3, activity=act),
                         "running")
        self.assertNotIn("dv1", marks)

    def test_idle_unchanged_finishes(self):
        marks = {}
        self.assertEqual(self.status(marks, 1000), "running")
        self.assertEqual(self.status(marks, 1000 + SETTLE), "finished")

    def test_idle_with_new_output_resets(self):
        marks = {}
        self.assertEqual(self.status(marks, 1000), "running")
        act = {"level": helper.ACTIVITY_IDLE, "last_output": 99}
        self.assertEqual(self.status(marks, 1000 + SETTLE, activity=act), "running")

    def test_db_errors_treated_as_running(self):
        import sqlite3
        with mock.patch.object(helper, "devin_session_by_id",
                               side_effect=sqlite3.Error("locked")):
            self.assertEqual(helper.parent_status(
                "dv1", self.jobs_dir, self.archive_dir, {}, 0,
                roster={}, procs={}, children={},
            ), "running")


class QueueTickTests(TempDirCase):
    def setUp(self):
        super().setUp()
        for target, value in (
            ("read_roster", {}), ("read_process_table", ({}, {})),
        ):
            p = mock.patch.object(helper, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def tick(self, launch, verdicts, now=0):
        return helper.queue_tick(
            self.jobs_dir, self.sidecar, self.archive_dir, {}, now=now,
            launch=launch,
            status=lambda after, *a, **k: verdicts.get(after, "running"),
        )

    def test_finished_parent_launches_and_rewrites_dependents(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        launch = mock.Mock(return_value=("new1", ""))
        events = self.tick(launch, {"j1": "finished"})
        launch.assert_called_once()
        self.assertEqual(launch.call_args[0][0]["id"], "a")
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("b", ["new1"])])
        self.assertEqual(events, [("a", "launched", "new1")])

    def test_launch_error_keeps_entry_and_is_not_retried(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        launch = mock.Mock(return_value=("", "boom"))
        self.tick(launch, {"j1": "finished"})
        self.assertEqual(self.queue()[0]["error"], "boom")
        self.tick(launch, {"j1": "finished"})
        launch.assert_called_once()

    def test_raising_launch_keeps_entry_with_error(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        launch = mock.Mock(side_effect=OSError("db locked"))
        events = self.tick(launch, {"j1": "finished"})
        [e] = self.queue()
        self.assertTrue(e["error"].startswith("launch error:"))
        self.assertEqual([(q, o) for q, o, _ in events], [("a", "error")])
        self.tick(launch, {"j1": "finished"})
        launch.assert_called_once()

    def test_running_parent_untouched(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        launch = mock.Mock()
        self.assertEqual(self.tick(launch, {"j1": "running"}), [])
        launch.assert_not_called()
        self.assertEqual(self.queue(), [entry("a")])

    def test_missing_parent_treated_as_finished(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        launch = mock.Mock(return_value=("new1", ""))
        self.tick(launch, {"j1": "missing"})
        launch.assert_called_once()
        self.assertEqual(self.queue(), [])

    def test_unidentified_devin_launch_errors_dependents(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", backend="devin"), entry("b", after="queued:a"),
        ])
        self.tick(mock.Mock(return_value=("", "")), {"j1": "finished"})
        left = self.queue()
        self.assertEqual([e["id"] for e in left], ["b"])
        self.assertIn("could not be identified", left[0]["error"])

    def test_removed_or_failed_queued_parent_errors_child(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", error="x"), entry("b", after="queued:a"),
        ])
        self.tick(mock.Mock(), {})
        errors = {e["id"]: e.get("error") for e in self.queue()}
        self.assertIn("failed to launch", errors["b"])

    def test_vanished_queued_parent_treated_as_finished(self):
        helper.write_queue(self.jobs_dir, [
            entry("c", after="queued:gone"),
        ])
        launch = mock.Mock(return_value=("new1", ""))
        self.tick(launch, {})
        launch.assert_called_once()
        self.assertEqual(self.queue(), [])

    def test_failed_parent_sets_error_via_tick(self):
        helper.write_queue(self.jobs_dir, [entry("a", after=["j1", "j2"])])
        launch = mock.Mock()
        self.tick(launch, {"j1": "finished", "j2": "failed"})
        launch.assert_not_called()
        self.assertEqual(self.queue()[0]["error"], "parent j2 failed")

    def test_paused_entry_is_skipped_and_blocks_nested(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", paused=True), entry("b", after="queued:a"),
        ])
        launch = mock.Mock()
        self.assertEqual(self.tick(launch, {"j1": "finished"}), [])
        launch.assert_not_called()
        self.assertEqual(len(self.queue()), 2)

    def test_multi_parent_launch_waits_for_all(self):
        helper.write_queue(self.jobs_dir, [entry("a", after=["j1", "j2"])])
        launch = mock.Mock(return_value=("new1", ""))
        self.tick(launch, {"j1": "finished", "j2": "running"})
        launch.assert_not_called()
        self.tick(launch, {"j1": "finished", "j2": "finished"})
        launch.assert_called_once()


class LeftTheQueueTests(QueueTickTests):
    """A `queued:<id>` parent stops naming a queue entry once that entry
    launches or is removed. Steps that still point at it must follow it, not
    fail with "parent job not found"."""

    def errors(self):
        return {e["id"]: e.get("error") for e in self.queue()}

    def afters(self):
        return {e["id"]: e["after"] for e in self.queue()}

    def launch_a(self, jid="new1"):
        helper.write_queue(self.jobs_dir, [entry("a", after="j1")])
        self.tick(mock.Mock(return_value=(jid, "")), {"j1": "finished"})
        self.assertEqual(self.queue(), [])

    def test_step_queued_behind_an_already_launched_step_waits_on_its_job(self):
        # The prompt was typed while the parent step launched.
        self.launch_a()
        stored = helper.enqueue(self.jobs_dir, entry("b", after="queued:a"))
        self.assertEqual(stored["after"], ["new1"])
        self.assertEqual(self.afters(), {"b": ["new1"]})
        launch = mock.Mock(return_value=("new2", ""))
        self.assertEqual(self.tick(launch, {"new1": "running"}), [])
        self.assertEqual(self.errors(), {"b": None})
        events = self.tick(launch, {"new1": "finished"})
        self.assertEqual(events, [("b", "launched", "new2")])

    def test_tick_repairs_a_stale_parent_written_by_someone_else(self):
        self.launch_a()
        helper.write_queue(self.jobs_dir, [
            entry("b", after=["queued:a", "j2"]),
        ])
        events = self.tick(mock.Mock(), {"new1": "running", "j2": "finished"})
        self.assertEqual(self.afters(), {"b": ["new1", "j2"]})
        self.assertEqual(self.errors(), {"b": None})
        self.assertEqual(events, [("b", "reparented", "new1,j2")])

    def test_dependent_waits_while_its_parent_is_launching(self):
        # Enter on a queued row in the dash: the entry is claimed, and the
        # watcher ticks before the launch has given a job id.
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1", paused=True), entry("b", after="queued:a"),
        ])
        helper.claim_queue_entry(self.jobs_dir, "a")
        launch = mock.Mock()
        self.assertEqual(self.tick(launch, {}), [])
        launch.assert_not_called()
        self.assertEqual(self.errors(), {"b": None})
        helper.settle_queue_dependents(self.jobs_dir, "a", "new1")
        self.assertEqual(self.afters(), {"b": ["new1"]})

    def test_launch_that_never_reports_back_fails_the_dependent(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        helper.claim_queue_entry(self.jobs_dir, "a")
        late = helper.time.time() + helper.QUEUE_LAUNCH_GRACE_SECS + 1
        self.tick(mock.Mock(), {}, now=late)
        self.assertEqual(self.errors(), {"b": "parent job not found"})

    def test_failed_launch_puts_the_entry_back_for_its_dependents(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        self.tick(mock.Mock(return_value=("", "boom")), {"j1": "finished"})
        self.assertNotIn("a", helper.read_queue_gone(self.jobs_dir))
        self.tick(mock.Mock(), {"j1": "finished"})
        errors = self.errors()
        self.assertEqual(errors["a"], "boom")
        self.assertIn("failed to launch", errors["b"])

    def test_step_queued_behind_an_unidentified_launch_says_so(self):
        helper.write_queue(self.jobs_dir, [entry("a", backend="devin")])
        self.tick(mock.Mock(return_value=("", "")), {"j1": "finished"})
        helper.enqueue(self.jobs_dir, entry("b", after="queued:a"))
        self.tick(mock.Mock(), {})
        self.assertIn("could not be identified", self.errors()["b"])

    def test_removing_a_step_keeps_the_steps_behind_it(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
            entry("c", after="queued:b"),
        ])
        self.assertTrue(helper.remove_queue_entry(self.jobs_dir, "b"))
        self.assertEqual(self.afters(), {"a": ["j1"], "c": ["queued:a"]})
        self.assertTrue(helper.remove_queue_entry(self.jobs_dir, "a"))
        self.assertEqual(self.afters(), {"c": ["j1"]})
        self.tick(mock.Mock(), {"j1": "running"})
        self.assertEqual(self.errors(), {"c": None})

    def test_step_queued_behind_a_removed_step_takes_its_parent(self):
        helper.write_queue(self.jobs_dir, [entry("a", after="j1")])
        helper.remove_queue_entry(self.jobs_dir, "a")
        stored = helper.enqueue(self.jobs_dir, entry("b", after="queued:a"))
        self.assertEqual(stored["after"], ["j1"])

    def test_chain_of_departures_is_followed_to_a_live_parent(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        helper.remove_queue_entry(self.jobs_dir, "b")
        self.tick(mock.Mock(return_value=("new1", "")), {"j1": "finished"})
        stored = helper.enqueue(self.jobs_dir, entry("c", after="queued:b"))
        self.assertEqual(stored["after"], ["new1"])

    def test_requeued_id_is_no_longer_gone(self):
        helper.write_queue(self.jobs_dir, [entry("a", after="j1")])
        claimed = helper.claim_queue_entry(self.jobs_dir, "a")
        self.assertIn("a", helper.read_queue_gone(self.jobs_dir))
        helper.enqueue(self.jobs_dir, {**claimed, "error": "boom"})
        self.assertNotIn("a", helper.read_queue_gone(self.jobs_dir))

    def test_launched_entry_records_what_it_waited_behind(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        helper.claim_queue_entry(self.jobs_dir, "a")
        gone = helper.read_queue_gone(self.jobs_dir)
        self.assertEqual((gone["a"]["to"], gone["a"]["after"]), (None, ["j1"]))
        helper.settle_queue_dependents(self.jobs_dir, "a", "new1")
        gone = helper.read_queue_gone(self.jobs_dir)
        self.assertEqual((gone["a"]["to"], gone["a"]["after"]), (["new1"], ["j1"]))
        # A step that was taken out, not launched, records no parents.
        helper.remove_queue_entry(self.jobs_dir, "b")
        self.assertNotIn("after", helper.read_queue_gone(self.jobs_dir)["b"])

    def test_queue_heirs_and_heir(self):
        gone = {
            "a": {"at": 1, "to": ["n1"], "lost": False, "after": ["j1"]},
            "b": {"at": 3, "to": ["n2"], "lost": False, "after": ["n1"]},
            "c": {"at": 2, "to": ["n9"], "lost": False, "after": ["n1"]},
            # not launches: taken out, still launching, lost, no parents kept
            "d": {"at": 4, "to": ["j5"], "lost": False},
            "e": {"at": 4, "to": None, "lost": False, "after": ["j6"]},
            "f": {"at": 4, "to": None, "lost": True, "after": ["j7"]},
            "g": {"at": 4, "to": ["queued:x"], "lost": False, "after": ["j8"]},
        }
        heirs = helper.queue_heirs(gone)
        self.assertEqual(heirs, {"j1": ["n1"], "n1": ["n2", "n9"]})
        # Followed to the job that heads a queue now, over several launches.
        self.assertEqual(helper.queue_heir("j1", heirs, {"n9"}), "n9")
        self.assertEqual(helper.queue_heir("j1", heirs, {"n1"}), "n1")
        # No queue left: the newest launch at each hop.
        self.assertEqual(helper.queue_heir("j1", heirs, set()), "n2")
        # A job that still heads a queue, or never did, stays itself.
        self.assertEqual(helper.queue_heir("j1", heirs, {"j1"}), "j1")
        self.assertEqual(helper.queue_heir("zz", heirs, set()), "zz")
        self.assertEqual(
            helper.queue_heir("x", {"x": ["y"], "y": ["x"]}, set()), "y")

    def test_gone_file_is_capped_and_survives_garbage(self):
        helper.write_queue(self.jobs_dir, [
            entry(f"q{i}", after="j1")
            for i in range(helper.QUEUE_GONE_KEEP + 5)
        ])
        for i in range(helper.QUEUE_GONE_KEEP + 5):
            helper.remove_queue_entry(self.jobs_dir, f"q{i}")
        gone = helper.read_queue_gone(self.jobs_dir)
        self.assertEqual(len(gone), helper.QUEUE_GONE_KEEP)
        self.assertIn(f"q{helper.QUEUE_GONE_KEEP + 4}", gone)
        (self.jobs_dir / "queue-gone.json").write_text("{not json")
        self.assertEqual(helper.read_queue_gone(self.jobs_dir), {})
        (self.jobs_dir / "queue-gone.json").write_text(json.dumps(
            {"a": "x", "b": {"to": []}, "c": {"to": ["j9"], "at": "soon"}}
        ))
        self.assertEqual(
            helper.read_queue_gone(self.jobs_dir),
            {"c": {"at": 0, "to": ["j9"], "lost": False}},
        )

    def test_cycle_in_the_gone_file_leaves_the_parent_alone(self):
        (self.jobs_dir / "queue-gone.json").write_text(json.dumps({
            "a": {"at": 1, "to": ["queued:b"]},
            "b": {"at": 1, "to": ["queued:a"]},
        }))
        stored = helper.enqueue(self.jobs_dir, entry("c", after="queued:a"))
        self.assertEqual(stored["after"], ["queued:a"])


class LaunchQueuedTests(TempDirCase):
    def run_claude(self, returncode=0, stderr=""):
        def fake_run(argv, **kw):
            if returncode == 0:
                write_state(self.jobs_dir, "new1", name=argv[3], state="working")
            return types.SimpleNamespace(
                returncode=returncode, stdout="", stderr=stderr
            )
        return mock.patch.object(helper.subprocess, "run", side_effect=fake_run)

    def test_claude_success_records_category_and_group(self):
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j1"]},
        ])
        e = entry("a", category="FOO", group_id="g1", cwd=str(self.base))
        with self.run_claude() as run:
            jid, err = helper.launch_queued(e, self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("new1", ""))
        argv = run.call_args[0][0]
        self.assertEqual(argv, ["claude", "--bg", "--name", "[FOO] name a", "prompt a"])
        self.assertEqual(run.call_args[1]["cwd"], str(self.base))
        self.assertEqual(helper.load_sidecar(self.sidecar)["new1"]["category"], "FOO")
        self.assertEqual(helper.read_groups(self.jobs_dir)[0]["jobs"], ["j1", "new1"])

    def test_claude_success_writes_meta_under_lock(self):
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j1"]},
        ])
        events = []

        @contextlib.contextmanager
        def fake_lock(jobs_dir):
            events.append("enter")
            try:
                yield
            finally:
                events.append("exit")

        e = entry("a", category="FOO", group_id="g1", cwd=str(self.base))
        with self.run_claude(), mock.patch.object(helper, "meta_lock", fake_lock):
            helper.launch_queued(e, self.jobs_dir, self.sidecar)
        self.assertEqual(events, ["enter", "exit", "enter", "exit"])

    def test_claude_nonzero_exit_reports_first_line(self):
        with self.run_claude(returncode=2, stderr="\nnope\nmore"):
            self.assertEqual(
                helper.launch_queued(entry("a"), self.jobs_dir, self.sidecar),
                ("", "nope"),
            )

    def test_claude_exception_reported(self):
        with mock.patch.object(helper.subprocess, "run",
                               side_effect=FileNotFoundError("no claude")):
            jid, err = helper.launch_queued(entry("a"), self.jobs_dir, self.sidecar)
        self.assertEqual((jid, "no claude" in err), ("", True))

    def test_claude_id_not_found(self):
        done = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(helper.subprocess, "run", return_value=done), \
                mock.patch.object(helper, "find_new_job", return_value=""):
            self.assertEqual(
                helper.launch_queued(entry("a"), self.jobs_dir, self.sidecar),
                ("", "launched but the new job id was not found"),
            )

    def test_devin_returns_new_session_id(self):
        done = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        sessions = [[], [{"id": "s1", "last_activity_at": "5"},
                         {"id": "s2", "last_activity_at": "9"}]]
        e = entry("a", backend="devin", category="FOO", cwd=str(self.base))
        with mock.patch.object(helper.subprocess, "run", return_value=done) as run, \
                mock.patch.object(helper, "list_devin_sessions",
                                  side_effect=sessions):
            jid, err = helper.launch_queued(e, self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("s2", ""))
        self.assertIn("--detached", run.call_args[0][0])
        self.assertTrue(run.call_args[1]["shell"])
        self.assertEqual(helper.load_sidecar(self.sidecar)["s2"]["category"], "FOO")

    def test_devin_nonzero_exit(self):
        bad = types.SimpleNamespace(returncode=1, stdout="", stderr="tmux missing")
        with mock.patch.object(helper.subprocess, "run", return_value=bad), \
                mock.patch.object(helper, "list_devin_sessions", return_value=[]):
            jid, err = helper.launch_queued(
                entry("a", backend="devin"), self.jobs_dir, self.sidecar
            )
        self.assertEqual((jid, err), ("", "tmux missing"))


class EnsureWatcherTests(TempDirCase):
    def call(self):
        spawn = mock.Mock()
        spawned = real_ensure_queue_watcher(
            self.jobs_dir, self.sidecar, self.archive_dir, spawn=spawn
        )
        return spawned, spawn

    def test_spawns_for_a_paused_parked_job(self):
        helper.write_queue(self.jobs_dir, [held("h3", after="j1", paused=True)])
        spawned, spawn = self.call()
        self.assertTrue(spawned)
        self.assertIn("queue-watch", spawn.call_args[0][0])

    def test_does_not_spawn_for_a_paused_fresh_step_alone(self):
        helper.write_queue(self.jobs_dir, [entry("a", paused=True)])
        spawned, spawn = self.call()
        self.assertFalse(spawned)
        spawn.assert_not_called()

    def test_spawns_when_pending_and_no_pidfile(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        spawned, spawn = self.call()
        self.assertTrue(spawned)
        argv = spawn.call_args[0][0]
        self.assertIn("queue-watch", argv)
        self.assertIn("--jobs-dir", argv)
        self.assertLess(argv.index("--jobs-dir"), argv.index("queue-watch"))
        self.assertTrue(spawn.call_args[1]["start_new_session"])

    def test_live_pid_not_respawned(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        (self.jobs_dir / "queue-watch.pid").write_text(str(os.getpid()))
        spawned, spawn = self.call()
        self.assertFalse(spawned)
        spawn.assert_not_called()

    def test_stale_pid_respawned(self):
        helper.write_queue(self.jobs_dir, [entry("a")])
        (self.jobs_dir / "queue-watch.pid").write_text("999999999")
        self.assertTrue(self.call()[0])

    def test_only_error_entries_not_spawned(self):
        helper.write_queue(self.jobs_dir, [entry("a", error="x")])
        spawned, spawn = self.call()
        self.assertFalse(spawned)
        spawn.assert_not_called()

    def test_empty_queue_not_spawned(self):
        self.assertFalse(self.call()[0])


class CliTests(TempDirCase):
    def run_cli(self, *args):
        env = {
            **os.environ,
            "SB_AGENTS_JOBS_DIR": str(self.jobs_dir),
            "SB_AGENTS_SIDECAR": str(self.sidecar),
            "SB_AGENTS_ARCHIVE_DIR": str(self.archive_dir),
        }
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-helper.py"), *args],
            env=env, capture_output=True, text=True,
        )

    def test_queue_lists_and_removes(self):
        self.assertIn("No queued jobs", self.run_cli("queue").stdout)
        helper.write_queue(self.jobs_dir, [
            entry("a", category="FOO", error="boom"),
        ])
        out = self.run_cli("queue").stdout
        self.assertRegex(out, r"a  failed  claude")
        self.assertIn("[FOO] name a", out)
        self.assertIn("boom", out)
        self.assertEqual(json.loads(self.run_cli("queue", "--json").stdout)[0]["id"], "a")
        self.assertEqual(self.run_cli("queue", "--rm", "a").returncode, 0)
        self.assertEqual(self.queue(), [])
        self.assertEqual(self.run_cli("queue", "--rm", "a").returncode, 1)

    def test_queue_watch_exits_when_nothing_pending(self):
        helper.write_queue(self.jobs_dir, [entry("a", error="x")])
        res = self.run_cli("queue-watch", "--poll", "0.1")
        self.assertEqual(res.returncode, 0)
        self.assertFalse((self.jobs_dir / "queue-watch.pid").exists())

    def test_doctor_flags_and_fixes_orphaned_entries(self):
        write_state(self.jobs_dir, "j1")
        helper.write_queue(self.jobs_dir, [
            entry("ok", after="j1"), entry("child", after="queued:ok"),
            entry("lost", after="nojob99"),
        ])
        out = self.run_cli("doctor", "--no-fix").stdout
        self.assertIn("queue lost: parent nojob99 not found", out)
        self.assertNotIn("queue ok", out)
        self.assertNotIn("queue child", out)
        self.run_cli("doctor", "--fix")
        self.assertEqual([e["id"] for e in self.queue()], ["ok", "child"])

    def test_doctor_leaves_a_step_whose_parent_is_launching(self):
        write_state(self.jobs_dir, "j1")
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        helper.claim_queue_entry(self.jobs_dir, "a")
        self.assertNotIn("queue b", self.run_cli("doctor", "--no-fix").stdout)
        self.run_cli("doctor", "--fix")
        self.assertEqual([e["id"] for e in self.queue()], ["b"])

    def test_pause_resume_and_state_column(self):
        helper.write_queue(self.jobs_dir, [entry("a", after=["j1", "j2"])])
        self.assertEqual(self.run_cli("queue", "--pause", "a").returncode, 0)
        self.assertTrue(self.queue()[0]["paused"])
        out = self.run_cli("queue").stdout
        self.assertRegex(out, r"a  paused  claude  j1,j2")
        self.assertEqual(self.run_cli("queue", "--resume", "a").returncode, 0)
        self.assertNotIn("paused", self.queue()[0])
        self.assertEqual(self.run_cli("queue", "--pause", "zz").returncode, 1)


class FakeScr:
    def getmaxyx(self):
        return (30, 100)


class RealDash(dash.Dashboard):
    """Dashboard over a real temp jobs dir so reload() runs for real."""

    def __init__(self, jobs_dir, archive_dir):
        self.scr = FakeScr()
        self.jobs_dir = jobs_dir
        self.archive_dir = archive_dir
        self.sidecar_path = jobs_dir / "sidecar.json"
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0
        self.group_idx = 0
        self.search = ""
        self.expanded_chains = set()
        self.expanded_groups = set()
        self.collapsed_queues = set()
        self.queue_names = {}
        self.groups = []
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
        self.jobs = []
        self.total_jobs = 0
        self.reload()

    def _devin_sessions(self, force=False):
        return [], set(), set()

    def _clamp_scroll(self):
        pass

    def goto(self, kind, **match):
        for i, r in enumerate(self.rows):
            if r["kind"] == kind and all(r.get(k) == v for k, v in match.items()):
                self.cursor = i
                return
        raise AssertionError(f"no {kind} row {match}")

    def ids(self):
        return [r["id"] for r in self.rows]


class DashBase(TempDirCase):
    def setUp(self):
        super().setUp()
        self.prefs = self.base / "prefs.json"
        self._orig_prefs = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs
        for jid, created in (("j1", "01"), ("j2", "02"), ("j3", "03")):
            write_state(self.jobs_dir, jid, name=f"Job {jid}",
                        createdAt=f"2026-01-01T{created}:00:00Z",
                        updatedAt=f"2026-01-01T{created}:00:00Z")
        self.d = RealDash(self.jobs_dir, self.archive_dir)
        self.d._confirm = lambda *a, **k: True
        ensure_watcher.reset_mock()

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig_prefs

    def queue_after(self, row_kind, text="[FOO] Follow up\nmore", key="A", **match):
        d = self.d
        d._edit_text = lambda *a, **k: text
        d.goto(row_kind, **match)
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"):
            if key == "A":
                d._action_queue_after()
            else:
                d._action_queue_after_devin()


class QueueAfterActionTests(DashBase):
    def test_a_queues_entry_under_parent(self):
        d = self.d
        self.queue_after(dash.ROW_JOB, id="j1")
        [e] = self.queue()
        self.assertEqual(
            (e["after"], e["backend"], e["category"], e["name"], e["cwd"]),
            (["j1"], "claude", "FOO", "Follow up", os.getcwd()),
        )
        self.assertTrue(e["prompt"].startswith("Follow up"))
        self.assertNotIn("[FOO]", e["prompt"])
        self.assertEqual(d.rows[d.cursor]["id"], f"queued:{e['id']}")
        self.assertEqual(d.rows[d.cursor - 2]["kind"], dash.ROW_QUEUE_HEADER)
        self.assertIn("Queued after", d.flash_msg)
        self.assertIn("[FOO] Follow up", d.flash_msg)
        ensure_watcher.assert_called()

    def test_a_queues_claude_by_default(self):
        d = self.d
        d._edit_text = lambda *a, **k: "Plain"
        d.goto(dash.ROW_JOB, id="j1")
        d._action_queue_after()
        self.assertEqual(self.queue()[0]["backend"], "claude")

    def test_keys_dispatch_to_backends(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j1")
        d._action_queue_after = mock.Mock()
        d._action_queue_after_devin = mock.Mock()
        d._handle_key(ord("A"))
        d._action_queue_after.assert_called_once()
        d._action_queue_after_devin.assert_not_called()
        d._handle_key(dash.KEY_QUEUE_DEVIN)
        d._action_queue_after_devin.assert_called_once()
        d._action_new_devin = mock.Mock()
        d._handle_key(ord("N"))
        d._action_queue_after_devin.assert_called_once()
        d._action_new_devin.assert_called_once()

    def test_ctrl_alt_a_decodes(self):
        self.assertEqual(dash.Dashboard.decode_ctrl_alt_key("\x01"), 1)
        self.assertEqual(dash.Dashboard.decode_ctrl_alt_key("[97;7u"), 1)
        self.assertNotEqual(dash.KEY_QUEUE_DEVIN, dash.KEY_NEW_DEVIN)

    def test_a_queues_devin_entry(self):
        self.queue_after(dash.ROW_JOB, key="N", id="j1")
        self.assertEqual(self.queue()[0]["backend"], "devin")
        self.assertEqual(self.d.rows[self.d.cursor]["backend"], "devin")

    def test_n_without_devin_cli_flashes(self):
        d = self.d
        d._edit_text = lambda *a, **k: "x"
        d.goto(dash.ROW_JOB, id="j1")
        with mock.patch.object(dash.shutil, "which", return_value=None):
            d._action_queue_after_devin()
        self.assertEqual(d.flash_msg, "devin CLI not found")
        self.assertEqual(self.queue(), [])

    def test_a_inside_group_records_group(self):
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j2"]},
        ])
        self.d.expanded_groups = {"g1"}
        self.d.reload()
        self.queue_after(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.assertEqual(self.queue()[0]["group_id"], "g1")
        self.assertEqual(self.d.rows[self.d.cursor]["kind"], dash.ROW_QUEUED)

    def test_a_on_queued_row_chains(self):
        d = self.d
        self.queue_after(dash.ROW_JOB, id="j1")
        first = self.queue()[0]
        d._edit_text = lambda *a, **k: "Second step"
        d._action_queue_after()
        second = self.queue()[1]
        self.assertEqual(second["after"], [f"queued:{first['id']}"])
        rows = {r["id"]: r for r in d.rows}
        self.assertEqual(
            rows[f"queued:{second['id']}"]["indent"],
            rows[f"queued:{first['id']}"]["indent"],
        )
        self.assertEqual(d.ids()[d.cursor - 1], f"queued:{first['id']}")

    def test_a_on_queued_row_that_launches_while_typing(self):
        # What broke: the step under the cursor launched while the prompt for
        # the next step was being typed, and the new step failed at once with
        # "parent job not found".
        d = self.d
        self.queue_after(dash.ROW_JOB, id="j1")
        first = self.queue()[0]
        write_state(self.jobs_dir, "new1", name="Launched step", state="working")

        def type_slowly(*a, **k):
            claimed = helper.claim_queue_entry(self.jobs_dir, first["id"])
            helper.settle_queue_dependents(self.jobs_dir, claimed["id"], "new1")
            return "Second step"

        d._edit_text = type_slowly
        d._action_queue_after()
        [second] = self.queue()
        self.assertEqual(second["after"], ["new1"])
        self.assertIn("Queued after Launched step", d.flash_msg)
        with mock.patch.object(helper, "read_roster", return_value={}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=({}, {})):
            events = helper.queue_tick(
                self.jobs_dir, self.sidecar, self.archive_dir, {},
                launch=mock.Mock(), status=lambda *a, **k: "running",
            )
        self.assertEqual(events, [])
        self.assertIsNone(self.queue()[0].get("error"))

    def test_a_on_non_job_row_flashes(self):
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j2"]},
        ])
        self.d.reload()
        self.queue_after(dash.ROW_JOBGROUP_HEADER, group_id="g1")
        self.assertEqual(self.d.flash_msg, "Move to a job row first")
        self.assertEqual(self.queue(), [])

    def test_search_cleared_so_row_is_visible(self):
        self.d.search = "j1"
        self.d.reload()
        self.queue_after(dash.ROW_JOB, id="j1")
        self.assertEqual(self.d.search, "")


class QueuedRowTests(unittest.TestCase):
    JOBS = [
        {"_id": "j1", "name": "One", "state": "done",
         "createdAt": "2026-01-01T01:00:00Z", "updatedAt": "2026-01-01T01:00:00Z"},
        {"_id": "j2", "name": "Two", "state": "done",
         "createdAt": "2026-01-01T02:00:00Z", "updatedAt": "2026-01-01T02:00:00Z"},
    ]
    CHAIN = [
        {"_id": "c1", "name": "Chain [1/2] a", "state": "done",
         "createdAt": "2026-01-01T06:00:00Z", "updatedAt": "2026-01-01T06:00:00Z"},
        {"_id": "c2", "name": "Chain [2/2] b", "state": "done",
         "createdAt": "2026-01-01T07:00:00Z", "updatedAt": "2026-01-01T07:00:00Z"},
    ]

    def rows(self, queue, jobs=None, **kw):
        kw.setdefault("sort_key", "date")
        kw.setdefault("group_mode", "none")
        return dash.prepare_rows(jobs or self.JOBS, {}, set(), queue=queue, **kw)

    def test_follows_parent_in_every_grouping(self):
        queue = [entry("q1", after="j1", category="FOO")]
        for mode in ("none", "category", "state", "date"):
            rows = self.rows(queue, group_mode=mode, expanded_chains=set())
            ids = [r["id"] for r in rows]
            at = ids.index("j1")
            self.assertEqual(ids[at - 1], "queuehdr:j1", mode)
            self.assertEqual(rows[at - 1]["kind"], dash.ROW_QUEUE_HEADER)
            self.assertEqual(ids[at + 1], "queued:q1", mode)
            queued = rows[at + 1]
            self.assertEqual(queued["kind"], dash.ROW_QUEUED)
            self.assertEqual(queued["name"], "[FOO] name q1")
            self.assertEqual(queued["state"], "queued")
            self.assertEqual(queued["indent"], rows[at].get("indent", 0) + 1)
            self.assertFalse(queued["orphan"])

    def test_chain_step_hidden_when_collapsed_shown_when_expanded(self):
        queue = [entry("q1", after="c1")]
        collapsed = self.rows(queue, self.JOBS + self.CHAIN, group_mode="chain")
        self.assertNotIn("queued:q1", [r["id"] for r in collapsed])
        expanded = self.rows(
            queue, self.JOBS + self.CHAIN, group_mode="chain",
            expanded_chains={"Chain"},
        )
        ids = [r["id"] for r in expanded]
        self.assertEqual(ids[ids.index("c1") - 1], "queuehdr:c1")
        self.assertEqual(ids[ids.index("c1") + 1], "queued:q1")
        self.assertEqual(expanded[ids.index("queued:q1")]["indent"], 2)

    def test_follows_expanded_pr_rows(self):
        url = "https://github.com/acme/repo/pull/7"
        rows = self.rows(
            [entry("q1", after="j1")], pr_links={"j1": [url]},
            pr_sources={"j1": {url: "manual"}}, expanded_job_prs={"j1"},
        )
        kinds = [r["kind"] for r in rows]
        at = [r["id"] for r in rows].index("j1")
        self.assertEqual(kinds[at - 1], dash.ROW_QUEUE_HEADER)
        self.assertEqual(kinds[at + 1], dash.ROW_JOB_PR)
        self.assertEqual(kinds[at + 2], dash.ROW_QUEUED)

    def test_nested_entries_indent_and_order(self):
        queue = [
            entry("q2", after="queued:q1"), entry("q1", after="j1"),
            entry("q3", after="queued:q2"),
        ]
        rows = self.rows(queue)
        ids = [r["id"] for r in rows]
        at = ids.index("j1")
        self.assertEqual(ids[at - 1], "queuehdr:j1")
        self.assertEqual(ids[at + 1:at + 4], ["queued:q1", "queued:q2", "queued:q3"])
        self.assertEqual([r["indent"] for r in rows[at + 1:at + 4]], [1, 1, 1])

    def test_cycles_do_not_hang(self):
        rows = self.rows([entry("a", after="queued:b"), entry("b", after="queued:a")])
        self.assertEqual(sum(r["kind"] == dash.ROW_QUEUED for r in rows), 0)

    def test_orphan_rendered_last_with_note(self):
        rows = self.rows([entry("q1", after="nope")])
        # The orphan's queue is the last block: its closing line ends the list.
        self.assertEqual(rows[-1]["kind"], dash.ROW_BLOCK_END)
        last = rows[-2]
        self.assertEqual((last["id"], last["orphan"], last["indent"]),
                         ("queued:q1", True, 0))
        text = dash.format_row_plain(last)
        self.assertIn("(job not found)", text)
        self.assertIn(dash.QUEUED_GLYPH, text)

    def test_hidden_parent_does_not_become_orphan(self):
        rows = self.rows([entry("q1", after="j1")], filter_query="Two")
        self.assertNotIn("queued:q1", [r["id"] for r in rows])

    def test_error_row_is_failed_with_message(self):
        rows = self.rows([entry("q1", after="j1", error="boom")])
        queued = next(r for r in rows if r["kind"] == dash.ROW_QUEUED)
        self.assertEqual(queued["state"], "failed")
        self.assertIn("· boom", dash.format_row_plain(queued))

    def test_devin_glyph_in_label(self):
        rows = self.rows([entry("q1", after="j1", backend="devin")])
        queued = next(r for r in rows if r["kind"] == dash.ROW_QUEUED)
        self.assertIn(dash.DEVIN_GLYPH, dash.format_row_plain(queued))

    def test_queue_none_is_a_no_op(self):
        self.assertEqual(
            [r["id"] for r in self.rows(None)], [r["id"] for r in self.rows([])]
        )

    def test_render_subprocess_shows_queued_row(self):
        base = Path(tempfile.mkdtemp())
        jobs_dir = base / "jobs"
        for jid, name, created in (
            ("aaaaaaaa", "Parent job", "2026-01-01T01:00:00Z"),
            ("bbbbbbbb", "Other job", "2026-01-01T02:00:00Z"),
        ):
            write_state(jobs_dir, jid, name=name, createdAt=created, updatedAt=created)
        helper.write_queue(jobs_dir, [entry("q1", after="aaaaaaaa", name="Later task")])
        env = {
            **os.environ,
            "SB_AGENTS_JOBS_DIR": str(jobs_dir),
            "SB_AGENTS_SIDECAR": str(base / "sidecar.json"),
        }
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"),
             "--render", "--color", "never"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        at = next(i for i, l in enumerate(out) if "Parent job" in l)
        self.assertIn("▾", out[at - 1])
        self.assertIn("Later task", out[at - 1])
        self.assertIn("1 queued", out[at - 1])
        self.assertIn("↳", out[at + 1])
        self.assertIn("queued", out[at + 1])
        self.assertIn("Later task", out[at + 1])


class Grid:
    """A cell grid filled from the dashboard's addnstr calls."""

    def __init__(self, h, w):
        self.h, self.w = h, w
        self.text = [[" "] * w for _ in range(h)]

    def getmaxyx(self):
        return (self.h, self.w)

    def addnstr(self, y, x, text, n, attr=0):
        for ch in text:
            cw = dash.char_width(ch)
            if cw == 0 or x >= self.w:
                continue
            self.text[y][x] = ch
            if cw == 2 and x + 1 < self.w:
                self.text[y][x + 1] = ""
            x += cw

    def cell_x(self, y, needle):
        """Screen column where `needle` starts on line y."""
        line = self.text[y]
        for x in range(self.w):
            if "".join(line[x:]).startswith(needle):
                return x
        raise AssertionError(f"{needle!r} not on line {y}: {''.join(line)!r}")


class QueuedRowLayoutTests(unittest.TestCase):
    """The ↳ of a queued row sits under the first cell of its parent's
    state, at every nesting depth, and the later columns stay aligned."""

    JOBS = [
        {"_id": "job1aaaa", "name": "One", "state": "working",
         "createdAt": "2026-01-01T01:00:00Z", "updatedAt": "2026-01-01T01:00:00Z"},
        {"_id": "job2bbbb", "name": "Two", "state": "working",
         "createdAt": "2026-01-01T02:00:00Z", "updatedAt": "2026-01-01T02:00:00Z"},
        {"_id": "chn1cccc", "name": "Chain [1/2] a", "state": "working",
         "createdAt": "2026-01-01T06:00:00Z", "updatedAt": "2026-01-01T06:00:00Z"},
        {"_id": "chn2dddd", "name": "Chain [2/2] b", "state": "working",
         "createdAt": "2026-01-01T07:00:00Z", "updatedAt": "2026-01-01T07:00:00Z"},
    ]
    GROUPS = [{"id": "g1", "name": "G", "created": "t", "jobs": ["job2bbbb", "chn1cccc", "chn2dddd"]}]
    QUEUE = [
        entry("q1", after="job1aaaa", category="FOO"),
        entry("q2", after="queued:q1", paused=True),
        entry("q3", after="job2bbbb", error="boom"),
        entry("q4", after="chn1cccc"),
        entry("q5", after="queued:q4", model="claude-opus-4-8", effort="high"),
    ]
    HIDDEN_SETS = (
        set(), {"id"}, {"pin"}, {"done", "icon"}, {"id", "pin", "done", "icon"},
        {"datetime", "age", "run", "mem", "prs", "category"},
    )

    def rows(self, **kw):
        kw.setdefault("group_mode", "none")
        return dash.prepare_rows(
            self.JOBS, {}, set(), sort_key="date", queue=self.QUEUE,
            groups=self.GROUPS, expanded_groups={"g1"}, expanded_chains={"Chain"},
            **kw,
        )

    def families(self, rows, depths=3):
        """(parent row, queued row) for every queued row; the three parents
        sit at three different depths (top level, group member, chain step
        inside the group)."""
        by_id = {r["id"]: r for r in rows}
        root = {}
        for e in self.QUEUE:
            after = e["after"][0]
            root[f"queued:{e['id']}"] = root.get(after, after)
        pairs = [
            (by_id[root[r["id"]]], r) for r in rows if r["kind"] == dash.ROW_QUEUED
        ]
        self.assertEqual(len(pairs), len(self.QUEUE))
        if depths:
            self.assertEqual(len({p.get("indent") or 0 for p, _ in pairs}), depths)
        return pairs

    @staticmethod
    def width(parts):
        return sum(dash.display_width(p) for p in parts)

    def test_glyph_is_under_the_parent_state(self):
        for mode in ("none", "category", "state", "date", "chain"):
            for hidden in self.HIDDEN_SETS:
                rows = self.rows(group_mode=mode)
                # State grouping lists group members flat.
                depths = None if mode == "state" else 3
                for parent, queued in self.families(rows, depths):
                    job = dash.job_row_parts(parent, 200, hidden)
                    parts = dash.queued_row_parts(queued, 200, hidden)
                    msg = (mode, sorted(hidden), queued["id"])
                    self.assertEqual(parts[1], dash.QUEUED_GLYPH + " ", msg)
                    self.assertEqual(self.width(parts[:1]), self.width(job[:1]), msg)
                    self.assertEqual(
                        parts[2], queued["state"] + " " * dash.COL_GAP, msg
                    )
                    # Queued rows use a compact mid (datetime + model +
                    # effort), so they don't align with the parent's full
                    # column set. The ↳ and prefix alignment still hold.

    def test_group_column_keeps_the_prefix_alignment(self):
        rows = self.rows(cluster_groups=False)
        for parent, queued in self.families(rows, depths=2):
            job = dash.job_row_parts(parent, 200, set(), show_group=True)
            parts = dash.queued_row_parts(queued, 200, set(), show_group=True)
            self.assertEqual(self.width(parts[:1]), self.width(job[:1]))

    def test_hidden_state_column_keeps_the_glyph(self):
        for parent, queued in self.families(self.rows()):
            job = dash.job_row_parts(parent, 200, {"state"})
            parts = dash.queued_row_parts(queued, 200, {"state"})
            self.assertEqual(parts[1:3], (dash.QUEUED_GLYPH + " ", ""))
            self.assertEqual(self.width(parts[:2]), self.width(job[:1]))

    def test_fresh_row_shows_category_in_its_column(self):
        queued = next(r for r in self.rows() if r["id"] == "queued:q1")
        parts = dash.queued_row_parts(queued, 200)
        self.assertIn("[FOO]", parts[4])
        self.assertEqual(parts[6].strip(), "name q1")
        # With the Category column hidden the [CAT] prefix stays in the name.
        parts_h = dash.queued_row_parts(queued, 200, {"category"})
        self.assertEqual(parts_h[4], "")
        self.assertEqual(parts_h[6].strip(), "[FOO] name q1")

    def test_row_shows_when_it_was_queued(self):
        queued = next(r for r in self.rows() if r["id"] == "queued:q1")
        self.assertEqual(
            queued["date_display"], helper.format_date("2026-01-01T00:00:00.000Z")
        )
        self.assertIn(queued["date_display"], dash.queued_row_parts(queued, 200)[3])
        bare = dash.queued_row({**entry("q9"), "created": ""}, orphan=True)
        self.assertEqual((bare["date_display"], bare["age"]), ("", ""))
        # Laid out in the same block as the dated row.
        bare.update({k: queued[k] for k in ("pad", "tree", "shift")})
        self.assertEqual(
            self.width(dash.queued_row_parts(bare, 200)[:6]),
            self.width(dash.queued_row_parts(queued, 200)[:6]),
        )

    def test_parts_never_pass_the_width(self):
        queued = next(r for r in self.rows() if r["id"] == "queued:q5")
        queued = {**queued, "bare_name": "n" * 300, "name": "n" * 300}
        for width in (30, 60, 100, 140, 200):
            self.assertLessEqual(self.width(dash.queued_row_parts(queued, width)), max(
                width, self.width(dash.queued_row_parts(queued, width)[:6]),
            ))
        parts = dash.queued_row_parts(queued, 200)
        self.assertEqual(self.width(parts), 200)

    def test_plain_render_puts_the_glyph_under_the_state(self):
        for hidden in self.HIDDEN_SETS:
            rows = self.rows()
            lines = {r["id"]: dash.format_row_plain(r, hidden=hidden) for r in rows}
            for parent, queued in self.families(rows):
                at = lines[queued["id"]].index(dash.QUEUED_GLYPH)
                self.assertEqual(
                    at, lines[parent["id"]].index("working"), sorted(hidden)
                )
                self.assertTrue(
                    lines[queued["id"]][at:].startswith(f"↳ {queued['state']} ")
                )
                # Left of it: only the lines of the blocks the row is in.
                self.assertEqual(
                    lines[queued["id"]][:at].replace(dash.TREE_LINE, "").strip(), ""
                )
                self.assertEqual(
                    lines[queued["id"]][:at].count(dash.TREE_LINE),
                    len(queued["tree"]),
                )

    def test_plain_render_with_state_hidden(self):
        rows = self.rows()
        hidden = {"state"}
        for parent, queued in self.families(rows):
            line = dash.format_row_plain(queued, hidden=hidden)
            date_x = dash.format_row_plain(parent, hidden=hidden).index(
                parent["date_display"]
            )
            self.assertEqual(line.index(dash.QUEUED_GLYPH), date_x - 2)
            self.assertEqual(
                line[:date_x].replace(dash.TREE_LINE, "").strip(),
                dash.QUEUED_GLYPH,
            )

    def draw(self, rows, hidden=frozenset(), w=170, is_sel=False):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = Grid(len(rows) + 1, w)
        d.hidden_columns = set(hidden)
        d.expanded_names = set()
        d.show_full_name = False
        d.sort_idx = d.group_idx = 0
        d.zombie_mode = False
        d.panel_hosted = False
        d.panel_job = None
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            for y, row in enumerate(rows):
                d._draw_row(y, w, row, False, is_sel)
        return d.scr

    def test_drawn_glyph_is_under_the_drawn_state(self):
        for hidden in (set(), {"id", "pin"}):
            rows = self.rows()
            grid = self.draw(rows, hidden)
            ys = {r["id"]: y for y, r in enumerate(rows)}
            for parent, queued in self.families(rows):
                state_x = grid.cell_x(ys[parent["id"]], "working")
                y = ys[queued["id"]]
                self.assertEqual(grid.text[y][state_x], dash.QUEUED_GLYPH)
                self.assertEqual(
                    "".join(grid.text[y][:state_x])
                    .replace(dash.TREE_LINE, "").strip(), "",
                )
                # Model and effort have their own cells between the date
                # and the name, written as on a job row ("opus 4.8").
                if queued.get("model"):
                    line = "".join(grid.text[y])
                    self.assertIn(f"  {dash.short_model(queued['model'])}  ", line)
                    self.assertIn(f"  {queued['effort']}  ", line)

    def test_selected_queue_header_shows_the_dot_in_the_sel_cell(self):
        headers = [r for r in self.rows() if r["kind"] == dash.ROW_QUEUE_HEADER]
        self.assertTrue(headers)
        for hidden in (set(), {"id", "pin"}, {"done", "icon", "state"}):
            plain = self.draw(headers, hidden)
            grid = self.draw(headers, hidden, is_sel=True)
            for y, row in enumerate(headers):
                x = dash.column_x("sel", hidden, indent=dash.row_pad(row))
                self.assertEqual(grid.text[y][x], "●")
                self.assertEqual(plain.text[y][x], " ")
                # Nothing else on the row moves or is covered.
                self.assertEqual(grid.text[y][:x], plain.text[y][:x])
                self.assertEqual(grid.text[y][x + 1:], plain.text[y][x + 1:])

    def test_hollow_cursor_cell_is_blank(self):
        for hidden in (set(), {"done", "icon", "id"}):
            for _parent, queued in self.families(self.rows()):
                prefix = dash.queued_row_parts(queued, 200, hidden)[0]
                self.assertEqual(prefix.replace(dash.TREE_LINE, "").strip(), "")
                self.assertEqual(prefix[dash.hollow_cursor_x(queued, hidden)], " ")


class QueuedRowActionTests(DashBase):
    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [entry("q1", after="j2", prompt="the prompt")])
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="q1")

    def test_x_deletes_and_lands_on_parent(self):
        d = self.d
        asked = []
        d._confirm = lambda question, items=(), **k: asked.append(question) or True
        d._handle_key(ord("x"))
        self.assertEqual(asked, ["Delete the queued job? (it will not run)"])
        self.assertEqual(self.queue(), [])
        self.assertEqual(d.flash_msg, "Deleted queued job: name q1")
        self.assertEqual(d.rows[d.cursor]["id"], "j2")

    def test_x_on_a_selection_deletes_them(self):
        d = self.d
        helper.enqueue(self.jobs_dir, entry("q2", after="queued:q1"))
        d.reload()
        d.selected = {"queued:q1", "queued:q2"}
        asked = []
        d._confirm = lambda question, items=(), **k: asked.append(question) or True
        d._action_kill()
        self.assertEqual(asked, ["Delete 2 queued job(s)? (they will not run)"])
        self.assertEqual(self.queue(), [])
        self.assertEqual(d.flash_msg, "Deleted 2 queued job(s)")

    def launched(self, jid="j9"):
        """A launch_queued stand-in that leaves a real job behind."""
        def launch(claimed, jobs_dir, sidecar_path):
            write_state(self.jobs_dir, jid, name="Job " + jid,
                        createdAt="2026-01-01T09:00:00Z",
                        updatedAt="2026-01-01T09:00:00Z")
            return jid, ""
        return launch

    def test_shift_x_launches_it_paused_outside_the_queue(self):
        d = self.d
        helper.enqueue(self.jobs_dir, entry("q2", after="queued:q1"))
        d.reload()
        d.goto(dash.ROW_QUEUED, qid="q1")
        asked = []

        def confirm(question, items=(), **k):
            asked.append((question, list(items)))
            return True

        d._confirm = confirm
        d._show_working = mock.Mock()
        with mock.patch.object(helper, "launch_queued",
                               side_effect=self.launched()) as launch, \
                mock.patch.object(helper, "pause_launched_job",
                                  return_value=True) as pause:
            d._handle_key(ord("X"))
        self.assertEqual(asked[0][0], "Take this job out of the queue and pause it?")
        self.assertEqual(asked[0][1][0], "name q1")
        self.assertIn("launched now and paused at once", asked[0][1][1])
        self.assertEqual(launch.call_args[0][0]["id"], "q1")
        pause.assert_called_once_with("j9", "claude")
        # The step behind it goes on without it: it waits on what q1 waited on.
        [q2] = self.queue()
        self.assertEqual((q2["id"], q2["after"]), ("q2", ["j2"]))
        self.assertEqual(d.rows[d.cursor]["id"], "j9")
        self.assertEqual(d.flash_msg,
                         "Out of the queue, paused: name q1 — Ctrl-P resumes it")
        d._show_working.assert_called_once()

    def test_shift_x_says_when_the_new_job_could_not_be_paused(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               side_effect=self.launched()), \
                mock.patch.object(helper, "pause_launched_job", return_value=False):
            d._action_unqueue_paused()
        self.assertEqual(self.queue(), [])
        self.assertEqual(d.flash_msg,
                         "Out of the queue and launched, but not paused: name q1")

    def test_shift_x_launch_failure_keeps_the_entry(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               return_value=("", "boom")), \
                mock.patch.object(helper, "pause_launched_job") as pause:
            d._action_unqueue_paused()
        pause.assert_not_called()
        [e] = self.queue()
        self.assertEqual((e["id"], e["after"], e["error"]), ("q1", ["j2"], "boom"))
        self.assertEqual(d.flash_msg, "Launch failed: boom")
        self.assertEqual(d.rows[d.cursor]["id"], "queued:q1")

    def test_shift_x_declined_keeps_entry(self):
        self.d._confirm = lambda *a, **k: False
        with mock.patch.object(helper, "launch_queued") as launch:
            self.d._action_unqueue_paused()
        launch.assert_not_called()
        self.assertEqual(len(self.queue()), 1)

    def test_shift_x_off_a_queue_row_is_refused(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j1")
        with mock.patch.object(helper, "launch_queued") as launch:
            d._handle_key(ord("X"))
        launch.assert_not_called()
        self.assertEqual(d.flash_msg, "Move to a queued or parked row first")
        self.assertEqual(len(self.queue()), 1)

    def test_shift_x_in_queue_editor(self):
        d = self.d
        node = next(n for n in dash.chain_tree_nodes(
            "j2", "Job j2", "working", self.queue()) if n.get("qid") == "q1")
        d._show_working = mock.Mock()
        with mock.patch.object(helper, "launch_queued",
                               side_effect=self.launched()), \
                mock.patch.object(helper, "pause_launched_job", return_value=True):
            d._queue_editor_key(ord("X"), node, node["id"])
        self.assertEqual(self.queue(), [])
        self.assertIn("Out of the queue, paused", d.flash_msg)
        self.assertIn("X=take out paused", d.QUEUE_EDITOR_FOOTER)
        self.assertIn("x=delete", d.QUEUE_EDITOR_FOOTER)

    def test_x_declined_keeps_entry(self):
        self.d._confirm = lambda *a, **k: False
        self.d._action_kill()
        self.assertEqual(len(self.queue()), 1)

    def test_enter_launches_now(self):
        d = self.d
        write_state(self.jobs_dir, "new1", name="name q1", state="working")
        helper.enqueue(self.jobs_dir, entry("q2", after="queued:q1"))
        d.reload()
        d.goto(dash.ROW_QUEUED, qid="q1")
        with mock.patch.object(helper, "launch_queued",
                               return_value=("new1", "")) as launch:
            d._enter_job()
        self.assertEqual(launch.call_args[0][0]["id"], "q1")
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("q2", ["new1"])])
        self.assertEqual(d.rows[d.cursor]["id"], "new1")
        self.assertIn("Launched", d.flash_msg)

    def test_enter_failure_puts_entry_back_as_failed(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued", return_value=("", "boom")):
            d._enter_job()
        self.assertEqual(self.queue()[0]["error"], "boom")
        row = d.rows[d.cursor]
        self.assertEqual((row["id"], row["state"]), ("queued:q1", "failed"))
        self.assertIn("Launch failed", d.flash_msg)

    def test_enter_raising_launch_puts_entry_back_as_failed(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               side_effect=RuntimeError("kaboom")):
            d._enter_job()
        self.assertTrue(self.queue()[0]["error"].startswith("launch error:"))
        self.assertEqual(d.rows[d.cursor]["state"], "failed")
        self.assertTrue(d.flash_msg.startswith("Launch failed"))

    def test_enter_when_already_claimed(self):
        helper.claim_queue_entry(self.jobs_dir, "q1")
        with mock.patch.object(helper, "launch_queued") as launch:
            self.d._enter_job()
        launch.assert_not_called()
        self.assertEqual(self.d.flash_msg, "Already launched or removed")

    def test_enter_declined_does_nothing(self):
        self.d._confirm = lambda *a, **k: False
        with mock.patch.object(helper, "launch_queued") as launch:
            self.d._enter_job()
        launch.assert_not_called()
        self.assertEqual(len(self.queue()), 1)

    def test_k_flashes_and_keeps_entry(self):
        self.d._action_stop()
        self.assertIn("not running", self.d.flash_msg)
        self.assertEqual(len(self.queue()), 1)

    def test_space_does_not_select(self):
        self.d._toggle_select()
        self.assertEqual(self.d.selected, {"queued:q1"})
        self.assertEqual(self.d._get_action_ids(), ["queued:q1"])

    def test_i_shows_prompt_modal(self):
        d = self.d
        d._show_text_modal = mock.Mock()
        d._peek_job()
        title, sections = d._show_text_modal.call_args[0]
        self.assertEqual(sections[0], ("Queued prompt", "the prompt"))
        self.assertEqual(sections[1], ("Runs after", "j2"))
        self.assertIn("q1", title)

    def test_i_shows_model_override(self):
        helper.write_queue(self.jobs_dir, [dict(entry("q8", after="j2"),
                                                model="opus", effort="high")])
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="q8")
        self.d._show_text_modal = mock.Mock()
        self.d._peek_job()
        sections = self.d._show_text_modal.call_args[0][1]
        self.assertEqual(sections[2][0], "Model")
        self.assertIn("high", sections[2][1])

    def test_update_queue_entry_sets_and_clears_model(self):
        helper.write_queue(self.jobs_dir, [entry("q7", after="j2")])
        helper.update_queue_entry(self.jobs_dir, "q7", model="opus", effort="high")
        e = helper.read_queue(self.jobs_dir)[0]
        self.assertEqual((e["model"], e["effort"]), ("opus", "high"))
        helper.update_queue_entry(self.jobs_dir, "q7", model="", effort="")
        e = helper.read_queue(self.jobs_dir)[0]
        self.assertNotIn("model", e)
        self.assertNotIn("effort", e)

    def test_i_on_orphan_notes_missing_job(self):
        helper.write_queue(self.jobs_dir, [entry("q9", after="nope")])
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="q9")
        self.d._show_text_modal = mock.Mock()
        self.d._peek_job()
        self.assertEqual(
            self.d._show_text_modal.call_args[0][1][1],
            ("Runs after", "nope (job not found)"),
        )

    def test_i_does_not_open_read_only_modal(self):
        d = self.d
        d._show_text_modal = mock.Mock()
        d._edit_text = lambda *a, **k: None
        d._action_view_prompt()
        d._show_text_modal.assert_not_called()

    def test_left_moves_to_queue_header(self):
        self.d._collapse_chain_at_cursor()
        self.assertEqual(self.d.rows[self.d.cursor]["kind"], dash.ROW_QUEUE_HEADER)
        self.assertEqual(self.d.rows[self.d.cursor]["parent_id"], "j2")

    def test_left_on_queue_header_stays_when_collapsed(self):
        self.d.goto(dash.ROW_QUEUE_HEADER, parent_id="j2")
        self.d._collapse_chain_at_cursor()  # first: collapse
        self.assertEqual(self.d.rows[self.d.cursor]["kind"], dash.ROW_QUEUE_HEADER)
        self.d._collapse_chain_at_cursor()  # second: parent is inside, stays on header
        self.assertEqual(self.d.rows[self.d.cursor]["kind"], dash.ROW_QUEUE_HEADER)

    def test_rename_keeps_name_plain(self):
        d = self.d
        d._input_prompt = lambda *a, **k: "Fresh name"
        d._action_rename()
        e = self.queue()[0]
        self.assertEqual((e["name"], e["category"]), ("Fresh name", ""))
        self.assertEqual(d.rows[d.cursor]["qid"], "q1")

    def test_pin_and_copy_do_not_crash(self):
        self.d._action_current()
        self.assertEqual(self.d.flash_msg, "No jobs selected")
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            self.d._action_copy()
        cp.assert_called_once_with("name q1")

    def test_duplicate_opens_editor_with_prompt(self):
        d = self.d
        d._edit_and_launch = mock.Mock()
        d._action_duplicate()
        self.assertEqual(d._edit_and_launch.call_args[1]["initial"], "the prompt")

    def test_reload_ensures_watcher(self):
        ensure_watcher.reset_mock()
        self.d.reload()
        ensure_watcher.assert_called_once_with(
            self.jobs_dir, self.d.sidecar_path, self.archive_dir
        )


class ActionEntriesAndHelpTests(unittest.TestCase):
    def keys(self, row, n=0):
        return [(e[0], e[1], e[2]) for e in dash.job_action_entries(row, n)]

    def test_queued_row_entries(self):
        row = {"kind": dash.ROW_QUEUED, "id": "queued:q1"}
        self.assertEqual(
            dash.job_action_entries(row, 0),
            [
                ("Launch now (skip the wait)", "Enter", "_enter_job", ()),
                ("View queued prompt", "v", "_peek_job", ()),
                ("Edit queued prompt…", "i", "_action_view_prompt", ()),
                ("Model, effort & mode…", "Ctrl-O", "_action_queued_model_effort", ()),
                ("Rename queued job…", "Ctrl-R", "_action_rename", ()),
                ("Pause / resume", "p / Ctrl-P", "_action_pin", ()),
                ("Switch backend (Claude ↔ Devin)", "B",
                 "_action_queued_backend", ()),
                ("Move up in the queue", "<", "_action_move", (-1,)),
                ("Move down in the queue", ">", "_action_move", (1,)),
                ("Queue a Claude job after this one…", "A",
                 "_action_queue_after", ()),
                ("Queue a Devin session after this one…", "Ctrl-Alt-A",
                 "_action_queue_after_devin", ()),
                ("Queue editor…", "C", "_action_queue_editor", ()),
                ("Take out of the queue (launches it paused)…", "X",
                 "_action_unqueue_paused", ()),
                ("Delete", "x", "_action_kill", ()),
            ],
        )

    def test_job_row_has_run_after_entries(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "state": "done"}
        entries = dash.job_action_entries(row, 0)
        labels = [e[0] for e in entries]
        at = labels.index("Duplicate (same prompt)")
        self.assertEqual(
            entries[at + 1:at + 4],
            [
                ("Run a Claude job after this one…", "A",
                 "_action_queue_after", ()),
                ("Run a Devin session after this one…", "Ctrl-Alt-A",
                 "_action_queue_after_devin", ()),
                ("Queue editor…", "C", "_action_queue_editor", ()),
            ],
        )

    def test_chain_header_and_selection_have_none(self):
        header = {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:x", "name": "x"}
        self.assertNotIn("A", [e[1] for e in dash.job_action_entries(header, 0)])
        job = {"kind": dash.ROW_JOB, "id": "j1", "state": "done"}
        self.assertNotIn("A", [e[1] for e in dash.job_action_entries(job, 2)])

    def test_every_menu_method_exists(self):
        for method in ("_action_queue_after", "_action_queue_after_devin",
                       "_action_launch_queued_now", "_show_text_modal"):
            self.assertTrue(callable(getattr(dash.Dashboard, method)), method)

    def test_help_search_finds_queue_lines(self):
        lines = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "queued")
        keys = [ln[1] for ln in lines if ln[0] == "key"]
        self.assertIn("A", keys)
        claude = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "queue a claude job")
        self.assertIn("A", [ln[1] for ln in claude if ln[0] == "key"])
        devin = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "devin session")
        self.assertIn("Ctrl-Alt-A", [ln[1] for ln in devin if ln[0] == "key"])
        on_queued = dict(dash.Dashboard.HELP_JOBS_SECTIONS)["On a queued row"]
        self.assertIn("Enter", [k for k, _ in on_queued])
        self.assertTrue(any(
            "queue-watch" in ln[2] for ln in lines if ln[0] == "key"
        ))


class DashFindNewJobDelegateTests(DashBase):
    def test_delegates_to_helper(self):
        with mock.patch.object(helper, "find_new_job", return_value="zz") as f:
            self.assertEqual(self.d._find_new_job({"a"}, "nm", 3), "zz")
        f.assert_called_once_with(self.jobs_dir, {"a"}, "nm", 3)

    def test_find_new_job_prefers_named(self):
        write_state(self.jobs_dir, "n1", name="other", createdAt="2026-02-01T00:00:00Z")
        write_state(self.jobs_dir, "n2", name="want", createdAt="2026-02-01T00:00:00Z")
        self.assertEqual(
            helper.find_new_job(self.jobs_dir, {"j1", "j2", "j3"}, "want", 1), "n2"
        )
        self.assertEqual(
            helper.find_new_job(self.jobs_dir, {"j1", "j2", "j3", "n1"}, "x", 1), "n2"
        )


class HelperSemanticsTests(TempDirCase):
    def test_read_queue_normalizes_string_after(self):
        (self.jobs_dir / "queue.json").write_text(json.dumps([
            {"id": "a", "after": "j1", "prompt": "p"},
            {"id": "b", "after": [], "prompt": "p"},
            {"id": "c", "after": ["j1", ""], "prompt": "p"},
            {"id": "d", "after": ["j3", "j2"], "prompt": "p"},
        ]))
        self.assertEqual(
            [(e["id"], e["after"]) for e in self.queue()],
            [("a", ["j1"]), ("d", ["j3", "j2"])],
        )

    def test_new_queue_entry_accepts_list(self):
        e = helper.new_queue_entry(["a", "b"], "claude", "", "n", "p", "/x")
        self.assertEqual(e["after"], ["a", "b"])

    def test_rewrite_after_inside_multi_parent_list(self):
        helper.write_queue(self.jobs_dir, [entry("b", after=["j1", "queued:a"])])
        helper.rewrite_queue_after(self.jobs_dir, "queued:a", "j1")
        self.assertEqual(self.queue()[0]["after"], ["j1"])

    def test_pending_excludes_paused_and_errors(self):
        got = helper.queue_pending(
            [entry("a"), entry("b", paused=True), entry("c", error="x")]
        )
        self.assertEqual([e["id"] for e in got], ["a"])

    def test_update_clears_error_when_after_changes(self):
        helper.write_queue(self.jobs_dir, [entry("a", error="parent j1 failed")])
        helper.update_queue_entry(self.jobs_dir, "a", name="new")
        self.assertIn("error", self.queue()[0])
        e = helper.update_queue_entry(self.jobs_dir, "a", after="j2", bogus=1)
        self.assertEqual((e["after"], "error" in e, "bogus" in e), (["j2"], False, False))
        self.assertIsNone(helper.update_queue_entry(self.jobs_dir, "zz", name="x"))

    def test_set_paused_counts_changes(self):
        helper.write_queue(self.jobs_dir, [entry("a"), entry("b", paused=True)])
        self.assertEqual(helper.set_queue_paused(self.jobs_dir, ["a", "b"], True), 1)
        self.assertEqual(helper.set_queue_paused(self.jobs_dir, ["a", "b"], False), 2)
        self.assertEqual([e.get("paused") for e in self.queue()], [None, None])

    def test_move_trades_places_with_the_next_step(self):
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("x", after="j9"), entry("b"), entry("c"),
        ])
        self.assertFalse(helper.move_queue_entry(self.jobs_dir, "a", -1))
        self.assertTrue(helper.move_queue_entry(self.jobs_dir, "a", 1))
        self.assertEqual([e["id"] for e in self.queue()], ["b", "x", "a", "c"])
        self.assertFalse(helper.move_queue_entry(self.jobs_dir, "c", 1))

    def test_move_up_swaps_with_queued_parent(self):
        """Chain: j1 → a → b → c.  Moving b up gives j1 → b → a → c."""
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("b", after="queued:a"), entry("c", after="queued:b"),
        ])
        self.assertTrue(helper.move_queue_entry(self.jobs_dir, "b", -1))
        q = self.queue()
        self.assertEqual([e["id"] for e in q], ["b", "a", "c"])
        self.assertEqual(q[0]["after"], ["j1"])
        self.assertEqual(q[1]["after"], ["queued:b"])
        self.assertEqual(q[2]["after"], ["queued:a"])

    def test_move_down_swaps_with_first_child(self):
        """Chain: j1 → a → b → c.  Moving a down gives j1 → b → a → c."""
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("b", after="queued:a"), entry("c", after="queued:b"),
        ])
        self.assertTrue(helper.move_queue_entry(self.jobs_dir, "a", 1))
        q = self.queue()
        self.assertEqual([e["id"] for e in q], ["b", "a", "c"])
        self.assertEqual(q[0]["after"], ["j1"])
        self.assertEqual(q[1]["after"], ["queued:b"])
        self.assertEqual(q[2]["after"], ["queued:a"])

    def test_move_up_blocked_at_real_job_parent(self):
        """First entry in a chain can't move above its real job parent."""
        helper.write_queue(self.jobs_dir, [entry("a")])
        self.assertFalse(helper.move_queue_entry(self.jobs_dir, "a", -1))

    def test_move_down_blocked_at_chain_end(self):
        """Last entry with no children can't move down."""
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("b", after="queued:a"),
        ])
        self.assertFalse(helper.move_queue_entry(self.jobs_dir, "b", 1))


class EntryVerdictTests(TempDirCase):
    def verdict(self, entry_, others=(), **statuses):
        by_id = {e["id"]: e for e in [entry_, *others]}
        return helper.entry_verdict(entry_, by_id, lambda pid: statuses[pid])

    def test_all_finished(self):
        self.assertEqual(
            self.verdict(entry("a", after=["j1", "j2"]), j1="finished", j2="finished"),
            ("finished", ""),
        )

    def test_one_running_waits(self):
        self.assertEqual(
            self.verdict(entry("a", after=["j1", "j2"]), j1="finished", j2="running")[0],
            "running",
        )

    def test_failed_parent_holds_with_error(self):
        self.assertEqual(
            self.verdict(entry("a", after=["j1", "j2"]), j1="running", j2="failed"),
            ("error", "parent j2 failed"),
        )

    def test_missing_parent_treated_as_finished(self):
        self.assertEqual(
            self.verdict(entry("a"), j1="missing"), ("finished", "")
        )

    def test_queued_parents(self):
        e = entry("b", after="queued:a")
        self.assertEqual(self.verdict(e, [entry("a", paused=True)])[0], "running")
        self.assertEqual(
            self.verdict(e, [entry("a", error="x")]),
            ("error", "parent queued job failed to launch"),
        )

    def test_vanished_queued_parent_treated_as_finished(self):
        e = entry("b", after="queued:a")
        self.assertEqual(self.verdict(e), ("finished", ""))


class ChainTreeTests(unittest.TestCase):
    def test_nodes_order_and_depth(self):
        queue = [
            entry("s1", after="root"), entry("s2", after="root"),
            entry("sub", after="queued:s1"),
            entry("multi", after=["queued:s2", "other"], backend="devin"),
            entry("elsewhere", after="other"),
        ]
        nodes = dash.chain_tree_nodes("root", "Root job", "done", queue)
        self.assertEqual(
            [(n["id"], n["depth"]) for n in nodes],
            [("root", 0), ("queued:s1", 1), ("queued:s2", 1),
             ("queued:sub", 1), ("queued:multi", 1)],
        )
        self.assertEqual(nodes[0]["kind"], "root")
        self.assertIn("also after 1 more", dash.chain_node_line(nodes[-1]))
        self.assertIn(dash.DEVIN_GLYPH, dash.chain_node_line(nodes[-1]))

    def test_node_line_shows_model_and_effort(self):
        queue = [entry("s1", after="root")]
        queue[0]["model"], queue[0]["effort"] = "claude-opus-4-7", "high"
        nodes = dash.chain_tree_nodes("root", "Root job", "done", queue)
        line = dash.chain_node_line(nodes[1])
        self.assertIn("[" + dash._queued_model_text(nodes[1]) + "]", line)
        self.assertIn("high", line)
        self.assertNotIn("[", dash.chain_node_line(nodes[0]))


class QueuedKeyTests(DashBase):
    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("q1", after="j2"), entry("q2", after="j2"),
        ])
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="q1")

    def order(self):
        return [e["id"] for e in self.queue()]

    def test_space_selects_queued_rows(self):
        self.d._handle_key(ord(" "))
        self.assertEqual(self.d.selected, {"queued:q1"})

    def test_multi_parent_creation_from_selection(self):
        d = self.d
        d.selected = {"j3", "j1"}
        d._edit_text = lambda *a, **k: "Joined work"
        d.goto(dash.ROW_JOB, id="j2")
        d._action_queue_after()
        e = self.queue()[-1]
        order = [r["id"] for r in d.rows if r["id"] in ("j1", "j3")]
        self.assertEqual(e["after"], order)
        self.assertEqual(d.selected, set())
        self.assertIn("Queued after 2 jobs", d.flash_msg)
        row = d.rows[d.cursor]
        self.assertEqual(row["after_primary"], order[0])
        self.assertIn("also after 1 more", dash.format_row_plain(row))
        self.assertEqual(d.rows[d.cursor - 2]["kind"], dash.ROW_QUEUE_HEADER)

    def test_p_toggles_paused(self):
        d = self.d
        d._handle_key(ord("p"))
        self.assertTrue(self.queue()[0]["paused"])
        row = d.rows[d.cursor]
        self.assertEqual(row["state"], "paused")
        self.assertIn("paused", dash.format_row_plain(row))
        self.assertEqual(d.flash_msg, "Paused 1")
        d._handle_key(ord("p"))
        self.assertNotIn("paused", self.queue()[0])
        self.assertEqual(d.flash_msg, "Resumed 1")

    def test_p_on_selection_pauses_all_then_resumes(self):
        d = self.d
        d.selected = {"queued:q1", "queued:q2"}
        d._handle_key(ord("p"))
        self.assertTrue(all(e.get("paused") for e in self.queue()))
        d.selected = {"queued:q1", "queued:q2"}
        d._handle_key(ord("p"))
        self.assertFalse(any(e.get("paused") for e in self.queue()))

    def test_ctrl_p_toggles_paused(self):
        d = self.d
        d._handle_key(16)
        self.assertTrue(self.queue()[0]["paused"])
        self.assertEqual(d.rows[d.cursor]["state"], "paused")
        self.assertEqual(d.flash_msg, "Paused 1")
        d._handle_key(16)
        self.assertNotIn("paused", self.queue()[0])
        self.assertEqual(d.flash_msg, "Resumed 1")

    def test_ctrl_p_on_selection_pauses_all_then_resumes(self):
        d = self.d
        d.selected = {"queued:q1", "queued:q2"}
        d._handle_key(16)
        self.assertTrue(all(e.get("paused") for e in self.queue()))
        d.selected = {"queued:q1", "queued:q2"}
        d._handle_key(16)
        self.assertFalse(any(e.get("paused") for e in self.queue()))

    def test_shift_z_is_not_a_key(self):
        before = self.queue()
        self.d._handle_key(ord("Z"))
        self.assertEqual(self.queue(), before)

    def test_p_on_mixed_selection_pins_jobs_and_notes_skip(self):
        d = self.d
        d.selected = {"j1", "queued:q1"}
        d._handle_key(ord("p"))
        self.assertEqual(helper.read_pins(self.jobs_dir), ["j1"])
        self.assertIn("queued rows skipped", d.flash_msg)
        self.assertNotIn("paused", self.queue()[0])

    def test_move_keys_reorder_siblings(self):
        d = self.d
        d._handle_key(ord(">"))
        self.assertEqual(self.order(), ["q2", "q1"])
        self.assertEqual(d.rows[d.cursor]["qid"], "q1")
        d._handle_key(ord(">"))
        self.assertIn("Already last", d.flash_msg)
        d._handle_key(ord("<"))
        self.assertEqual(self.order(), ["q1", "q2"])

    def test_rename_splits_category(self):
        d = self.d
        d._input_prompt = lambda *a, **k: "[FOO] shiny"
        d._handle_key(18)
        e = self.queue()[0]
        self.assertEqual((e["category"], e["name"]), ("FOO", "Shiny"))

    def test_i_edits_prompt_and_keeps_name(self):
        d = self.d
        d._edit_text = lambda *a, **k: "[BAR] brand new prompt"
        d._handle_key(ord("i"))
        e = self.queue()[0]
        self.assertEqual(e["prompt"], "brand new prompt")
        self.assertEqual((e["category"], e["name"]), ("BAR", "name q1"))

    def test_i_cancel_keeps_entry(self):
        self.d._edit_text = lambda *a, **k: None
        self.d._handle_key(ord("i"))
        self.assertEqual(self.queue()[0]["prompt"], "prompt q1")

    def test_b_toggles_backend(self):
        d = self.d
        with mock.patch.object(dash.shutil, "which", return_value="/bin/devin"):
            d._handle_key(ord("B"))
            self.assertEqual(self.queue()[0]["backend"], "devin")
            d._handle_key(ord("B"))
        self.assertEqual(self.queue()[0]["backend"], "claude")

    def test_b_without_devin_cli(self):
        with mock.patch.object(dash.shutil, "which", return_value=None):
            self.d._handle_key(ord("B"))
        self.assertEqual(self.queue()[0]["backend"], "claude")
        self.assertEqual(self.d.flash_msg, "devin CLI not found")

    def test_x_removes_selected_queued_rows(self):
        d = self.d
        d.selected = {"queued:q1", "queued:q2"}
        d._handle_key(ord("x"))
        self.assertEqual(self.queue(), [])
        self.assertEqual(d.selected, set())

    def test_x_with_mixed_selection_removes_queued_then_handles_jobs(self):
        d = self.d
        d.selected = {"queued:q1", "j1"}
        with mock.patch.object(dash.subprocess, "run") as run:
            d._handle_key(ord("x"))
        self.assertEqual(self.order(), ["q2"])
        self.assertTrue(run.called)


class ChainEditorTests(DashBase):
    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("q1", after="j2"), entry("q2", after="j2"),
        ])
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="q2")
        d = self.d
        d.scr.erase = lambda: None
        d.scr.refresh = lambda: None
        d._safe_addstr = lambda *a, **k: None
        d._disable_mouse = lambda: None
        d._enable_mouse = lambda: None
        d._read_escape_seq = lambda: ""
        self._cp = mock.patch.object(dash.curses, "color_pair", return_value=0)
        self._cp.start()
        self.addCleanup(self._cp.stop)

    def drive(self, keys):
        it = iter(keys)
        self.d._getch = lambda: next(it)
        self.d._action_queue_editor()

    def test_enter_on_parent_job_opens_it(self):
        d = self.d
        d._open_in_claude = mock.Mock()
        # Up twice: q2 -> q1 -> root (the parent job), then Enter.
        self.drive([ord("k"), ord("k"), 10])
        d._open_in_claude.assert_called_once()
        self.assertEqual(d._open_in_claude.call_args[0][0]["id"], "j2")
        self.assertEqual(len(self.queue()), 2)

    def test_reorder_pause_and_remove_in_modal(self):
        self.drive([ord("<"), ord("p"), ord("x"), 27])
        self.assertEqual([e["id"] for e in self.queue()], ["q1"])

    def test_ctrl_p_pauses_in_modal(self):
        self.drive([16, 27])
        paused = {e["id"]: bool(e.get("paused")) for e in self.queue()}
        self.assertEqual(paused, {"q1": False, "q2": True})

    def test_add_step_after_node(self):
        d = self.d
        d._edit_text = lambda *a, **k: "Step three"
        self.drive([ord("a"), 27])
        e = self.queue()[-1]
        self.assertEqual((e["after"], e["backend"]), (["queued:q2"], "claude"))

    def test_add_devin_step_needs_cli(self):
        with mock.patch.object(dash.shutil, "which", return_value=None):
            self.drive([dash.KEY_QUEUE_DEVIN, 27])
        self.assertEqual(len(self.queue()), 2)

    def test_add_devin_step_with_chord(self):
        self.d._edit_text = lambda *a, **k: "Devin step"
        with mock.patch.object(dash.shutil, "which", return_value="/bin/devin"):
            self.drive([dash.KEY_QUEUE_DEVIN, 27])
        e = self.queue()[-1]
        self.assertEqual((e["after"], e["backend"]), (["queued:q2"], "devin"))

    def test_plain_c_does_not_queue_anything(self):
        self.d._edit_text = lambda *a, **k: "should not happen"
        self.drive([ord("c"), 27])
        self.assertEqual(len(self.queue()), 2)

    def test_opens_from_job_row(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.drive([27])
        self.assertEqual(self.d.rows[self.d.cursor]["id"], "j2")

    def test_root_node_rejects_queue_edits(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.drive([ord("x"), 27])
        self.assertEqual(len(self.queue()), 2)


class HelpAndMenuTests(unittest.TestCase):
    def test_help_lists_new_keys(self):
        on_queued = dict(dash.Dashboard.HELP_JOBS_SECTIONS)["On a queued row"]
        keys = [k for k, _ in on_queued]
        for k in ("p / Ctrl-P", "< / >", "Ctrl-R", "i", "B"):
            self.assertIn(k, keys)
        c = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "queue editor")
        self.assertIn("C", [ln[1] for ln in c if ln[0] == "key"])
        self.assertTrue(any(
            "failed" in ln[2] and "multi-parent" in ln[2].lower()
            for ln in dash.help_lines(dash.Dashboard.HELP_SECTIONS, "multi-parent")
            if ln[0] == "key"
        ))

    def test_queued_menu_methods_exist(self):
        row = {"kind": dash.ROW_QUEUED, "id": "queued:q"}
        for _label, _key, method, _args in dash.job_action_entries(row, 0):
            self.assertTrue(callable(getattr(dash.Dashboard, method)), method)


class QueueRootTests(TempDirCase):
    def by_id(self, *entries):
        return {e["id"]: e for e in entries}

    def test_direct_parent(self):
        q1 = entry("q1", after="j1")
        self.assertEqual(helper.queue_root_job(q1, self.by_id(q1)), "j1")

    def test_nested_parent(self):
        q1, q2 = entry("q1", after="j1"), entry("q2", after="queued:q1")
        self.assertEqual(helper.queue_root_job(q2, self.by_id(q1, q2)), "j1")

    def test_multi_parent_uses_first(self):
        q1 = entry("q1", after="j1")
        q2 = entry("q2", after=["queued:q1", "j2"])
        self.assertEqual(helper.queue_root_job(q2, self.by_id(q1, q2)), "j1")

    def test_missing_parent_and_cycle_give_none(self):
        q2 = entry("q2", after="queued:zz")
        self.assertIsNone(helper.queue_root_job(q2, self.by_id(q2)))
        a, b = entry("q1", after="queued:q2"), entry("q2", after="queued:q1")
        self.assertIsNone(helper.queue_root_job(a, self.by_id(a, b)))

    def test_regroup_follows_root_group(self):
        entries = [entry("q1", after="j1"), entry("q2", after="queued:q1")]
        out, changed = helper.regroup_queue(entries, {"j1": "gA"}, {"j1"})
        self.assertEqual([e["group_id"] for e in out], ["gA", "gA"])
        self.assertEqual(changed, 2)

    def test_regroup_clears_stale_group_of_ungrouped_root(self):
        out, changed = helper.regroup_queue(
            [entry("q1", after="j1", group_id="gOld")], {}, {"j1"}
        )
        self.assertEqual(out[0]["group_id"], "")
        self.assertEqual(changed, 1)

    def test_regroup_leaves_unknown_root_alone(self):
        entries = [entry("q1", after="gone", group_id="gOld")]
        out, changed = helper.regroup_queue(entries, {}, {"j1"})
        self.assertEqual(out, entries)
        self.assertEqual(changed, 0)

    def test_regroup_root_in_group_but_not_known(self):
        out, changed = helper.regroup_queue(
            [entry("q1", after="j9")], {"j9": "gB"}, set()
        )
        self.assertEqual(out[0]["group_id"], "gB")
        self.assertEqual(changed, 1)

    def test_sync_queue_groups_writes_only_when_changed(self):
        path = self.jobs_dir / "queue.json"
        helper.write_queue(self.jobs_dir, [entry("q1", after="j1", group_id="gA")])
        before = path.read_text()
        helper.sync_queue_groups(self.jobs_dir, {"j1": "gA"}, {"j1"})
        self.assertEqual(path.read_text(), before)
        helper.write_queue(self.jobs_dir, [entry("q1", after="j1", group_id="gOld")])
        out = helper.sync_queue_groups(self.jobs_dir, {"j1": "gA"}, {"j1"})
        self.assertEqual(self.queue()[0]["group_id"], "gA")
        self.assertEqual(out, self.queue())


class QueueGroupSyncTests(DashBase):
    def stored_groups(self):
        return json.loads((self.jobs_dir / "groups.json").read_text())

    def group_ids(self):
        return [e["group_id"] for e in self.queue()]

    def enqueue_chain(self):
        helper.enqueue(self.jobs_dir, entry("q1", after="j1"))
        helper.enqueue(self.jobs_dir, entry("q2", after="queued:q1"))
        self.d.reload()

    def pick(self, value):
        self.d._pick_group = lambda *a, **k: value(a[1]) if callable(value) else value

    def test_new_group_takes_queued_steps(self):
        d = self.d
        self.enqueue_chain()
        d._input_prompt = lambda *a, **k: "Grp"
        d.goto(dash.ROW_JOB, id="j1")
        d._action_new_group()
        gid = self.stored_groups()[0]["id"]
        self.assertEqual(self.group_ids(), [gid, gid])
        kinds = [(r["kind"], r.get("indent")) for r in d.rows]
        at = next(i for i, r in enumerate(d.rows) if r["id"] == "j1")
        self.assertEqual(d.rows[at - 1]["kind"], dash.ROW_QUEUE_HEADER)
        self.assertEqual(d.rows[at + 1]["id"], "queued:q1")
        self.assertEqual(d.rows[at + 2]["id"], "queued:q2")
        self.assertEqual(
            [d.rows[at + 1].get("indent"), d.rows[at + 2].get("indent")], [2, 2],
            kinds,
        )

    def test_move_between_groups_follows(self):
        d = self.d
        helper.write_groups(self.jobs_dir, [
            helper.new_group("A", ["j1"]), helper.new_group("B", ["j2"]),
        ])
        gA, gB = (g["id"] for g in self.stored_groups())
        d.groups = helper.read_groups(self.jobs_dir)
        helper.enqueue(self.jobs_dir, entry("q1", after="j1"))
        d.reload()
        self.assertEqual(self.group_ids(), [gA])
        self.pick(lambda groups: next(g for g in groups if g["id"] == gB))
        d.selected = {"j1"}
        d._action_add_to_group()
        self.assertEqual(self.group_ids(), [gB])
        self.pick("remove")
        d.selected = {"j1"}
        d._action_add_to_group()
        self.assertEqual(self.group_ids(), [""])

    def test_reload_reconciles_stale_group_id_without_rewriting_consistent_queue(self):
        helper.enqueue(self.jobs_dir, entry("q1", after="j1", group_id="zz"))
        self.d.reload()
        self.assertEqual(self.group_ids(), [""])
        path = self.jobs_dir / "queue.json"
        before = path.read_text()
        self.d.reload()
        self.assertEqual(path.read_text(), before)

    def test_ctrl_g_on_queued_row_moves_root_job(self):
        d = self.d
        helper.write_groups(self.jobs_dir, [helper.new_group("A", ["j2"])])
        d.groups = helper.read_groups(self.jobs_dir)
        gid = d.groups[0]["id"]
        helper.enqueue(self.jobs_dir, entry("q1", after="j1"))
        d.reload()
        d.goto(dash.ROW_QUEUED, qid="q1")
        self.pick(lambda groups: groups[0])
        d._action_add_to_group()
        self.assertEqual(self.stored_groups()[0]["jobs"], ["j2", "j1"])
        self.assertEqual(self.group_ids(), [gid])
        self.assertEqual(d.flash_msg, "Added 1 job to 'A'")

    def test_g_on_queued_row_makes_group_from_root(self):
        d = self.d
        helper.enqueue(self.jobs_dir, entry("q1", after="j1"))
        d.reload()
        d._input_prompt = lambda *a, **k: "Grp"
        d.goto(dash.ROW_QUEUED, qid="q1")
        d._action_new_group()
        self.assertEqual(self.stored_groups()[0]["jobs"], ["j1"])

    def test_link_pr_ignores_queued_rows(self):
        d = self.d
        helper.enqueue(self.jobs_dir, entry("q1", after="j1"))
        d.reload()
        d.goto(dash.ROW_QUEUED, qid="q1")
        d._action_link_pr()
        self.assertEqual(d.flash_msg, "Select a job first")


class QueueViewStateFollowsTests(DashBase):
    """A queue's name and collapsed state are stored under the job it hangs
    off. When that job finishes and the first step launches, the queue
    hangs off the new job, and both have to move with it."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("b", after="queued:a"),
        ])
        d = self.d
        d.queue_names = {"j1": "Nightly"}
        dash._save_queue_names(d.queue_names)
        d.collapsed_queues = {"j1"}
        d._persist_collapsed_queues()
        d.reload()

    def header(self):
        return next(r for r in self.d.rows if r["kind"] == dash.ROW_QUEUE_HEADER)

    def advance(self, qid="a", jid="new1"):
        helper.claim_queue_entry(self.jobs_dir, qid)
        write_state(self.jobs_dir, jid, name=f"Job {jid}", state="working")
        helper.settle_queue_dependents(self.jobs_dir, qid, jid)

    def test_name_and_collapse_follow_the_queue(self):
        d = self.d
        self.assertEqual((self.header()["name"], self.header()["expanded"]),
                         ("Nightly", False))
        self.advance()
        d.reload()
        h = self.header()
        self.assertEqual((h["parent_id"], h["name"], h["expanded"]),
                         ("new1", "Nightly", False))
        self.assertEqual(d.queue_names, {"new1": "Nightly"})
        self.assertEqual(dash._load_queue_names(), {"new1": "Nightly"})
        self.assertEqual(dash._load_collapsed_queues(), {"new1"})
        [target] = [t for t in d._move_targets({"j3"}) if not t["new"]]
        self.assertEqual((target["root"], target["name"]), ("new1", "Nightly"))

    def test_waits_while_the_step_is_still_launching(self):
        helper.claim_queue_entry(self.jobs_dir, "a")
        self.d.reload()
        self.assertEqual(self.d.queue_names, {"j1": "Nightly"})
        write_state(self.jobs_dir, "new1", name="Job new1", state="working")
        helper.settle_queue_dependents(self.jobs_dir, "a", "new1")
        self.d.reload()
        self.assertEqual(self.d.queue_names, {"new1": "Nightly"})

    def test_several_launches_while_the_dashboard_was_closed(self):
        self.advance("a", "new1")
        self.advance("b", "new2")
        helper.enqueue(self.jobs_dir, entry("c", after="new2"))
        self.d.reload()
        self.assertEqual(self.d.queue_names, {"new2": "Nightly"})
        self.assertEqual(self.header()["name"], "Nightly")

    def test_a_step_added_on_the_job_joins_the_queue_and_moves_with_it(self):
        """A job heads one queue, a straight line: a step queued on the job
        goes to the end of it, so nothing is left behind on j1."""
        helper.enqueue(self.jobs_dir, entry("side", after="j1"))
        self.advance()
        self.d.reload()
        self.assertEqual(self.d.queue_names, {"new1": "Nightly"})
        self.assertEqual(self.header()["qids"], ["b", "side"])

    def test_does_not_replace_a_name_the_new_queue_already_has(self):
        self.advance()
        self.d.queue_names["new1"] = "Mine"
        self.d.reload()
        self.assertEqual(self.d.queue_names, {"new1": "Mine"})


class QueueHeaderDeleteTests(DashBase):
    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("q1", after="j2", error="boom"),
            entry("q2", after="queued:q1", error="boom"),
        ])
        self.d.reload()

    def test_x_on_header_deletes_whole_queue(self):
        d = self.d
        d.goto(dash.ROW_QUEUE_HEADER)
        d._action_kill()
        self.assertEqual(self.queue(), [])
        self.assertIn("Deleted 1 queue", d.flash_msg)

    def test_clear_failed_queues_keeps_live_ones(self):
        d = self.d
        helper.enqueue(self.jobs_dir, entry("q3", after="j1"))
        d.reload()
        d._action_clear_failed_queues()
        self.assertEqual([e["id"] for e in self.queue()], ["q3"])

    def test_declined_keeps_queue(self):
        d = self.d
        d._confirm = lambda *a, **k: False
        d.goto(dash.ROW_QUEUE_HEADER)
        d._action_kill()
        self.assertEqual(len(self.queue()), 2)


# ── Held jobs: a running job frozen as a queue step ─────────────────────────

def held(qid="h3", after="queued:q2", job_id="j3", **kw):
    return entry(qid, after=after, job_id=job_id, **kw)


HELD_PROCS = ({50: {"ppid": 1}, 51: {"ppid": 50}}, {50: [51]})


class HeldBasicsTests(unittest.TestCase):
    def test_entry_is_held_and_map(self):
        self.assertTrue(helper.entry_is_held(held()))
        self.assertFalse(helper.entry_is_held(entry("a")))
        self.assertEqual(
            helper.held_job_ids([entry("a"), held()]), {"j3": held()})

    def test_listed_state_shows_parked_for_a_held_job(self):
        job = {"_id": "j3", "state": "running"}
        act = {"level": helper.ACTIVITY_PAUSED}
        self.assertEqual(helper.listed_state(job, act, {"j3"}), "parked")
        self.assertEqual(helper.listed_state(job, act, set()), "paused")
        self.assertEqual(
            helper.listed_state(job, {"level": helper.ACTIVITY_IDLE}, {"j3"}),
            "parked")

    def test_listed_state_shows_paused_for_a_paused_parked_job(self):
        idle = {"level": helper.ACTIVITY_IDLE}
        job = {"_id": "j3", "state": "running"}
        parked = helper.held_job_ids([held()])
        paused = helper.held_job_ids([held(paused=True)])
        self.assertEqual(helper.listed_state(job, idle, parked), "parked")
        self.assertEqual(helper.listed_state(job, idle, paused), "paused")
        self.assertEqual(helper.listed_state(job, None, paused), "paused")

    def test_queue_entry_state(self):
        for e, state in (
            (entry("a"), "queued"),
            (entry("a", paused=True), "paused"),
            (held(), "parked"),
            (held(paused=True), "paused"),
            (entry("a", error="x"), "failed"),
            (held(paused=True, error="x"), "failed"),
        ):
            self.assertEqual(helper.queue_entry_state(e), state, e)

    def test_state_color(self):
        self.assertEqual(helper.state_color("parked"), helper.MAGENTA)
        self.assertEqual(helper.state_color("held"), "")

    def test_state_held_is_the_old_name_of_parked(self):
        self.assertEqual(helper.STATE_HELD, helper.STATE_PARKED)


class QueueTailRefTests(unittest.TestCase):
    def test_empty_queue_is_the_root(self):
        self.assertEqual(helper.queue_tail_ref([], "j1"), "j1")
        self.assertEqual(helper.queue_tail_ref([entry("x", after="j9")], "j1"), "j1")

    def test_chain(self):
        entries = [entry("b", after="queued:a"), entry("a", after="j1")]
        self.assertEqual(helper.queue_tail_ref(entries, "j1"), "queued:b")

    def test_siblings_breadth_first(self):
        entries = [
            entry("a", after="j1"), entry("c", after="queued:a"),
            entry("b", after="j1"), entry("x", after="j9"),
        ]
        # order a, b, c: c is last
        self.assertEqual(helper.queue_tail_ref(entries, "j1"), "queued:c")
        self.assertEqual(
            helper.queue_tail_ref(entries[:1] + entries[2:], "j1"), "queued:b")

    def test_first_parent_only(self):
        entries = [entry("a", after="j1"), entry("m", after=["j9", "queued:a"])]
        self.assertEqual(helper.queue_tail_ref(entries, "j1"), "queued:a")


class HoldJobTests(TempDirCase):
    def hold(self, job_id="j3", target="j1", **kw):
        args = dict(backend="claude", name="job three", category="FOO",
                    prompt="do three", cwd="/tmp", group_id="g1")
        args.update(kw)
        return helper.hold_job_in_queue(self.jobs_dir, job_id, target, **args)

    def test_worked_example(self):
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1"), entry("q4", after="j3"),
        ])
        h, err = self.hold()
        self.assertEqual(err, "")
        self.assertEqual(h["after"], ["queued:q2"])
        self.assertEqual(h["job_id"], "j3")
        self.assertEqual(
            (h["name"], h["category"], h["prompt"], h["cwd"], h["group_id"],
             h["backend"]),
            ("job three", "FOO", "do three", "/tmp", "g1", "claude"))
        by_id = {e["id"]: e for e in self.queue()}
        self.assertEqual(set(by_id), {"q2", "q4", h["id"]})
        self.assertEqual(by_id["q4"]["after"], [f"queued:{h['id']}"])
        self.assertEqual(by_id[h["id"]], h)
        self.assertEqual(
            helper.queue_root_job(by_id["q4"], by_id), "j1")

    def test_job_with_no_steps_on_an_empty_queue(self):
        h, err = self.hold()
        self.assertEqual((err, h["after"]), ("", ["j1"]))
        self.assertEqual(self.queue(), [h])

    def test_empty_prompt_falls_back_to_name(self):
        h, _ = self.hold(prompt="")
        self.assertEqual(h["prompt"], "job three")
        self.assertEqual(self.queue()[0]["id"], h["id"])

    def test_multi_parent_after_and_duplicates(self):
        helper.write_queue(self.jobs_dir, [
            entry("m", after=["j9", "j3"]), entry("d", after=["j3", "j3"]),
        ])
        h, _ = self.hold()
        by_id = {e["id"]: e for e in self.queue()}
        ref = f"queued:{h['id']}"
        self.assertEqual(by_id["m"]["after"], ["j9", ref])
        self.assertEqual(by_id["d"]["after"], [ref])

    def test_tail_is_computed_before_moving_the_jobs_steps(self):
        # j3's own step must not become the tail of j1's queue
        helper.write_queue(self.jobs_dir, [entry("q4", after="j3")])
        h, _ = self.hold()
        self.assertEqual(h["after"], ["j1"])

    def test_refusals_leave_the_queue_alone(self):
        before = [entry("q2", after="j1"), held("h5", after="j1", job_id="j5")]
        helper.write_queue(self.jobs_dir, before)
        for job_id, target in (("j3", "j3"), ("j5", "j1"), ("j3", "j5")):
            h, err = self.hold(job_id=job_id, target=target)
            self.assertIsNone(h)
            self.assertTrue(err)
            self.assertEqual(self.queue(), before)

    def test_cycle_refused(self):
        before = [entry("q4", after="j3")]
        helper.write_queue(self.jobs_dir, before)
        with mock.patch.object(helper, "queue_tail_ref", return_value="queued:q4"):
            h, err = self.hold()
        self.assertIsNone(h)
        self.assertIn("cycle", err)
        self.assertEqual(self.queue(), before)


class HeldLaunchTests(TempDirCase):
    def patches(self, roster=None, lock=None, procs=HELD_PROCS, resumed=2,
                paused=True):
        resume = mock.Mock(return_value=resumed)
        run = mock.Mock()
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(
            helper, "read_roster", return_value=roster or {}))
        stack.enter_context(mock.patch.object(
            helper, "devin_lock_pid", side_effect=lambda i: (lock or {}).get(i)))
        stack.enter_context(mock.patch.object(
            helper, "read_process_table", return_value=procs))
        stack.enter_context(mock.patch.object(
            helper, "job_paused", return_value=paused))
        stack.enter_context(mock.patch.object(helper, "resume_tree", resume))
        stack.enter_context(mock.patch.object(helper.subprocess, "run", run))
        return stack, resume, run

    def test_resumes_claude_job_without_launching(self):
        stack, resume, run = self.patches(roster={"j3": 50})
        with stack:
            jid, err = helper.launch_queued(held(category="FOO", group_id="g1"),
                                            self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("j3", ""))
        resume.assert_called_once()
        self.assertEqual(resume.call_args.args[:2], ("claude", 50))
        run.assert_not_called()
        self.assertFalse(self.sidecar.exists())

    def test_resumes_devin_session(self):
        stack, resume, _ = self.patches(lock={"j3": 50})
        with stack:
            jid, err = helper.launch_queued(held(backend="devin"),
                                            self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("j3", ""))
        self.assertEqual(resume.call_args.args[:2], ("devin", 50))

    def test_gone_job_with_no_state_is_an_error_and_launches_nothing(self):
        # An entry from before `hold` counts as mid-turn, so a gone process
        # means a wake; with no state.json there is nothing to wake.
        for kw in ({}, {"roster": {"j3": 99}}):
            stack, resume, run = self.patches(**kw)
            with stack:
                jid, err = helper.launch_queued(held(), self.jobs_dir, self.sidecar)
            self.assertEqual((jid, err), ("", "parked job not found"))
            resume.assert_not_called()
            run.assert_not_called()

    def test_nothing_signalled_is_an_error(self):
        stack, _, _ = self.patches(roster={"j3": 50}, resumed=0)
        with stack:
            jid, err = helper.launch_queued(held(), self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("", "could not resume the parked job"))


def ok_run(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


class ResumeHeldRulesTests(TempDirCase):
    """resume_held_job: one test per line of the plan's rules table."""

    def setUp(self):
        super().setUp()
        write_state(self.jobs_dir, "j3", state="stopped", sessionId="sess-j3",
                    cwd=str(self.base))
        self.calls = mock.Mock()
        self.roster = mock.Mock(return_value={"j3": 50})
        self.paused = mock.Mock(return_value=True)
        self.calls.attach_mock(mock.Mock(return_value=2), "resume_tree")
        self.calls.attach_mock(
            mock.Mock(side_effect=self.fake_run), "run")
        self.run_results = {}
        for target, value in (
            ("read_roster", self.roster),
            ("read_process_table", mock.Mock(return_value=HELD_PROCS)),
            ("devin_lock_pid", mock.Mock(return_value=None)),
            ("job_paused", self.paused),
            ("resume_tree", self.calls.resume_tree),
            ("QUEUE_STOP_WAIT_SECS", 0.2),
        ):
            p = mock.patch.object(helper, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(helper.subprocess, "run", self.calls.run)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(helper.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def fake_run(self, argv, **kw):
        if argv[:2] == ["claude", "stop"]:
            self.roster.return_value = self.roster_after_stop
            return ok_run()
        return ok_run("note: woke session sess-j3\nbackgrounded · j3 · Job j3\n")

    roster_after_stop = {}

    def resume(self, **hold):
        e = held("h3", after="j1")
        if hold:
            e["hold"] = hold
        return helper.resume_held_job(e, self.jobs_dir)

    def argvs(self):
        return [c.args[0] for c in self.calls.run.call_args_list]

    def log(self):
        path = self.jobs_dir / "queue-watch.log"
        return path.read_text() if path.exists() else ""

    def test_same_and_paused_sends_sigcont(self):
        self.assertEqual(self.resume(pid=50, mid_turn=True), ("j3", ""))
        self.calls.resume_tree.assert_called_once()
        self.assertEqual(self.argvs(), [])

    def test_same_and_paused_nothing_signalled(self):
        self.calls.resume_tree.return_value = 0
        self.assertEqual(self.resume(pid=50, mid_turn=True),
                         ("", "could not resume the parked job"))

    def test_same_and_not_paused_is_already_resumed(self):
        self.paused.return_value = False
        self.assertEqual(self.resume(pid=50, mid_turn=True), ("j3", ""))
        self.calls.resume_tree.assert_not_called()
        self.assertEqual(self.argvs(), [])

    def test_entry_without_hold_counts_any_live_process(self):
        self.assertEqual(self.resume(), ("j3", ""))
        self.calls.resume_tree.assert_called_once()
        self.assertEqual(self.argvs(), [])

    def test_replaced_process_idle_when_parked_is_only_resumed(self):
        self.assertEqual(self.resume(pid=40, mid_turn=False), ("j3", ""))
        self.calls.resume_tree.assert_called_once()
        self.assertEqual(self.argvs(), [])

    def test_replaced_process_mid_turn_resume_stop_then_wake(self):
        self.assertEqual(self.resume(pid=40, mid_turn=True), ("j3", ""))
        names = [c[0] for c in self.calls.mock_calls]
        self.assertEqual(names, ["resume_tree", "run", "run"])
        stop, wake = self.argvs()
        self.assertEqual(stop, ["claude", "stop", "j3"])
        self.assertEqual(wake, ["claude", "--bg", "--resume", "sess-j3",
                                helper.QUEUE_WAKE_PROMPT])
        self.assertIn("h3 woke j3 (session was restarted)", self.log())

    def test_a_stop_that_does_not_take_does_not_wake(self):
        self.roster_after_stop = {"j3": 50}
        self.assertEqual(
            self.resume(pid=40, mid_turn=True),
            ("", "could not stop the parked job before waking it"))
        self.assertEqual(self.argvs(), [["claude", "stop", "j3"]])

    def test_gone_mid_turn_is_woken(self):
        self.roster.return_value = {}
        self.assertEqual(self.resume(pid=50, mid_turn=True), ("j3", ""))
        self.calls.resume_tree.assert_not_called()
        self.assertEqual(self.argvs(), [["claude", "--bg", "--resume", "sess-j3",
                                         helper.QUEUE_WAKE_PROMPT]])
        self.assertIn("h3 woke j3 (process gone)", self.log())

    def test_gone_with_a_dead_roster_pid_is_woken(self):
        self.roster.return_value = {"j3": 99}  # not in the process table
        self.assertEqual(self.resume(pid=0, mid_turn=True), ("j3", ""))
        self.assertEqual(len(self.argvs()), 1)

    def test_gone_idle_is_left_be(self):
        self.roster.return_value = {}
        self.assertEqual(self.resume(pid=50, mid_turn=False), ("j3", ""))
        self.assertEqual(self.argvs(), [])
        self.assertEqual(self.log(), "")

    def test_gone_devin_session_is_resumed_without_a_prompt(self):
        self.roster.return_value = {}
        e = held("h3", after="j1", job_id="d1", backend="devin",
                 cwd=str(self.base), hold={"pid": 77, "mid_turn": False})
        self.assertEqual(helper.resume_held_job(e, self.jobs_dir), ("d1", ""))
        [call] = self.calls.run.call_args_list
        self.assertEqual(call.args[0], helper.devin_attach_cmd(
            helper.devin_resume_argv("d1"), str(self.base), "d1", detached=True))
        self.assertTrue(call.kwargs["shell"])
        self.assertNotIn(helper.QUEUE_WAKE_PROMPT, call.args[0])


class WakeParkedJobTests(TempDirCase):
    def wake(self, run_result, entry_kw=None, prompt="go on"):
        run = mock.Mock(return_value=run_result)
        e = held("h3", after="j1", **(entry_kw or {}))
        with mock.patch.object(helper.subprocess, "run", run):
            out = helper.wake_parked_job(e, self.jobs_dir, prompt)
        return out, run

    def log(self):
        path = self.jobs_dir / "queue-watch.log"
        return path.read_text() if path.exists() else ""

    def test_command_line_and_cwd(self):
        write_state(self.jobs_dir, "j3", state="stopped", sessionId="old",
                    resumeSessionId="sess-1", cwd=str(self.base))
        out, run = self.wake(ok_run("backgrounded · j3 · Job three\n"))
        self.assertEqual(out, ("j3", ""))
        self.assertEqual(run.call_args.args[0],
                         ["claude", "--bg", "--resume", "sess-1", "go on"])
        self.assertEqual(run.call_args.kwargs["cwd"], str(self.base))
        self.assertEqual(run.call_args.kwargs["timeout"], 90)
        self.assertIn("h3 woke j3 (process gone)", self.log())

    def test_session_id_and_cwd_fallbacks(self):
        write_state(self.jobs_dir, "j3", state="stopped", sessionId="sess-2",
                    cwd="/no/such/dir")
        out, run = self.wake(ok_run("no id line"),
                             entry_kw={"cwd": str(self.archive_dir)})
        self.assertEqual(out, ("j3", ""))
        self.assertEqual(run.call_args.args[0][3], "sess-2")
        self.assertEqual(run.call_args.kwargs["cwd"], str(self.archive_dir))

    def test_non_zero_exit(self):
        write_state(self.jobs_dir, "j3", sessionId="s")
        out, _ = self.wake(ok_run("", 1, "error: no such session\nmore"))
        self.assertEqual(out, ("", "error: no such session"))
        self.assertEqual(self.log(), "")

    def test_a_different_id_means_a_copy(self):
        write_state(self.jobs_dir, "j3", sessionId="s")
        out, _ = self.wake(ok_run("backgrounded · c0ffee12 · Job three\n"))
        self.assertEqual(out, ("c0ffee12", ""))
        self.assertIn("h3 wake of j3 started a copy c0ffee12", self.log())

    def test_no_session_id_and_no_state(self):
        out, run = self.wake(ok_run())
        self.assertEqual(out, ("", "parked job not found"))
        write_state(self.jobs_dir, "j3")
        out, run = self.wake(ok_run())
        self.assertEqual(out, ("", "parked job has no session id"))
        run.assert_not_called()

    def test_devin_command(self):
        out, run = self.wake(ok_run(), entry_kw={
            "job_id": "d1", "backend": "devin", "cwd": str(self.base)})
        self.assertEqual(out, ("d1", ""))
        self.assertEqual(run.call_args.args[0], helper.devin_attach_cmd(
            helper.devin_resume_argv("d1"), str(self.base), "d1", detached=True))
        kw = run.call_args.kwargs
        self.assertTrue(kw["shell"])
        self.assertEqual((kw["timeout"], kw["env"]["COLUMNS"], kw["env"]["LINES"]),
                         (30, "200", "50"))
        out, _ = self.wake(ok_run("", 2, "devin: boom"), entry_kw={
            "job_id": "d1", "backend": "devin"})
        self.assertEqual(out, ("", "devin: boom"))


class ParkJobTests(TempDirCase):
    STAMP = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$"

    def setUp(self):
        super().setUp()
        write_state(self.jobs_dir, "j1", state="working")
        self.roster = mock.Mock(return_value={"j3": 50})
        self.procs = mock.Mock(return_value=HELD_PROCS)
        self.paused = mock.Mock(side_effect=[False, True])
        self.pause = mock.Mock(return_value=2)
        self.resume = mock.Mock(return_value=2)
        self.devin = mock.Mock(return_value=None)
        self.lock = mock.Mock(return_value=None)
        for target, value in (
            ("read_roster", self.roster), ("read_process_table", self.procs),
            ("job_paused", self.paused), ("pause_tree", self.pause),
            ("resume_tree", self.resume), ("devin_session_by_id", self.devin),
            ("devin_lock_pid", self.lock),
        ):
            p = mock.patch.object(helper, target, value)
            p.start()
            self.addCleanup(p.stop)

    def park(self, job_id="j3", target="j1", **kw):
        return helper.park_job(self.jobs_dir, job_id, target, **kw)

    def test_running_job_is_paused_then_parked(self):
        write_state(self.jobs_dir, "j3", name="Job three", state="working",
                    intent="Do three", cwd="/tmp")
        e, err = self.park()
        self.assertEqual(err, "")
        self.pause.assert_called_once()
        self.assertEqual(self.pause.call_args.args[:2], ("claude", 50))
        self.resume.assert_not_called()
        self.assertEqual((e["job_id"], e["after"], e["backend"]),
                         ("j3", ["j1"], "claude"))
        self.assertEqual((e["hold"]["pid"], e["hold"]["mid_turn"]), (50, True))
        self.assertRegex(e["hold"]["at"], self.STAMP)
        self.assertEqual(self.queue(), [e])

    def test_already_paused_job_gets_no_signal(self):
        write_state(self.jobs_dir, "j3", state="idle", tempo="idle")
        self.paused.side_effect = None
        self.paused.return_value = True
        e, err = self.park()
        self.assertEqual(err, "")
        self.pause.assert_not_called()
        self.resume.assert_not_called()
        self.assertEqual((e["hold"]["pid"], e["hold"]["mid_turn"]), (50, False))

    def test_stopped_and_stale_jobs_are_parked_with_no_signal(self):
        self.roster.return_value = {}
        for jid, state in (("j3", "stopped"), ("j4", "working")):
            write_state(self.jobs_dir, jid, state=state)
            e, err = self.park(job_id=jid)
            self.assertEqual(err, "")
            self.assertEqual((e["hold"]["pid"], e["hold"]["mid_turn"]), (0, True))
        self.pause.assert_not_called()
        self.resume.assert_not_called()
        self.paused.assert_not_called()

    def test_finished_jobs_are_refused(self):
        for state in ("done", "failed"):
            write_state(self.jobs_dir, "j3", state=state)
            self.assertEqual(self.park(), (None, "the job is finished"))
        self.assertEqual(self.queue(), [])
        self.pause.assert_not_called()

    def test_unknown_job(self):
        self.assertEqual(self.park(job_id="nope"), (None, "job not found"))
        self.devin.assert_called_once_with("nope")
        self.assertEqual(self.park(job_id="nope", backend="claude"),
                         (None, "job not found"))
        self.assertEqual(self.devin.call_count, 1)

    def test_claude_codes_own_backend_value_is_a_claude_job(self):
        """Claude Code writes its own "backend" into state.json ("daemon")."""
        self.assertEqual(helper.job_backend({"backend": "daemon"}), "claude")
        self.assertEqual(helper.job_backend({}), "claude")
        self.assertEqual(helper.job_backend({"backend": "devin"}), "devin")
        write_state(self.jobs_dir, "j3", state="working", backend="daemon")
        e, err = self.park(backend="daemon")
        self.assertEqual(err, "")
        self.assertEqual((e["job_id"], e["backend"]), ("j3", "claude"))
        self.devin.assert_not_called()

    def test_transient_state_read_failure_retries(self):
        path = Path(self.jobs_dir) / "j3" / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{bad json")
        calls = {"n": 0}
        orig_sleep = time.sleep

        def counting_sleep(secs):
            calls["n"] += 1
            path.write_text('{"state": "working"}')

        with mock.patch("time.sleep", side_effect=counting_sleep):
            result = helper._read_state_file(path)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["state"], "working")
        self.assertEqual(calls["n"], 1)

    def test_pause_not_confirmed_is_undone(self):
        write_state(self.jobs_dir, "j3", state="working")
        self.paused.side_effect = [False, False]
        self.assertEqual(self.park(), (None, "could not pause the job"))
        self.resume.assert_called_once()
        self.assertEqual(self.queue(), [])

    def test_nothing_signalled(self):
        write_state(self.jobs_dir, "j3", state="working")
        self.pause.return_value = 0
        self.assertEqual(self.park(), (None, "could not pause the job"))
        self.resume.assert_not_called()

    def test_write_error_after_a_pause_resumes_again(self):
        write_state(self.jobs_dir, "j3", state="working")
        with mock.patch.object(helper, "hold_job_in_queue",
                               side_effect=OSError("disk full")):
            e, err = self.park()
        self.assertIsNone(e)
        self.assertIn("disk full", err)
        self.resume.assert_called_once()
        self.paused.side_effect = [False, True]
        e, err = self.park(target="j3")  # refused by hold_job_in_queue
        self.assertEqual((e, err), (None, "the job is the root of that queue"))
        self.assertEqual(self.resume.call_count, 2)

    def test_error_without_a_pause_sends_nothing(self):
        write_state(self.jobs_dir, "j3", state="stopped")
        self.roster.return_value = {}
        self.assertEqual(self.park(target="j3"),
                         (None, "the job is the root of that queue"))
        self.resume.assert_not_called()

    def test_fields_from_the_job_and_the_sidecar(self):
        write_state(self.jobs_dir, "j3", name="[FOO] Job three", state="stopped",
                    intent="Do three", cwd="/somewhere")
        self.roster.return_value = {}
        e, _ = self.park()
        self.assertEqual((e["name"], e["category"], e["prompt"], e["cwd"]),
                         ("Job three", "FOO", "Do three", "/somewhere"))
        helper.remove_queue_entry(self.jobs_dir, e["id"])
        self.sidecar.write_text(json.dumps({"j3": {"category": "BAR"}}))
        e, _ = self.park(sidecar_path=self.sidecar, group_id="g1")
        self.assertEqual((e["name"], e["category"], e["group_id"]),
                         ("Job three", "BAR", "g1"))

    def test_prompt_falls_back_to_name_then_id(self):
        self.roster.return_value = {}
        write_state(self.jobs_dir, "j3", name="Job three", state="stopped")
        self.assertEqual(self.park()[0]["prompt"], "Job three")
        write_state(self.jobs_dir, "j4", name="", state="stopped")
        self.assertEqual(self.park(job_id="j4")[0]["prompt"], "j4")

    def test_explicit_fields_win(self):
        write_state(self.jobs_dir, "j3", name="[FOO] Job three", state="stopped",
                    intent="Do three", cwd="/somewhere")
        self.roster.return_value = {}
        e, _ = self.park(name="N", category="CAT", prompt="P", cwd="/c")
        self.assertEqual((e["name"], e["category"], e["prompt"], e["cwd"]),
                         ("N", "CAT", "P", "/c"))

    def test_devin_session_not_running_is_refused(self):
        self.devin.return_value = {"id": "d1", "title": "Dev one",
                                   "working_directory": "/w"}
        self.assertEqual(self.park(job_id="d1"),
                         (None, "the session is not running"))
        self.lock.return_value = 99  # lock pid with no process
        self.assertEqual(self.park(job_id="d1"),
                         (None, "the session is not running"))
        self.pause.assert_not_called()

    def test_running_devin_session(self):
        self.devin.return_value = {"id": "d1", "title": "Dev one",
                                   "working_directory": "/w"}
        self.lock.return_value = 50
        e, err = self.park(job_id="d1")
        self.assertEqual(err, "")
        self.assertEqual(self.pause.call_args.args[:2], ("devin", 50))
        self.assertEqual((e["backend"], e["name"], e["cwd"], e["hold"]["mid_turn"]),
                         ("devin", "Dev one", "/w", False))


class HoldFieldTests(TempDirCase):
    def test_hold_is_stored_only_when_given(self):
        kw = dict(backend="claude", name="n", category="", prompt="p", cwd="/tmp")
        e, _ = helper.hold_job_in_queue(self.jobs_dir, "j3", "j1", **kw)
        self.assertNotIn("hold", e)
        h = {"pid": 5, "mid_turn": False, "at": "x"}
        e2, _ = helper.hold_job_in_queue(self.jobs_dir, "j4", "j1", hold=h, **kw)
        self.assertEqual(e2["hold"], h)
        self.assertEqual(self.queue()[1]["hold"], h)
        self.assertNotIn("hold", helper.QUEUE_EDITABLE_FIELDS)

    def test_refusal_wording(self):
        kw = dict(backend="claude", name="n", category="", prompt="p", cwd="/tmp")
        helper.hold_job_in_queue(self.jobs_dir, "j3", "j1", **kw)
        self.assertEqual(helper.hold_job_in_queue(self.jobs_dir, "j3", "j9", **kw),
                         (None, "the job is already parked in a queue"))
        self.assertEqual(helper.hold_job_in_queue(self.jobs_dir, "j5", "j3", **kw),
                         (None, "that queue's root is a parked job"))


class EnforceHoldsTests(TempDirCase):
    def run_enforce(self, paused, roster=None):
        pause = mock.Mock(return_value=2)
        with mock.patch.object(helper, "pause_tree", pause), \
                mock.patch.object(helper, "job_paused", return_value=paused), \
                mock.patch.object(helper, "devin_lock_pid", return_value=None):
            out = helper.enforce_holds(
                self.jobs_dir, {"j3": 50} if roster is None else roster,
                *HELD_PROCS)
        return out, pause

    def test_refreezes_a_running_held_job(self):
        helper.write_queue(self.jobs_dir, [held()])
        out, pause = self.run_enforce(paused=False)
        self.assertEqual(out, ["j3"])
        self.assertEqual(pause.call_args.args[:2], ("claude", 50))

    def test_leaves_a_paused_one(self):
        helper.write_queue(self.jobs_dir, [held()])
        out, pause = self.run_enforce(paused=True)
        self.assertEqual(out, [])
        pause.assert_not_called()

    def test_skips_a_gone_process_and_plain_entries(self):
        helper.write_queue(self.jobs_dir, [held(), entry("a")])
        out, pause = self.run_enforce(paused=False, roster={})
        self.assertEqual(out, [])
        pause.assert_not_called()

    def test_skips_an_entry_claimed_before_the_lock(self):
        helper.write_queue(self.jobs_dir, [held()])
        real_lock = helper.queue_lock

        @contextlib.contextmanager
        def claim_then_lock(jobs_dir):
            # the dashboard's "launch now" claims the entry between the
            # watcher's first read and its lock
            with mock.patch.object(helper, "queue_lock", real_lock):
                helper.claim_queue_entry(jobs_dir, "h3")
            with real_lock(jobs_dir):
                yield

        with mock.patch.object(helper, "queue_lock", claim_then_lock):
            out, pause = self.run_enforce(paused=False)
        self.assertEqual(out, [])
        pause.assert_not_called()


class HeldQueueTickTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.resume = mock.Mock(return_value=2)
        self.pause = mock.Mock(return_value=2)
        self.run = mock.Mock()
        for target, value in (
            ("read_roster", mock.Mock(return_value={"j3": 50})),
            ("read_process_table", mock.Mock(return_value=HELD_PROCS)),
            ("devin_lock_pid", mock.Mock(return_value=None)),
            ("job_paused", mock.Mock(return_value=True)),
            ("resume_tree", self.resume), ("pause_tree", self.pause),
        ):
            p = mock.patch.object(helper, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(helper.subprocess, "run", self.run)
        p.start()
        self.addCleanup(p.stop)

    def tick(self, verdicts):
        def launch(e, jobs_dir, sidecar):
            if helper.entry_is_held(e):
                return helper.launch_queued(e, jobs_dir, sidecar)
            return f"new-{e['id']}", ""

        return helper.queue_tick(
            self.jobs_dir, self.sidecar, self.archive_dir, {}, now=0,
            launch=launch,
            status=lambda after, *a, **k: verdicts.get(after, "running"),
        )

    def test_worked_example_end_to_end(self):
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1"), held("h3", after="queued:q2"),
            entry("q4", after="queued:h3"),
        ])
        self.assertEqual(self.tick({}), [])
        self.resume.assert_not_called()
        self.assertEqual(self.tick({"j1": "finished"}),
                         [("q2", "launched", "new-q2")])
        by_id = {e["id"]: e for e in self.queue()}
        self.assertEqual(by_id["h3"]["after"], ["new-q2"])
        self.resume.assert_not_called()
        events = self.tick({"j1": "finished", "new-q2": "finished"})
        self.assertEqual(events, [("h3", "resumed", "j3")])
        self.resume.assert_called_once()
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("q4", ["j3"])])
        self.run.assert_not_called()
        self.pause.assert_not_called()

    def test_failed_wake_puts_the_entry_back_with_its_error(self):
        helper.read_roster.return_value = {}
        write_state(self.jobs_dir, "j3", state="stopped", sessionId="s3")
        self.run.return_value = ok_run("", 1, "error: session is gone")
        helper.write_queue(self.jobs_dir, [
            held("h3", after="j1"), entry("q4", after="queued:h3"),
        ])
        events = self.tick({"j1": "finished"})
        self.assertEqual(events, [("h3", "error", "error: session is gone")])
        by_id = {e["id"]: e for e in self.queue()}
        self.assertEqual(by_id["h3"]["error"], "error: session is gone")
        self.assertEqual(by_id["h3"]["job_id"], "j3")
        self.assertEqual(by_id["q4"]["after"], ["queued:h3"])
        [call] = self.run.call_args_list
        self.assertEqual(call.args[0][:3], ["claude", "--bg", "--resume"])

    def test_woken_job_is_resumed_and_the_steps_follow_it(self):
        helper.read_roster.return_value = {}
        write_state(self.jobs_dir, "j3", state="stopped", sessionId="s3")
        self.run.return_value = ok_run("backgrounded · j3 · Job three\n")
        helper.write_queue(self.jobs_dir, [
            held("h3", after="j1", hold={"pid": 50, "mid_turn": True}),
            entry("q4", after="queued:h3"),
        ])
        self.assertEqual(self.tick({"j1": "finished"}), [("h3", "resumed", "j3")])
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("q4", ["j3"])])

    def test_idle_job_whose_process_is_gone_lets_the_queue_move_on(self):
        helper.read_roster.return_value = {}
        helper.write_queue(self.jobs_dir, [
            held("h3", after="j1", hold={"pid": 50, "mid_turn": False}),
            entry("q4", after="queued:h3"),
        ])
        self.assertEqual(self.tick({"j1": "finished"}), [("h3", "resumed", "j3")])
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("q4", ["j3"])])
        self.run.assert_not_called()

    def test_refreezes_a_resumed_held_job_while_it_waits(self):
        helper.job_paused.return_value = False
        helper.write_queue(self.jobs_dir, [held("h3", after="j1")])
        self.assertEqual(self.tick({}), [("h3", "re-held", "j3")])
        self.pause.assert_called_once()
        self.resume.assert_not_called()


    def test_a_paused_parked_job_is_not_resumed_at_its_turn(self):
        helper.write_queue(self.jobs_dir, [
            held("h3", after="j1", paused=True), entry("q4", after="queued:h3"),
        ])
        # j1 has finished: it is h3's turn, but p paused it.
        self.assertEqual(self.tick({"j1": "finished"}), [])
        self.resume.assert_not_called()
        self.run.assert_not_called()
        # It stays in the queue, and the step behind it waits.
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("h3", ["j1"]), ("q4", ["queued:h3"])])

    def test_an_unpaused_parked_job_is_resumed_at_the_next_pass(self):
        helper.write_queue(self.jobs_dir, [
            held("h3", after="j1", paused=True), entry("q4", after="queued:h3"),
        ])
        self.assertEqual(self.tick({"j1": "finished"}), [])
        self.assertEqual(helper.set_queue_paused(self.jobs_dir, ["h3"], False), 1)
        self.assertEqual(self.tick({"j1": "finished"}), [("h3", "resumed", "j3")])
        self.resume.assert_called_once()
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()],
                         [("q4", ["j3"])])

    def test_refreezes_a_paused_parked_job_that_something_resumed(self):
        helper.job_paused.return_value = False
        helper.write_queue(self.jobs_dir, [held("h3", after="j1", paused=True)])
        self.assertEqual(self.tick({"j1": "finished"}), [("h3", "re-held", "j3")])
        self.pause.assert_called_once()
        self.resume.assert_not_called()


class HeldStorageTests(TempDirCase):
    def test_set_queue_paused_flags_held_entries_too(self):
        helper.write_queue(self.jobs_dir, [entry("a"), held("h3", after="j1")])
        self.assertEqual(helper.set_queue_paused(self.jobs_dir, ["a", "h3"], True), 2)
        by_id = {e["id"]: e for e in self.queue()}
        self.assertTrue(by_id["a"]["paused"])
        self.assertTrue(by_id["h3"]["paused"])
        # Still a parked entry: the job id and the hold stay.
        self.assertTrue(helper.entry_is_held(by_id["h3"]))
        self.assertEqual(helper.set_queue_paused(self.jobs_dir, ["h3"], False), 1)
        self.assertNotIn("paused", {e["id"]: e for e in self.queue()}["h3"])

    def test_watcher_is_needed_for_a_paused_parked_job(self):
        # Nothing is pending, but the watcher is what keeps a parked job
        # frozen (enforce_holds), so it has to stay up.
        self.assertFalse(helper.queue_needs_watcher([]))
        self.assertTrue(helper.queue_needs_watcher([entry("a")]))
        self.assertFalse(helper.queue_needs_watcher([entry("a", paused=True)]))
        self.assertFalse(helper.queue_needs_watcher([entry("a", error="x")]))
        self.assertTrue(helper.queue_needs_watcher([held()]))
        self.assertTrue(helper.queue_needs_watcher([held(paused=True)]))
        self.assertFalse(
            helper.queue_needs_watcher([held(paused=True, error="x")]))


class HeldCliTests(TempDirCase):
    run_cli = CliTests.run_cli

    def test_queue_lists_parked_state_and_job(self):
        helper.write_queue(self.jobs_dir, [held("h3", after="j1", job_id="j3abcdefgh")])
        out = self.run_cli("queue").stdout
        self.assertRegex(out, r"h3  parked  claude  j1")
        self.assertTrue(out.rstrip().endswith("job j3abcdef"))

    def test_queue_pause_and_resume_work_on_a_parked_job(self):
        helper.write_queue(self.jobs_dir, [held("h3", after="j1", job_id="j3abcdefgh")])
        self.assertIn("Paused queued job h3",
                      self.run_cli("queue", "--pause", "h3").stdout)
        self.assertTrue(self.queue()[0]["paused"])
        out = self.run_cli("queue").stdout
        self.assertRegex(out, r"h3  paused  claude  j1")
        self.assertTrue(out.rstrip().endswith("job j3abcdef"))
        self.run_cli("queue", "--resume", "h3")
        self.assertNotIn("paused", self.queue()[0])
        self.assertRegex(self.run_cli("queue").stdout, r"h3  parked  claude  j1")

    def test_doctor_flags_and_fixes_a_lost_held_job(self):
        write_state(self.jobs_dir, "j1")
        write_state(self.jobs_dir, "j3", state="running")
        helper.write_queue(self.jobs_dir, [
            held("ok", after="j1", job_id="j3"),
            held("lost", after="j1", job_id="nojob99"),
        ])
        out = self.run_cli("doctor", "--no-fix").stdout
        self.assertIn("queue lost: parked job nojob99 not found", out)
        self.assertNotIn("queue ok", out)
        self.run_cli("doctor", "--fix")
        self.assertEqual([e["id"] for e in self.queue()], ["ok"])


class WatcherRestartTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.file = self.base / "helper.py"
        self.file.write_text("x = 1\n")
        self.started = self.file.stat().st_mtime_ns - 1  # "changed"
        p = mock.patch.dict(os.environ, {"SB_AGENTS_QUEUE_WATCH_RELOAD": ""})
        p.start()
        self.addCleanup(p.stop)

    def check(self, returncode=0, started=None, raises=None):
        def run(argv, **kw):
            self.argv = argv
            if raises:
                raise raises
            return ok_run(returncode=returncode)
        return helper.watcher_should_restart(
            self.started if started is None else started, path=self.file, run=run)

    def test_all_four_conditions_hold(self):
        self.assertTrue(self.check())
        self.assertEqual(self.argv, ["git", "-C", str(helper.WORKSPACE), "diff",
                                     "--quiet", "HEAD", "--", str(self.file)])

    def test_reload_switch_off(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_QUEUE_WATCH_RELOAD": "0"}):
            self.assertFalse(self.check())

    def test_unchanged_mtime(self):
        self.assertFalse(self.check(started=self.file.stat().st_mtime_ns))

    def test_does_not_compile(self):
        self.file.write_text("def broken(:\n")
        self.assertFalse(self.check())

    def test_not_committed_or_git_trouble(self):
        self.assertFalse(self.check(returncode=1))
        self.assertFalse(self.check(returncode=128))
        self.assertFalse(self.check(raises=FileNotFoundError("git")))
        self.assertFalse(self.check(
            raises=subprocess.TimeoutExpired(["git"], 10)))

    def test_missing_file(self):
        self.file.unlink()
        self.assertFalse(self.check())


class WatcherLoopTests(TempDirCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {
            "SB_AGENTS_JOBS_DIR": str(self.jobs_dir),
            "SB_AGENTS_SIDECAR": str(self.sidecar),
            "SB_AGENTS_ARCHIVE_DIR": str(self.archive_dir),
        })
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(helper.signal, "signal")
        p.start()
        self.addCleanup(p.stop)
        self.args = helper.build_parser().parse_args(["queue-watch", "--poll", "0"])

    def log(self):
        path = self.jobs_dir / "queue-watch.log"
        return path.read_text() if path.exists() else ""

    def test_own_pid_in_the_pid_file_does_not_count(self):
        pidfile = self.jobs_dir / "queue-watch.pid"
        pidfile.write_text(str(os.getpid()))
        self.assertTrue(helper._queue_watcher_alive(self.jobs_dir))
        self.assertFalse(helper._queue_watcher_alive(
            self.jobs_dir, ignore_pid=os.getpid()))
        with mock.patch.object(helper, "watcher_should_restart", return_value=False), \
                mock.patch.object(helper, "queue_tick", return_value=[]) as tick:
            helper.cmd_queue_watch(self.args)
        tick.assert_called_once()  # it ran instead of returning at once
        self.assertFalse(pidfile.exists())

    def test_another_live_watcher_still_counts(self):
        (self.jobs_dir / "queue-watch.pid").write_text(str(os.getppid()))
        with mock.patch.object(helper, "queue_tick") as tick:
            helper.cmd_queue_watch(self.args)
        tick.assert_not_called()

    def test_restart_execs_at_the_top_of_a_pass(self):
        class Exec(BaseException):
            pass
        execv = mock.Mock(side_effect=Exec)
        with mock.patch.object(helper, "watcher_should_restart", return_value=True), \
                mock.patch.object(helper.os, "execv", execv), \
                mock.patch.object(helper, "queue_tick") as tick, \
                mock.patch.object(helper.sys, "argv", ["x", "queue-watch"]):
            with self.assertRaises(Exec):
                helper.cmd_queue_watch(self.args)
        tick.assert_not_called()
        self.assertEqual(execv.call_args.args, (
            helper.sys.executable,
            [helper.sys.executable, str(helper.HELPER_PATH), "queue-watch"]))
        self.assertIn("- restart new helper code", self.log())

    def test_restart_waits_for_the_next_pass(self):
        # restart is checked once per pass, before the tick
        order = []
        checks = iter([False, True])

        def should(started):
            order.append("check")
            return next(checks)

        def tick(*a, **k):
            order.append("tick")
            return []

        class Exec(BaseException):
            pass

        helper.write_queue(self.jobs_dir, [entry("a")])
        with mock.patch.object(helper, "watcher_should_restart", side_effect=should), \
                mock.patch.object(helper, "queue_tick", side_effect=tick), \
                mock.patch.object(helper.os, "execv", side_effect=Exec), \
                mock.patch.object(helper.time, "sleep"):
            with self.assertRaises(Exec):
                helper.cmd_queue_watch(self.args)
        self.assertEqual(order, ["check", "tick", "check"])

    def test_keeps_watching_while_a_paused_parked_job_waits(self):
        # Nothing is pending, yet the loop goes on: it keeps the job frozen.
        passes = []

        class Stop(BaseException):
            pass

        def tick(*a, **k):
            passes.append(1)
            if len(passes) == 3:
                raise Stop
            return []

        helper.write_queue(self.jobs_dir, [held("h3", after="j1", paused=True)])
        with mock.patch.object(helper, "watcher_should_restart", return_value=False), \
                mock.patch.object(helper, "queue_tick", side_effect=tick), \
                mock.patch.object(helper.time, "sleep"):
            with self.assertRaises(Stop):
                helper.cmd_queue_watch(self.args)
        self.assertEqual(len(passes), 3)

    def test_failed_execv_keeps_watching(self):
        with mock.patch.object(helper, "watcher_should_restart", return_value=True), \
                mock.patch.object(helper.os, "execv", side_effect=OSError("nope")), \
                mock.patch.object(helper, "queue_tick", return_value=[]) as tick:
            helper.cmd_queue_watch(self.args)
        tick.assert_called_once()
        self.assertIn("- restart-error nope", self.log())


class QueueParkCliTests(TempDirCase):
    def run_queue(self, *argv):
        args = helper.build_parser().parse_args(
            ["--jobs-dir", str(self.jobs_dir), "--sidecar", str(self.sidecar),
             "queue", *argv])
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with mock.patch.dict(os.environ, {"SB_AGENTS_JOBS_DIR": "",
                                          "SB_AGENTS_SIDECAR": ""}), \
                mock.patch.object(helper, "read_roster", return_value={}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=({}, {})), \
                mock.patch.object(helper, "pause_tree") as pause, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                helper.cmd_queue(args)
            except SystemExit as exc:
                code = exc.code
        pause.assert_not_called()
        return code, out.getvalue(), err.getvalue()

    def test_park_a_stopped_job(self):
        write_state(self.jobs_dir, "j1abcdef", state="working")
        write_state(self.jobs_dir, "j3abcdef", name="Job three", state="stopped")
        self.sidecar.write_text(json.dumps({"j3abcdef": {"category": "FOO"}}))
        code, out, _ = self.run_queue("--park", "j3ab", "--after", "j1ab")
        self.assertEqual(code, 0)
        [e] = self.queue()
        self.assertEqual((e["job_id"], e["after"], e["category"]),
                         ("j3abcdef", ["j1abcdef"], "FOO"))
        self.assertEqual(e["hold"]["pid"], 0)
        self.assertEqual(out.strip(),
                         f"Parked j3abcdef behind j1abcdef (step {e['id']})")
        code, out, _ = self.run_queue()
        self.assertRegex(out, rf"{e['id']}  parked  claude  j1abcdef")

    def test_park_error(self):
        write_state(self.jobs_dir, "j3", state="done")
        code, out, err = self.run_queue("--park", "j3", "--after", "j1")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Not parked: the job is finished", err)
        self.assertEqual(self.queue(), [])

    def test_both_flags_are_needed(self):
        for argv in (("--park", "j3"), ("--after", "j1")):
            code, _, err = self.run_queue(*argv)
            self.assertEqual(code, 1)
            self.assertIn("--park and --after are needed together", err)
        self.assertEqual(self.queue(), [])


if __name__ == "__main__":
    unittest.main()
