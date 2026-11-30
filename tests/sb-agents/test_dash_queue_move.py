#!/usr/bin/env python3
"""Unit tests for the dashboard's "Move to a queue…" action (Q,
Dashboard._action_move_to_queue in scripts/sb-agents-dash.py): a running or
paused job is frozen and put at the end of another queue as a held step, and
the steps queued behind it come along.

Plan: docs/todos/todo-agents-queue-move-job.md (step 3).

Run directly:  python3 tests/sb-agents/test_dash_queue_move.py

Nothing here signals a real process or reads ~/.claude/jobs: every test uses
a temp jobs dir, and pause_tree / resume_tree / job_paused /
read_process_table / read_roster are mocked.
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
    """The plan's worked example before the move. Queue A: j1 (root,
    running) → q2. Queue B: j3 (root, running) → q4."""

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
        self.pause = mock.Mock(return_value=2)
        self.resume = mock.Mock(return_value=2)
        self.paused = mock.Mock(return_value=True)
        for target, value in (
            ("pause_tree", self.pause), ("resume_tree", self.resume),
            ("job_paused", self.paused),
            # Empty, so the dashboard's live-map thread has nothing to parse;
            # the watcher part of the worked example swaps in HELD_PROCS.
            ("read_process_table", mock.Mock(return_value=({}, {}))),
            ("read_roster", mock.Mock(return_value={"j3": 50})),
            ("devin_lock_pid", mock.Mock(return_value=None)),
        ):
            p = mock.patch.object(helper, target, value)
            p.start()
            self.addCleanup(p.stop)
        d = self.d
        d._original_prompt_for_row = lambda row: ""
        d.confirms = []

        def confirm(title, items, **k):
            d.confirms.append((title, items))
            return self.answer

        self.answer = True
        d._confirm = confirm
        d.picks = []

        def pick(title, items, label, haystack, **k):
            d.picks.append((title, [label(t) for t in items], items))
            return next((t for t in items if t["root"] == self.pick_root), None)

        self.pick_root = "j1"
        d._fuzzy_pick = pick
        d.reload()

    def live(self, jid, paused=False, pid=50, backend="claude"):
        """Mark the job's row as a live process (the test has no ps)."""
        for r in self.d.rows:
            if r["id"] == jid and r["kind"] in dash.JOB_ROW_KINDS:
                r.update(alive=True, pid=pid, backend=backend,
                         state="paused" if paused else "working",
                         paused=paused)
                return r
        raise AssertionError(f"no job row {jid}")

    def move(self, jid="j3", **kw):
        self.live(jid, **kw)
        self.d.goto(dash.ROW_JOB, id=jid)
        self.d._action_move_to_queue()

    def by_id(self):
        return {e["id"]: e for e in self.queue()}

    def held_entry(self):
        held = [e for e in self.queue() if helper.entry_is_held(e)]
        self.assertEqual(len(held), 1, self.queue())
        return held[0]

    def assert_unchanged(self):
        self.assertEqual(
            [(e["id"], e["after"]) for e in self.queue()],
            [("q2", ["j1"]), ("q4", ["j3"])],
        )


# ── Refusals ─────────────────────────────────────────────────────────────

class RefusalTests(MoveBase):
    def run_on(self, row):
        d = self.d
        d.rows = [row]
        d.cursor = 0
        d._action_move_to_queue()
        self.assertEqual(d.picks, [])
        self.pause.assert_not_called()
        self.assert_unchanged()
        return d.flash_msg

    def test_held_row(self):
        msg = self.run_on({"kind": dash.ROW_QUEUED, "id": "queued:h", "held": True})
        self.assertEqual(msg, "Already in a queue — x takes it out first")

    def test_queued_row(self):
        msg = self.run_on({"kind": dash.ROW_QUEUED, "id": "queued:q2"})
        self.assertEqual(msg, "Queued job is not running yet")

    def test_chain_step(self):
        msg = self.run_on({"kind": dash.ROW_CHAIN_STEP, "id": "s1", "alive": True,
                           "pid": 50})
        self.assertEqual(msg, "A chain step can't be moved to a queue")

    def test_chain_header(self):
        msg = self.run_on({"kind": dash.ROW_CHAIN_HEADER, "id": "chain:x"})
        self.assertEqual(msg, "A chain step can't be moved to a queue")

    def test_finished_job(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": "j2", "state": "done",
                           "alive": False, "pid": None})
        self.assertEqual(msg, "Only a running or paused job can be moved to a queue")

    def test_other_row_kinds(self):
        msg = self.run_on({"kind": dash.ROW_QUEUE_HEADER, "id": "queuehdr:j1"})
        self.assertEqual(msg, dash.MOVE_NOT_LIVE_MSG)

    def test_pending_launch_row(self):
        msg = self.run_on({"kind": dash.ROW_JOB, "id": dash.PENDING_PREFIX + "x",
                           "alive": True, "pid": 5})
        self.assertEqual(msg, dash.MOVE_NOT_LIVE_MSG)

    def test_two_jobs_selected(self):
        d = self.d
        self.live("j3")
        self.live("j1")
        d.selected = {"j1", "j3"}
        d._action_move_to_queue()
        self.assertEqual(d.flash_msg, "Move one job at a time")
        self.assertEqual(d.picks, [])
        self.assert_unchanged()

    def test_one_selected_job_is_used_over_the_cursor(self):
        d = self.d
        self.live("j3")
        d.goto(dash.ROW_JOB, id="j2")
        d.selected = {"j3"}
        d._action_move_to_queue()
        self.assertEqual(self.held_entry()["job_id"], "j3")
        self.assertEqual(d.selected, set())

    def test_devin_session_with_pid_is_live(self):
        r = self.live("j3", backend="devin")
        r["alive"] = None
        self.d.goto(dash.ROW_JOB, id="j3")
        self.d._action_move_to_queue()
        e = self.held_entry()
        self.assertEqual((e["job_id"], e["backend"]), ("j3", "devin"))


