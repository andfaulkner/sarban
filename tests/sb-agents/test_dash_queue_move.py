#!/usr/bin/env python3
"""Unit tests for the dashboard's "Park in a queue…" action (Q,
Dashboard._action_move_to_queue in scripts/sb-agents-dash.py): the cursor's
job, or every selected job, is parked at the end of a queue (or behind a live
job, which starts a queue) through _helper.park_job, which pauses a running
job itself. The steps queued behind a moved job come along.

Plans: docs/todos/todo-agents-queue-move-job.md (the first build) and
docs/todos/todo-agents-queue-park.md (step 3).

Run directly:  python3 tests/sb-agents/test_dash_queue_move.py

Nothing here signals a real process or reads ~/.claude/jobs: every test uses
a temp jobs dir, and pause_tree / resume_tree / job_paused /
read_process_table / read_roster / devin lookups are mocked. Tests about the
dashboard's own logic mock _helper.park_job; the rest let it run.
"""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The queue tests' temp-dir dashboard and the dash module they loaded.
tq = _load("test_dash_queue", TESTS_DIR / "test_dash_queue.py")
dash = tq.dash
helper = tq.helper
entry = tq.entry
write_state = tq.write_state


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


class MoveBase(tq.DashBase):
    """The 2026-11-28 plan's worked example before the move. Queue A: j1
    (root, running) → q2. Queue B: j3 (root, running) → q4. j2 is done.

    Processes are faked: self.roster maps a job to its pid, the process
    table is built from it while an action runs (pid and one child), and
    pause_tree / resume_tree / job_paused track a set of frozen pids."""

    def setUp(self):
        super().setUp()
        write_state(self.jobs_dir, "j1", name="Job j1", state="working",
                    createdAt="2026-01-01T01:00:00Z",
                    updatedAt="2026-01-01T01:00:00Z")
        write_state(self.jobs_dir, "j3", name="Job j3", state="working",
                    sessionId="sess-j3", cwd=os.getcwd(), intent="Do the j3 thing",
                    createdAt="2026-01-01T03:00:00Z",
                    updatedAt="2026-01-01T03:00:00Z")
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1", name="Job 2"),
            entry("q4", after="j3", name="Job 4"),
        ])
        self.roster = {"j3": 50}
        self.frozen = set()
        self.signals = []

        def pause(backend, pid, procs, children):
            self.signals.append(("STOP", pid))
            if pid not in procs:
                return 0
            self.frozen.add(pid)
            return 2

        def resume(backend, pid, procs, children):
            self.signals.append(("CONT", pid))
            self.frozen.discard(pid)
            return 2

        self.pause = mock.Mock(side_effect=pause)
        self.resume = mock.Mock(side_effect=resume)
        self.paused = mock.Mock(
            side_effect=lambda backend, pid, procs, children: pid in self.frozen)
        # Empty outside an action, so the dashboard's live-map thread has
        # nothing to parse; act() swaps in the faked table.
        self.procs = mock.Mock(return_value=({}, {}))
        self.devin_pid = mock.Mock(return_value=None)
        self.devin_session = mock.Mock(return_value=None)
        for target, value in (
            ("pause_tree", self.pause), ("resume_tree", self.resume),
            ("job_paused", self.paused),
            ("read_process_table", self.procs),
            ("read_roster", mock.Mock(side_effect=lambda *a, **k: dict(self.roster))),
            ("devin_lock_pid", self.devin_pid),
            ("devin_session_by_id", self.devin_session),
        ):
            p = mock.patch.object(helper, target, value)
            p.start()
            self.addCleanup(p.stop)
        d = self.d
        d._original_prompt_for_row = lambda row: ""
        d.confirms = []

        def confirm(title, items, **k):
            d.confirms.append((title, items))
            return True

        d._confirm = confirm
        d.picks = []

        def pick(title, items, label, haystack, **k):
            d.picks.append((title, [label(t) for t in items], items, k))
            return next((t for t in items if t["root"] == self.pick_root), None)

        self.pick_root = "j1"
        d._fuzzy_pick = pick
        d.reload()

    def table(self):
        procs, children = {}, {}
        for pid in list(self.roster.values()) + [self.devin_pid.return_value]:
            if pid:
                procs[pid] = {"ppid": 1, "rss": 0, "cpu": 0.0, "stopped": False,
                              "comm": "claude"}
                procs[pid + 1] = {"ppid": pid, "rss": 0, "cpu": 0.0,
                                  "stopped": False, "comm": "node"}
                children[pid] = [pid + 1]
        return procs, children

    def act(self):
        self.procs.return_value = self.table()
        try:
            self.d._action_move_to_queue()
        finally:
            self.procs.return_value = ({}, {})

    def live(self, jid, paused=False, pid=50, backend="claude"):
        """Mark the job's row as a live process and give it a pid."""
        for r in self.d.rows:
            if r["id"] == jid and r["kind"] in dash.JOB_ROW_KINDS:
                r.update(alive=True, pid=pid, backend=backend,
                         state="paused" if paused else "working",
                         paused=paused)
                if backend == "claude":
                    self.roster[jid] = pid
                if paused:
                    self.frozen.add(pid)
                return r
        raise AssertionError(f"no job row {jid}")

    def row(self, jid):
        return next(r for r in self.d.rows
                    if r["id"] == jid and r["kind"] in dash.JOB_ROW_KINDS)

    def move(self, jid="j3", **kw):
        self.live(jid, **kw)
        self.d.goto(dash.ROW_JOB, id=jid)
        self.act()

    def by_id(self):
        return {e["id"]: e for e in self.queue()}

    def held_entries(self):
        return [e for e in self.queue() if helper.entry_is_held(e)]

    def held_entry(self):
        held = self.held_entries()
        self.assertEqual(len(held), 1, self.queue())
        return held[0]

    def assert_unchanged(self):
        self.assertEqual(
            [(e["id"], e["after"]) for e in self.queue()],
            [("q2", ["j1"]), ("q4", ["j3"])],
        )

    def fake_park(self, fail=()):
        """A park_job that records its calls and fails for the ids in
        `fail` (error text "boom <id>"), else runs the real one."""
        real = helper.park_job
        calls = []

        def park(jobs_dir, job_id, root, **kw):
            calls.append((job_id, root, kw))
            if job_id in fail:
                return None, f"boom {job_id}"
            return real(jobs_dir, job_id, root, **kw)

        p = mock.patch.object(helper, "park_job", side_effect=park)
        p.start()
        self.addCleanup(p.stop)
        return calls


