#!/usr/bin/env python3
"""Unit tests for parking a running chain in a queue (Q on a chain header
or chain step): _chain_parkable_step finds the running step,
_park_chain_step parks it via _helper.park_job, and the .menu entry
"Park chain in a queue…" appears for chain rows.

Run directly:  python3 tests/sb-agents/test_dash_queue_chain_park.py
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


tq = _load("test_dash_queue", TESTS_DIR / "test_dash_queue.py")
dash = tq.dash
helper = tq.helper
entry = tq.entry
write_state = tq.write_state


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


# ── Helpers ──────────────────────────────────────────────────────────────

CHAIN_NAME = "[C] Build it"


def write_chain_steps(jobs_dir, steps):
    """Write state.json for each step of a chain.

    `steps` is [(jid, step_n, total, state, extra_fields), ...].
    The job name follows the chain naming convention that match_chain
    expects: "ChainName [n/N] step-n" where ChainName includes [C].
    """
    for jid, n, total, state, extra in steps:
        name = f"{CHAIN_NAME} [{n}/{total}] step-{n}"
        write_state(
            jobs_dir, jid, name=name, state=state,
            createdAt=f"2026-01-01T0{n}:00:00Z",
            updatedAt=f"2026-01-01T0{n}:00:00Z",
            **extra,
        )


class ChainParkBase(tq.DashBase):
    """A chain "[C] Build it" with 3 steps: step 1 done, step 2 working
    (alive), step 3 not yet launched. Plus a standalone running job j4
    to serve as a queue target."""

    def setUp(self):
        super().setUp()
        write_chain_steps(self.jobs_dir, [
            ("s1", 1, 3, "done", {}),
            ("s2", 2, 3, "working", {}),
        ])
        write_state(self.jobs_dir, "j4", name="Job j4", state="working",
                    createdAt="2026-01-01T04:00:00Z",
                    updatedAt="2026-01-01T04:00:00Z")
        self.roster = {"s2": 60, "j4": 70}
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
        self.resume_fn = mock.Mock(side_effect=resume)
        self.paused = mock.Mock(
            side_effect=lambda backend, pid, procs, children: pid in self.frozen)
        self.procs = mock.Mock(return_value=({}, {}))
        self.devin_pid = mock.Mock(return_value=None)
        self.devin_session = mock.Mock(return_value=None)
        for target, value in (
            ("pause_tree", self.pause), ("resume_tree", self.resume_fn),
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
        d._confirm = lambda *a, **k: True
        d.picks = []
        self.pick_root = "j4"

        def pick(title, items, label, haystack, **k):
            d.picks.append((title, [label(t) for t in items], items, k))
            return next((t for t in items if t["root"] == self.pick_root), None)

        d._fuzzy_pick = pick
        # Expand chains so step rows are visible
        d.expanded_chains = {CHAIN_NAME}
        d.reload()
        # Mark step 2 and the target job as alive
        self._mark_alive("s2", 60)
        self._mark_alive("j4", 70)

    def _mark_alive(self, jid, pid):
        for r in self.d.rows:
            if r["id"] == jid and r["kind"] in dash.JOB_ROW_KINDS:
                r.update(alive=True, pid=pid, backend="claude", state="working")
                return
        raise AssertionError(f"no job row {jid}")

    def table(self):
        procs, children = {}, {}
        for jid, pid in self.roster.items():
            if pid:
                procs[pid] = {"ppid": 1, "rss": 0, "cpu": 0.0,
                              "stopped": False, "comm": "claude"}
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


# ── _chain_parkable_step ────────────────────────────────────────────────

class ChainParkableStepTests(ChainParkBase):
    def test_finds_running_step_from_header(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        step = d._chain_parkable_step()
        self.assertIsNotNone(step)
        self.assertEqual(step["id"], "s2")

    def test_finds_running_step_from_step_row(self):
        d = self.d
        # Cursor on done step s1 — should still find the running step s2
        d.goto(dash.ROW_CHAIN_STEP, id="s1")
        step = d._chain_parkable_step()
        self.assertIsNotNone(step)
        self.assertEqual(step["id"], "s2")

    def test_returns_none_when_all_terminal(self):
        d = self.d
        # Mark s2 as done too
        for r in d.rows:
            if r["id"] == "s2":
                r["state"] = "done"
                r["alive"] = False
                r["pid"] = 0
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        step = d._chain_parkable_step()
        self.assertIsNone(step)

    def test_returns_none_with_selection(self):
        d = self.d
        d.selected = {"s2"}
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        step = d._chain_parkable_step()
        self.assertIsNone(step)

    def test_stopped_step_is_parkable(self):
        d = self.d
        for r in d.rows:
            if r["id"] == "s2":
                r["state"] = "stopped"
                r["alive"] = False
                r["pid"] = 0
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        step = d._chain_parkable_step()
        self.assertIsNotNone(step)
        self.assertEqual(step["id"], "s2")


# ── Q on a chain header ─────────────────────────────────────────────────

class ParkChainFromHeaderTests(ChainParkBase):
    def test_q_on_chain_header_parks_running_step(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        self.act()
        self.assertTrue(d.picks, "picker should have been shown")
        title = d.picks[0][0]
        self.assertIn("Park chain", title)
        self.assertIn("Build it", title)
        held = [e for e in self.queue() if helper.entry_is_held(e)]
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]["job_id"], "s2")
        self.assertIn("Parked chain", d.flash_msg)

    def test_the_queue_moved_on_since_the_dashboard_last_read_it(self):
        """j4 → q1 → q2 when last read; q1 has launched as L1 since. The
        chain's step goes to the end of the queue, which hangs off L1."""
        d = self.d
        helper.write_queue(self.jobs_dir, [
            tq.entry("q1", after="j4"), tq.entry("q2", after="queued:q1"),
        ])
        d.reload()
        self._mark_alive("s2", 60)
        helper.claim_queue_entry(self.jobs_dir, "q1")
        helper.settle_queue_dependents(self.jobs_dir, "q1", "L1")
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        self.act()
        [held] = [e for e in self.queue() if helper.entry_is_held(e)]
        self.assertEqual(held["job_id"], "s2")
        self.assertEqual(
            {e["id"]: e["after"] for e in self.queue()},
            {"q2": ["L1"], held["id"]: ["queued:q2"]},
        )

    def test_q_on_chain_header_no_running_step_flashes(self):
        d = self.d
        for r in d.rows:
            if r["id"] == "s2":
                r["state"] = "done"
                r["alive"] = False
                r["pid"] = 0
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        self.act()
        self.assertEqual(d.picks, [])
        self.assertEqual(d.flash_msg, "No running step to park")