# ── Targets and picker ───────────────────────────────────────────────────

class TargetTests(MoveBase):
    def test_no_other_queue(self):
        helper.write_queue(self.jobs_dir, [entry("q4", after="j3")])
        self.d.reload()
        self.move()
        self.assertEqual(self.d.flash_msg, "No other queue to move it to")
        self.assertEqual(self.d.picks, [])
        self.pause.assert_not_called()

    def test_queue_with_unknown_root_is_left_out(self):
        helper.write_queue(self.jobs_dir, [
            entry("q4", after="j3"), entry("g1", after="ghost"),
        ])
        self.d.reload()
        self.move()
        self.assertEqual(self.d.flash_msg, "No other queue to move it to")

    def test_targets_list_queues_by_root_with_names_and_counts(self):
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1", name="Job 2"),
            entry("q5", after="queued:q2", name="Job 5"),
            entry("q4", after="j3", name="Job 4"),
            entry("q6", after="j2", name="Job 6"),
        ])
        d = self.d
        d.queue_names = {"j2": "Nightly"}
        d.reload()
        targets = d._move_targets("j3")
        self.assertEqual(
            [(t["root"], t["name"], t["root_name"], t["steps"]) for t in targets],
            [("j1", "Job 2", "Job j1", 2), ("j2", "Nightly", "Job j2", 1)],
        )

    def test_picker_lines(self):
        self.answer = False
        self.move()
        [(title, lines, items)] = self.d.picks
        self.assertIn("Job j3", title)
        self.assertEqual([t["root"] for t in items], ["j1"])
        self.assertIn("Job 2", lines[0])
        self.assertIn("Job j1", lines[0])
        self.assertIn("(1 step)", lines[0])

    def test_picker_cancelled_changes_nothing(self):
        self.pick_root = None
        self.move()
        self.assertEqual(self.d.confirms, [])
        self.pause.assert_not_called()
        self.resume.assert_not_called()
        self.assert_unchanged()


# ── Pause, write, undo ───────────────────────────────────────────────────

class PauseAndWriteTests(MoveBase):
    def test_running_job_confirm_no_changes_nothing(self):
        self.answer = False
        self.move()
        [(title, items)] = self.d.confirms
        self.assertEqual(title, "Pause this job and move it to the queue?")
        self.assertEqual(items, ["Job j3", "→ Job 2",
                                 "It stays paused until the queue reaches it."])
        self.pause.assert_not_called()
        self.resume.assert_not_called()
        self.assert_unchanged()

    def test_running_job_yes_pauses_then_writes(self):
        seen = []

        def pause(*a):
            seen.append([e["id"] for e in self.queue()])
            return 2

        self.pause.side_effect = pause
        self.move()
        # The queue had no held entry yet when the job was paused.
        self.assertEqual(seen, [["q2", "q4"]])
        self.pause.assert_called_once_with("claude", 50, {}, {})
        self.paused.assert_called()
        e = self.held_entry()
        self.assertEqual(
            (e["job_id"], e["after"], e["name"], e["backend"], e["prompt"]),
            ("j3", ["queued:q2"], "Job j3", "claude", "Do the j3 thing"),
        )
        self.resume.assert_not_called()

    def test_pause_not_confirmed_by_ps_is_not_moved(self):
        self.paused.return_value = False
        self.move()
        self.assertEqual(self.d.flash_msg, "Could not pause the job — not moved")
        self.assert_unchanged()

    def test_pause_signalled_nothing_is_not_moved(self):
        self.pause.return_value = 0
        self.move()
        self.assertEqual(self.d.flash_msg, "Could not pause the job — not moved")
        self.assert_unchanged()

    def test_already_paused_job_skips_the_modal(self):
        self.move(paused=True)
        self.assertEqual(self.d.confirms, [])
        self.pause.assert_not_called()
        self.assertEqual(self.held_entry()["job_id"], "j3")

    def test_write_error_after_pause_resumes_the_job(self):
        with mock.patch.object(helper, "hold_job_in_queue",
                               return_value=(None, "boom")):
            self.move()
        self.pause.assert_called_once()
        self.resume.assert_called_once_with("claude", 50, {}, {})
        self.assertEqual(self.d.flash_msg, "Not moved: boom")
        self.assert_unchanged()

    def test_oserror_after_pause_resumes_the_job(self):
        with mock.patch.object(helper, "hold_job_in_queue",
                               side_effect=OSError("disk full")):
            self.move()
        self.resume.assert_called_once()
        self.assertIn("disk full", self.d.flash_msg)

    def test_write_error_on_already_paused_job_leaves_it_paused(self):
        with mock.patch.object(helper, "hold_job_in_queue",
                               return_value=(None, "boom")):
            self.move(paused=True)
        self.resume.assert_not_called()
        self.assertEqual(self.d.flash_msg, "Not moved: boom")

    def test_group_of_target_root_is_used(self):
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j1"]},
        ])
        self.d.reload()
        self.move()
        self.assertEqual(self.held_entry()["group_id"], "g1")

    def test_prompt_falls_back_to_transcript_then_name(self):
        self.d._original_prompt_for_row = lambda row: "From the transcript"
        self.move()
        self.assertEqual(self.held_entry()["prompt"], "From the transcript")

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