# ── Refusals (nothing selected) ──────────────────────────────────────────

class RefusalTests(MoveBase):
    def run_on(self, row):
        d = self.d
        d.rows = [row]
        d.cursor = 0
        self.act()
        self.assertEqual(d.picks, [])
        self.assertEqual(self.signals, [])
        self.assert_unchanged()
        return d.flash_msg

    def test_parked_row(self):
        msg = self.run_on({"kind": dash.ROW_QUEUED, "id": "queued:h", "held": True})
        self.assertEqual(msg, "Already in a queue — x takes it out first")

    def test_queued_row(self):
        msg = self.run_on({"kind": dash.ROW_QUEUED, "id": "queued:q2"})
        self.assertEqual(msg, "Queued job is not running yet")

    def test_chain_step_redirects_to_chain_park(self):
        # Q on a chain step now parks the chain's running step instead of
        # refusing outright. With a single row (no full chain in self.jobs),
        # the step itself is offered to the picker.
        d = self.d
        row = {"kind": dash.ROW_CHAIN_STEP, "id": "s1", "alive": True,
               "pid": 50, "state": "working", "backend": "claude", "name": "step"}
        d.rows = [row]
        d.cursor = 0
        self.act()
        # The picker was shown (chain park path), not refused.
        self.assertTrue(d.picks)

    def test_chain_header_no_steps(self):
        # A chain header with no step_ids flashes "No running step to park".
        d = self.d
        row = {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:x"}
        d.rows = [row]
        d.cursor = 0
        self.act()
        self.assertEqual(d.picks, [])
        self.assertEqual(d.flash_msg, "No running step to park")

    def test_chain_step_shown_as_a_job_row(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": "s1", "alive": True, "pid": 50,
                           "name": "[C] Build it [1/3] plan"})
        self.assertEqual(msg, "A chain step can't be moved to a queue")

    def test_paused_job_with_dead_process_is_allowed(self):
        row = {"kind": dash.ROW_JOB, "id": "j3", "state": "paused",
               "raw_state": "working", "alive": False, "pid": None,
               "backend": "claude", "name": "Job j3"}
        result = self.d._park_refusal(row)
        self.assertEqual(result, "")

    def test_finished_job(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": "j2", "state": "done",
                           "raw_state": "done", "alive": False, "pid": None})
        self.assertEqual(msg, "Only an unfinished job can be moved to a queue")

    def test_failed_job(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": "j2", "state": "failed",
                           "raw_state": "failed"})
        self.assertEqual(msg, dash.MOVE_NOT_LIVE_MSG)

    def test_devin_session_not_running(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": "dv", "backend": "devin",
                           "state": "stopped", "pid": None})
        self.assertEqual(msg, dash.MOVE_NOT_LIVE_MSG)

    def test_other_row_kinds(self):
        msg = self.run_on({"kind": dash.ROW_QUEUE_HEADER, "id": "queuehdr:j1"})
        self.assertEqual(msg, dash.MOVE_NOT_LIVE_MSG)

    def test_pending_launch_row(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": dash.PENDING_PREFIX + "x",
                           "alive": True, "pid": 5})
        self.assertEqual(msg, dash.MOVE_NOT_LIVE_MSG)

    def test_no_rows(self):
        self.d.rows = []
        self.act()
        self.assertEqual(self.d.flash_msg, dash.MOVE_NOT_LIVE_MSG)


# ── Which jobs can be parked ─────────────────────────────────────────────

