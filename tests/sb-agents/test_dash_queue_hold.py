#!/usr/bin/env python3
"""Unit tests for held jobs in the dashboard (scripts/sb-agents-dash.py): a
live job frozen as a queue step (a queue.json entry with "job_id") shows only
as its row inside the queue, and the keys that would resume, stop or edit it
are refused. The helper side is in test_dash_queue.py.

Plan: docs/todos/todo-agents-queue-move-job.md (step 2).

Run directly:  python3 tests/sb-agents/test_dash_queue_hold.py

Nothing here signals a real process or reads ~/.claude/jobs: every test uses
a temp jobs dir, and pause_tree / resume_tree / read_process_table are mocked.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS_DIR.parent.parent / "scripts"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Reuse the queue tests' temp-dir dashboard (RealDash, DashBase, entry, ...)
# and the very same dash module they loaded.
tq = _load("test_dash_queue", TESTS_DIR / "test_dash_queue.py")
dash = tq.dash
helper = tq.helper
entry = tq.entry
write_state = tq.write_state


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


def held(qid="h3", after="queued:q2", job_id="j3", **kw):
    return entry(qid, after=after, job_id=job_id, **kw)


class HeldDashBase(tq.DashBase):
    """The plan's worked example after the move: queue A is j1 → q2 → j3
    (held as h3) → q4. j3 is a live job with its own session."""

    def setUp(self):
        super().setUp()
        write_state(self.jobs_dir, "j3", name="Job j3", state="working",
                    sessionId="sess-j3", cwd=os.getcwd(), intent="Do the j3 thing",
                    createdAt="2026-01-01T03:00:00Z",
                    updatedAt="2026-01-01T03:00:00Z")
        helper.write_queue(self.jobs_dir, [
            entry("q2", after="j1"),
            held("h3", name="Job j3", prompt="Do the j3 thing"),
            entry("q4", after="queued:h3"),
        ])
        # No real signals, whatever a test does.
        for name in ("pause_tree", "resume_tree"):
            p = mock.patch.object(helper, name, return_value=0)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        p = mock.patch.object(helper, "read_process_table", return_value=({}, {}))
        p.start()
        self.addCleanup(p.stop)
        self.d.reload()

    def goto_held(self):
        self.d.goto(dash.ROW_QUEUED, qid="h3")
        return self.d.rows[self.d.cursor]


# ── Rows ─────────────────────────────────────────────────────────────────

class HeldRowsTests(HeldDashBase):
    def job_row_ids(self):
        return [r["id"] for r in self.d.rows if r["kind"] in dash.JOB_ROW_KINDS]

    def test_held_job_has_no_normal_row(self):
        self.assertNotIn("j3", self.job_row_ids())
        self.assertIn("j1", self.job_row_ids())

    def test_hidden_in_every_grouping_mode(self):
        d = self.d
        for mode in ("none", "chain", "category", "state", "date"):
            d.group_idx = dash.GROUP_MODES.index(mode)
            d._rebuild_rows()
            self.assertNotIn("j3", self.job_row_ids(), mode)
            held_rows = [r for r in d.rows if r.get("held")]
            self.assertEqual([r["qid"] for r in held_rows], ["h3"], mode)

    def test_hidden_inside_a_job_group(self):
        helper.write_groups(self.jobs_dir, [
            {"id": "g1", "name": "G", "created": "t", "jobs": ["j2", "j3"]},
        ])
        d = self.d
        d.expanded_groups = {"g1"}
        d.reload()
        members = [r["id"] for r in d.rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]
        self.assertIn("j2", members)
        self.assertNotIn("j3", members)
        self.assertNotIn("j3", self.job_row_ids())

    def test_hidden_as_a_chain_step(self):
        write_state(self.jobs_dir, "j3", name="[chain:Build] step 2/3: thing",
                    state="working", sessionId="sess-j3")
        d = self.d
        d.group_idx = dash.GROUP_MODES.index("chain")
        d.expanded_chains = {"Build"}
        d.reload()
        self.assertNotIn("j3", [r["id"] for r in d.rows
                                if r["kind"] != dash.ROW_QUEUED])

    def test_one_queue_in_order(self):
        d = self.d
        ids = d.ids()
        start = ids.index("queuehdr:j1")
        self.assertEqual(
            ids[start:start + 5],
            ["queuehdr:j1", "j1", "queued:q2", "queued:h3", "queued:q4"],
        )
        headers = [r for r in d.rows if r["kind"] == dash.ROW_QUEUE_HEADER]
        self.assertEqual([h["parent_id"] for h in headers], ["j1"])

    def test_held_row_state_flag_and_job_fields(self):
        row = self.goto_held()
        self.assertEqual(row["state"], "held")
        self.assertTrue(row["held"])
        self.assertEqual(row["job_id"], "j3")
        self.assertFalse(row["paused"])
        self.assertEqual(row["session_id"], "sess-j3")
        self.assertEqual(row["cwd"], os.getcwd())
        self.assertEqual(row["backend"], "claude")
        self.assertEqual(row["intent"], "Do the j3 thing")
        self.assertIn("pid", row)
        self.assertIn("alive", row)

    def test_held_job_from_another_project_keeps_its_fields(self):
        write_state(self.jobs_dir, "j3", name="Job j3", state="working",
                    sessionId="sess-j3", cwd="/elsewhere/j3")
        d = self.d
        d.reload()
        row = self.goto_held()
        self.assertEqual((row["session_id"], row["cwd"]), ("sess-j3", "/elsewhere/j3"))
        self.assertNotIn("j3", self.job_row_ids())

    def test_held_row_failed_when_entry_has_error(self):
        q = self.queue()
        for e in q:
            if e["id"] == "h3":
                e["error"] = "held job is no longer running"
        helper.write_queue(self.jobs_dir, q)
        self.d.reload()
        row = self.goto_held()
        self.assertEqual(row["state"], "failed")
        self.assertTrue(row["held"])

    def test_other_rows_not_held(self):
        rows = {r["id"]: r for r in self.d.rows}
        self.assertNotIn("held", rows["queued:q2"])
        self.assertEqual(rows["queued:q4"]["state"], "queued")

    def test_title_count_excludes_held_job(self):
        # j1, j2, j3 are on disk; j3 is held.
        self.assertEqual(self.d.total_jobs, 2)

    def test_state_colour(self):
        # Held rows never reach a sort (the job is dropped before sorting and
        # queued rows are not sorted), so STATE_ORDER does not list "held".
        self.assertEqual(dash.STATE_COLORS["held"], dash.STATE_COLORS["paused"])


class HeldRowPureTests(unittest.TestCase):
    """prepare_rows / queued_row / plain output without a dashboard."""

    def raw_job(self, jid, **kw):
        return {"_id": jid, "name": f"Job {jid}", "state": "working",
                "createdAt": "2026-01-01T01:00:00Z",
                "updatedAt": "2026-01-01T01:00:00Z", **kw}

    def test_copies_pid_and_alive_from_the_enriched_job(self):
        jobs = [self.raw_job("j1"), self.raw_job("j3", sessionId="s3", cwd="/w",
                                                 backend="devin", _pid=50)]
        activity = {"j3": {"last_output": None, "run_secs": None, "level": "",
                           "bg_active": 0, "alive": True, "pid": 50,
                           "paused": True}}
        rows = dash.prepare_rows(
            jobs, {}, set(), queue=[held("h3", after="j1")],
            activity_map=activity,
        )
        row = next(r for r in rows if r.get("held"))
        self.assertEqual((row["pid"], row["alive"], row["backend"],
                          row["session_id"], row["cwd"]),
                         (50, True, "devin", "s3", "/w"))
        self.assertNotIn("j3", [r["id"] for r in rows])

    def test_unknown_job_still_renders(self):
        rows = dash.prepare_rows(
            [self.raw_job("j1")], {}, set(),
            queue=[held("h3", after="j1", job_id="gone", name="Lost job")],
        )
        row = next(r for r in rows if r.get("kind") == dash.ROW_QUEUED)
        self.assertEqual((row["state"], row["held"], row["job_id"]),
                         ("held", True, "gone"))
        self.assertEqual(row["bare_name"], "Lost job")
        self.assertNotIn("session_id", row)

    def test_queued_row_from_raw_job(self):
        row = dash.queued_row(
            held("h3", after="j1"),
            job=self.raw_job("j3", sessionId="s3", cwd="/w", _pid=7),
        )
        self.assertEqual((row["session_id"], row["cwd"], row["pid"]),
                         ("s3", "/w", 7))

    def test_plain_render_shows_held(self):
        rows = dash.prepare_rows(
            [self.raw_job("j1"), self.raw_job("j3")], {}, set(),
            queue=[held("h3", after="j1", name="Held one")],
        )
        row = next(r for r in rows if r.get("held"))
        line = dash.format_row_plain(row)
        self.assertIn("held", line)
        self.assertIn("Held one", line)

    def test_queue_editor_node(self):
        queue = [entry("q2", after="j1"), held("h3"), entry("q4", after="queued:h3")]
        nodes = dash.chain_tree_nodes("j1", "Job j1", "working", queue)
        node = next(n for n in nodes if n["qid"] == "h3")
        self.assertEqual((node["state"], node["held"], node["job_id"]),
                         ("held", True, "j3"))
        self.assertFalse(node["paused"])
        self.assertIn("held", dash.chain_node_line(node))
        other = next(n for n in nodes if n["qid"] == "q4")
        self.assertFalse(other["held"])
        self.assertEqual(other["state"], "queued")


class RenderCliTests(unittest.TestCase):
    """--render and --open against a temp jobs dir (subprocess, no TTY)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.jobs_dir = self.tmp / "jobs"
        self.jobs_dir.mkdir()
        for jid in ("j1", "j3"):
            write_state(self.jobs_dir, jid, name=f"Job {jid}", state="working")
        helper.write_queue(self.jobs_dir, [held("h3", after="j1", name="Job j3")])
        self.env = {
            **os.environ,
            "SB_AGENTS_DASH_PREFS": str(self.tmp / "prefs.json"),
            "SB_AGENTS_PANEL": "0",
        }
        self.env.pop("SB_AGENTS_PANEL_HOST", None)

    def run_dash(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"),
             "--jobs-dir", str(self.jobs_dir), *args],
            capture_output=True, text=True, env=self.env, stdin=subprocess.DEVNULL,
            timeout=60,
        )

    def test_render_shows_job_once_as_held(self):
        out = self.run_dash("--render").stdout
        lines = [l for l in out.splitlines() if "Job j3" in l and "▾" not in l]
        self.assertEqual(len(lines), 1, out)
        self.assertIn("held", lines[0])

    def test_render_json_marks_held(self):
        rows = json.loads(self.run_dash("--render-json").stdout)
        self.assertNotIn("j3", [r["id"] for r in rows])
        [h] = [r for r in rows if r.get("held")]
        self.assertEqual((h["job_id"], h["state"]), ("j3", "held"))

    def test_open_held_job_does_not_hand_off(self):
        resume = self.tmp / "resume"
        res = self.run_dash("--open", "j3", "--resume-file", str(resume))
        self.assertNotEqual(res.returncode, dash.Dashboard.EXIT_HANDOFF)
        self.assertFalse(resume.exists() and resume.read_text().strip())


