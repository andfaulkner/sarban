#!/usr/bin/env python3
"""Unit tests for a chain as a queue step, helper side (sb-agents-helper.py,
"Chains as queue steps"): the entry, how it is started in place with
chain-watch.py, how its run is followed from the run record, the runner's
exit code and its state file, what happens to the steps queued behind it,
and the first version's `chain_pid` entries.

The dashboard side is tests/sb-agents/test_dash_queued_chain.py.

Run directly:  python3 tests/sb-agents/test_chain_queue.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


helper = _load("helper", "sb-agents-helper.py")
chains = helper._chains_module()

# No chain state dir or runner from the outside: each test names its own.
_env_patch = mock.patch.dict(os.environ)
DEAD_PID = 999999999

FAKE_RUNNER = '''#!/usr/bin/env python3
"""Stands in for scripts/claude-chain: records its arguments, waits, writes
the state file a failed run leaves and exits as FAKE_CHAIN_EXIT says."""
import hashlib, os, re, sys, time
chain_file = os.path.abspath(sys.argv[1])
with open(os.environ["FAKE_CHAIN_ARGV"], "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
print("Chain: Demo (2 steps)", flush=True)
time.sleep(float(os.environ.get("FAKE_CHAIN_SECS", "0.3")))
code = int(os.environ.get("FAKE_CHAIN_EXIT", "0"))
stem = os.path.basename(chain_file)[:-3]
slug = re.sub(r"[^a-zA-Z0-9._-]", "-", stem)
state = os.path.join(
    os.environ["CHAIN_STATE_DIR"],
    f"{slug}-{hashlib.sha256(chain_file.encode()).hexdigest()[:8]}.state",
)
if code:
    with open(state, "w") as f:
        f.write(f"#chain\\t{chain_file}\\tabc\\t2\\n1\\tdone\\t1\\tone\\n2\\tfailed\\t2\\ttwo\\n")
elif os.path.exists(state):
    os.remove(state)
sys.exit(code)
'''


def setUpModule():
    _env_patch.start()
    for key in ("CHAIN_STATE_DIR", "CHAIN_ROOT", "SB_CHAIN_WATCH_ROOT",
                "SB_CHAIN_WATCH_RUNNER"):
        os.environ.pop(key, None)


def tearDownModule():
    _env_patch.stop()


def entry(qid="q1", after="j1", **kw):
    return {
        "id": qid, "after": [after] if isinstance(after, str) else list(after),
        "backend": "claude", "category": "",
        "name": f"name {qid}", "prompt": f"prompt {qid}", "cwd": "/tmp",
        "group_id": "", "created": "2026-01-01T00:00:00.000Z", **kw,
    }


def write_state(jobs_dir, jid, **fields):
    d = Path(jobs_dir) / jid
    d.mkdir(parents=True, exist_ok=True)
    state = {
        "name": jid, "state": "done", "createdAt": "2026-01-01T01:00:00Z",
        "updatedAt": "2026-01-01T01:00:00Z", **fields,
    }
    (d / "state.json").write_text(json.dumps(state))


class ChainCase(unittest.TestCase):
    """A temp jobs dir and a temp project with one chain file."""

    def setUp(self):
        base = Path(tempfile.mkdtemp()).resolve()
        self.base = base
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        self.archive_dir = base / "archive"
        self.archive_dir.mkdir()
        self.sidecar = base / "sidecar.json"
        self.root = base / "proj"
        (self.root / "docs" / "prompts").mkdir(parents=True)
        self.chain_file = self.root / "docs" / "prompts" / "demo-2026-01-01-prompt.md"
        self.chain_file.write_text(
            "# Demo\n\ncategory: C\n\n## one\n\ndo it\n"
            "-----[NEXT_PROMPT]-----\n## two\n\nmore\n"
        )

    def chain(self, qid="c1", after="j1", **kw):
        fields = dict(
            backend="chain", prompt="", name="Demo", cwd=str(self.root),
            chain_path=str(self.chain_file), chain_category="C",
            chain_steps=["one", "two"],
        )
        return entry(qid, after, **{**fields, **kw})

    def queue(self):
        return helper.read_queue(self.jobs_dir)

    def by_id(self):
        return {e["id"]: e for e in self.queue()}

    def paths(self, e=None):
        return helper.chain_entry_paths(e or self.chain())

    def write_run(self, started, pid=DEAD_PID, exit_code=None):
        """A chain-watch run record, with the exit file when `exit_code`."""
        paths = self.paths()
        paths["run_file"].parent.mkdir(parents=True, exist_ok=True)
        exit_file = paths["run_file"].parent / "demo.exit"
        if exit_code is None:
            exit_file.unlink(missing_ok=True)
        else:
            exit_file.write_text(f"{exit_code}\n")
        paths["run_file"].write_text(json.dumps({
            "pid": pid, "exit_file": str(exit_file), "started_at": started,
            "log": str(paths["run_file"].parent / "demo.log"),
        }))

    def write_runner_state(self, *statuses):
        """The runner's state file: one (status, name) per step."""
        path = self.paths()["state_file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"#chain\t{self.chain_file}\tabc\t{len(statuses)}"]
        lines += [f"{i}\t{status}\t1\t{name}"
                  for i, (status, name) in enumerate(statuses, 1)]
        path.write_text("\n".join(lines) + "\n")


# ── The entry ────────────────────────────────────────────────────────────

class NewQueueEntryTests(unittest.TestCase):
    def test_chain_entry_records_what_the_file_said(self):
        e = helper.new_queue_entry(
            "j1", "chain", "", "My Chain", "", "/x", chain_path="/p/chain.md",
            chain_category="C", chain_steps=["a", "b"],
        )
        self.assertEqual(
            (e["backend"], e["chain_path"], e["chain_category"], e["chain_steps"]),
            ("chain", "/p/chain.md", "C", ["a", "b"]),
        )
        self.assertEqual(e["prompt"], "")

    def test_plain_entry_has_no_chain_keys(self):
        e = helper.new_queue_entry("j1", "claude", "", "Job", "prompt", "/x")
        self.assertFalse(any(k.startswith("chain_") for k in e))
        self.assertFalse(helper.entry_is_chain(e))


class ReadQueueTests(ChainCase):
    def test_chain_entry_with_empty_prompt_is_kept(self):
        helper.write_queue(self.jobs_dir, [self.chain()])
        self.assertEqual([e["id"] for e in self.queue()], ["c1"])

    def test_plain_entry_with_empty_prompt_is_dropped(self):
        helper.write_queue(self.jobs_dir, [entry(prompt="")])
        self.assertEqual(self.queue(), [])


class EntryStateTests(ChainCase):
    def test_states(self):
        c = self.chain()
        cases = (
            (c, "queued"),
            ({**c, "paused": True}, helper.STATE_PAUSED),
            ({**c, "chain_started": 100}, "running"),
            ({**c, "chain_pid": 4660}, "running"),
            ({**c, "chain_started": 100, "paused": True}, "running"),
            ({**c, "chain_started": 100, "error": "x"}, "failed"),
            ({**c, "error": "never started"}, "failed"),
        )
        for e, want in cases:
            self.assertEqual(helper.queue_entry_state(e), want, e)

    def test_started_and_running(self):
        c = self.chain()
        self.assertFalse(helper.chain_entry_started(c))
        failed = {**c, "chain_started": 100, "error": "x"}
        self.assertTrue(helper.chain_entry_started(failed))
        self.assertFalse(helper.chain_entry_running(failed))
        self.assertFalse(helper.chain_entry_running(entry(chain_started=5)))

    def test_since_keeps_the_first_start(self):
        c = self.chain()
        self.assertEqual(helper.chain_entry_since(c), 0)
        self.assertEqual(helper.chain_entry_since({**c, "chain_started": 9}), 9)
        self.assertEqual(
            helper.chain_entry_since({**c, "chain_started": 9, "chain_since": 4}), 4
        )

    def test_pending_leaves_out_a_running_chain(self):
        entries = [entry("a"), self.chain("c"), self.chain("r", chain_started=5),
                   self.chain("f", chain_started=5, error="x")]
        self.assertEqual([e["id"] for e in helper.queue_pending(entries)], ["a", "c"])

    def test_watcher_stays_for_a_running_chain_only(self):
        running = self.chain(chain_started=5)
        failed = self.chain(chain_started=5, error="x")
        self.assertTrue(helper.queue_needs_watcher([running]))
        self.assertTrue(helper.queue_needs_watcher([{**running, "paused": True}]))
        self.assertFalse(helper.queue_needs_watcher([failed]))
        self.assertFalse(helper.queue_needs_watcher([]))


class LaunchQueuedTests(ChainCase):
    def test_a_chain_is_not_launched_as_a_job(self):
        with mock.patch.object(helper.subprocess, "run") as run:
            jid, err = helper.launch_queued(self.chain(), self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("", helper.CHAIN_NOT_A_JOB_ERROR))
        run.assert_not_called()


# ── Starting the runner ──────────────────────────────────────────────────

class ChainWatchStartTests(ChainCase):
    def start(self, returncode=0, stdout="", stderr="", resume=False, e=None):
        done = mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)
        with mock.patch.object(helper.subprocess, "run", return_value=done) as run:
            result = helper._chain_watch_start(e or self.chain(), resume=resume)
        return result, run

    def test_missing_file(self):
        (started, err), run = self.start(e=self.chain(chain_path="/no/such.md"))
        self.assertEqual(started, 0)
        self.assertIn("chain file not found", err)
        run.assert_not_called()

    def test_runs_chain_watch_start_in_the_project(self):
        self.write_run(started=1234)
        (started, err), run = self.start()
        self.assertEqual((started, err), (1234, ""))
        argv = run.call_args[0][0]
        self.assertEqual(argv[1:], [str(SCRIPTS_DIR / "chain-watch.py"), "start",
                                    str(self.chain_file)])
        self.assertEqual(run.call_args[1]["cwd"], str(self.root))
        self.assertEqual(run.call_args[1]["env"]["CHAIN_ROOT"], str(self.root))

    def test_resume_is_passed_on(self):
        _result, run = self.start(resume=True)
        self.assertEqual(run.call_args[0][0][-1], "--resume")

    def test_the_runner_belongs_to_no_job(self):
        with mock.patch.dict(os.environ, {
            "CLAUDE_JOB_DIR": "/jobs/abcd1234", "SB_CHAIN_WATCH_ROOT": "/elsewhere",
        }):
            _result, run = self.start()
        env = run.call_args[1]["env"]
        self.assertNotIn("CLAUDE_JOB_DIR", env)
        self.assertNotIn("SB_CHAIN_WATCH_ROOT", env)

    def test_refusal_gives_its_first_line(self):
        (started, err), _run = self.start(
            returncode=4, stderr="\nA run of this chain is still going\nmore\n"
        )
        self.assertEqual((started, err), (0, "A run of this chain is still going"))

    def test_start_time_falls_back_to_now(self):
        (started, err), _run = self.start()      # no run record on disk
        self.assertEqual(err, "")
        self.assertAlmostEqual(started, time.time(), delta=5)

    def test_subprocess_error(self):
        with mock.patch.object(helper.subprocess, "run",
                               side_effect=OSError("no python")):
            started, err = helper._chain_watch_start(self.chain())
        self.assertEqual(started, 0)
        self.assertIn("chain launch failed", err)