class EligibleTests(MoveBase):
    def test_stopped_claude_job_is_parked_with_no_signal(self):
        write_state(self.jobs_dir, "j5", name="Job j5", state="stopped",
                    createdAt="2026-01-01T05:00:00Z")
        self.d.reload()
        self.d.goto(dash.ROW_JOB, id="j5")
        self.act()
        e = self.held_entry()
        self.assertEqual((e["job_id"], e["after"]), ("j5", ["queued:q2"]))
        self.assertEqual(e["hold"]["pid"], 0)
        self.assertTrue(e["hold"]["mid_turn"])
        self.assertEqual(self.signals, [])
        self.assertEqual(self.d.flash_msg, "Parked in queue Job 2: Job j5")

    def test_stale_claude_job_is_parked_with_no_signal(self):
        # j3 says `working` but has no process: the dash shows it as stale.
        self.roster.clear()
        self.row("j3")["state"] = "stale"
        self.d.goto(dash.ROW_JOB, id="j3")
        self.act()
        e = self.held_entry()
        self.assertEqual((e["job_id"], e["hold"]["pid"]), ("j3", 0))
        self.assertEqual(self.signals, [])

    def test_one_selected_job_is_used_over_the_cursor(self):
        d = self.d
        self.live("j3")
        d.goto(dash.ROW_JOB, id="j2")
        d.selected = {"j3"}
        self.act()
        self.assertEqual(self.held_entry()["job_id"], "j3")
        self.assertEqual(d.selected, set())

    def test_selection_skips_and_counts_rows_that_cannot_be_parked(self):
        d = self.d
        self.live("j3")
        # j2 is done, q2 is a queued row: both skipped.
        d.selected = {"j2", "j3", "queued:q2"}
        self.act()
        [(title, _, _, _)] = d.picks
        self.assertEqual(title, "Park Job j3 at the end of a queue")
        self.assertEqual(self.held_entry()["job_id"], "j3")
        self.assertEqual(
            d.flash_msg,
            "Parked in queue Job 2: Job j3 (+1 queued step) (2 skipped: can't be parked)",
        )

    def test_selection_with_nothing_parkable_flashes_the_first_reason(self):
        d = self.d
        d.selected = {"j2", "queued:q2"}
        self.act()
        self.assertEqual(d.picks, [])
        # Screen order: the queued row q2 (under j1) comes before j2.
        first = next(r for r in d.rows if r["id"] in d.selected)
        expect = ("Queued job is not running yet" if first["id"] == "queued:q2"
                  else dash.MOVE_NOT_LIVE_MSG)
        self.assertEqual(d.flash_msg, expect)
        self.assert_unchanged()

    def test_devin_session_with_pid_is_parked(self):
        self.devin_pid.return_value = 70
        self.devin_session.return_value = {"title": "Job j3",
                                           "working_directory": os.getcwd()}
        with mock.patch.object(helper, "_read_state_file", return_value=None):
            r = self.live("j3", backend="devin", pid=70)
            r["alive"] = None
            self.d.goto(dash.ROW_JOB, id="j3")
            self.act()
        e = self.held_entry()
        self.assertEqual((e["job_id"], e["backend"]), ("j3", "devin"))
        self.assertEqual(self.signals, [("STOP", 70)])


# ── Targets and picker ───────────────────────────────────────────────────