# ── Guards ───────────────────────────────────────────────────────────────

class HeldGuardTests(HeldDashBase):
    def setUp(self):
        super().setUp()
        self.asked = []

        def confirm(question, items=(), **kw):
            self.asked.append((question, list(items)))
            return True

        self.d._confirm = confirm
        self.goto_held()

    def entry(self, qid):
        return next(e for e in self.queue() if e["id"] == qid)

    def test_enter_resumes_ahead_of_the_queue(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               return_value=("j3", "")) as launch:
            d._enter_job()
        self.assertEqual(self.asked[0][0],
                         "Resume this held job now, ahead of the queue?")
        self.assertEqual(launch.call_args[0][0]["job_id"], "j3")
        self.assertEqual(self.entry("q4")["after"], ["j3"])
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertEqual(d.rows[d.cursor]["id"], "j3")
        self.assertEqual(d.flash_msg, "Resumed: Job j3")

    def test_enter_resume_failure_marks_the_step_failed(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               return_value=("", "held job is no longer running")):
            d._enter_job()
        self.assertEqual(self.entry("h3")["error"], "held job is no longer running")
        self.assertTrue(d.flash_msg.startswith("Launch failed"))

    def test_enter_declined_keeps_it_held(self):
        self.d._confirm = lambda *a, **k: False
        with mock.patch.object(helper, "launch_queued") as launch:
            self.d._enter_job()
        launch.assert_not_called()
        self.assertIn("h3", [e["id"] for e in self.queue()])

    def test_x_takes_it_out_and_selects_the_job(self):
        d = self.d
        d._action_kill()
        self.assertEqual(
            self.asked[0][0],
            "Take this job out of the queue? It stays paused — Z resumes it",
        )
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        # Steps behind it wait on what it waited on.
        self.assertEqual(self.entry("q4")["after"], ["queued:q2"])
        self.assertEqual(d.rows[d.cursor]["id"], "j3")
        self.resume_tree.assert_not_called()

    def test_x_in_queue_editor_takes_it_out(self):
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        self.d._queue_editor_key(ord("x"), node, node["id"])
        self.assertIn("Take this job out", self.asked[0][0])

    def test_x_on_queue_header_mentions_held_jobs(self):
        d = self.d
        d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")
        d._action_kill()
        question, items = self.asked[0]
        self.assertIn("Delete 1 queue(s)", question)
        self.assertIn("1 held job(s) stay paused", items)
        self.assertEqual(self.queue(), [])

    def test_x_on_queue_header_without_held_jobs(self):
        helper.write_queue(self.jobs_dir, [entry("q2", after="j1")])
        d = self.d
        d.reload()
        d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")
        d._action_kill()
        self.assertFalse(any("held" in i for i in self.asked[0][1]))

    def test_z_refuses(self):
        self.d._action_pause()
        self.assertEqual(self.d.flash_msg, dash.HELD_ROW_MSG)
        self.pause_tree.assert_not_called()
        self.resume_tree.assert_not_called()

    def test_p_refuses(self):
        self.d._action_pin()
        self.assertEqual(self.d.flash_msg, dash.HELD_PAUSE_MSG)
        self.assertFalse(self.entry("h3").get("paused"))

    def test_p_skips_held_in_a_mixed_selection(self):
        d = self.d
        d.selected = {"queued:h3", "queued:q2"}
        d._action_pin()
        self.assertTrue(self.entry("q2").get("paused"))
        self.assertFalse(self.entry("h3").get("paused"))
        self.assertIn("Paused 1", d.flash_msg)

    def test_k_refuses(self):
        with mock.patch.object(dash.subprocess, "run") as run:
            self.d._action_stop()
        run.assert_not_called()
        self.assertEqual(self.d.flash_msg, dash.HELD_STOP_MSG)

    def test_edits_refused(self):
        d = self.d
        d._input_prompt = mock.Mock(return_value="new name")
        d._edit_text = mock.Mock(return_value="new prompt")
        d._action_pick_job_model_effort = mock.Mock(return_value=("m", "e"))
        for action in (d._action_rename, d._action_queued_backend,
                       d._action_queued_model_effort):
            d.flash_msg = ""
            action()
            self.assertEqual(d.flash_msg, dash.HELD_EDIT_MSG, action.__name__)
        d._input_prompt.assert_not_called()
        d._edit_text.assert_not_called()
        d._action_pick_job_model_effort.assert_not_called()
        e = self.entry("h3")
        self.assertEqual((e["name"], e["backend"], e["prompt"]),
                         ("Job j3", "claude", "Do the j3 thing"))

    def test_edit_helpers_refuse_a_held_entry(self):
        d = self.d
        d._edit_text = mock.Mock()
        self.assertFalse(d._queued_edit_prompt(self.entry("h3")))
        self.assertFalse(d._queued_toggle_backend(self.entry("h3")))
        d._edit_text.assert_not_called()

    def test_queue_editor_edit_keys_refused(self):
        d = self.d
        d._input_prompt = mock.Mock()
        d._edit_text = mock.Mock()
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        for key, msg in (("e", dash.HELD_EDIT_MSG), ("i", dash.HELD_EDIT_MSG),
                         ("b", dash.HELD_EDIT_MSG), ("r", dash.HELD_EDIT_MSG),
                         ("p", dash.HELD_PAUSE_MSG)):
            d.flash_msg = ""
            d._queue_editor_key(ord(key), node, node["id"])
            self.assertEqual(d.flash_msg, msg, key)
        d._input_prompt.assert_not_called()
        d._edit_text.assert_not_called()
        e = self.entry("h3")
        self.assertFalse(e.get("paused"))
        self.assertEqual(e["backend"], "claude")

    def test_queue_editor_enter_resumes(self):
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        with mock.patch.object(helper, "launch_queued", return_value=("j3", "")):
            self.d._queue_editor_key(10, node, node["id"])
        self.assertIn("Resume this held job", self.asked[0][0])

    def test_v_peeks_the_transcript(self):
        d = self.d
        d._view_thread = mock.Mock()
        d._view_queued_prompt = mock.Mock()
        d._peek_job()
        d._view_queued_prompt.assert_not_called()
        row = d._view_thread.call_args[0][0]
        self.assertEqual((row["session_id"], row["backend"]), ("sess-j3", "claude"))

    def test_i_shows_the_original_prompt_read_only(self):
        d = self.d
        d._show_text_modal = mock.Mock()
        d._edit_text = mock.Mock()
        d._action_view_prompt()
        d._edit_text.assert_not_called()
        title, sections = d._show_text_modal.call_args[0][:2]
        self.assertIn("j3", title)
        self.assertEqual(sections[0], ("Original prompt", "Do the j3 thing"))

    def test_move_keys_work_on_the_entry(self):
        helper.enqueue(self.jobs_dir, entry("q5", after="queued:q2"))
        d = self.d
        d.reload()
        self.goto_held()
        d._action_move(1)
        sibs = [e["id"] for e in self.queue() if e["after"] == ["queued:q2"]]
        self.assertEqual(sibs, ["q5", "h3"])

    def test_space_selects_it(self):
        self.d._toggle_select()
        self.assertEqual(self.d.selected, {"queued:h3"})

    def test_a_queues_after_it(self):
        d = self.d
        d._edit_text = lambda *a, **k: "After the held one"
        d._action_queue_after()
        new = self.queue()[-1]
        self.assertEqual(new["after"], ["queued:h3"])
        self.assertNotIn("job_id", new)

    def test_open_refuses_the_held_row(self):
        d = self.d
        d._resume_rows = mock.Mock()
        d._open_in_claude(d.rows[d.cursor])
        d._resume_rows.assert_not_called()
        self.assertFalse(d.handoff_exit)
        self.assertEqual(d.flash_msg, dash.HELD_ROW_MSG)

    def test_open_refuses_the_held_job_id(self):
        # The --open <id> path inside the panel host builds a bare job row.
        d = self.d
        d._resume_rows = mock.Mock()
        d.resume_file = str(self.base / "resume")
        d._open_in_claude({"id": "j3", "kind": dash.ROW_JOB, "paused": True,
                           "pid": 50, "backend": "claude"})
        d._resume_rows.assert_not_called()
        self.assertFalse(d.handoff_exit)
        self.assertFalse(Path(d.resume_file).exists())
        self.assertEqual(d.flash_msg, dash.HELD_ROW_MSG)

    def test_menu_lists_only_what_works(self):
        row = self.d.rows[self.d.cursor]
        methods = [m for _, _, m, _ in dash.job_action_entries(row, 0)]
        for refused in ("_action_queued_model_effort", "_action_rename",
                        "_action_pin", "_action_queued_backend"):
            self.assertNotIn(refused, methods)
        for works in ("_enter_job", "_peek_job", "_action_view_prompt",
                      "_action_kill", "_action_move", "_action_queue_editor"):
            self.assertIn(works, methods)
        labels = [l for l, *_ in dash.job_action_entries(row, 0)]
        self.assertIn("Take out of the queue (stays paused)", labels)


if __name__ == "__main__":
    unittest.main()