class StartChainEntryTests(ChainCase):
    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("a"), self.chain("c1", after="queued:a"), entry("z", after="queued:c1"),
        ])

    def test_started_in_place(self):
        start = mock.Mock(return_value=(500, ""))
        self.assertEqual(
            helper.start_chain_entry(self.jobs_dir, "c1", start=start),
            ("chain_started", ""),
        )
        self.assertEqual([e["id"] for e in self.queue()], ["a", "c1", "z"])
        c = self.by_id()["c1"]
        self.assertEqual((c["chain_started"], c["chain_since"]), (500, 500))
        self.assertEqual(c["after"], ["queued:a"])
        self.assertEqual(self.by_id()["z"]["after"], ["queued:c1"])
        self.assertEqual(start.call_args[1], {"resume": False})
        self.assertEqual(start.call_args[0][0]["id"], "c1")

    def test_start_error_marks_it_failed_and_not_started(self):
        start = mock.Mock(return_value=(0, "A run of this chain is still going"))
        outcome = helper.start_chain_entry(self.jobs_dir, "c1", start=start)
        self.assertEqual(outcome, ("error", "A run of this chain is still going"))
        c = self.by_id()["c1"]
        self.assertEqual(c["error"], "A run of this chain is still going")
        self.assertNotIn("chain_started", c)
        self.assertEqual(helper.queue_entry_state(c), "failed")

    def test_raising_start_is_an_error(self):
        start = mock.Mock(side_effect=RuntimeError("kaboom"))
        outcome, detail = helper.start_chain_entry(self.jobs_dir, "c1", start=start)
        self.assertEqual(outcome, "error")
        self.assertTrue(detail.startswith("launch error:"))

    def test_a_running_chain_is_not_started_twice(self):
        start = mock.Mock(return_value=(500, ""))
        helper.start_chain_entry(self.jobs_dir, "c1", start=start)
        self.assertEqual(
            helper.start_chain_entry(self.jobs_dir, "c1", start=start), ("gone", "")
        )
        start.assert_called_once()

    def test_gone_or_not_a_chain(self):
        start = mock.Mock()
        self.assertEqual(helper.start_chain_entry(self.jobs_dir, "nope", start=start),
                         ("gone", ""))
        self.assertEqual(helper.start_chain_entry(self.jobs_dir, "a", start=start),
                         ("gone", ""))
        start.assert_not_called()

    def test_a_failed_run_is_resumed_and_keeps_its_first_start(self):
        queue = self.queue()
        queue[1].update(chain_started=500, chain_since=500, error="step 2 failed")
        helper.write_queue(self.jobs_dir, queue)
        start = mock.Mock(return_value=(900, ""))
        helper.start_chain_entry(self.jobs_dir, "c1", start=start)
        self.assertEqual(start.call_args[1], {"resume": True})
        c = self.by_id()["c1"]
        self.assertEqual((c["chain_started"], c["chain_since"]), (900, 500))
        self.assertNotIn("error", c)

    def test_a_failed_resume_stays_resumable(self):
        queue = self.queue()
        queue[1].update(chain_started=500, chain_since=500, error="step 2 failed")
        helper.write_queue(self.jobs_dir, queue)
        helper.start_chain_entry(
            self.jobs_dir, "c1", start=mock.Mock(return_value=(0, "busy")),
        )
        c = self.by_id()["c1"]
        self.assertEqual((c["chain_started"], c["error"]), (500, "busy"))

    def test_a_start_that_failed_before_running_starts_fresh(self):
        queue = self.queue()
        queue[1]["error"] = "chain file not found"
        helper.write_queue(self.jobs_dir, queue)
        start = mock.Mock(return_value=(900, ""))
        helper.start_chain_entry(self.jobs_dir, "c1", start=start)
        self.assertEqual(start.call_args[1], {"resume": False})


