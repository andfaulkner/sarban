#!/usr/bin/env python3
"""Unit tests for parked jobs in the dashboard (scripts/sb-agents-dash.py): a
job parked as a queue step (a queue.json entry with "job_id"; the code calls
it "held") shows only as its row inside the queue, with state `parked` and the
job's own cells. Enter / → / v open its transcript, Ctrl-P resumes it now, x takes
it out, and the keys that would stop or edit it are refused. The helper side
is in test_dash_queue.py.

Plans: docs/todos/todo-agents-queue-move-job.md (step 2) and
docs/todos/todo-agents-queue-park.md (step 2).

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
        self.assertEqual(row["state"], "parked")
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
        # Parked rows never reach a sort (the job is dropped before sorting
        # and queued rows are not sorted), so STATE_ORDER does not list it.
        self.assertEqual(helper.STATE_PARKED, "parked")
        self.assertEqual(dash.STATE_COLORS["parked"], dash.C_MAGENTA)
        self.assertNotIn("held", dash.STATE_COLORS)
        others = {v for k, v in dash.STATE_COLORS.items() if k != "parked"}
        self.assertNotIn(dash.C_MAGENTA, others)

    def test_row_keeps_its_queue_id_kind_and_paused_flag(self):
        row = self.goto_held()
        self.assertEqual((row["id"], row["kind"], row["qid"]),
                         ("queued:h3", dash.ROW_QUEUED, "h3"))
        self.assertFalse(row["paused"])
        self.assertIn("job_paused", row)

    def test_row_has_the_jobs_own_fields(self):
        row = self.goto_held()
        self.assertEqual(row["created"], "2026-01-01T03:00:00Z")
        self.assertEqual(row["date_display"],
                         helper.format_date("2026-01-01T03:00:00Z"))
        self.assertEqual((row["name"], row["bare_name"]), ("Job j3", "Job j3"))
        self.assertEqual(row["raw_state"], "working")
        self.assertTrue(row["job_known"])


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

    def test_claude_codes_own_backend_value_does_not_reach_the_rows(self):
        """Claude Code writes "backend": "daemon" into every state.json."""
        jobs = [self.raw_job("j1", backend="daemon"),
                self.raw_job("j3", backend="daemon", sessionId="s3")]
        rows = dash.prepare_rows(
            jobs, {}, set(), queue=[held("h3", after="j1")])
        parked = next(r for r in rows if r.get("held"))
        head = next(r for r in rows if r["id"] == "j1")
        self.assertEqual((parked["backend"], head["backend"]), ("claude", "claude"))
        # From a raw job too (a parked job the screen has no row for).
        row = dict(parked, backend="claude")
        dash._copy_held_job_fields(row, jobs[1])
        self.assertEqual(row["backend"], "claude")

    def test_unknown_job_still_renders(self):
        rows = dash.prepare_rows(
            [self.raw_job("j1")], {}, set(),
            queue=[held("h3", after="j1", job_id="gone", name="Lost job")],
        )
        row = next(r for r in rows if r.get("kind") == dash.ROW_QUEUED)
        self.assertEqual((row["state"], row["held"], row["job_id"]),
                         ("parked", True, "gone"))
        self.assertEqual(row["bare_name"], "Lost job")
        self.assertNotIn("session_id", row)
        self.assertNotIn("job_known", row)
        # Drawn as a queued row: no job id, the entry's own date.
        line = dash.format_row_plain(row)
        self.assertNotIn("gone", line)
        self.assertIn("↳ parked", line)

    def test_queued_row_from_raw_job(self):
        row = dash.queued_row(
            held("h3", after="j1"),
            job=self.raw_job("j3", sessionId="s3", cwd="/w", _pid=7),
        )
        self.assertEqual((row["session_id"], row["cwd"], row["pid"]),
                         ("s3", "/w", 7))

    def test_plain_render_shows_parked(self):
        rows = dash.prepare_rows(
            [self.raw_job("j1"), self.raw_job("j3", name="[FIX] Parked one")],
            {}, set(), queue=[held("h3", after="j1", name="Entry name")],
        )
        row = next(r for r in rows if r.get("held"))
        line = dash.format_row_plain(row)
        self.assertIn("↳ parked", line)
        # The job's own name, not the entry's.
        self.assertIn("Parked one", line)
        self.assertNotIn("Entry name", line)

    def test_queue_editor_node(self):
        queue = [entry("q2", after="j1"), held("h3"), entry("q4", after="queued:h3")]
        nodes = dash.chain_tree_nodes("j1", "Job j1", "working", queue)
        node = next(n for n in nodes if n["qid"] == "h3")
        self.assertEqual((node["state"], node["held"], node["job_id"]),
                         ("parked", True, "j3"))
        self.assertFalse(node["paused"])
        self.assertIn("parked", dash.chain_node_line(node))
        other = next(n for n in nodes if n["qid"] == "q4")
        self.assertFalse(other["held"])
        self.assertEqual(other["state"], "queued")

    def test_queue_editor_node_of_a_paused_parked_job(self):
        queue = [held("h3", after="j1", paused=True)]
        node = dash.chain_tree_nodes("j1", "Job j1", "working", queue)[1]
        self.assertEqual((node["state"], node["held"], node["paused"]),
                         ("paused", True, True))
        failed = [held("h3", after="j1", paused=True, error="boom")]
        node = dash.chain_tree_nodes("j1", "Job j1", "working", failed)[1]
        self.assertEqual(node["state"], "failed")


class ParkedCellsTests(unittest.TestCase):
    """The parked row is drawn with the job's own cells (queued_row_parts,
    _plain_queued_row); a fresh queued row is drawn as before."""

    PR1 = "https://github.com/o/r/pull/1"
    PR2 = "https://github.com/o/r/pull/2"

    def rows(self, hidden_job_fields=False):
        jobs = [
            {"_id": "j1aaaaaa", "name": "Root job", "state": "working",
             "createdAt": "2026-01-01T01:00:00Z", "updatedAt": "2026-01-01T01:00:00Z"},
            {"_id": "j3bbbbbbcc", "name": "[FIX] Parked job", "state": "working",
             "sessionId": "s3", "cwd": "/w",
             "createdAt": "2025-11-29T22:40:00Z", "updatedAt": "2025-11-29T23:00:00Z"},
        ]
        activity = {"j3bbbbbbcc": {
            "last_output": None, "run_secs": 48 * 60, "level": "", "bg_active": 0,
            "alive": True, "pid": 50, "paused": True,
        }}
        rows = dash.prepare_rows(
            jobs, {"j3bbbbbbcc": {"done": True}}, {"j3bbbbbbcc"},
            queue=[
                held("h3", after="j1aaaaaa", job_id="j3bbbbbbcc", name="Entry name",
                     created="2026-01-02T00:00:00Z"),
                entry("q4", after="queued:h3", name="Fresh prompt",
                      created="2026-01-02T00:20:00Z"),
            ],
            activity_map=activity,
            mem_map={"j3bbbbbbcc": 430 * 1024},
            pr_links={"j3bbbbbbcc": [self.PR1, self.PR2]},
        )
        by_id = {r["id"]: r for r in rows}
        return by_id["queued:h3"], by_id["queued:q4"]

    def test_parked_row_fields_from_the_enriched_job(self):
        parked, _ = self.rows()
        self.assertEqual((parked["id"], parked["kind"], parked["paused"]),
                         ("queued:h3", dash.ROW_QUEUED, False))
        self.assertTrue(parked["job_paused"])
        self.assertEqual(parked["state"], "parked")
        self.assertEqual(parked["date_display"],
                         helper.format_date("2025-11-29T22:40:00Z"))
        self.assertEqual(parked["run"], "48m")
        self.assertEqual(parked["run_secs"], 48 * 60)
        self.assertEqual(parked["mem_kb"], 430 * 1024)
        self.assertEqual(parked["prs"], [self.PR1, self.PR2])
        self.assertTrue(parked["pinned"])
        self.assertTrue(parked["done"])
        self.assertEqual(parked["category"], "FIX")
        self.assertEqual(parked["name"], "[FIX] Parked job")
        self.assertEqual(parked["bare_name"], "Parked job")
        self.assertEqual(parked["created"], "2025-11-29T22:40:00Z")
        self.assertEqual(parked["raw_state"], "working")

    def test_plain_cells(self):
        parked, fresh = self.rows()
        line = dash.format_row_plain(parked)
        self.assertIn("j3bbbbbb ", line)
        self.assertIn("↳ parked", line)
        self.assertIn(helper.format_date("2025-11-29T22:40:00Z"), line)
        self.assertIn("48m", line)
        self.assertIn(parked["mem"], line)
        self.assertIn("▸ 2 PRs", line)
        self.assertIn("[FIX]", line)
        self.assertIn("Parked job", line)
        self.assertTrue(line.startswith("D "), line)   # done mark
        # The ↳ sits under the parent's State column, as for a fresh row.
        self.assertEqual(line.index("↳"), dash.format_row_plain(fresh).index("↳"))

    def test_curses_cells(self):
        parked, fresh = self.rows()
        (prefix, glyph, state_text, mid, cat_text, _group, label,
         _tail) = dash.queued_row_parts(parked, 200)
        self.assertIn("j3bbbbbb", prefix)
        self.assertIn("📌", prefix)
        self.assertIn(dash.DONE_GLYPH, prefix)
        self.assertIn(dash.icon_cell(dash.icon_for_tag("FIX")), prefix)
        self.assertEqual(glyph, dash.QUEUED_GLYPH + " ")
        self.assertEqual(state_text.strip(), "parked")
        self.assertIn(helper.format_date("2025-11-29T22:40:00Z"), mid)
        self.assertIn("48m", mid)
        self.assertIn(parked["mem"], mid)
        self.assertIn("▸ 2 PRs", mid)
        self.assertEqual(cat_text.strip(), "[FIX]")
        self.assertEqual(label, "Parked job")
        fparts = dash.queued_row_parts(fresh, 200)
        # Prefix alignment (↳ under the same column) still holds.
        self.assertEqual(dash.display_width(prefix), dash.display_width(fparts[0]))
        # Parked rows use the full mid (all job columns); fresh rows use
        # a compact mid (datetime + model + effort only), so the name
        # column does not align between the two.

    def test_fresh_queued_row_unchanged(self):
        _, fresh = self.rows()
        self.assertNotIn("job_known", fresh)
        self.assertEqual(dash._queued_shell(fresh), {
            "kind": dash.ROW_QUEUED, "id": " " * 8,
            "indent": dash.queued_col_indent(fresh),
            # In its queue's block: one line, two cells in.
            "pad": 0, "tree": (-2,), "shift": 2,
            "state": f"{dash.QUEUED_GLYPH} queued",
            "date_display": helper.format_date("2026-01-02T00:20:00Z"),
            "age": fresh["age"], "run": " ", "mem": " ", "prs": [],
            "category": "", "group_name": "", "pinned": False, "name": "",
            "_selected": False, "model": "", "effort": "",
        })
        prefix, glyph, state_text, mid, *_ = dash.queued_row_parts(fresh, 200)
        # Nothing but the line of its queue's block left of the ↳.
        self.assertEqual(prefix.strip(), dash.TREE_LINE)
        self.assertEqual(state_text.strip(), "queued")
        self.assertNotIn("PR", mid)
        self.assertNotIn("-", mid.replace(fresh["date_display"], ""))

    def test_hidden_columns_keep_the_prefix_alignment(self):
        parked, fresh = self.rows()
        hidden = {"id", "pin", "mem"}
        a = dash.queued_row_parts(parked, 200, hidden)
        b = dash.queued_row_parts(fresh, 200, hidden)
        self.assertNotIn("j3bbbbbb", a[0])
        # Prefix (↳) alignment still holds; mid width differs because
        # parked rows keep the full column set.
        self.assertEqual(
            dash.display_width(a[0]), dash.display_width(b[0]),
        )

    def test_parked_row_from_a_raw_job(self):
        row = dash.queued_row(
            held("h3", after="j1", name="Entry name", created="2026-01-02T00:00:00Z"),
            job={"_id": "j3", "name": "[OPS] Raw parked", "state": "stopped",
                 "createdAt": "2025-11-29T22:40:00Z",
                 "updatedAt": "2025-11-29T23:00:00Z", "sessionId": "s3"},
        )
        self.assertEqual((row["id"], row["kind"], row["paused"]),
                         ("queued:h3", dash.ROW_QUEUED, False))
        self.assertEqual(row["date_display"], helper.format_date("2025-11-29T22:40:00Z"))
        self.assertEqual(row["created"], "2025-11-29T22:40:00Z")
        self.assertEqual(row["raw_state"], "stopped")
        self.assertEqual((row["name"], row["bare_name"], row["category"]),
                         ("[OPS] Raw parked", "Raw parked", "OPS"))
        # What a raw job does not have stays as queued_row set it.
        self.assertEqual((row["run"], row["mem"], row["prs"]), ("", "", []))
        self.assertNotIn("job_paused", row)
        line = dash.format_row_plain(row)
        self.assertIn("j3 ", line)
        self.assertIn("↳ parked", line)

    def test_paused_flag_is_the_entrys(self):
        row = dash.queued_row(
            held("h3", after="j1", paused=True),
            job={"id": "j3", "name": "J", "paused": True, "session_id": "s"},
        )
        # p paused the entry: the queue will not resume it at its turn.
        self.assertTrue(row["paused"])
        self.assertTrue(row["job_paused"])
        self.assertEqual(row["state"], "paused")
        self.assertTrue(row["held"])
        self.assertIn("↳ paused", dash.format_row_plain(row))

    def test_a_frozen_process_alone_does_not_make_the_row_paused(self):
        # The job's process is frozen (SIGSTOP) while it is parked: that is
        # not the entry's pause flag, so the queue still resumes it.
        row = dash.queued_row(
            held("h3", after="j1"),
            job={"id": "j3", "name": "J", "paused": True, "session_id": "s"},
        )
        self.assertFalse(row["paused"])
        self.assertTrue(row["job_paused"])
        self.assertEqual(row["state"], "parked")

    def test_a_failed_paused_parked_row_shows_failed(self):
        row = dash.queued_row(held("h3", after="j1", paused=True, error="boom"))
        self.assertEqual(row["state"], "failed")

    def test_draw_colours_the_state_magenta(self):
        parked, fresh = self.rows()
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (40, 200)
        d._hidden_cols = lambda: set()
        d._show_group_column = lambda: False
        calls = []
        d._safe_addstr = lambda y, x, text, attr=0: calls.append((text, attr))
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8), \
                mock.patch.object(dash.Dashboard, "_hidden_cols", lambda self: set()):
            d._draw_row_body(0, 200, parked, False, False)
            parked_calls = list(calls)
            calls.clear()
            d._draw_row_body(0, 200, fresh, False, False)
            fresh_calls = list(calls)
        state_attr = next(a for t, a in parked_calls if t.strip() == "parked")
        self.assertEqual(state_attr & (0xff << 8), dash.C_MAGENTA << 8)
        # The job's middle cells draw like a job row (not dim); a fresh row's are dim.
        mid = next(a for t, a in parked_calls if "48m" in t)
        self.assertFalse(mid & dash.curses.A_DIM)
        fmid = next(a for t, a in fresh_calls
                    if fresh["date_display"] and fresh["date_display"] in t)
        self.assertTrue(fmid & (0xff << 8))


class RenderCliTests(unittest.TestCase):
    """--render and --open against a temp jobs dir (subprocess, no TTY)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.jobs_dir = self.tmp / "jobs"
        self.jobs_dir.mkdir()
        write_state(self.jobs_dir, "j1", name="Job j1", state="working")
        write_state(self.jobs_dir, "j3", name="Job j3", state="stopped",
                    createdAt="2025-06-01T08:00:00Z",
                    updatedAt="2025-06-01T09:00:00Z")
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

    def test_render_shows_job_once_as_parked(self):
        out = self.run_dash("--render").stdout
        lines = [l for l in out.splitlines() if "Job j3" in l and "▾" not in l]
        self.assertEqual(len(lines), 1, out)
        self.assertIn("↳ parked", lines[0])
        # The job's id and its own date, not the entry's.
        self.assertIn(" j3 ", lines[0])
        self.assertIn(helper.format_date("2025-06-01T08:00:00Z"), lines[0])

    def test_render_json_marks_parked(self):
        rows = json.loads(self.run_dash("--render-json").stdout)
        self.assertNotIn("j3", [r["id"] for r in rows])
        [h] = [r for r in rows if r.get("held")]
        self.assertEqual((h["job_id"], h["state"], h["id"]),
                         ("j3", "parked", "queued:h3"))
        self.assertEqual(h["created"], "2025-06-01T08:00:00Z")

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

    def assert_opens_transcript(self, key_action):
        d = self.d
        d._view_thread = mock.Mock()
        d._view_queued_prompt = mock.Mock()
        d._open_in_claude = mock.Mock()
        with mock.patch.object(helper, "launch_queued") as launch, \
                mock.patch.object(helper, "claim_queue_entry") as claim:
            key_action()
        launch.assert_not_called()
        claim.assert_not_called()
        d._open_in_claude.assert_not_called()
        d._view_queued_prompt.assert_not_called()
        self.assertEqual(self.asked, [])
        row = d._view_thread.call_args[0][0]
        self.assertEqual((row["id"], row["session_id"]), ("queued:h3", "sess-j3"))
        self.assertIn("h3", [e["id"] for e in self.queue()])
        self.pause_tree.assert_not_called()
        self.resume_tree.assert_not_called()

    def test_enter_opens_the_transcript_and_resumes_nothing(self):
        self.assert_opens_transcript(self.d._enter_job)

    def test_enter_and_right_arrow_keys_open_the_transcript(self):
        for key in (10, dash.curses.KEY_RIGHT):
            self.asked.clear()
            self.goto_held()
            self.assert_opens_transcript(lambda: self.d._handle_key(key))

    def test_v_key_opens_the_transcript(self):
        self.assert_opens_transcript(lambda: self.d._handle_key(ord("v")))

    def test_ctrl_p_resumes_ahead_of_the_queue(self):
        d = self.d
        d._show_working = mock.Mock()
        with mock.patch.object(helper, "launch_queued",
                               return_value=("j3", "")) as launch:
            d._action_pause()
        self.assertEqual(self.asked[0][0],
                         "Resume this parked job now, ahead of the queue?")
        self.assertEqual(self.asked[0][1], ["Job j3"])
        self.assertEqual(launch.call_args[0][0]["job_id"], "j3")
        self.assertEqual(self.entry("q4")["after"], ["j3"])
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertEqual(d.rows[d.cursor]["id"], "j3")
        self.assertEqual(d.flash_msg, "Resumed: Job j3")
        d._show_working.assert_called_once()
        self.assertIn("Resuming", d._show_working.call_args[0][0])
        self.pause_tree.assert_not_called()

    def test_ctrl_p_resume_failure_marks_the_step_failed(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               return_value=("", "could not resume the parked job")):
            d._action_pause()
        self.assertEqual(self.entry("h3")["error"], "could not resume the parked job")
        self.assertTrue(d.flash_msg.startswith("Resume failed"), d.flash_msg)
        row = d.rows[d.cursor]
        self.assertEqual((row["id"], row["state"]), ("queued:h3", "failed"))

    def test_ctrl_p_on_a_failed_parked_row_tries_again(self):
        q = self.queue()
        for e in q:
            if e["id"] == "h3":
                e["error"] = "could not resume the parked job"
        helper.write_queue(self.jobs_dir, q)
        d = self.d
        d.reload()
        self.goto_held()
        self.assertEqual(d.rows[d.cursor]["state"], "failed")
        with mock.patch.object(helper, "launch_queued",
                               return_value=("j3", "")) as launch:
            d._action_pause()
        launch.assert_called_once()
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertEqual(d.flash_msg, "Resumed: Job j3")

    def test_ctrl_p_declined_keeps_it_parked(self):
        self.d._confirm = lambda *a, **k: False
        with mock.patch.object(helper, "launch_queued") as launch:
            self.d._action_pause()
        launch.assert_not_called()
        self.assertIn("h3", [e["id"] for e in self.queue()])

    def test_ctrl_p_key_resumes_and_shift_z_does_nothing(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued",
                               return_value=("j3", "")) as launch:
            d._handle_key(ord("Z"))
            launch.assert_not_called()
            self.assertEqual(self.asked, [])
            self.assertIn("h3", [e["id"] for e in self.queue()])
            d._handle_key(16)
        launch.assert_called_once()
        self.assertEqual(d.flash_msg, "Resumed: Job j3")

    def test_ctrl_p_with_a_selection_skips_parked_rows(self):
        d = self.d
        d.selected = {"queued:h3"}
        with mock.patch.object(helper, "launch_queued") as launch:
            d._action_pause()
        launch.assert_not_called()
        self.assertEqual(self.asked, [])
        self.pause_tree.assert_not_called()
        self.resume_tree.assert_not_called()
        self.assertEqual(d.flash_msg, "No running jobs to pause")
        self.assertIn("h3", [e["id"] for e in self.queue()])

    def test_shift_x_takes_a_live_job_out_and_selects_it(self):
        d = self.d
        d.rows[d.cursor]["alive"] = True
        d._handle_key(ord("X"))
        self.assertEqual(
            self.asked[0][0],
            "Take this job out of the queue? It stays paused — Ctrl-P resumes it",
        )
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        # Steps behind it wait on what it waited on.
        self.assertEqual(self.entry("q4")["after"], ["queued:q2"])
        self.assertEqual(d.rows[d.cursor]["id"], "j3")
        self.assertEqual(d.flash_msg, "Taken out of the queue (still paused): Job j3")
        self.resume_tree.assert_not_called()

    def test_shift_x_takes_a_dead_job_out(self):
        d = self.d
        d.rows[d.cursor]["alive"] = False
        d._action_unqueue_paused()
        self.assertEqual(self.asked[0][0], "Take this job out of the queue?")
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertEqual(d.rows[d.cursor]["id"], "j3")
        self.assertEqual(d.flash_msg, "Taken out of the queue: Job j3")
        self.resume_tree.assert_not_called()

    def test_shift_x_declined_keeps_it_parked(self):
        self.d._confirm = lambda *a, **k: False
        self.d._action_unqueue_paused()
        self.assertIn("h3", [e["id"] for e in self.queue()])

    def test_held_row_alive_on_a_devin_session(self):
        d = self.d
        row = d.rows[d.cursor]
        row.update(backend="devin", alive=None, pid=77)
        self.assertTrue(d._held_row_alive(row))
        row.update(pid=None)
        self.assertFalse(d._held_row_alive(row))

    def test_shift_x_in_queue_editor_takes_it_out(self):
        d = self.d
        d.rows[d.cursor]["alive"] = True
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        # The stub has no job fields: the table row says whether it is alive.
        d._queue_editor_key(ord("X"), node, node["id"])
        self.assertEqual(
            self.asked[0][0],
            "Take this job out of the queue? It stays paused — Ctrl-P resumes it",
        )
        self.assertNotIn("h3", [e["id"] for e in self.queue()])

    def claude_calls(self, run):
        """The claude / devin commands run (a reload also runs git)."""
        return [c.args[0] for c in run.call_args_list
                if c.args and c.args[0][0] in ("claude", dash.DEVIN_BIN)]

    def test_x_deletes_a_live_parked_job(self):
        d = self.d
        d.rows[d.cursor].update(alive=True, pid=4242)
        with mock.patch.object(dash.subprocess, "run") as run:
            d._handle_key(ord("x"))
        question, items = self.asked[0]
        self.assertEqual(question, "Delete this parked job? (cannot undo)")
        self.assertEqual(items[0], "Job j3")
        self.assertIn("X takes it out of the queue", items[1])
        # Out of the queue, and the steps behind it wait on what it waited on.
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertEqual(self.entry("q4")["after"], ["queued:q2"])
        # A frozen process cannot act on a stop: it is let go first.
        self.resume_tree.assert_called_once()
        self.assertEqual(self.resume_tree.call_args[0][:2], ("claude", 4242))
        self.assertEqual(self.claude_calls(run),
                         [["claude", "stop", "j3"], ["claude", "rm", "j3"]])
        self.assertEqual(d.flash_msg, "Deleted parked job: Job j3")
        self.assertEqual(d.rows[d.cursor]["id"], "queued:q2")

    def test_x_deletes_a_dead_parked_job_without_a_signal(self):
        d = self.d
        d.rows[d.cursor].update(alive=False, pid=None, raw_state="stopped")
        with mock.patch.object(dash.subprocess, "run") as run:
            d._action_kill()
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.resume_tree.assert_not_called()
        self.assertEqual(self.claude_calls(run), [["claude", "rm", "j3"]])
        self.assertEqual(d.flash_msg, "Deleted parked job: Job j3")

    def test_x_declined_keeps_the_parked_job(self):
        self.d._confirm = lambda *a, **k: False
        with mock.patch.object(dash.subprocess, "run") as run:
            self.d._action_kill()
        self.assertEqual(self.claude_calls(run), [])
        self.assertIn("h3", [e["id"] for e in self.queue()])
        self.resume_tree.assert_not_called()

    def test_x_on_a_parked_devin_session_that_will_not_stop(self):
        d = self.d
        d.rows[d.cursor].update(backend="devin", alive=None, pid=77)
        with mock.patch.object(dash.subprocess, "run") as run, \
                mock.patch.object(helper, "stop_devin_session",
                                  return_value=False) as stop:
            d._action_kill()
        stop.assert_called_once_with(77)
        self.assertEqual(self.claude_calls(run), [])
        # It is out of the queue either way, and the message says so.
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertTrue(
            d.flash_msg.startswith("Taken out of the queue, but not deleted: j3"),
            d.flash_msg,
        )

    def test_x_in_queue_editor_deletes_the_job(self):
        d = self.d
        d.rows[d.cursor].update(alive=True, pid=4242)
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        # The stub has no job fields: the table row has the job's process.
        with mock.patch.object(dash.subprocess, "run") as run:
            d._queue_editor_key(ord("x"), node, node["id"])
        self.assertEqual(self.asked[0][0], "Delete this parked job? (cannot undo)")
        self.assertEqual(self.resume_tree.call_args[0][:2], ("claude", 4242))
        self.assertEqual(self.claude_calls(run),
                         [["claude", "stop", "j3"], ["claude", "rm", "j3"]])
        self.assertNotIn("h3", [e["id"] for e in self.queue()])

    def test_x_in_queue_editor_with_the_queue_folded(self):
        """A folded queue has no table row for the step: the roster and the
        process table say whether the job has a process to let go."""
        d = self.d
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        d.rows = [r for r in d.rows if r.get("id") != "queued:h3"]
        with mock.patch.object(dash.subprocess, "run") as run, \
                mock.patch.object(helper, "read_roster", return_value={"j3": 55}), \
                mock.patch.object(helper, "read_process_table", return_value=(
                    {55: {"ppid": 1, "rss": 0, "cpu": 0.0, "stopped": True,
                          "comm": "claude"}}, {})):
            job = d._parked_job_row(d._queued_stub(node))
            d._queue_editor_key(ord("x"), node, node["id"])
        self.assertEqual((job["id"], job["backend"], job["pid"], job["state"]),
                         ("j3", "claude", 55, "paused"))
        self.assertEqual(self.resume_tree.call_args[0][:2], ("claude", 55))
        self.assertEqual(self.claude_calls(run),
                         [["claude", "stop", "j3"], ["claude", "rm", "j3"]])

    def test_x_on_a_selection_deletes_the_parked_job_too(self):
        d = self.d
        d.rows[d.cursor].update(alive=True, pid=4242)
        d.selected = {"queued:h3", "queued:q4"}
        with mock.patch.object(dash.subprocess, "run") as run:
            d._action_kill()
        question, items = self.asked[0]
        self.assertEqual(question, "Delete 2 queued job(s)? (cannot undo)")
        self.assertIn("Job j3  (parked: the job is deleted)", items)
        self.assertEqual([e["id"] for e in self.queue()], ["q2"])
        self.assertEqual(self.claude_calls(run),
                         [["claude", "stop", "j3"], ["claude", "rm", "j3"]])
        self.assertEqual(d.flash_msg, "Deleted 2 queued job(s)")
        self.assertEqual(d.selected, set())

    def test_x_on_queue_header_mentions_held_jobs(self):
        d = self.d
        d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")
        d._action_kill()
        question, items = self.asked[0]
        self.assertIn("Delete 1 queue(s)", question)
        self.assertIn("1 parked job(s) stay paused", items)
        self.assertEqual(self.queue(), [])

    def test_x_on_queue_header_without_held_jobs(self):
        helper.write_queue(self.jobs_dir, [entry("q2", after="j1")])
        d = self.d
        d.reload()
        d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")
        d._action_kill()
        self.assertFalse(any("parked" in i for i in self.asked[0][1]))

    def test_p_pauses_a_parked_row(self):
        d = self.d
        d._action_pin()
        self.assertTrue(self.entry("h3").get("paused"))
        row = d.rows[d.cursor]
        self.assertEqual((row["id"], row["state"], row["paused"], row["held"]),
                         ("queued:h3", "paused", True, True))
        self.assertEqual(
            d.flash_msg,
            "Paused 1 — the queue will skip the parked job until p again",
        )
        # The entry is flagged; the job's process is not signalled.
        self.pause_tree.assert_not_called()
        self.resume_tree.assert_not_called()

    def test_p_again_lets_the_queue_resume_it(self):
        d = self.d
        d._action_pin()
        d._action_pin()
        self.assertNotIn("paused", self.entry("h3"))
        row = d.rows[d.cursor]
        self.assertEqual((row["id"], row["state"], row["paused"]),
                         ("queued:h3", "parked", False))
        self.assertEqual(
            d.flash_msg,
            "Unpaused 1 — the queue resumes the parked job at its turn",
        )
        # Still parked: nothing resumes the job itself.
        self.resume_tree.assert_not_called()

    def test_p_on_a_mixed_selection_pauses_both(self):
        d = self.d
        d.selected = {"queued:h3", "queued:q2"}
        d._action_pin()
        self.assertTrue(self.entry("q2").get("paused"))
        self.assertTrue(self.entry("h3").get("paused"))
        self.assertEqual(
            d.flash_msg,
            "Paused 2 — the queue will skip the parked job until p again",
        )

    def test_p_on_two_parked_rows_names_them_in_the_plural(self):
        write_state(self.jobs_dir, "j5", name="Job j5", state="working",
                    sessionId="sess-j5", cwd=os.getcwd())
        helper.write_queue(self.jobs_dir, self.queue() + [
            held("h5", after="queued:q4", job_id="j5", name="Job j5"),
        ])
        d = self.d
        d.reload()
        d.selected = {"queued:h3", "queued:h5"}
        d._action_pin()
        self.assertEqual(
            d.flash_msg,
            "Paused 2 — the queue will skip the parked jobs until p again",
        )
        d.selected = {"queued:h3", "queued:h5"}
        d._action_pin()
        self.assertEqual(
            d.flash_msg,
            "Unpaused 2 — the queue resumes the parked jobs at their turn",
        )

    def test_p_on_fresh_rows_keeps_its_wording(self):
        d = self.d
        d.goto(dash.ROW_QUEUED, qid="q2")
        d._action_pin()
        self.assertEqual(d.flash_msg, "Paused 1")
        d._action_pin()
        self.assertEqual(d.flash_msg, "Resumed 1")

    def test_z_resumes_a_paused_parked_row_now(self):
        d = self.d
        d._action_pin()
        with mock.patch.object(helper, "launch_queued",
                               return_value=("j3", "")) as launch:
            d._action_pause()
        self.assertEqual(launch.call_args[0][0]["id"], "h3")
        self.assertNotIn("h3", [e["id"] for e in self.queue()])
        self.assertEqual(d.flash_msg, "Resumed: Job j3")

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
        # Ctrl-O is not here: a parked job's model can change
        # (test_dash_parked_model.py).
        for action in (d._action_rename, d._action_queued_backend):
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
                         ("b", dash.HELD_EDIT_MSG), ("r", dash.HELD_EDIT_MSG)):
            d.flash_msg = ""
            d._queue_editor_key(ord(key), node, node["id"])
            self.assertEqual(d.flash_msg, msg, key)
        d._input_prompt.assert_not_called()
        d._edit_text.assert_not_called()
        e = self.entry("h3")
        self.assertFalse(e.get("paused"))
        self.assertEqual(e["backend"], "claude")

    def test_queue_editor_p_pauses_and_unpauses(self):
        d = self.d
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        d.flash_msg = ""
        d._queue_editor_key(ord("p"), node, node["id"])
        self.assertTrue(self.entry("h3").get("paused"))
        self.assertEqual(d.flash_msg, "")
        d._queue_editor_key(ord("p"), node, node["id"])
        self.assertNotIn("paused", self.entry("h3"))
        self.pause_tree.assert_not_called()
        self.resume_tree.assert_not_called()

    def test_queue_editor_enter_resumes(self):
        node = next(n for n in dash.chain_tree_nodes(
            "j1", "Job j1", "working", self.queue()) if n["qid"] == "h3")
        with mock.patch.object(helper, "launch_queued", return_value=("j3", "")):
            self.d._queue_editor_key(10, node, node["id"])
        self.assertIn("Resume this parked job", self.asked[0][0])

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
        self.assertIn("(parked)", title)
        self.assertEqual(sections[0], ("Original prompt", "Do the j3 thing"))

    def test_move_keys_work_on_the_entry(self):
        d = self.d
        d._action_move(1)
        line = [e["id"] for e in helper.queue_listed(self.queue(), "j1")]
        self.assertEqual(line, ["q2", "q4", "h3"])
        self.assertEqual(d.rows[d.cursor]["qid"], "h3")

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
        entries = dash.job_action_entries(row, 0)
        methods = [m for _, _, m, _ in entries]
        for refused in ("_action_rename", "_action_queued_backend"):
            self.assertNotIn(refused, methods)
        self.assertEqual(
            [(label, key, method) for label, key, method, _ in entries],
            [
                ("Open transcript (read-only)", "Enter", "_enter_job"),
                ("Resume now (ahead of the queue)…", "Ctrl-P", "_action_pause"),
                ("Pause (the queue will skip it)", "p", "_action_pin"),
                ("Toggle active ⭐", "!", "_action_active"),
                ("Toggle current 🔥", "c", "_action_current"),
                ("Toggle pin 📌", "", "_action_pin_jobs"),
                ("Toggle done ✅", "D", "_action_done"),
                ("Promote tier", "+", "_action_tier"),
                ("Demote tier", "-", "_action_tier"),
                ("View original prompt", "i", "_action_view_prompt"),
                ("Model & effort (from its turn on)…", "Ctrl-O",
                 "_action_queued_model_effort"),
                ("Move up in the queue", "<", "_action_move"),
                ("Move down in the queue", ">", "_action_move"),
                ("Queue a Claude job after this one…", "A", "_action_queue_after"),
                ("Queue a Devin session after this one…", "Ctrl-Alt-A",
                 "_action_queue_after_devin"),
                ("Queue editor…", "C", "_action_queue_editor"),
                ("Take out of the queue (stays paused)", "X",
                 "_action_unqueue_paused"),
                ("Delete", "x", "_action_kill"),
            ],
        )
        self.assertFalse(any("held" in label.lower() for label, *_ in entries))

    def test_menu_offers_unpause_on_a_paused_parked_row(self):
        d = self.d
        d._action_pin()
        entries = dash.job_action_entries(d.rows[d.cursor], 0)
        self.assertIn(
            ("Unpause (the queue resumes it at its turn)", "p", "_action_pin"),
            [(label, key, method) for label, key, method, _ in entries],
        )
        self.assertIn("_action_pause", [m for _, _, m, _ in entries])

    def test_menu_resume_entry_resumes(self):
        d = self.d
        with mock.patch.object(helper, "launch_queued", return_value=("j3", "")):
            getattr(d, "_action_pause")()
        self.assertEqual(d.flash_msg, "Resumed: Job j3")

    def test_refusal_texts(self):
        self.assertEqual(dash.HELD_ROW_MSG,
                         "Parked in a queue — Ctrl-P resumes it now, X takes it out")
        self.assertEqual(dash.HELD_STOP_MSG,
                         "Parked job — X takes it out of the queue first (x deletes it)")
        # p pauses a parked row like any queue row: there is no refusal.
        self.assertFalse(hasattr(dash, "HELD_PAUSE_MSG"))
        self.assertEqual(
            dash.HELD_EDIT_MSG,
            "A parked job can't be edited (Ctrl-O changes its model) — "
            "take it out of the queue first",
        )

    def test_ctrl_r_and_b_keys_refused(self):
        d = self.d
        d._input_prompt = mock.Mock()
        d._edit_text = mock.Mock()
        d._action_pick_job_model_effort = mock.Mock()
        for key in (18, ord("B")):
            d.flash_msg = ""
            self.goto_held()
            d._handle_key(key)
            self.assertEqual(d.flash_msg, dash.HELD_EDIT_MSG, key)
        d._input_prompt.assert_not_called()
        d._edit_text.assert_not_called()
        d._action_pick_job_model_effort.assert_not_called()

    def test_k_key_refused(self):
        d = self.d
        with mock.patch.object(dash.subprocess, "run") as run:
            d._handle_key(ord("K"))
        run.assert_not_called()
        self.assertEqual(d.flash_msg, dash.HELD_STOP_MSG)

    def test_p_key_pauses(self):
        d = self.d
        d._handle_key(ord("p"))
        self.assertTrue(self.entry("h3").get("paused"))
        self.assertNotIn("already paused", d.flash_msg)
        self.assertEqual(d.rows[d.cursor]["state"], "paused")

    def test_transcript_footer_says_parked(self):
        d = self.d
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (24, 200)
        written = []
        d._safe_addstr = lambda y, x, text, attr=0: written.append(text)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_thread(d.rows[d.cursor], [], 0, 24, 200)
        text = "\n".join(written)
        self.assertIn("parked: Ctrl-P on its row resumes it", text)
        self.assertNotIn("i/Enter=open claude", text)
        self.assertIn("[parked]", text)