class TargetTests(MoveBase):
    def test_no_target(self):
        helper.write_queue(self.jobs_dir, [entry("q4", after="j3")])
        self.d.reload()
        self.move()
        self.assertEqual(self.d.flash_msg, "No queue or running job to move it behind")
        self.assertEqual(self.d.picks, [])
        self.assertEqual(self.signals, [])

    def test_queue_with_unknown_root_is_left_out(self):
        helper.write_queue(self.jobs_dir, [
            entry("q4", after="j3"), entry("g1", after="ghost"),
        ])
        self.d.reload()
        self.move()
        self.assertEqual(self.d.flash_msg, "No queue or running job to move it behind")

    def test_queues_by_root_with_names_and_counts(self):
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1", name="Job 2"),
            entry("q5", after="queued:q2", name="Job 5"),
            entry("q4", after="j3", name="Job 4"),
            entry("q6", after="j2", name="Job 6"),
        ])
        d = self.d
        d.queue_names = {"j2": "Nightly"}
        d.reload()
        targets = d._move_targets({"j3"})
        self.assertEqual(
            [(t["root"], t["name"], t["root_name"], t["steps"], t["new"])
             for t in targets],
            [("j1", "Job 2", "Job j1", 2, False), ("j2", "Nightly", "Job j2", 1, False)],
        )

    def test_a_queue_target_names_the_last_step_it_has(self):
        """What park_job gets as seen_tail; a job with no queue has none."""
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1", name="Job 2"),
            entry("q5", after="queued:q2", name="Job 5"),
            entry("q4", after="j3", name="Job 4"),
        ])
        write_state(self.jobs_dir, "j5", name="Job j5", state="working",
                    createdAt="2026-01-01T05:00:00Z")
        d = self.d
        d.reload()
        self.live("j5", pid=55)
        self.assertEqual(
            [(t["root"], t["tail"]) for t in d._move_targets({"j3"})],
            [("j1", "queued:q5"), ("j5", "")],
        )

    def test_a_queue_whose_first_step_is_launching_is_still_offered(self):
        """q2 is out of the queue and has no job yet. Its queue is still
        j1's: listed under j1, and j1 is not offered as a job with no
        queue (a job parked "after j1" would run at once, outside it)."""
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1", name="Job 2"),
            entry("q5", after="queued:q2", name="Job 5"),
            entry("q6", after="queued:q5", name="Job 6"),
        ])
        helper.claim_queue_entry(self.jobs_dir, "q2")
        d = self.d
        d.reload()
        self.live("j1", pid=51)
        self.assertEqual(
            [(t["root"], t["steps"], t["tail"], t["new"])
             for t in d._move_targets({"j3"})],
            [("j1", 2, "queued:q6", False)],
        )
        self.move()
        e = self.held_entry()
        self.assertEqual(e["after"], ["queued:q6"])
        helper.settle_queue_dependents(self.jobs_dir, "q2", "L1")
        self.assertEqual(
            {x["id"]: x["after"] for x in self.queue()},
            {"q5": ["L1"], "q6": ["queued:q5"], e["id"]: ["queued:q6"]},
        )

    def test_queues_first_then_live_jobs_with_no_queue(self):
        d = self.d
        for jid, n in (("j5", "05"), ("j6", "06"), ("j7", "07"), ("j8", "08")):
            write_state(self.jobs_dir, jid, name=f"Job {jid}", state="working",
                        createdAt=f"2026-01-01T{n}:00:00Z",
                        updatedAt=f"2026-01-01T{n}:00:00Z")
        write_state(self.jobs_dir, "c1", name="[C] Build it [1/2] plan",
                    state="working")
        # j8 is parked behind j1.
        helper.write_queue(self.jobs_dir, self.queue() + [
            {**entry("h8", after="queued:q2", name="Job j8"), "job_id": "j8"},
        ])
        d.reload()
        for jid in ("j3", "j5", "j6", "j7", "j1"):
            self.live(jid, pid={"j3": 50, "j5": 55, "j6": 56, "j7": 57, "j1": 51}[jid])
        # j7 is live but not on screen (a collapsed group, say): the
        # activity map says so. j8 (parked) and c1 (chain step) say so too.
        d.rows = [r for r in d.rows if r["id"] != "j7"]
        d.activity_map = {"j7": {"alive": True}, "j8": {"alive": True},
                          "c1": {"alive": True}}
        targets = d._move_targets({"j3", "j5"})
        screen = [r["id"] for r in d.rows]
        live = [t["root"] for t in targets if t["new"]]
        self.assertEqual([t["root"] for t in targets if not t["new"]], ["j1"])
        self.assertEqual(targets[0]["root"], "j1")
        # j6 from the screen first, then j7 (not on screen). Not j1 (has a
        # queue), j3 / j5 (being moved), j8 (parked), c1 (chain step), j2
        # (done, not live).
        self.assertEqual(live, ["j6", "j7"])
        self.assertIn("j6", screen)

    def test_moved_jobs_own_queue_is_left_out(self):
        self.live("j1", pid=51)
        self.live("j3")
        targets = self.d._move_targets({"j1", "j3"})
        self.assertEqual(targets, [])

    def test_live_job_out_of_scope_is_left_out(self):
        d = self.d
        write_state(self.jobs_dir, "j9", name="Job j9", state="working",
                    cwd="/somewhere/else")
        d.reload()
        d.activity_map = {"j9": {"alive": True}}
        self.assertNotIn("j9", [t["root"] for t in d._move_targets({"j3"})])
        d.job_scope = dash.JOB_SCOPE_ALL
        self.assertIn("j9", [t["root"] for t in d._move_targets({"j3"})])

    def test_picker_title_lines_and_footer(self):
        self.live("j2", pid=52)
        self.row("j2")["state"] = "working"
        self.pick_root = None
        self.move()
        [(title, lines, items, kw)] = self.d.picks
        self.assertEqual(title, "Park Job j3 at the end of a queue")
        self.assertEqual([t["root"] for t in items], ["j1", "j2"])
        self.assertEqual(lines[0], "Job 2  —  after Job j1  (1 step)")
        self.assertEqual(lines[1], "after Job j2  (starts a queue)")
        self.assertIn("Enter=park here (a running job is paused)  Esc=cancel",
                      kw["footer"])
        # It fits inside the picker box (76 wide, 74 inside).
        self.assertLessEqual(dash.display_width(kw["footer"]), 74)

    def test_picker_title_for_several(self):
        self.live("j3")
        write_state(self.jobs_dir, "j5", name="Job j5", state="stopped")
        self.d.reload()
        self.live("j3")
        self.d.selected = {"j3", "j5"}
        self.pick_root = None
        self.act()
        self.assertEqual(self.d.picks[0][0], "Park 2 jobs at the end of a queue")

    def test_esc_changes_nothing(self):
        calls = self.fake_park()
        self.pick_root = None
        self.d.selected = {"j3"}
        self.move()
        self.assertEqual(calls, [])
        self.assertEqual(self.d.confirms, [])
        self.assertEqual(self.signals, [])
        self.assertEqual(self.d.selected, {"j3"})
        self.assert_unchanged()


# ── Park: pause, write, order, failures ──────────────────────────────────