# ── Following the run ────────────────────────────────────────────────────

class ChainPhaseTests(ChainCase):
    def phase(self, started=1000, now=None, **kw):
        return helper.chain_entry_phase(
            self.chain(chain_started=started, **kw),
            time.time() if now is None else now,
        )

    def test_running_while_the_runner_lives(self):
        self.write_run(started=1000, pid=os.getpid())
        self.assertEqual(self.phase(), ("running", ""))

    def test_finished_on_exit_zero_with_no_step_left(self):
        self.write_run(started=1000, exit_code=0)
        self.assertEqual(self.phase(), ("finished", ""))

    def test_exit_zero_with_a_stopped_step_is_a_failure(self):
        self.write_run(started=1000, exit_code=0)
        self.write_runner_state(("done", "one"), ("stopped", "two"))
        self.assertEqual(
            self.phase(), ("failed", "chain stopped at step 2: two (stopped)")
        )

    def test_failed_step_is_named(self):
        self.write_run(started=1000, exit_code=1)
        self.write_runner_state(("done", "one"), ("failed", "two"), ("pending", "x"))
        self.assertEqual(
            self.phase(), ("failed", "chain stopped at step 2: two (failed)")
        )

    def test_failure_before_any_step(self):
        self.write_run(started=1000, exit_code=1)
        self.assertEqual(
            self.phase(), ("failed", "the chain's runner exited with code 1")
        )

    def test_runner_gone_without_an_exit_code(self):
        self.write_run(started=1000, pid=DEAD_PID)
        self.assertEqual(self.phase(), ("failed", helper.CHAIN_RUNNER_GONE_ERROR))

    def test_no_run_record_yet_is_still_starting(self):
        self.assertEqual(self.phase(started=1000, now=1030), ("running", ""))

    def test_no_run_record_after_the_grace(self):
        verdict, detail = self.phase(
            started=1000, now=1000 + helper.CHAIN_START_GRACE_SECS + 1
        )
        self.assertEqual(verdict, "failed")
        self.assertIn("no run record", detail)

    def test_an_earlier_runs_record_does_not_count(self):
        self.write_run(started=500, exit_code=0)     # last week's run
        self.assertEqual(self.phase(started=1000, now=1010), ("running", ""))

    def test_a_later_manual_rerun_is_followed(self):
        self.write_run(started=2000, pid=os.getpid())
        self.assertEqual(self.phase(started=1000), ("running", ""))