class ParkedHelpTests(unittest.TestCase):
    def test_help_lines(self):
        lines = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "parked row")
        self.assertEqual(
            [ln[1] for ln in lines if ln[0] == "section"], ["On a parked row"])
        keys = [ln[1] for ln in lines if ln[0] == "key" and ln[1]]
        self.assertEqual(keys, ["Enter / → / v", "Ctrl-P", "p", "Ctrl-O", "X", "x"])
        every = dash.help_lines(dash.Dashboard.HELP_SECTIONS, "")
        self.assertFalse(
            any("held" in " ".join(map(str, ln[1:])).lower() for ln in every
                if ln[0] == "key"),
            "no help line says held",
        )

    def test_legend(self):
        states = dict(next(
            entries for title, entries in dash.Dashboard._LEGEND_SECTIONS
            if title.startswith("State")
        ))
        self.assertEqual(
            states["parked"],
            "Paused in a queue with its history kept — the queue resumes it",
        )
        self.assertNotIn("held", states)
        self.assertEqual(
            states["paused"],
            "Job paused by user; on a queue row, the queue skips it until p again",
        )


class HeldTierTests(HeldDashBase):
    """Priority tags (pin, current, active, tier, done) on a parked row act on
    the underlying job via _resolve_ids, not on the queue entry."""

    def test_current_on_held_row(self):
        self.goto_held()
        self.d._action_current()
        self.assertIn("j3", self.d.current_set)

    def test_current_toggle_off_held_row(self):
        self.d._write_current(["j3"])
        self.d.reload()
        self.goto_held()
        self.d._action_current()
        self.assertNotIn("j3", self.d.current_set)

    def test_active_on_held_row(self):
        self.goto_held()
        self.d._action_active()
        self.assertIn("j3", self.d.active_set)

    def test_active_toggle_off_held_row(self):
        self.d._write_active(["j3"])
        self.d.reload()
        self.goto_held()
        self.d._action_active()
        self.assertNotIn("j3", self.d.active_set)

    def test_tier_promote_held_row(self):
        self.goto_held()
        self.d._action_tier(1)
        self.assertIn("j3", self.d.pin_set)

    def test_tier_promote_to_current(self):
        self.d._write_pins(["j3"])
        self.d.reload()
        self.goto_held()
        self.d._action_tier(1)
        self.assertIn("j3", self.d.current_set)
        self.assertNotIn("j3", self.d.pin_set)

    def test_tier_demote_held_row(self):
        self.d._write_pins(["j3"])
        self.d.reload()
        self.goto_held()
        self.d._action_tier(-1)
        self.assertNotIn("j3", self.d.pin_set)

    def test_done_on_held_row(self):
        self.goto_held()
        self.d._action_done()
        self.assertTrue(self.d.sidecar.get("j3", {}).get("done"))

    def test_pin_jobs_on_held_row(self):
        self.goto_held()
        self.d._action_pin_jobs()
        self.assertIn("j3", self.d.pin_set)

    def test_pin_jobs_toggle_off_held_row(self):
        self.d._write_pins(["j3"])
        self.d.reload()
        self.goto_held()
        self.d._action_pin_jobs()
        self.assertNotIn("j3", self.d.pin_set)

    def test_resolve_ids_held_row(self):
        """_resolve_ids maps a held row's queued:id to its job_id."""
        row = self.goto_held()
        ids = self.d._resolve_ids([row["id"]])
        self.assertEqual(ids, ["j3"])

    def test_resolve_ids_non_held_queued(self):
        """_resolve_ids keeps a plain queued row's id as-is."""
        ids = self.d._resolve_ids(["queued:q2"])
        self.assertEqual(ids, ["queued:q2"])

    def test_action_menu_includes_tier_entries(self):
        """The . menu on a held row lists tier entries."""
        row = self.goto_held()
        entries = dash.job_action_entries(row, 0)
        labels = [e[0] for e in entries]
        self.assertIn("Toggle active ⭐", labels)
        self.assertIn("Toggle current 🔥", labels)
        self.assertIn("Toggle pin 📌", labels)
        self.assertIn("Toggle done ✅", labels)
        self.assertIn("Promote tier", labels)
        self.assertIn("Demote tier", labels)


if __name__ == "__main__":
    unittest.main()