class ParkTests(MoveBase):
    def test_running_job_is_paused_with_no_modal(self):
        seen = []

        def pause(backend, pid, procs, children):
            seen.append([e["id"] for e in self.queue()])
            self.frozen.add(pid)
            return 2

        self.pause.side_effect = pause
        self.move()
        self.assertEqual(self.d.confirms, [])
        # The queue had no parked entry yet when the job was paused.
        self.assertEqual(seen, [["q2", "q4"]])
        self.pause.assert_called_once()
        e = self.held_entry()
        self.assertEqual(
            (e["job_id"], e["after"], e["name"], e["backend"], e["prompt"]),
            ("j3", ["queued:q2"], "Job j3", "claude", "Do the j3 thing"),
        )
        self.assertEqual((e["hold"]["pid"], e["hold"]["mid_turn"]), (50, True))
        self.resume.assert_not_called()

    def test_queue_line_fits_the_picker_box(self):
        """The picker box shows 73 cells of a line. A long queue name must
        not push the head job's name and the step count out of it."""
        line = self.d._park_target_line({
            "name": "SB AGENTS: in queued items, make the column and effort",
            "root_name": "JOBS TAB: paused jobs STILL can't be moved onto queues",
            "steps": 12, "new": False,
        })
        self.assertLessEqual(dash.display_width(line), 73)
        self.assertTrue(line.endswith("  (12 steps)"), line)
        self.assertIn("  —  after JOBS TAB: paused jobs STILL ca  ", line)
        self.assertTrue(line.startswith("SB AGENTS: in queued"), line)
        short = self.d._park_target_line({
            "name": "Nightly", "root_name": "Job j1", "steps": 1, "new": False})
        self.assertEqual(short, "Nightly  —  after Job j1  (1 step)")

    def test_job_whose_state_file_names_the_daemon_backend(self):
        """Every real Claude job: Claude Code writes "backend": "daemon"
        into state.json. That is not the dashboard's claude / devin."""
        write_state(self.jobs_dir, "j3", name="Job j3", state="working",
                    backend="daemon", sessionId="sess-j3", cwd=os.getcwd(),
                    intent="Do the j3 thing",
                    createdAt="2026-01-01T03:00:00Z",
                    updatedAt="2026-01-01T03:00:00Z")
        self.d.reload()
        row = self.row("j3")
        self.assertEqual(row["backend"], "claude")
        row.update(alive=True, pid=50, state="paused", paused=True)
        self.frozen.add(50)
        self.d.goto(dash.ROW_JOB, id="j3")
        self.act()
        self.assertTrue(self.d.flash_msg.startswith("Parked"), self.d.flash_msg)
        e = self.held_entry()
        self.assertEqual((e["job_id"], e["backend"]), ("j3", "claude"))
        self.pause.assert_not_called()

    def test_park_job_gets_what_the_action_works_out(self):
        calls = self.fake_park()
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j1"]},
        ])
        self.d.reload()
        self.d._original_prompt_for_row = lambda row: "From the transcript"
        self.move()
        [(jid, root, kw)] = calls
        self.assertEqual((jid, root), ("j3", "j1"))
        self.assertEqual(kw["sidecar_path"], self.d.sidecar_path)
        self.assertEqual(kw["group_id"], "g1")
        self.assertEqual(kw["backend"], "claude")
        self.assertEqual(kw["name"], "Job j3")
        self.assertEqual(kw["prompt"], "From the transcript")
        self.assertEqual(kw["cwd"], os.getcwd())
        self.assertEqual(kw["seen_tail"], "queued:q2")
        self.assertEqual(self.held_entry()["group_id"], "g1")

    def test_pause_not_confirmed_by_ps_is_not_moved(self):
        self.paused.side_effect = lambda *a: False
        self.move()
        self.assertEqual(self.d.flash_msg, "Not moved: could not pause the job")
        self.assert_unchanged()

    def test_already_paused_job_gets_no_signal(self):
        self.move(paused=True)
        self.assertEqual(self.d.confirms, [])
        self.assertEqual(self.signals, [])
        self.assertEqual(self.held_entry()["job_id"], "j3")

    def test_write_error_after_pause_resumes_the_job(self):
        with mock.patch.object(helper, "hold_job_in_queue",
                               return_value=(None, "boom")):
            self.move()
        self.assertEqual(self.signals, [("STOP", 50), ("CONT", 50)])
        self.assertEqual(self.d.flash_msg, "Not moved: boom")
        self.assert_unchanged()

    def test_oserror_from_park_job_is_reported(self):
        with mock.patch.object(helper, "park_job", side_effect=OSError("disk full")):
            self.move()
        self.assertIn("disk full", self.d.flash_msg)
        self.assertTrue(self.d.flash_msg.startswith("Not moved: "))

    def test_category_prefix_is_not_doubled(self):
        write_state(self.jobs_dir, "j3", name="[FIX] Job j3", state="working",
                    createdAt="2026-01-01T03:00:00Z",
                    updatedAt="2026-01-01T03:00:00Z")
        self.d.reload()
        self.move()
        e = self.held_entry()
        self.assertEqual((e["name"], e["category"]), ("Job j3", "FIX"))
        row = next(r for r in self.d.rows if r.get("held"))
        self.assertEqual(row["name"], "[FIX] Job j3")

    def three(self):
        """j5, j6, j7: stopped Claude jobs with no queue, in that screen
        order (the default sort is newest first, so j7 is created first)."""
        for jid, n in (("j5", "09"), ("j6", "08"), ("j7", "07")):
            write_state(self.jobs_dir, jid, name=f"Job {jid}", state="stopped",
                        createdAt=f"2026-01-01T{n}:00:00Z",
                        updatedAt=f"2026-01-01T{n}:00:00Z")
        self.d.reload()
        ids = [r["id"] for r in self.d.rows if r["id"] in ("j5", "j6", "j7")]
        self.d.selected = {"j5", "j6", "j7"}
        return ids

    def test_three_jobs_end_up_in_screen_order_behind_the_old_tail(self):
        order = self.three()
        calls = self.fake_park()
        self.act()
        self.assertEqual([c[0] for c in calls], order)
        held = {e["job_id"]: e for e in self.held_entries()}
        first, second, third = (held[j] for j in order)
        self.assertEqual(first["after"], ["queued:q2"])
        self.assertEqual(second["after"], [f"queued:{first['id']}"])
        self.assertEqual(third["after"], [f"queued:{second['id']}"])
        ids = self.d.ids()
        start = ids.index("queuehdr:j1")
        self.assertEqual(ids[start:start + 6], [
            "queuehdr:j1", "j1", "queued:q2",
            f"queued:{first['id']}", f"queued:{second['id']}",
            f"queued:{third['id']}",
        ])
        parked_rows = [r for r in self.d.rows if r.get("held")]
        self.assertEqual([r["job_id"] for r in parked_rows], order)
        self.assertTrue(all(r["state"] == "parked" for r in parked_rows))
        self.assertEqual(self.d.rows[self.d.cursor]["id"], f"queued:{first['id']}")
        self.assertEqual(self.d.flash_msg, "Parked 3 jobs in queue Job 2")
        self.assertEqual(self.d.selected, set())
        self.assertEqual(self.signals, [])
        tq.ensure_watcher.assert_called()

    def test_one_of_three_fails_and_the_others_are_parked(self):
        order = self.three()
        self.fake_park(fail={order[1]})
        self.act()
        held = [e["job_id"] for e in self.held_entries()]
        self.assertEqual(held, [order[0], order[2]])
        self.assertEqual(
            self.d.flash_msg,
            f"Parked 2 jobs in queue Job 2 — 1 not moved: boom {order[1]}",
        )
        # The one that failed keeps its normal row.
        self.assertIn(order[1], self.d.ids())

    def test_all_fail(self):
        order = self.three()
        self.fake_park(fail=set(order))
        self.act()
        self.assertEqual(self.held_entries(), [])
        self.assertEqual(self.d.flash_msg, f"Not moved: boom {order[0]}")
        self.assertEqual(self.d.selected, set())

    def test_one_of_two_fails(self):
        order = self.three()
        self.d.selected = set(order[:2])
        self.fake_park(fail={order[0]})
        self.act()
        self.assertEqual(
            self.d.flash_msg,
            f"Parked in queue Job 2: Job {order[1]} — 1 not moved: boom {order[0]}",
        )
        self.assertEqual(self.d.rows[self.d.cursor]["id"],
                         f"queued:{self.held_entry()['id']}")

    def test_running_and_stopped_mixed(self):
        write_state(self.jobs_dir, "j5", name="Job j5", state="stopped",
                    createdAt="2026-01-01T05:00:00Z")
        self.d.reload()
        self.live("j3")
        self.d.selected = {"j3", "j5"}
        self.act()
        self.assertEqual(self.d.confirms, [])
        self.assertEqual(self.signals, [("STOP", 50)])
        holds = {e["job_id"]: e["hold"]["pid"] for e in self.held_entries()}
        self.assertEqual(holds, {"j3": 50, "j5": 0})
        self.assertEqual(self.d.flash_msg,
                         "Parked 2 jobs in queue Job 2 (+1 queued step)")

    def test_target_job_with_no_queue_gets_a_queue(self):
        write_state(self.jobs_dir, "j5", name="Job j5", state="working",
                    createdAt="2026-01-01T05:00:00Z")
        self.d.reload()
        self.live("j5", pid=55)
        self.pick_root = "j5"
        self.move()
        e = self.held_entry()
        self.assertEqual(e["after"], ["j5"])
        self.assertEqual(self.by_id()["q4"]["after"], [f"queued:{e['id']}"])
        ids = self.d.ids()
        start = ids.index("queuehdr:j5")
        self.assertEqual(ids[start:start + 4],
                         ["queuehdr:j5", "j5", f"queued:{e['id']}", "queued:q4"])
        self.assertEqual(self.d.flash_msg,
                         "Parked in a new queue after Job j5: Job j3 (+1 queued step)")