class RunnerGoneTests(unittest.TestCase):
    def test_own_child_is_collected_when_it_ends(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertFalse(helper.chain_runner_gone(proc.pid))
            proc.kill()
            deadline = time.time() + 5
            while not helper.chain_runner_gone(proc.pid) and time.time() < deadline:
                time.sleep(0.05)
            self.assertTrue(helper.chain_runner_gone(proc.pid))
            # Collected: it is no zombie that still answers a signal.
            self.assertFalse(helper._pid_alive(proc.pid))
        finally:
            proc.wait()

    def test_another_live_process(self):
        with mock.patch.object(helper, "_pid_is_zombie", return_value=False):
            self.assertFalse(helper.chain_runner_gone(os.getppid()))

    def test_another_process_that_is_a_zombie(self):
        with mock.patch.object(helper, "_pid_is_zombie", return_value=True):
            self.assertTrue(helper.chain_runner_gone(os.getppid()))

    def test_no_such_process(self):
        self.assertTrue(helper.chain_runner_gone(DEAD_PID))


class FirstVersionEntryTests(ChainCase):
    """An entry the first version started: `chain_pid`, no run record."""

    def test_followed_by_its_process(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            legacy = self.chain(chain_pid=proc.pid)
            self.assertEqual(helper.chain_entry_phase(legacy), ("running", ""))
            proc.kill()
            deadline = time.time() + 5
            while (helper.chain_entry_phase(legacy)[0] == "running"
                   and time.time() < deadline):
                time.sleep(0.05)
            self.assertEqual(helper.chain_entry_phase(legacy), ("finished", ""))
        finally:
            proc.wait()

    def test_a_state_file_left_behind_means_it_failed(self):
        self.write_runner_state(("done", "one"), ("failed", "two"))
        self.assertEqual(
            helper.chain_entry_phase(self.chain(chain_pid=DEAD_PID)),
            ("failed", "chain stopped at step 2: two (failed)"),
        )

    def test_tick_takes_it_out_when_its_process_is_gone(self):
        helper.write_queue(self.jobs_dir, [self.chain(chain_pid=DEAD_PID)])
        with mock.patch.object(helper, "read_roster", return_value={}), \
                mock.patch.object(helper, "read_process_table", return_value=({}, {})):
            events = helper.queue_tick(self.jobs_dir, self.sidecar, self.archive_dir, {})
        self.assertEqual([(q, o) for q, o, _ in events], [("c1", "chain_finished")])
        self.assertEqual(self.queue(), [])

    def test_restarting_it_drops_the_pid(self):
        helper.write_queue(self.jobs_dir, [
            self.chain(chain_pid=DEAD_PID, error="chain stopped at step 2"),
        ])
        start = mock.Mock(return_value=(900, ""))
        helper.start_chain_entry(self.jobs_dir, "c1", start=start)
        c = self.by_id()["c1"]
        self.assertNotIn("chain_pid", c)
        self.assertEqual(c["chain_started"], 900)
        self.assertEqual(start.call_args[1], {"resume": True})


# ── When the run ends ────────────────────────────────────────────────────

class FinishTests(ChainCase):
    def test_last_step_job_of_this_run(self):
        t0 = "2026-01-02T00:00:00Z"
        write_state(self.jobs_dir, "old2", name="[C] Demo [2/2] two",
                    createdAt="2026-01-01T00:00:00Z")
        write_state(self.jobs_dir, "new1", name="[C] Demo [1/2] one", createdAt=t0)
        write_state(self.jobs_dir, "other", name="[C] Other [2/2] two", createdAt=t0)
        since = int(chains.job_timestamp({"createdAt": t0}))
        e = self.chain(chain_started=since, chain_since=since)
        self.assertEqual(helper.chain_last_step_job(self.jobs_dir, e), "new1")
        write_state(self.jobs_dir, "new2", name="[C] Demo [2/2] two",
                    createdAt="2026-01-02T00:10:00Z")
        self.assertEqual(helper.chain_last_step_job(self.jobs_dir, e), "new2")

    def test_no_job_found(self):
        self.assertEqual(
            helper.chain_last_step_job(self.jobs_dir, self.chain(chain_started=5)), ""
        )

    def test_steps_behind_it_move_to_the_last_step(self):
        write_state(self.jobs_dir, "s2", name="[C] Demo [2/2] two")
        c = self.chain(chain_pid=DEAD_PID)
        helper.write_queue(self.jobs_dir, [c, entry("z", after="queued:c1")])
        self.assertEqual(helper.finish_chain_entry(self.jobs_dir, c), "s2")
        self.assertEqual([(e["id"], e["after"]) for e in self.queue()], [("z", ["s2"])])

    def test_without_a_job_they_point_at_the_entry_id(self):
        c = self.chain(chain_started=5)
        helper.write_queue(self.jobs_dir, [c, entry("z", after="queued:c1")])
        self.assertEqual(helper.finish_chain_entry(self.jobs_dir, c), "c1")
        self.assertEqual(self.queue()[0]["after"], ["c1"])

    def test_the_queue_can_be_followed_through_the_chain(self):
        """queue_heirs: the queue that hung off j1 hangs off the last step."""
        write_state(self.jobs_dir, "s2", name="[C] Demo [2/2] two")
        c = self.chain(chain_pid=DEAD_PID)
        helper.write_queue(self.jobs_dir, [c])
        helper.finish_chain_entry(self.jobs_dir, c)
        heirs = helper.queue_heirs(helper.read_queue_gone(self.jobs_dir))
        self.assertEqual(heirs, {"j1": ["s2"]})

    def test_settle_marks_a_failed_run_and_keeps_the_entry(self):
        entries = [self.chain(chain_started=5), entry("z", after="queued:c1")]
        helper.write_queue(self.jobs_dir, entries)
        events = helper.settle_chain_entries(
            self.jobs_dir, entries, phase=lambda e, now: ("failed", "step 2 failed"),
        )
        self.assertEqual(events, [("c1", "chain_failed", "step 2 failed")])
        self.assertEqual(self.by_id()["c1"]["error"], "step 2 failed")
        self.assertEqual(entries[0]["error"], "step 2 failed")
        self.assertEqual(self.by_id()["z"]["after"], ["queued:c1"])

    def test_settle_leaves_running_and_unstarted_chains_alone(self):
        entries = [self.chain("r", chain_started=5), self.chain("q")]
        helper.write_queue(self.jobs_dir, entries)
        phase = mock.Mock(return_value=("running", ""))
        self.assertEqual(
            helper.settle_chain_entries(self.jobs_dir, entries, phase=phase), []
        )
        self.assertEqual([c[0][0]["id"] for c in phase.call_args_list], ["r"])
        self.assertEqual(len(self.queue()), 2)

    def test_a_bad_read_does_not_end_the_watch(self):
        entries = [self.chain(chain_started=5)]
        helper.write_queue(self.jobs_dir, entries)
        events = helper.settle_chain_entries(
            self.jobs_dir, entries, phase=mock.Mock(side_effect=OSError("disk")),
        )
        self.assertEqual([(q, o) for q, o, _ in events], [("c1", "chain_check_error")])
        self.assertEqual(len(self.queue()), 1)


class EntryVerdictTests(ChainCase):
    def verdict(self, e, entries, statuses=None):
        return helper.entry_verdict(
            e, {x["id"]: x for x in entries},
            lambda pid: (statuses or {}).get(pid, "running"), gone={}, now=0,
        )

    def test_waits_behind_a_running_chain(self):
        c, z = self.chain(chain_started=5), entry("z", after="queued:c1")
        self.assertEqual(self.verdict(z, [c, z]), ("running", ""))

    def test_waits_behind_a_failed_chain(self):
        c = self.chain(chain_started=5, error="step 2 failed")
        z = entry("z", after="queued:c1")
        self.assertEqual(self.verdict(z, [c, z]), ("running", ""))

    def test_a_job_that_failed_to_launch_still_fails_what_is_behind_it(self):
        a, z = entry("a", error="boom"), entry("z", after="queued:a")
        self.assertEqual(self.verdict(z, [a, z])[0], "error")


class QueueTickTests(ChainCase):
    def setUp(self):
        super().setUp()
        for target, value in (
            ("read_roster", {}), ("read_process_table", ({}, {})),
        ):
            p = mock.patch.object(helper, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.launch = mock.Mock(return_value=("new1", ""))
        self.start = mock.Mock(return_value=("chain_started", ""))

    def tick(self, verdicts, phase=None):
        phase = phase or (lambda e, now=None: ("running", ""))
        with mock.patch.object(helper, "chain_entry_phase", side_effect=phase):
            return helper.queue_tick(
                self.jobs_dir, self.sidecar, self.archive_dir, {}, now=0,
                launch=self.launch, start_chain=self.start,
                status=lambda after, *a, **k: verdicts.get(after, "running"),
            )

    def test_a_chain_is_started_not_launched(self):
        helper.write_queue(self.jobs_dir, [self.chain()])
        events = self.tick({"j1": "finished"})
        self.start.assert_called_once_with(self.jobs_dir, "c1")
        self.launch.assert_not_called()
        self.assertEqual(events, [("c1", "chain_started", "")])
        self.assertEqual(len(self.queue()), 1)      # never claimed

    def test_it_waits_for_its_parent(self):
        helper.write_queue(self.jobs_dir, [self.chain()])
        self.assertEqual(self.tick({"j1": "running"}), [])
        self.start.assert_not_called()

    def test_a_paused_chain_is_skipped(self):
        helper.write_queue(self.jobs_dir, [self.chain(paused=True)])
        self.tick({"j1": "finished"})
        self.start.assert_not_called()

    def test_start_error_is_logged(self):
        helper.write_queue(self.jobs_dir, [self.chain()])
        self.start.return_value = ("error", "chain file not found")
        self.assertEqual(
            self.tick({"j1": "finished"}), [("c1", "error", "chain file not found")]
        )

    def test_what_is_behind_a_running_chain_waits(self):
        helper.write_queue(self.jobs_dir, [
            self.chain(chain_started=5), entry("z", after="queued:c1"),
        ])
        self.assertEqual(self.tick({"j1": "finished"}), [])
        self.start.assert_not_called()      # not started a second time
        self.launch.assert_not_called()
        self.assertEqual(len(self.queue()), 2)

    def test_what_is_behind_it_goes_on_in_the_tick_it_finishes(self):
        write_state(self.jobs_dir, "s2", name="[C] Demo [2/2] two")
        helper.write_queue(self.jobs_dir, [
            self.chain(chain_pid=DEAD_PID), entry("z", after="queued:c1"),
        ])
        events = self.tick(
            {"j1": "finished", "s2": "finished"},
            phase=lambda e, now=None: ("finished", ""),
        )
        self.assertEqual(events, [("c1", "chain_finished", "s2"),
                                  ("z", "launched", "new1")])
        self.assertEqual(self.launch.call_args[0][0]["id"], "z")
        self.assertEqual(self.queue(), [])

    def test_what_is_behind_a_failed_chain_waits_and_is_not_failed(self):
        helper.write_queue(self.jobs_dir, [
            self.chain(chain_started=5), entry("z", after="queued:c1"),
        ])
        events = self.tick(
            {"j1": "finished"}, phase=lambda e, now=None: ("failed", "step 2 failed"),
        )
        self.assertEqual(events, [("c1", "chain_failed", "step 2 failed")])
        self.launch.assert_not_called()
        q = self.by_id()
        self.assertEqual(q["c1"]["error"], "step 2 failed")
        self.assertNotIn("error", q["z"])
        # ... and still does on the next pass: nothing is retried untold.
        self.assertEqual(self.tick({"j1": "finished"}), [])
        self.start.assert_not_called()
        self.assertNotIn("error", self.by_id()["z"])

    def test_a_chain_behind_a_failed_job_is_marked(self):
        helper.write_queue(self.jobs_dir, [self.chain()])
        events = self.tick({"j1": "failed"})
        self.assertEqual([(q, o) for q, o, _ in events], [("c1", "error")])
        self.start.assert_not_called()


# ── The real chain-watch.py, a fake runner ───────────────────────────────

class RealChainWatchTests(ChainCase):
    """start_chain_entry and queue_tick against scripts/chain-watch.py, with
    a stand-in for the runner (no claude is launched)."""

    def setUp(self):
        super().setUp()
        runner = self.base / "fake-runner.py"
        runner.write_text(FAKE_RUNNER)
        runner.chmod(0o755)
        self.argv_log = self.base / "argv.log"
        env = mock.patch.dict(os.environ, {
            "SB_CHAIN_WATCH_RUNNER": str(runner),
            "FAKE_CHAIN_ARGV": str(self.argv_log),
            "FAKE_CHAIN_SECS": "0.3",
        })
        env.start()
        self.addCleanup(env.stop)
        for target, value in (
            ("read_roster", {}), ("read_process_table", ({}, {})),
        ):
            p = mock.patch.object(helper, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.launch = mock.Mock(return_value=("new1", ""))

    def tick(self, verdicts):
        return helper.queue_tick(
            self.jobs_dir, self.sidecar, self.archive_dir, {}, launch=self.launch,
            status=lambda after, *a, **k: verdicts.get(after, "running"),
        )

    def runner_calls(self, count):
        """The fake runner's argument lines, once it was started `count` times."""
        deadline = time.time() + 15
        while time.time() < deadline:
            lines = (self.argv_log.read_text().splitlines()
                     if self.argv_log.exists() else [])
            if len(lines) >= count:
                return lines
            time.sleep(0.05)
        self.fail(f"the fake runner was not started {count} time(s)")

    def wait_until_ended(self):
        deadline = time.time() + 15
        while time.time() < deadline:
            e = self.by_id().get("c1")
            if e is None or helper.chain_entry_phase(e)[0] != "running":
                return
            time.sleep(0.1)
        self.fail("the fake runner did not end")

    def test_a_run_that_finishes(self):
        helper.write_queue(self.jobs_dir, [self.chain(), entry("z", after="queued:c1")])
        self.assertEqual(self.tick({"j1": "finished"}), [("c1", "chain_started", "")])
        c = self.by_id()["c1"]
        self.assertEqual(helper.queue_entry_state(c), "running")
        self.assertTrue(self.paths()["run_file"].is_file())
        self.assertEqual(self.tick({"j1": "finished"}), [])     # still running
        self.launch.assert_not_called()
        self.wait_until_ended()
        events = self.tick({"j1": "finished", "c1": "finished"})
        self.assertEqual([(q, o) for q, o, _ in events],
                         [("c1", "chain_finished"), ("z", "launched")])
        self.assertEqual(self.queue(), [])
        self.assertEqual(self.runner_calls(1)[0].split()[1:], ["--stop-on-fail"])

    def test_a_run_that_fails_then_resumes(self):
        helper.write_queue(self.jobs_dir, [self.chain(), entry("z", after="queued:c1")])
        with mock.patch.dict(os.environ, {"FAKE_CHAIN_EXIT": "1"}):
            self.tick({"j1": "finished"})
            self.wait_until_ended()
            events = self.tick({"j1": "finished"})
        self.assertEqual(events, [
            ("c1", "chain_failed", "chain stopped at step 2: two (failed)"),
        ])
        self.launch.assert_not_called()
        failed = self.by_id()["c1"]
        self.assertEqual(helper.queue_entry_state(failed), "failed")
        first = failed["chain_started"]
        # Started again by hand: it resumes, and this time it finishes.
        self.assertEqual(helper.start_chain_entry(self.jobs_dir, "c1"),
                         ("chain_started", ""))
        self.assertIn("--resume", self.runner_calls(2)[-1])
        self.assertEqual(self.by_id()["c1"]["chain_since"], first)
        self.wait_until_ended()
        events = self.tick({"j1": "finished", "c1": "finished"})
        self.assertEqual([(q, o) for q, o, _ in events],
                         [("c1", "chain_finished"), ("z", "launched")])

    def test_a_second_start_while_it_runs_is_refused_by_chain_watch(self):
        with mock.patch.dict(os.environ, {"FAKE_CHAIN_SECS": "3"}):
            helper.write_queue(self.jobs_dir, [self.chain(), self.chain("c2")])
            self.assertEqual(helper.start_chain_entry(self.jobs_dir, "c1")[0],
                             "chain_started")
            outcome, detail = helper.start_chain_entry(self.jobs_dir, "c2")
        self.assertEqual(outcome, "error")
        self.assertIn("still going", detail)


if __name__ == "__main__":
    unittest.main()