# ── Q on a chain step ───────────────────────────────────────────────────

class ParkChainFromStepTests(ChainParkBase):
    def test_q_on_chain_step_parks_running_step(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_STEP, id="s2")
        self.act()
        self.assertTrue(d.picks)
        held = [e for e in self.queue() if helper.entry_is_held(e)]
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]["job_id"], "s2")

    def test_q_on_done_step_still_finds_running_step(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_STEP, id="s1")
        self.act()
        self.assertTrue(d.picks)
        held = [e for e in self.queue() if helper.entry_is_held(e)]
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]["job_id"], "s2")


# ── Picker cancelled ────────────────────────────────────────────────────

class ParkChainCancelTests(ChainParkBase):
    def test_cancel_does_nothing(self):
        d = self.d
        d._fuzzy_pick = lambda *a, **k: None
        d.goto(dash.ROW_CHAIN_HEADER, name=CHAIN_NAME)
        self.act()
        self.assertEqual(self.queue(), [])


# ── Menu entries ─────────────────────────────────────────────────────────

class MenuEntryTests(unittest.TestCase):
    def test_chain_header_has_park_chain_entry(self):
        row = {"kind": dash.ROW_CHAIN_HEADER, "name": CHAIN_NAME,
               "step_ids": ["s1", "s2"], "all_done": False, "state": "",
               "expanded": True, "step_count": 2, "total": 2, "summary": "",
               "pending_count": 0}
        entries = dash.job_action_entries(row, 0)
        labels = [e[0] for e in entries]
        self.assertIn("Park chain in a queue…", labels)
        self.assertNotIn("Park in a queue…", labels)

    def test_chain_step_has_park_chain_entry(self):
        row = {"kind": dash.ROW_CHAIN_STEP, "id": "s2", "name": "step",
               "state": "working", "alive": True, "pid": 60}
        entries = dash.job_action_entries(row, 0)
        labels = [e[0] for e in entries]
        self.assertIn("Park chain in a queue…", labels)
        self.assertNotIn("Park in a queue…", labels)

    def test_regular_job_has_plain_park_entry(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "Job",
               "state": "working", "alive": True, "pid": 50}
        entries = dash.job_action_entries(row, 0)
        labels = [e[0] for e in entries]
        self.assertIn("Park in a queue…", labels)
        self.assertNotIn("Park chain in a queue…", labels)


if __name__ == "__main__":
    unittest.main()