# ── The worked example ───────────────────────────────────────────────────

class WorkedExampleTests(MoveBase):
    def test_move_then_rows_then_watcher(self):
        d = self.d
        self.move()
        e = self.held_entry()
        hid = e["id"]
        # Data: the parked entry waits behind q2; q4 follows the parked job.
        self.assertEqual(e["after"], ["queued:q2"])
        self.assertEqual(e["job_id"], "j3")
        self.assertEqual(self.by_id()["q4"]["after"], [f"queued:{hid}"])
        # Rows: one queue in order j1, q2, j3 (parked), q4.
        ids = d.ids()
        start = ids.index("queuehdr:j1")
        self.assertEqual(
            ids[start:start + 5],
            ["queuehdr:j1", "j1", "queued:q2", f"queued:{hid}", "queued:q4"],
        )
        self.assertEqual(d.rows[start + 3]["state"], "parked")
        self.assertNotIn("j3", ids)
        self.assertNotIn("queuehdr:j3", ids)
        self.assertEqual(
            [r["parent_id"] for r in d.rows if r["kind"] == dash.ROW_QUEUE_HEADER],
            ["j1"],
        )
        self.assertEqual(d.rows[d.cursor]["id"], f"queued:{hid}")
        self.assertEqual(d.flash_msg,
                         "Parked in queue Job 2: Job j3 (+1 queued step)")
        tq.ensure_watcher.assert_called()

        # The watcher: j1 finishes → q2 launches; that finishes → j3 resumed
        # (SIGCONT, same session, nothing launched) and q4 waits on j3.
        self.resume.reset_mock()
        run = mock.Mock()

        def launch(en, jobs_dir, sidecar):
            if helper.entry_is_held(en):
                return helper.launch_queued(en, jobs_dir, sidecar)
            return f"new-{en['id']}", ""

        def tick(verdicts):
            return helper.queue_tick(
                self.jobs_dir, self.sidecar, self.archive_dir, {}, now=0,
                launch=launch,
                status=lambda after, *a, **k: verdicts.get(after, "running"),
            )

        self.procs.return_value = self.table()
        with mock.patch.object(helper.subprocess, "run", run):
            self.assertEqual(tick({"j1": "finished"}),
                             [("q2", "launched", "new-q2")])
            self.resume.assert_not_called()
            self.assertEqual(
                tick({"j1": "finished", "new-q2": "finished"}),
                [(hid, "resumed", "j3")],
            )
        self.resume.assert_called_once()
        self.assertEqual([(x["id"], x["after"]) for x in self.queue()],
                         [("q4", ["j3"])])
        run.assert_not_called()

    def moved_on(self):
        """j1 → q2 → q5 as the dashboard last read it; since then the
        watcher has launched q2 as L1, so the queue hangs off L1."""
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1", name="Job 2"),
            entry("q5", after="queued:q2", name="Job 5"),
            entry("q4", after="j3", name="Job 4"),
        ])
        self.d.reload()
        write_state(self.jobs_dir, "L1", name="Job L1", state="working",
                    createdAt="2026-01-01T06:00:00Z",
                    updatedAt="2026-01-01T06:00:00Z")
        helper.claim_queue_entry(self.jobs_dir, "q2")

    def test_the_queue_moved_on_since_the_dashboard_last_read_it(self):
        """The report: the parked job went behind j1, a queue of its own
        above or below the one picked, and ran at once (j1 had finished)."""
        self.moved_on()
        helper.settle_queue_dependents(self.jobs_dir, "q2", "L1")
        self.move()
        e = self.held_entry()
        hid = e["id"]
        self.assertEqual(
            {x["id"]: x["after"] for x in self.queue()},
            {"q5": ["L1"], hid: ["queued:q5"], "q4": [f"queued:{hid}"]},
        )
        ids = self.d.ids()
        start = ids.index("queuehdr:L1")
        self.assertEqual(
            ids[start:start + 5],
            ["queuehdr:L1", "L1", "queued:q5", f"queued:{hid}", "queued:q4"],
        )
        self.assertEqual(
            [r["parent_id"] for r in self.d.rows
             if r["kind"] == dash.ROW_QUEUE_HEADER],
            ["L1"],
        )
        self.assertEqual(self.d.rows[self.d.cursor]["id"], f"queued:{hid}")

    def test_the_queues_first_step_is_launching_when_the_job_is_parked(self):
        self.moved_on()
        self.move()
        e = self.held_entry()
        self.assertEqual(e["after"], ["queued:q5"])
        helper.settle_queue_dependents(self.jobs_dir, "q2", "L1")
        self.assertEqual(
            {x["id"]: x["after"] for x in self.queue()},
            {"q5": ["L1"], e["id"]: ["queued:q5"],
             "q4": [f"queued:{e['id']}"]},
        )

    def test_three_jobs_parked_in_a_queue_that_moved_on(self):
        self.moved_on()
        helper.settle_queue_dependents(self.jobs_dir, "q2", "L1")
        for jid, n in (("j5", "09"), ("j6", "08"), ("j7", "07")):
            write_state(self.jobs_dir, jid, name=f"Job {jid}", state="stopped",
                        createdAt=f"2026-01-01T{n}:00:00Z",
                        updatedAt=f"2026-01-01T{n}:00:00Z")
        # Only the job files are new to the dashboard; the queue it shows
        # is still the one from before the launch.
        stale = list(self.d.queue)
        with mock.patch.object(helper, "read_queue", return_value=stale):
            self.d.reload()
        order = [r["id"] for r in self.d.rows if r["id"] in ("j5", "j6", "j7")]
        self.d.selected = {"j5", "j6", "j7"}
        self.act()
        held = {e["job_id"]: e for e in self.held_entries()}
        first, second, third = (held[j] for j in order)
        self.assertEqual(first["after"], ["queued:q5"])
        self.assertEqual(second["after"], [f"queued:{first['id']}"])
        self.assertEqual(third["after"], [f"queued:{second['id']}"])

    def test_job_with_no_steps(self):
        helper.write_queue(self.jobs_dir, [entry("q2", after="j1", name="Job 2")])
        write_state(self.jobs_dir, "j4", name="Job j4", state="working")
        self.d.reload()
        self.move("j4", pid=54)
        self.assertEqual(self.d.flash_msg, "Parked in queue Job 2: Job j4")
        self.assertEqual(self.held_entry()["after"], ["queued:q2"])


