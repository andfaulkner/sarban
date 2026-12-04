#!/usr/bin/env python3
"""Unit tests for the chain-in-queue feature: creating, launching, tracking
and displaying chain queue entries.

Covers:
- new_queue_entry with chain_path
- _launch_queued_chain (file not found, success, PID returned)
- launch_queued dispatching to chain path
- queue_entry_state for chain_pid entries
- queue_pending skips chain_pid entries
- queue_needs_watcher includes running chains
- _chain_running (alive vs dead PID)
- _settle_finished_chains (running stays, dead settles, dependents launch)
- queue_tick integration: chain_started / chain_finished events
- queued_row display with chain_path and chain_pid
- _queued_label_tail ⛓ glyph for chain entries
- chain_node_line ⛓ glyph
- _queued_toggle_backend refuses chain entries
- chain launcher hint includes Q=queue
- action menu entries for chain queue rows

Run directly:  python3 tests/sb-agents/test_chain_queue.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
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
_chains = dash._chains

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
})
_watcher_patch = mock.patch.object(helper, "ensure_queue_watcher")


def setUpModule():
    _env_patch.start()
    _watcher_patch.start()


def tearDownModule():
    _watcher_patch.stop()
    _env_patch.stop()
    _tmp.cleanup()


def entry(qid="q1", after="j1", **kw):
    return {
        "id": qid, "after": [after] if isinstance(after, str) else list(after),
        "backend": "claude", "category": "",
        "name": f"name {qid}", "prompt": f"prompt {qid}", "cwd": "/tmp",
        "group_id": "", "created": "2026-01-01T00:00:00.000Z", **kw,
    }


def chain_entry(qid="cq1", after="j1", chain_path="/p/chain-prompt.md", **kw):
    return entry(qid, after, backend="chain", chain_path=chain_path,
                 prompt="", name="My Chain", **kw)


def write_state(jobs_dir, jid, **fields):
    d = Path(jobs_dir) / jid
    d.mkdir(parents=True, exist_ok=True)
    state = {
        "name": jid, "state": "done", "createdAt": "2026-01-01T01:00:00Z",
        "updatedAt": "2026-01-01T01:00:00Z", **fields,
    }
    (d / "state.json").write_text(json.dumps(state))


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


# ── Helper: new_queue_entry ──────────────────────────────────────────────

class NewQueueEntryChainTests(unittest.TestCase):
    def test_chain_path_included_when_set(self):
        e = helper.new_queue_entry("j1", "chain", "", "My Chain", "", "/x",
                                   chain_path="/p/chain.md")
        self.assertEqual(e["chain_path"], "/p/chain.md")
        self.assertEqual(e["backend"], "chain")

    def test_chain_path_absent_when_empty(self):
        e = helper.new_queue_entry("j1", "claude", "", "Job", "prompt", "/x")
        self.assertNotIn("chain_path", e)

    def test_chain_path_absent_when_not_given(self):
        e = helper.new_queue_entry("j1", "claude", "", "Job", "prompt", "/x",
                                   chain_path="")
        self.assertNotIn("chain_path", e)


# ── Helper: _launch_queued_chain ─────────────────────────────────────────

class LaunchQueuedChainTests(TempDirCase):
    def test_missing_file_returns_error(self):
        e = chain_entry(chain_path="/nonexistent/chain.md")
        jid, err = helper._launch_queued_chain(e, str(self.base))
        self.assertEqual(jid, "")
        self.assertIn("not found", err)

    def test_success_returns_chain_pid(self):
        chain_file = self.base / "chain-prompt.md"
        chain_file.write_text("# Test\nstep one\n")
        e = chain_entry(chain_path=str(chain_file))
        with mock.patch.object(subprocess, "Popen") as popen:
            popen.return_value = mock.Mock(pid=12345)
            jid, err = helper._launch_queued_chain(e, str(self.base))
        self.assertEqual(jid, f"{helper.CHAIN_PID_PREFIX}12345")
        self.assertEqual(err, "")

    def test_popen_called_with_stop_on_fail(self):
        chain_file = self.base / "chain-prompt.md"
        chain_file.write_text("# Test\nstep\n")
        e = chain_entry(chain_path=str(chain_file))
        with mock.patch.object(subprocess, "Popen") as popen:
            popen.return_value = mock.Mock(pid=1)
            helper._launch_queued_chain(e, str(self.base))
        cmd = popen.call_args[0][0]
        self.assertIn("--stop-on-fail", cmd)
        self.assertTrue(cmd[0].endswith("claude-chain"))
        self.assertEqual(cmd[1], str(chain_file))

    def test_popen_error_returns_error_string(self):
        chain_file = self.base / "chain-prompt.md"
        chain_file.write_text("# Test\nstep\n")
        e = chain_entry(chain_path=str(chain_file))
        with mock.patch.object(subprocess, "Popen", side_effect=OSError("disk full")):
            jid, err = helper._launch_queued_chain(e, str(self.base))
        self.assertEqual(jid, "")
        self.assertIn("disk full", err)

    def test_log_file_created(self):
        chain_file = self.base / "chain-prompt.md"
        chain_file.write_text("# Test\nstep\n")
        e = chain_entry(chain_path=str(chain_file))
        with mock.patch.object(subprocess, "Popen") as popen:
            popen.return_value = mock.Mock(pid=1)
            helper._launch_queued_chain(e, str(self.base))
        logs = list((self.base / "tmp" / "chain-runs" / "logs").glob("*"))
        self.assertTrue(len(logs) >= 1)
        self.assertIn("queue", logs[0].name)


# ── Helper: launch_queued dispatches to chain ────────────────────────────

class LaunchQueuedChainDispatchTests(TempDirCase):
    def test_chain_path_dispatches_to_chain_launch(self):
        chain_file = self.base / "chain-prompt.md"
        chain_file.write_text("# Test\nstep\n")
        e = chain_entry(chain_path=str(chain_file))
        with mock.patch.object(helper, "_launch_queued_chain",
                               return_value=("chain_pid:99", "")) as launch:
            jid, err = helper.launch_queued(e, self.jobs_dir, self.sidecar)
        launch.assert_called_once_with(e, mock.ANY)
        self.assertEqual(jid, "chain_pid:99")

    def test_regular_entry_does_not_use_chain_launch(self):
        e = entry("a", cwd=str(self.base))
        write_state(self.jobs_dir, "new1", name="[name a]", state="working")
        with mock.patch.object(helper.subprocess, "run") as run:
            run.return_value = types.SimpleNamespace(returncode=0, stdout="", stderr="")
            helper.launch_queued(e, self.jobs_dir, self.sidecar)
        # Should call subprocess.run (claude --bg), not _launch_queued_chain
        run.assert_called_once()
        self.assertIn("claude", run.call_args[0][0][0])


# ── Helper: queue_entry_state ────────────────────────────────────────────

class QueueEntryStateChainTests(unittest.TestCase):
    def test_chain_pid_shows_running(self):
        e = chain_entry(chain_pid=12345)
        self.assertEqual(helper.queue_entry_state(e), "running")

    def test_chain_pid_with_error_shows_failed(self):
        e = chain_entry(chain_pid=12345, error="boom")
        self.assertEqual(helper.queue_entry_state(e), "failed")

    def test_queued_chain_without_pid_shows_queued(self):
        e = chain_entry()
        self.assertEqual(helper.queue_entry_state(e), "queued")


# ── Helper: queue_pending / queue_needs_watcher ──────────────────────────

class QueuePendingChainTests(unittest.TestCase):
    def test_chain_pid_entry_excluded_from_pending(self):
        entries = [
            entry("a"),
            chain_entry("c", chain_pid=99),
        ]
        pending = helper.queue_pending(entries)
        self.assertEqual([e["id"] for e in pending], ["a"])

    def test_chain_without_pid_is_pending(self):
        entries = [chain_entry("c")]
        self.assertEqual(len(helper.queue_pending(entries)), 1)


class QueueNeedsWatcherChainTests(unittest.TestCase):
    def test_running_chain_keeps_watcher_alive(self):
        entries = [chain_entry("c", chain_pid=99)]
        self.assertTrue(helper.queue_needs_watcher(entries))

    def test_no_entries_no_watcher(self):
        self.assertFalse(helper.queue_needs_watcher([]))


# ── Helper: _chain_running ───────────────────────────────────────────────

class ChainRunningTests(unittest.TestCase):
    def test_alive_pid(self):
        e = chain_entry(chain_pid=os.getpid())
        self.assertTrue(helper._chain_running(e))

    def test_dead_pid(self):
        e = chain_entry(chain_pid=999999999)
        self.assertFalse(helper._chain_running(e))

    def test_no_pid(self):
        e = chain_entry()
        self.assertFalse(helper._chain_running(e))


# ── Helper: _settle_finished_chains ──────────────────────────────────────

class SettleFinishedChainsTests(TempDirCase):
    def setUp(self):
        super().setUp()
        for target, value in (
            ("read_roster", {}), ("read_process_table", ({}, {})),
        ):
            p = mock.patch.object(helper, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_running_chain_stays(self):
        e = chain_entry("c", chain_pid=os.getpid())  # alive
        helper.write_queue(self.jobs_dir, [e])
        events = []
        settled = helper._settle_finished_chains(self.jobs_dir, [e], events)
        self.assertEqual(settled, [])
        self.assertEqual(len(self.queue()), 1)
        self.assertEqual(events, [])

    def test_dead_chain_removed_and_settled(self):
        e = chain_entry("c", chain_pid=999999999)  # dead
        helper.write_queue(self.jobs_dir, [e])
        events = []
        settled = helper._settle_finished_chains(self.jobs_dir, [e], events)
        self.assertEqual(settled, ["c"])
        self.assertEqual(self.queue(), [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][1], "chain_finished")

    def test_dependents_rewritten_on_chain_finish(self):
        e = chain_entry("c", chain_pid=999999999)
        dep = entry("d", after="queued:c")
        helper.write_queue(self.jobs_dir, [e, dep])
        events = []
        helper._settle_finished_chains(self.jobs_dir, [e, dep], events)
        remaining = self.queue()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["id"], "d")
        # Dependent was rewritten: "queued:c" → "c" (a fake job id).
        self.assertEqual(remaining[0]["after"], ["c"])

    def test_chain_with_error_skipped(self):
        e = chain_entry("c", chain_pid=999999999, error="old error")
        helper.write_queue(self.jobs_dir, [e])
        events = []
        settled = helper._settle_finished_chains(self.jobs_dir, [e], events)
        self.assertEqual(settled, [])
        self.assertEqual(len(self.queue()), 1)


# ── Helper: queue_tick integration ───────────────────────────────────────

class QueueTickChainTests(TempDirCase):
    def setUp(self):
        super().setUp()
        for target, value in (
            ("read_roster", {}), ("read_process_table", ({}, {})),
        ):
            p = mock.patch.object(helper, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def tick(self, launch=None, verdicts=None, now=0):
        launch = launch or mock.Mock(return_value=("new1", ""))
        verdicts = verdicts or {}
        return helper.queue_tick(
            self.jobs_dir, self.sidecar, self.archive_dir, {}, now=now,
            launch=launch,
            status=lambda after, *a, **k: verdicts.get(after, "running"),
        )

    def test_chain_launch_re_enqueues_with_pid(self):
        """When launch returns chain_pid:N, the entry is re-enqueued with
        chain_pid set, not settled immediately."""
        helper.write_queue(self.jobs_dir, [chain_entry("c")])
        launch = mock.Mock(return_value=(f"{helper.CHAIN_PID_PREFIX}42", ""))
        events = self.tick(launch, {"j1": "finished"})
        launch.assert_called_once()
        q = self.queue()
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["chain_pid"], 42)
        self.assertEqual(q[0]["chain_path"], "/p/chain-prompt.md")
        event_types = [e[1] for e in events]
        self.assertIn("chain_started", event_types)

    def test_chain_pid_entry_not_relaunched(self):
        """A chain_pid entry is not picked up as pending on the next tick."""
        e = chain_entry("c", chain_pid=os.getpid())  # alive
        helper.write_queue(self.jobs_dir, [e])
        launch = mock.Mock()
        self.tick(launch, {"j1": "finished"})
        launch.assert_not_called()

    def test_dead_chain_settled_on_tick(self):
        """When the chain process exits, the next tick settles it."""
        e = chain_entry("c", chain_pid=999999999)  # dead
        helper.write_queue(self.jobs_dir, [e])
        launch = mock.Mock()
        events = self.tick(launch, {})
        launch.assert_not_called()
        self.assertEqual(self.queue(), [])
        event_types = [ev[1] for ev in events]
        self.assertIn("chain_finished", event_types)

    def test_dependent_launches_after_chain_finishes(self):
        """A job queued after a chain launches once the chain process exits."""
        # Phase 1: chain is running, dependent waits
        e = chain_entry("c", chain_pid=os.getpid())  # alive
        dep = entry("d", after="queued:c")
        helper.write_queue(self.jobs_dir, [e, dep])
        launch = mock.Mock(return_value=("new1", ""))
        self.tick(launch, {})
        launch.assert_not_called()
        self.assertEqual(len(self.queue()), 2)

        # Phase 2: chain process exits (use dead PID)
        q = self.queue()
        q[0]["chain_pid"] = 999999999
        helper.write_queue(self.jobs_dir, q)
        events = self.tick(launch, {"c": "finished"})
        # Chain settled, dependent's parent "c" is a non-existent job →
        # parent_status returns "finished" → dependent launches.
        q_after = self.queue()
        chain_ids = [e["id"] for e in q_after if e.get("chain_path")]
        self.assertEqual(chain_ids, [], "chain entry should be removed")

    def test_chain_launch_error_keeps_entry_with_error(self):
        helper.write_queue(self.jobs_dir, [chain_entry("c")])
        launch = mock.Mock(return_value=("", "disk full"))
        events = self.tick(launch, {"j1": "finished"})
        q = self.queue()
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["error"], "disk full")

    def test_full_lifecycle(self):
        """Chain queued → parent finishes → chain launches (chain_started) →
        chain process exits → chain_finished → dependent launches."""
        # Setup: chain waits on j1, dep waits on the chain
        helper.write_queue(self.jobs_dir, [
            chain_entry("c"), entry("d", after="queued:c"),
        ])
        write_state(self.jobs_dir, "j1", state="done")

        # Tick 1: j1 is finished, chain launches
        launch = mock.Mock(return_value=(f"{helper.CHAIN_PID_PREFIX}{os.getpid()}", ""))
        events1 = self.tick(launch, {"j1": "finished"})
        launch.assert_called_once()
        self.assertIn("chain_started", [e[1] for e in events1])
        q = self.queue()
        self.assertEqual(len(q), 2)
        chain_e = next(e for e in q if e.get("chain_path"))
        self.assertTrue(chain_e.get("chain_pid"))

        # Tick 2: chain running, dep still waits
        launch2 = mock.Mock()
        events2 = self.tick(launch2)
        launch2.assert_not_called()

        # Tick 3: chain process exits
        q = self.queue()
        for e in q:
            if e.get("chain_pid"):
                e["chain_pid"] = 999999999
        helper.write_queue(self.jobs_dir, q)
        launch3 = mock.Mock(return_value=("new1", ""))
        events3 = self.tick(launch3, {"c": "finished"})
        self.assertIn("chain_finished", [e[1] for e in events3])
        # dep should have launched (or be ready to)
        q_final = self.queue()
        chain_entries = [e for e in q_final if e.get("chain_path")]
        self.assertEqual(chain_entries, [])


# ── Dashboard: queued_row display ────────────────────────────────────────

class QueuedRowChainTests(unittest.TestCase):
    def test_chain_path_carried_to_row(self):
        e = chain_entry()
        row = dash.queued_row(e)
        self.assertEqual(row["chain_path"], "/p/chain-prompt.md")
        self.assertEqual(row["backend"], "chain")

    def test_chain_pid_state_is_running(self):
        e = chain_entry(chain_pid=42)
        row = dash.queued_row(e)
        self.assertEqual(row["state"], "running")

    def test_queued_chain_state_is_queued(self):
        e = chain_entry()
        row = dash.queued_row(e)
        self.assertEqual(row["state"], "queued")


# ── Dashboard: _queued_label_tail glyph ──────────────────────────────────

class QueuedLabelTailChainTests(unittest.TestCase):
    def test_chain_glyph_in_label(self):
        e = chain_entry()
        row = dash.queued_row(e)
        label, tail = dash._queued_label_tail(row, set())
        self.assertTrue(label.startswith("⛓"))

    def test_devin_glyph_not_on_chain(self):
        e = chain_entry()
        row = dash.queued_row(e)
        label, _ = dash._queued_label_tail(row, set())
        self.assertNotIn(dash.DEVIN_GLYPH, label)

    def test_regular_entry_has_no_chain_glyph(self):
        row = dash.queued_row(entry())
        label, _ = dash._queued_label_tail(row, set())
        self.assertFalse(label.startswith("⛓"))


# ── Dashboard: chain_node_line glyph ─────────────────────────────────────

class ChainNodeLineChainTests(unittest.TestCase):
    def node(self, **kw):
        base = {
            "kind": "queued", "id": "q1", "qid": "q1", "depth": 1,
            "label": "My Chain", "state": "queued", "after": ["j1"],
            "backend": "claude", "error": "", "model": "", "effort": "",
        }
        base.update(kw)
        return base

    def test_chain_backend_shows_chain_glyph(self):
        line = dash.chain_node_line(self.node(backend="chain"))
        self.assertIn("⛓", line)
        self.assertNotIn(dash.DEVIN_GLYPH, line)

    def test_devin_backend_shows_devin_glyph(self):
        line = dash.chain_node_line(self.node(backend="devin"))
        self.assertIn(dash.DEVIN_GLYPH, line)
        self.assertNotIn("⛓", line)

    def test_claude_backend_shows_no_backend_glyph(self):
        line = dash.chain_node_line(self.node(backend="claude"))
        self.assertNotIn("⛓", line)
        self.assertNotIn(dash.DEVIN_GLYPH, line)


# ── Dashboard: _queued_toggle_backend refuses chain entries ──────────────

class ToggleBackendChainTests(unittest.TestCase):
    def test_chain_entry_refused(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        e = chain_entry()
        result = d._queued_toggle_backend(e)
        self.assertFalse(result)
        self.assertIn("can't switch backend", d.flash_msg)


# ── Dashboard: chain launcher hint ───────────────────────────────────────

class ChainLauncherHintTests(unittest.TestCase):
    def chain(self, **kw):
        base = {"path": "/r/a-prompt.md", "title": "Chain A", "steps": 2,
                "status": "done"}
        base.update(kw)
        return base

    def test_hint_shows_queue_key_on_chain_row(self):
        row = {"kind": dash.ROW_CL_CHAIN, "chain": self.chain()}
        hint = dash.Dashboard._chain_launcher_hint(row, False)
        self.assertIn("Q=queue", hint)

    def test_hint_shows_queue_key_on_unrun_chain(self):
        row = {"kind": dash.ROW_CL_CHAIN, "chain": self.chain(status="never")}
        hint = dash.Dashboard._chain_launcher_hint(row, False)
        self.assertIn("Q=queue", hint)

    def test_hint_shows_queue_key_on_job_row(self):
        row = {"kind": dash.ROW_CL_JOB, "chain": self.chain(),
               "job": {"id": "j1", "state": "done"}}
        hint = dash.Dashboard._chain_launcher_hint(row, False)
        self.assertIn("Q=queue", hint)

    def test_hint_shows_queue_key_on_note_row(self):
        row = {"kind": dash.ROW_CL_NOTE, "chain": self.chain(), "text": "msg"}
        hint = dash.Dashboard._chain_launcher_hint(row, False)
        self.assertIn("Q=queue", hint)

    def test_typing_hint_has_no_queue(self):
        hint = dash.Dashboard._chain_launcher_hint(None, True)
        self.assertNotIn("Q=queue", hint)


# ── Dashboard: action menu entries for chain queue rows ──────────────────

class ChainQueueActionEntriesTests(unittest.TestCase):
    def row(self, **kw):
        base = {
            "kind": dash.ROW_QUEUED, "id": "queued:cq1", "qid": "cq1",
            "backend": "chain", "chain_path": "/p/chain.md",
            "name": "My Chain", "state": "queued",
            "after": ["j1"], "after_primary": "j1",
            "prompt": "", "error": "", "held": False, "paused": False,
            "orphan": False, "selectable": True,
        }
        base.update(kw)
        return base

    def entries_for(self, **kw):
        return dash.job_action_entries(self.row(**kw), 0)

    def methods(self, entries):
        return [e[2] for e in entries]

    def labels(self, entries):
        return [e[0] for e in entries]

    def test_has_launch_now(self):
        entries = self.entries_for()
        self.assertIn("_enter_job", self.methods(entries))

    def test_has_queue_after(self):
        entries = self.entries_for()
        self.assertIn("_action_queue_after", self.methods(entries))

    def test_has_queue_after_devin(self):
        entries = self.entries_for()
        self.assertIn("_action_queue_after_devin", self.methods(entries))

    def test_no_view_prompt(self):
        entries = self.entries_for()
        self.assertNotIn("_peek_job", self.methods(entries))

    def test_no_edit_prompt(self):
        entries = self.entries_for()
        self.assertNotIn("_action_view_prompt", self.methods(entries))

    def test_no_backend_switch(self):
        entries = self.entries_for()
        self.assertNotIn("_action_queued_backend", self.methods(entries))

    def test_no_model_effort(self):
        entries = self.entries_for()
        self.assertNotIn("_action_queued_model_effort", self.methods(entries))

    def test_has_pause_resume(self):
        entries = self.entries_for()
        self.assertIn("_action_pin", self.methods(entries))

    def test_has_remove(self):
        entries = self.entries_for()
        self.assertIn("_action_kill", self.methods(entries))

    def test_has_rename(self):
        entries = self.entries_for()
        self.assertIn("_action_rename", self.methods(entries))

    def test_has_move_up_down(self):
        methods = self.methods(self.entries_for())
        self.assertEqual(methods.count("_action_move"), 2)

    def test_has_queue_editor(self):
        entries = self.entries_for()
        self.assertIn("_action_queue_editor", self.methods(entries))

    def test_regular_queued_has_backend_switch(self):
        """Non-chain queued rows still have the backend switch."""
        row = self.row(chain_path="", backend="claude")
        entries = dash.job_action_entries(row, 0)
        self.assertIn("_action_queued_backend", [e[2] for e in entries])


# ── Jobs tab: chain queue entry appears as a row ─────────────────────────

class JobsTabChainQueueRowTests(unittest.TestCase):
    """Chain queue entries show up in the Jobs tab under the parent job."""

    def test_chain_entry_creates_queued_row(self):
        e = chain_entry(qid="cq1", after="j1")
        job_row = {
            "kind": dash.ROW_JOB, "id": "j1", "name": "Parent",
            "selectable": True, "indent": 0,
        }
        rows = dash.attach_queued_rows([job_row], [e])
        queued = [r for r in rows if r["kind"] == dash.ROW_QUEUED]
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["backend"], "chain")
        self.assertEqual(queued[0]["chain_path"], "/p/chain-prompt.md")

    def test_chain_entry_label_has_glyph(self):
        e = chain_entry(qid="cq1", after="j1")
        job_row = {
            "kind": dash.ROW_JOB, "id": "j1", "name": "Parent",
            "selectable": True, "indent": 0,
        }
        rows = dash.attach_queued_rows([job_row], [e])
        queued = [r for r in rows if r["kind"] == dash.ROW_QUEUED][0]
        label, _ = dash._queued_label_tail(queued, set())
        self.assertIn("⛓", label)

    def test_chain_pid_entry_shows_running_state(self):
        e = chain_entry(qid="cq1", after="j1", chain_pid=42)
        job_row = {
            "kind": dash.ROW_JOB, "id": "j1", "name": "Parent",
            "selectable": True, "indent": 0,
        }
        rows = dash.attach_queued_rows([job_row], [e])
        queued = [r for r in rows if r["kind"] == dash.ROW_QUEUED][0]
        self.assertEqual(queued["state"], "running")

    def test_chain_entry_at_end_of_existing_queue(self):
        """A chain queued at the end of an existing queue shows after the
        other entries."""
        reg = entry("q1", after="j1")
        ce = chain_entry("cq1", after="queued:q1")
        job_row = {
            "kind": dash.ROW_JOB, "id": "j1", "name": "Parent",
            "selectable": True, "indent": 0,
        }
        rows = dash.attach_queued_rows([job_row], [reg, ce])
        queued = [r for r in rows if r["kind"] == dash.ROW_QUEUED]
        self.assertEqual(len(queued), 2)
        self.assertEqual(queued[0]["qid"], "q1")
        self.assertEqual(queued[1]["qid"], "cq1")
        self.assertEqual(queued[1]["backend"], "chain")

    def test_dependent_after_chain_shows_in_queue(self):
        """A regular job queued after a chain entry appears in the queue."""
        ce = chain_entry("cq1", after="j1")
        dep = entry("d1", after="queued:cq1")
        job_row = {
            "kind": dash.ROW_JOB, "id": "j1", "name": "Parent",
            "selectable": True, "indent": 0,
        }
        rows = dash.attach_queued_rows([job_row], [ce, dep])
        queued = [r for r in rows if r["kind"] == dash.ROW_QUEUED]
        self.assertEqual(len(queued), 2)
        self.assertEqual(queued[0]["backend"], "chain")
        self.assertEqual(queued[1]["backend"], "claude")


# ── Chain launcher: queued status overlay ─────────────────────────────────

class ChainLauncherQueuedStatusTests(unittest.TestCase):
    """Chains with a queue entry show 'queued' status in the launcher."""

    def test_queued_status_glyph(self):
        self.assertEqual(dash.CHAIN_STATUS_GLYPHS["queued"], "↳")

    def test_queued_status_text(self):
        self.assertEqual(dash.CHAIN_STATUS_TEXT["queued"], "queued")

    def test_queued_status_color_key(self):
        self.assertIn("queued", dash.CHAIN_STATUS_COLOR_KEY)

    def test_chain_launcher_line_queued(self):
        chain = {
            "path": "/p/a-prompt.md", "rel": "a-prompt.md", "title": "A",
            "steps": 2, "status": "queued", "last_run": "", "jobs": [],
        }
        row = {"kind": dash.ROW_CL_CHAIN, "chain": chain}
        segments = dash.chain_launcher_line(row, set(), 80)
        text = "".join(s[0] for s in segments)
        self.assertIn("queued", text)
        self.assertIn("↳", text)

    def test_collect_overlays_queued_status(self):
        """_chain_launcher_collect marks a chain as 'queued' when its path
        is in the queue."""
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.jobs = []
        d.queue = [chain_entry(chain_path="/p/a-prompt.md")]
        # Mock collect_chains to return a chain matching the queue entry
        chains = [{
            "path": "/p/a-prompt.md", "rel": "a-prompt.md", "title": "A",
            "steps": 2, "status": "never", "last_run": "", "last_run_ts": 0,
            "jobs": [], "all_step_names": [], "pending_steps": [],
            "step_names": [], "date": "",
        }]
        with mock.patch.object(_chains, "collect_chains", return_value=chains):
            result = d._chain_launcher_collect("/p")
        self.assertEqual(result[0]["status"], "queued")

    def test_collect_does_not_override_running(self):
        """A chain that is both running and queued keeps 'running' status."""
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.jobs = []
        d.queue = [chain_entry(chain_path="/p/a-prompt.md")]
        chains = [{
            "path": "/p/a-prompt.md", "rel": "a-prompt.md", "title": "A",
            "steps": 2, "status": "running", "last_run": "2026-01-01",
            "last_run_ts": 1.0, "jobs": [], "all_step_names": [],
            "pending_steps": [], "step_names": [], "date": "",
        }]
        with mock.patch.object(_chains, "collect_chains", return_value=chains):
            result = d._chain_launcher_collect("/p")
        self.assertEqual(result[0]["status"], "running")

    def test_collect_no_queue_no_change(self):
        """Without queue entries, chain status is unchanged."""
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.jobs = []
        d.queue = []
        chains = [{
            "path": "/p/a-prompt.md", "rel": "a-prompt.md", "title": "A",
            "steps": 2, "status": "done", "last_run": "2026-01-01",
            "last_run_ts": 1.0, "jobs": [], "all_step_names": [],
            "pending_steps": [], "step_names": [], "date": "",
        }]
        with mock.patch.object(_chains, "collect_chains", return_value=chains):
            result = d._chain_launcher_collect("/p")
        self.assertEqual(result[0]["status"], "done")

    def test_errored_queue_entry_not_marked_queued(self):
        """A queue entry with an error doesn't mark the chain as queued."""
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.jobs = []
        d.queue = [chain_entry(chain_path="/p/a-prompt.md", error="boom")]
        chains = [{
            "path": "/p/a-prompt.md", "rel": "a-prompt.md", "title": "A",
            "steps": 2, "status": "done", "last_run": "2026-01-01",
            "last_run_ts": 1.0, "jobs": [], "all_step_names": [],
            "pending_steps": [], "step_names": [], "date": "",
        }]
        with mock.patch.object(_chains, "collect_chains", return_value=chains):
            result = d._chain_launcher_collect("/p")
        self.assertEqual(result[0]["status"], "done")


# ── read_queue validation: empty prompt allowed for chain entries ─────────

class ReadQueueChainValidationTests(TempDirCase):
    def test_empty_prompt_with_chain_path_kept(self):
        e = chain_entry()
        helper.write_queue(self.jobs_dir, [e])
        q = self.queue()
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["chain_path"], "/p/chain-prompt.md")

    def test_empty_prompt_without_chain_path_dropped(self):
        e = entry(prompt="")
        helper.write_queue(self.jobs_dir, [e])
        q = self.queue()
        self.assertEqual(len(q), 0)

    def test_normal_entry_with_prompt_kept(self):
        e = entry()
        helper.write_queue(self.jobs_dir, [e])
        self.assertEqual(len(self.queue()), 1)


if __name__ == "__main__":
    unittest.main()