# ── The worked example ───────────────────────────────────────────────────

class WorkedExampleTests(MoveBase):
    def test_move_then_rows_then_watcher(self):
        d = self.d
        self.move()
        e = self.held_entry()
        hid = e["id"]
        # Data: the held entry waits behind q2; q4 follows the held job.
        self.assertEqual(e["after"], ["queued:q2"])
        self.assertEqual(e["job_id"], "j3")
        self.assertEqual(self.by_id()["q4"]["after"], [f"queued:{hid}"])
        # Rows: one queue in order j1, q2, j3 (held), q4.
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
                         "Moved to queue Job 2: Job j3 (+1 queued step)")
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

        helper.read_process_table.return_value = tq.HELD_PROCS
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

    def test_job_with_no_steps(self):
        helper.write_queue(self.jobs_dir, [entry("q2", after="j1", name="Job 2")])
        write_state(self.jobs_dir, "j4", name="Job j4", state="working")
        self.d.reload()
        self.move("j4")
        self.assertEqual(self.d.flash_msg, "Moved to queue Job 2: Job j4")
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
                         "Moved to queue Queue A: Job j3 (+1 queued step)")

    def test_other_collapsed_queues_kept(self):
        d = self.d
        helper.write_queue(self.jobs_dir, self.queue() + [entry("q6", after="j2")])
        d.collapsed_queues = {"j2"}
        d.reload()
        self.move()
        self.assertEqual(d.collapsed_queues, {"j2"})


# ── Wiring: key, menus, help ─────────────────────────────────────────────

class WiringTests(MoveBase):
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
        self.assertEqual(entries[at + 1],
                         ("Move to a queue…", "Q", "_action_move_to_queue", ()))
        member = {"kind": dash.ROW_JOBGROUP_MEMBER, "id": "j1", "state": "working"}
        self.assertIn("_action_move_to_queue",
                      [e[2] for e in dash.job_action_entries(member, 0)])

    def test_multi_select_menu_entry_after_pause(self):
        row = {"kind": dash.ROW_JOB, "id": "j1"}
        entries = dash.job_action_entries(row, 2)
        at = [e[0] for e in entries].index("Pause / resume")
        self.assertEqual(entries[at + 1],
                         ("Move to a queue…", "Q", "_action_move_to_queue", ()))

    def test_not_offered_where_it_is_refused(self):
        for row in (
            {"kind": dash.ROW_QUEUED, "id": "queued:h", "held": True},
            {"kind": dash.ROW_QUEUED, "id": "queued:q"},
            {"kind": dash.ROW_CHAIN_STEP, "id": "s1", "state": "working"},
            {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:x", "name": "x"},
        ):
            methods = [e[2] for e in dash.job_action_entries(row, 0)]
            self.assertNotIn("_action_move_to_queue", methods, row["kind"])

    def test_help_lists_q(self):
        lines = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "move to a queue")
        self.assertIn("Q", [ln[1] for ln in lines if ln[0] == "key"])
        parked = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "parked row")
        keys = [ln[1] for ln in parked if ln[0] == "key"]
        self.assertIn("Enter / → / v (on a parked row)", keys)
        self.assertIn("x (on a parked row)", keys)

    def test_footer_hint(self):
        d = self.d
        d.searching = False
        d.tab = dash.TAB_JOBS
        d.goto(dash.ROW_JOB, id="j1")
        self.assertIn("Q=to queue", d._footer_text(200))


if __name__ == "__main__":
    unittest.main()