class ViewStateCleanupTests(MoveBase):
    def test_queue_names_and_collapse_cleaned_up(self):
        d = self.d
        d.queue_names = {"j3": "Queue B", "j1": "Queue A"}
        dash._save_queue_names(d.queue_names)
        d.collapsed_queues = {"j3", "j1"}
        d._persist_collapsed_queues()
        self.move()
        self.assertEqual(d.queue_names, {"j1": "Queue A"})
        self.assertEqual(dash._load_queue_names(), {"j1": "Queue A"})
        self.assertEqual(d.collapsed_queues, set())
        self.assertEqual(dash._load_collapsed_queues(), set())
        self.assertIn(f"queued:{self.held_entry()['id']}", d.ids())
        self.assertEqual(d.flash_msg,
                         "Parked in queue Queue A: Job j3 (+1 queued step)")

    def test_cleanup_for_every_job_moved_and_not_for_a_failed_one(self):
        d = self.d
        write_state(self.jobs_dir, "j5", name="Job j5", state="stopped")
        write_state(self.jobs_dir, "j6", name="Job j6", state="stopped")
        helper.write_queue(self.jobs_dir, self.queue() + [
            entry("q7", after="j5"), entry("q8", after="j6"),
        ])
        d.queue_names = {"j3": "B", "j5": "C", "j6": "D"}
        d.reload()
        self.live("j3")
        # Collapsed after the rows are built (a collapsed queue hides its
        # root's row, and only rows on screen can be selected).
        d.collapsed_queues = {"j3", "j5", "j6"}
        d.selected = {"j3", "j5", "j6"}
        self.fake_park(fail={"j6"})
        self.act()
        self.assertEqual(d.queue_names, {"j6": "D"})
        self.assertEqual(d.collapsed_queues, {"j6"})
        self.assertIn("(+2 queued steps)", d.flash_msg)

    def test_other_collapsed_queues_kept(self):
        d = self.d
        helper.write_queue(self.jobs_dir, self.queue() + [entry("q6", after="j2")])
        d.collapsed_queues = {"j2"}
        d.reload()
        self.move()
        self.assertEqual(d.collapsed_queues, {"j2"})


# ── Wiring: key, menus, help, footer ─────────────────────────────────────

class WiringTests(MoveBase):
    ENTRY = ("Park in a queue…", "Q", "_action_move_to_queue", ())

    def test_q_key_dispatches(self):
        d = self.d
        d._action_move_to_queue = mock.Mock()
        d.goto(dash.ROW_JOB, id="j1")
        d._handle_key(ord("Q"))
        d._action_move_to_queue.assert_called_once()

    def test_job_row_menu_entry_after_queue_editor(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "state": "working"}
        entries = dash.job_action_entries(row, 0)
        at = [e[0] for e in entries].index("Queue editor…")
        self.assertEqual(entries[at + 1], self.ENTRY)
        member = {"kind": dash.ROW_JOBGROUP_MEMBER, "id": "j1", "state": "working"}
        self.assertIn("_action_move_to_queue",
                      [e[2] for e in dash.job_action_entries(member, 0)])

    def test_multi_select_menu_entry_after_pause(self):
        row = {"kind": dash.ROW_JOB, "id": "j1"}
        entries = dash.job_action_entries(row, 2)
        at = [e[0] for e in entries].index("Pause / resume")
        self.assertEqual(entries[at + 1], self.ENTRY)

    def test_no_menu_says_move_to_a_queue(self):
        for n in (0, 2):
            labels = [e[0] for e in dash.job_action_entries(
                {"kind": dash.ROW_JOB, "id": "j1", "state": "working"}, n)]
            self.assertNotIn("Move to a queue…", labels)

    def test_not_offered_where_it_is_refused(self):
        for row in (
            {"kind": dash.ROW_QUEUED, "id": "queued:h", "held": True},
            {"kind": dash.ROW_QUEUED, "id": "queued:q"},
        ):
            methods = [e[2] for e in dash.job_action_entries(row, 0)]
            self.assertNotIn("_action_move_to_queue", methods, row["kind"])

    def test_chain_rows_offered_park_chain(self):
        for row in (
            {"kind": dash.ROW_CHAIN_STEP, "id": "s1", "state": "working"},
            {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:x", "name": "x",
             "step_ids": [], "all_done": False, "state": "", "expanded": True,
             "step_count": 0, "total": 0, "summary": "", "pending_count": 0},
        ):
            labels = [e[0] for e in dash.job_action_entries(row, 0)]
            self.assertIn("Park chain in a queue…", labels, row["kind"])

    def test_help_line_for_q(self):
        lines = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "park in a queue")
        q = [ln for ln in lines if ln[0] == "key" and ln[1] == "Q"]
        self.assertEqual(len(q), 1)
        text = " ".join(str(x) for x in q[0][2:])
        for words in ("every selected job", "behind any running job",
                      "no question asked", "stopped or stale"):
            self.assertIn(words, text)
        self.assertNotIn("asks before pausing", text)
        parked = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "parked row")
        keys = [ln[1] for ln in parked if ln[0] == "key"]
        self.assertIn("Enter / → / v (on a parked row)", keys)
        self.assertIn("x (on a parked row)", keys)

    def test_footer_hint(self):
        d = self.d
        d.searching = False
        d.tab = dash.TAB_JOBS
        d.goto(dash.ROW_JOB, id="j1")
        foot = d._footer_text(400)
        self.assertIn("Q=park in queue", foot)
        self.assertNotIn("Q=to queue", foot)

    def test_old_modal_and_refusal_are_gone(self):
        import inspect
        src = inspect.getsource(dash.Dashboard._action_move_to_queue)
        src += inspect.getsource(dash.Dashboard._move_to_queue_rows)
        self.assertNotIn("Pause this job and move it to the queue?", src)
        self.assertNotIn("Move one job at a time", src)
        self.assertNotIn("pause_tree", src)
        self.assertNotIn("hold_job_in_queue", src)


if __name__ == "__main__":
    unittest.main()
