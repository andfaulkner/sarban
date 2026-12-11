#!/usr/bin/env python3
"""Unit tests for live job-activity detection (helper + dashboard wiring).

A live Claude job's state comes from the turn hook's record first, then from
its state file's `tempo` (test_turns.py covers both). What is tested here is
the rest: the evidence that decides when neither says (output landing in the
main or subagent transcripts, a live worker tree running tool shells, busy
cpu), the state file's "blocked" and "turn over" (TurnOver), the
process-table parser, transcript tail timestamps, job_activity levels,
effective_state / is_zombie, and the dash wiring.

Run directly:  python3 tests/sb-agents/test_dash_activity.py
"""

import importlib.util
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

# No test here may read the real turn-hook records.
_TURNS_TMP = tempfile.TemporaryDirectory()
os.environ["SB_AGENTS_TURNS_DIR"] = _TURNS_TMP.name

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
helper = dash._helper

NOW = 1_800_000_000.0


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z"
    )


def write_jsonl(path, stamps, trailer=()):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"type": "assistant", "timestamp": iso(s)}) for s in stamps
    ]
    lines.extend(trailer)
    Path(path).write_text("\n".join(lines) + "\n")


def away_summary_line(epoch):
    return json.dumps({"type": "system", "subtype": "away_summary",
                       "timestamp": iso(epoch), "content": "recap"})


def proc(ppid, comm="claude", cpu=0.0, rss=1000, stopped=False):
    return {"ppid": ppid, "rss": rss, "cpu": cpu, "comm": comm,
            "stopped": stopped}


def table(procs):
    children = {}
    for pid, p in procs.items():
        children.setdefault(p["ppid"], []).append(pid)
    return procs, children


class ProcessTable(unittest.TestCase):
    PS = (
        "    1     0   4000   0:00.77 Ss /sbin/launchd\n"
        "  100     1  20000  75:11.62 S+ /Applications/My App/bin/claude\n"
        "  101   100   3000 1-02:03:04 Ss -zsh\n"
        "  102   100   2000  01:02:03 TN node\n"
        "garbage line\n"
    )

    def parsed(self):
        with mock.patch.object(
            helper.subprocess, "check_output", return_value=self.PS
        ):
            return helper.read_process_table()

    def test_cpu_time_formats(self):
        procs, _ = self.parsed()
        self.assertAlmostEqual(procs[1]["cpu"], 0.77)
        self.assertAlmostEqual(procs[100]["cpu"], 75 * 60 + 11.62)
        self.assertEqual(procs[101]["cpu"], 86400 + 2 * 3600 + 3 * 60 + 4)
        self.assertEqual(procs[102]["cpu"], 3600 + 2 * 60 + 3)

    def test_fields_and_comm_with_spaces(self):
        procs, children = self.parsed()
        self.assertEqual(procs[100]["ppid"], 1)
        self.assertEqual(procs[100]["rss"], 20000)
        self.assertEqual(procs[100]["comm"], "/Applications/My App/bin/claude")
        self.assertEqual(sorted(children[100]), [101, 102])
        self.assertNotIn("garbage", procs)

    def test_stopped_flag_from_stat(self):
        procs, _ = self.parsed()
        self.assertTrue(procs[102]["stopped"])
        self.assertEqual(
            [p for p, v in procs.items() if v["stopped"]], [102])

    def test_legacy_wrapper_returns_rss_and_children(self):
        with mock.patch.object(
            helper.subprocess, "check_output", return_value=self.PS
        ):
            rss_map, children = helper._read_process_table()
        self.assertEqual(rss_map[100], 20000)
        self.assertEqual(sorted(children[100]), [101, 102])

    def test_ps_failure_gives_empty_tables(self):
        with mock.patch.object(
            helper.subprocess, "check_output", side_effect=OSError
        ):
            self.assertEqual(helper.read_process_table(), ({}, {}))

    def test_tree_helpers(self):
        procs, children = table({
            10: proc(1, cpu=1.0),
            11: proc(10, "-zsh", cpu=0.5),
            12: proc(10, "/bin/bash", cpu=0.25),
            13: proc(11, "node", cpu=2.0),
            99: proc(1, "zsh", cpu=9.0),
        })
        self.assertEqual(sorted(helper.tree_pids(10, children)),
                         [10, 11, 12, 13])
        self.assertAlmostEqual(helper.tree_cpu_secs(10, procs, children), 3.75)
        self.assertEqual(helper.tree_tool_shells(10, procs, children), 2)


class TranscriptLastTs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "t.jsonl"

    def ts(self, cache=None):
        return helper.transcript_last_ts(self.path, cache, now=NOW)

    def test_newest_timestamp_ignores_untimestamped_trailer(self):
        write_jsonl(
            self.path, [NOW - 300, NOW - 100],
            trailer=['{"type":"summary"}', '{"type":"meta","x":1}'],
        )
        self.assertAlmostEqual(self.ts(), NOW - 100, places=3)

    def test_max_not_last(self):
        write_jsonl(self.path, [NOW - 10, NOW - 500])
        self.assertAlmostEqual(self.ts(), NOW - 10, places=3)

    def test_nested_timestamp_in_tool_result_is_ignored(self):
        write_jsonl(
            self.path, [NOW - 400, NOW - 200],
            trailer=[json.dumps({
                "type": "user",
                "toolUseResult": {"timestamp": iso(NOW - 1)},
                "message": {"content": '"timestamp":"%s"' % iso(NOW - 2)},
            })],
        )
        self.assertAlmostEqual(self.ts(), NOW - 200, places=3)

    def test_future_top_level_timestamp_is_ignored(self):
        write_jsonl(self.path, [NOW - 50, NOW + 3600])
        self.assertAlmostEqual(self.ts(), NOW - 50, places=3)

    def test_small_clock_skew_is_tolerated(self):
        write_jsonl(self.path, [NOW + 60])
        self.assertAlmostEqual(self.ts(), NOW + 60, places=3)

    def test_partial_first_line_in_tail_is_dropped(self):
        pad = [NOW - 9000] * 1200
        write_jsonl(self.path, pad)
        with open(self.path, "a") as f:
            f.write(json.dumps({"timestamp": iso(NOW - 30)}) + "\n")
        self.assertGreater(os.path.getsize(self.path),
                           helper.TRANSCRIPT_TAIL_BYTES)
        self.assertAlmostEqual(self.ts(), NOW - 30, places=3)

    def test_only_reads_the_tail(self):
        write_jsonl(self.path, [NOW - 1])
        big = "x" * (helper.TRANSCRIPT_TAIL_BYTES + 10)
        with open(self.path, "a") as f:
            f.write(json.dumps({"pad": big}) + "\n")
        self.assertIsNone(self.ts())

    def test_cache_reused_until_file_changes(self):
        write_jsonl(self.path, [NOW - 50])
        cache = {}
        self.assertAlmostEqual(self.ts(cache), NOW - 50, places=3)
        st = os.stat(self.path)
        os.utime(self.path, (st.st_atime, st.st_mtime))
        with mock.patch("builtins.open", side_effect=AssertionError("reread")):
            self.assertAlmostEqual(self.ts(cache), NOW - 50, places=3)
        os.utime(self.path, (st.st_atime, st.st_mtime + 5))
        write_jsonl(self.path, [NOW - 50, NOW - 5])
        self.assertAlmostEqual(self.ts(cache), NOW - 5, places=3)

    def test_missing_and_unreadable_give_none(self):
        self.assertIsNone(self.ts())
        write_jsonl(self.path, [NOW])
        with mock.patch("builtins.open", side_effect=OSError):
            self.assertIsNone(self.ts())

    def test_away_summary_is_not_output(self):
        # Claude Code writes this recap minutes after a turn ended
        write_jsonl(self.path, [NOW - 1500], trailer=[away_summary_line(NOW - 20)])
        self.assertAlmostEqual(self.ts(), NOW - 1500, places=3)

    def test_other_system_entries_still_count(self):
        write_jsonl(self.path, [NOW - 1500], trailer=[json.dumps({
            "type": "system", "subtype": "api_error",
            "timestamp": iso(NOW - 20),
        })])
        self.assertAlmostEqual(self.ts(), NOW - 20, places=3)


class JobActivity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.main = self.root / "proj" / "sess1.jsonl"

    def job(self, state="working", main_age=3600, updated_age=3600,
            backend="claude", **extra):
        if main_age is not None:
            write_jsonl(self.main, [NOW - main_age])
        j = {
            "_id": "job1",
            "state": state,
            "updatedAt": iso(NOW - updated_age),
            "linkScanPath": str(self.main),
            "sessionId": "sess1",
        }
        j.update(extra)
        return j

    def subagent(self, age, name="agent-a.jsonl"):
        path = self.main.parent / "sess1" / "subagents" / name
        write_jsonl(path, [NOW - age])
        os.utime(path, (NOW - age, NOW - age))
        return path

    def act(self, job, pids=None, roster=None, prev_cpu=None, mono=1000.0):
        procs, children = table(pids or {})
        return helper.job_activity(
            job, roster if roster is not None else {}, procs, children,
            prev_cpu, now=NOW, cache={}, mono=mono,
        )

    def test_dead_working_is_stale(self):
        a = self.act(self.job("working"), roster={"job1": 50})
        self.assertFalse(a["alive"])
        self.assertEqual(a["level"], helper.ACTIVITY_STALE)

    def test_dead_done_is_none(self):
        a = self.act(self.job("done"))
        self.assertEqual(a["level"], helper.ACTIVITY_NONE)

    def test_alive_recent_main_transcript_is_active(self):
        a = self.act(self.job(main_age=20), {50: proc(1)}, {"job1": 50})
        self.assertTrue(a["alive"])
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        self.assertAlmostEqual(a["last_output"], NOW - 20, places=3)

    def test_alive_old_with_tool_shell_is_active(self):
        pids = {50: proc(1), 51: proc(50, "/bin/zsh")}
        a = self.act(self.job(), pids, {"job1": 50})
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        self.assertEqual(a["tool_shells"], 1)

    def test_alive_old_with_recent_subagent_is_active(self):
        job = self.job()
        self.subagent(10)
        self.subagent(5000, "agent-b.jsonl")
        a = self.act(job, {50: proc(1)}, {"job1": 50})
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        self.assertEqual(a["bg_active"], 1)
        self.assertAlmostEqual(a["last_output"], NOW - 10, places=3)

    def test_alive_old_with_cpu_delta_is_active(self):
        pids = {50: proc(1, cpu=100.0)}
        prev = {"job1": (90.0, 990.0)}  # 10s over 10s = 1.0 cpu/s
        a = self.act(self.job(), pids, {"job1": 50}, prev_cpu=prev, mono=1000.0)
        self.assertTrue(a["cpu_busy"])
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)

    def test_idle_cpu_delta_stays_idle(self):
        pids = {50: proc(1, cpu=90.15)}
        prev = {"job1": (90.0, 990.0)}  # 0.015 cpu/s
        a = self.act(self.job(), pids, {"job1": 50}, prev_cpu=prev, mono=1000.0)
        self.assertFalse(a["cpu_busy"])
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)

    def test_first_pass_old_transcript_is_idle(self):
        a = self.act(self.job(), {50: proc(1, cpu=500.0)}, {"job1": 50})
        self.assertFalse(a["cpu_busy"])
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)
        self.assertEqual(a["cpu_secs"], 500.0)

    def test_old_subagent_files_are_not_scanned(self):
        job = self.job()
        path = self.subagent(10)
        os.utime(path, (NOW - 3 * 86400, NOW - 3 * 86400))
        self.assertEqual(helper.subagent_transcripts(job, NOW), [])

    def test_devin_uses_lock_pid(self):
        job = {"_id": "dev1", "backend": "devin", "state": "open",
               "_pid": 77, "updatedAt": iso(NOW - 9999), "sessionId": "dev1"}
        a = self.act(job, {77: proc(1)})
        self.assertTrue(a["alive"])
        self.assertEqual(a["pid"], 77)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)
        dead = self.act(dict(job, _pid=78), {77: proc(1)})
        self.assertEqual(dead["level"], helper.ACTIVITY_STALE)

    def test_devin_transcript_mtime_counts_as_output(self):
        tdir = self.root / "transcripts"
        tdir.mkdir()
        tfile = tdir / "dev1.json"
        tfile.write_text("{}")
        os.utime(tfile, (NOW - 5, NOW - 5))
        job = {"_id": "dev1", "backend": "devin", "state": "open",
               "_pid": 77, "updatedAt": iso(NOW - 9999), "sessionId": "dev1"}
        with mock.patch.object(helper, "DEVIN_TRANSCRIPTS_DIR", tdir):
            with mock.patch.object(
                helper, "find_devin_transcript",
                side_effect=lambda sid: str(tfile),
            ):
                a = self.act(job, {77: proc(1)})
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)


class PauseResume(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(helper, "DEVIN_BIN", "devin")
        patcher.start()
        self.addCleanup(patcher.stop)

    def tree(self, host_stopped=False, child_stopped=True):
        return table({
            50: proc(1, "claude bg-pty-host", stopped=host_stopped),
            51: proc(50, "claude bg-spare", stopped=child_stopped),
            52: proc(51, "node", stopped=child_stopped),
            53: proc(50, "caffeinate", stopped=child_stopped),
        })

    def test_claude_targets_are_host_children(self):
        _, children = self.tree()
        self.assertEqual(helper.pause_targets("claude", 50, children), [51, 53])
        self.assertEqual(helper.pause_targets("claude", 99, children), [])

    def test_devin_targets_frontend_when_parent_is_devin(self):
        with mock.patch.object(helper, "_ps_parent",
                               return_value=(40, "/usr/local/bin/devin")):
            self.assertEqual(helper.pause_targets("devin", 77, {}), [40])
        with mock.patch.object(helper, "_ps_parent",
                               return_value=(40, "/bin/zsh")):
            self.assertEqual(helper.pause_targets("devin", 77, {}), [77])
        with mock.patch.object(helper, "_ps_parent", return_value=(1, "launchd")):
            self.assertEqual(helper.pause_targets("devin", 77, {}), [77])

    def test_devin_targets_from_process_table(self):
        procs, children = table({
            40: proc(10, "/usr/local/bin/devin"), 77: proc(40, "devin"),
        })
        self.assertEqual(helper.pause_targets("devin", 77, children, procs), [40])
        orphan, ochildren = table({77: proc(1, "devin")})
        self.assertEqual(helper.pause_targets("devin", 77, ochildren, orphan), [77])

    def test_job_paused_claude(self):
        procs, children = self.tree()
        self.assertTrue(helper.job_paused("claude", 50, procs, children))
        procs, children = self.tree(host_stopped=True, child_stopped=False)
        self.assertFalse(helper.job_paused("claude", 50, procs, children))
        procs, children = self.tree()
        procs[53]["stopped"] = False
        self.assertFalse(helper.job_paused("claude", 50, procs, children))
        lone, lchildren = table({50: proc(1, stopped=True)})
        self.assertFalse(helper.job_paused("claude", 50, lone, lchildren))

    def test_job_paused_tolerates_missing_stopped_key(self):
        procs = {50: {"ppid": 1, "rss": 1, "cpu": 0.0, "comm": "c"},
                 51: {"ppid": 50, "rss": 1, "cpu": 0.0, "comm": "c"}}
        _, children = table(procs)
        self.assertFalse(helper.job_paused("claude", 50, procs, children))

    def test_signal_order_and_counts(self):
        procs, children = self.tree(child_stopped=False)
        with mock.patch.object(helper.os, "kill") as kill:
            n = helper.pause_tree("claude", 50, procs, children)
        sent = [c.args for c in kill.call_args_list]
        self.assertEqual(n, 3)
        self.assertEqual({s for _, s in sent}, {helper.signal.SIGSTOP})
        self.assertNotIn(50, [p for p, _ in sent])
        order = [p for p, _ in sent]
        self.assertLess(order.index(51), order.index(52))
        with mock.patch.object(helper.os, "kill") as kill:
            n = helper.resume_tree("claude", 50, procs, children)
        sent = [c.args for c in kill.call_args_list]
        order = [p for p, _ in sent]
        self.assertEqual(n, 3)
        self.assertEqual({s for _, s in sent}, {helper.signal.SIGCONT})
        self.assertLess(order.index(52), order.index(51))

    def test_nothing_to_signal(self):
        lone, children = table({50: proc(1)})
        with mock.patch.object(helper.os, "kill") as kill:
            self.assertEqual(helper.pause_tree("claude", 50, lone, children), 0)
            self.assertEqual(helper.resume_tree("claude", 50, lone, children), 0)
        kill.assert_not_called()

    def test_vanished_process_is_tolerated(self):
        procs, children = self.tree(child_stopped=False)
        with mock.patch.object(helper.os, "kill",
                               side_effect=ProcessLookupError):
            self.assertEqual(helper.pause_tree("claude", 50, procs, children), 3)

    def test_devin_tree_signalled_from_frontend(self):
        procs, children = table({
            40: proc(10, "devin"), 77: proc(40, "devin"), 78: proc(77, "node"),
        })
        with mock.patch.object(helper.os, "kill") as kill:
            n = helper.pause_tree("devin", 77, procs, children)
        self.assertEqual(n, 3)
        self.assertEqual(kill.call_args_list[0].args[0], 40)

    def test_job_activity_paused_claude_and_devin(self):
        procs, children = self.tree()
        job = {"_id": "job1", "state": "working", "updatedAt": iso(NOW)}
        a = helper.job_activity(job, {"job1": 50}, procs, children,
                                now=NOW, cache={})
        self.assertTrue(a["paused"])
        self.assertEqual(a["level"], helper.ACTIVITY_PAUSED)
        self.assertEqual(helper.effective_state(job, a), "paused")
        self.assertFalse(helper.is_zombie(job, a))
        dprocs, dchildren = table({
            40: proc(10, "devin", stopped=True),
            77: proc(40, "devin", stopped=True),
        })
        djob = {"_id": "d1", "backend": "devin", "state": "open", "_pid": 77,
                "updatedAt": iso(NOW)}
        a = helper.job_activity(djob, {}, dprocs, dchildren, now=NOW, cache={})
        self.assertEqual(a["level"], helper.ACTIVITY_PAUSED)
        self.assertEqual(helper.effective_state(djob, a), "paused")

    def test_running_job_is_not_paused(self):
        procs, children = self.tree(child_stopped=False)
        job = {"_id": "job1", "state": "working", "updatedAt": iso(NOW)}
        a = helper.job_activity(job, {"job1": 50}, procs, children,
                                now=NOW, cache={})
        self.assertFalse(a["paused"])
        self.assertNotEqual(a["level"], helper.ACTIVITY_PAUSED)

    def test_state_color(self):
        self.assertEqual(helper.state_color("paused"), "\033[34m")


HEARTBEAT = (b"2026-10-14T15:00:00.000000Z  INFO run_acp_server: "
             b"chisel_agent::skills_loading: skills discovery: cwd=/x\n")
SPAN = b'run_acp_server:acp_bridge_dispatch{method="session/prompt" queue_wait_ms=0}'
PROMPT_START = (b"2026-10-14T15:26:00.000000Z  INFO " + SPAN
                + b":prompt:session_db_call: chisel_agent::session_db: close time.busy=1ms time.idle=2ms\n")
NESTED_CLOSE = (b"2026-10-14T15:26:30.000000Z  INFO " + SPAN
                + b":prompt:save_session_state: chisel_agent::acp_server: close time.busy=1ms time.idle=2ms\n")
OUTER_CLOSE = (b"2026-10-14T15:27:00.201634Z  INFO " + SPAN
               + b": chisel_agent::acp_server: close time.busy=11.7ms time.idle=55.8s\n")


class DevinTurnInFlight(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.logs = Path(self.tmp.name)
        self.state = {}

    def write(self, *chunks, name="devin_20261014-100000_77.log"):
        path = self.logs / name
        path.write_bytes(b"".join(chunks))
        return path

    def append(self, path, data):
        with open(path, "ab") as f:
            f.write(data)

    def verdict(self, pid=77):
        return helper.devin_turn_in_flight(pid, self.logs, self.state)

    def test_missing_or_heartbeat_only_is_none(self):
        self.assertIsNone(self.verdict())
        self.write(HEARTBEAT, HEARTBEAT)
        self.assertIsNone(self.verdict())

    def test_prompt_start_is_in_flight(self):
        self.write(HEARTBEAT, PROMPT_START, PROMPT_START, HEARTBEAT)
        self.assertIs(self.verdict(), True)

    def test_nested_close_stays_open_outer_close_ends(self):
        path = self.write(PROMPT_START, HEARTBEAT, NESTED_CLOSE)
        self.assertIs(self.verdict(), True)
        self.append(path, OUTER_CLOSE)
        self.assertIs(self.verdict(), False)

    def test_incremental_reads_only_appended_bytes(self):
        path = self.write(PROMPT_START, OUTER_CLOSE)
        self.assertIs(self.verdict(), False)
        self.assertEqual(self.state[str(path)][0], os.path.getsize(path))
        self.append(path, HEARTBEAT + PROMPT_START)
        self.assertIs(self.verdict(), True)
        self.assertEqual(self.state[str(path)][0], os.path.getsize(path))
        self.append(path, OUTER_CLOSE)
        self.assertIs(self.verdict(), False)
        consumed = os.path.getsize(path)
        self.append(path, PROMPT_START.rstrip(b"\n"))
        self.assertIs(self.verdict(), False)
        self.assertEqual(self.state[str(path)][0], consumed)
        self.append(path, b"\n")
        self.assertIs(self.verdict(), True)

    def test_truncated_log_is_reread(self):
        path = self.write(PROMPT_START, OUTER_CLOSE, HEARTBEAT)
        self.assertIs(self.verdict(), False)
        self.write(PROMPT_START)
        self.assertLess(os.path.getsize(path), self.state[str(path)][0])
        self.assertIs(self.verdict(), True)

    def test_newest_log_for_pid_wins(self):
        self.write(PROMPT_START, OUTER_CLOSE, name="devin_20261014-050000_77.log")
        self.write(PROMPT_START, name="devin_20261014-110000_77.log")
        self.write(PROMPT_START, OUTER_CLOSE, name="devin_20261014-120000_78.log")
        self.assertIs(self.verdict(), True)


class DevinTurnActivity(unittest.TestCase):
    def act(self, job, in_flight):
        procs, children = table({40: proc(10, "devin"), 77: proc(40, "devin")})
        with mock.patch.object(
            helper, "devin_turn_in_flight", return_value=in_flight
        ) as fn:
            a = helper.job_activity(job, {}, procs, children, now=NOW, cache={})
        return a, fn

    def djob(self, updated_age=600, **extra):
        j = {"_id": "d1", "backend": "devin", "state": "open", "_pid": 77,
             "updatedAt": iso(NOW - updated_age)}
        j.update(extra)
        return j

    def test_open_turn_is_working(self):
        job = self.djob()
        a, _ = self.act(job, True)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        self.assertEqual(helper.effective_state(job, a), "working")
        self.assertIs(a["turn_open"], True)

    def test_closed_turn_overrides_recent_update(self):
        a, _ = self.act(self.djob(updated_age=0), False)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)
        self.assertIs(a["turn_open"], False)

    def test_unknown_falls_back_to_recency(self):
        a, _ = self.act(self.djob(updated_age=0), None)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        a, _ = self.act(self.djob(updated_age=600), None)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)

    def test_blocked_skips_log(self):
        job = self.djob(state="blocked", updated_age=0)
        a, fn = self.act(job, True)
        fn.assert_not_called()
        self.assertEqual(a["level"], helper.ACTIVITY_BLOCKED)
        self.assertIsNone(a["turn_open"])
        self.assertEqual(helper.effective_state(job, a), "blocked")

    def test_claude_job_skips_log(self):
        procs, children = table({50: proc(10, "claude")})
        job = {"_id": "job1", "state": "working", "updatedAt": iso(NOW)}
        with mock.patch.object(helper, "devin_turn_in_flight") as fn:
            helper.job_activity(job, {"job1": 50}, procs, children,
                                now=NOW, cache={})
        fn.assert_not_called()


class BlockedActivity(unittest.TestCase):
    def claude(self, procs, **extra):
        job = {"_id": "job1", "state": "working", "updatedAt": iso(NOW)}
        job.update(extra)
        p, children = table(procs)
        return job, p, children

    def act(self, job, p, children, **kw):
        return helper.job_activity(job, {"job1": 50}, p, children,
                                   now=NOW, cache={}, **kw)

    def test_blocked_beats_all_activity_evidence(self):
        job, p, children = self.claude(
            {50: proc(1, "claude", cpu=100.0), 51: proc(50, "zsh")},
            state="blocked")
        a = self.act(job, p, children, prev_cpu={"job1": (0.0, 0.0)}, mono=10.0)
        self.assertTrue(a["cpu_busy"])
        self.assertEqual(a["tool_shells"], 1)
        self.assertEqual(a["level"], helper.ACTIVITY_BLOCKED)
        self.assertIs(a["blocked"], True)
        self.assertEqual(helper.effective_state(job, a), "blocked")
        self.assertTrue(helper.is_zombie(job, a))

    def test_devin_blocked_skips_turn_log(self):
        job = {"_id": "d1", "backend": "devin", "state": "blocked", "_pid": 77,
               "updatedAt": iso(NOW)}
        p, children = table({40: proc(10, "devin"), 77: proc(40, "devin")})
        with mock.patch.object(helper, "devin_turn_in_flight",
                               return_value=True) as fn:
            a = helper.job_activity(job, {}, p, children, now=NOW, cache={})
        fn.assert_not_called()
        self.assertEqual(a["level"], helper.ACTIVITY_BLOCKED)
        self.assertIsNone(a["turn_open"])

    def test_override_wins_over_dict(self):
        job, p, children = self.claude({50: proc(1, "claude")}, state="blocked")
        a = self.act(job, p, children, blocked=False)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        self.assertEqual(helper.effective_state(job, a), "working")
        djob = {"_id": "d1", "backend": "devin", "state": "open", "_pid": 77,
                "updatedAt": iso(NOW)}
        dp, dchildren = table({40: proc(10, "devin"), 77: proc(40, "devin")})
        with mock.patch.object(helper, "devin_turn_in_flight",
                               return_value=True):
            a = helper.job_activity(djob, {}, dp, dchildren, now=NOW,
                                    cache={}, blocked=True)
        self.assertEqual(a["level"], helper.ACTIVITY_BLOCKED)
        self.assertEqual(helper.effective_state(djob, a), "blocked")

    def test_paused_beats_blocked(self):
        job, p, children = self.claude(
            {50: proc(1, "claude"), 51: proc(50, "node", stopped=True)})
        a = self.act(job, p, children, blocked=True)
        self.assertEqual(a["level"], helper.ACTIVITY_PAUSED)

    def test_dead_worker_is_never_blocked(self):
        job, p, children = self.claude({}, state="blocked")
        a = self.act(job, p, children)
        self.assertEqual(a["level"], helper.ACTIVITY_STALE)
        self.assertIs(a["blocked"], False)


class TurnOver(unittest.TestCase):
    """Claude Code's own "the turn ended" beats the activity evidence, so a
    finished job never shows as working."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.main = self.root / "proj" / "sess1.jsonl"
        self.dir = self.root / "jobs" / "job1"
        self.dir.mkdir(parents=True)

    def state(self, state="done", tempo="idle", updated_age=20, **inflight):
        flight = {"tasks": 0, "queued": 0, "kinds": [], "drainableMonitors": 0}
        flight.update(inflight)
        return {"state": state, "tempo": tempo, "inFlight": flight,
                "updatedAt": iso(NOW - updated_age)}

    def job(self, on_disk, main_age=21, trailer=(), loaded=None):
        """A job whose state.json holds `on_disk`; `loaded` is what the last
        reload read (default: the same)."""
        write_jsonl(self.main, [NOW - main_age], trailer=trailer)
        (self.dir / "state.json").write_text(json.dumps(on_disk))
        job = dict(on_disk if loaded is None else loaded)
        job.update({"_id": "job1", "_dir": str(self.dir),
                    "linkScanPath": str(self.main), "sessionId": "sess1"})
        return job

    def act(self, job, pids=None, prev_cpu=None, **kw):
        procs, children = table(pids or {50: proc(1)})
        return helper.job_activity(job, {"job1": 50}, procs, children,
                                   prev_cpu, now=NOW, cache={}, mono=1000.0,
                                   **kw)

    def test_done_job_with_recent_output_is_idle(self):
        job = self.job(self.state())
        a = self.act(job)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)
        self.assertIs(a["turn_over"], True)
        self.assertEqual(helper.effective_state(job, a), "idle")
        self.assertAlmostEqual(a["last_output"], NOW - 20, places=3)

    def test_done_job_beats_shell_and_cpu_evidence(self):
        # a hook or the status line script, and the redraw when a job is opened
        pids = {50: proc(1, cpu=100.0), 51: proc(50, "/bin/bash")}
        a = self.act(self.job(self.state(updated_age=4000), main_age=4000),
                     pids, prev_cpu={"job1": (90.0, 990.0)})
        self.assertTrue(a["cpu_busy"])
        self.assertEqual(a["tool_shells"], 1)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)

    def test_recap_written_long_after_the_turn_keeps_it_idle(self):
        job = self.job(self.state(updated_age=1500), main_age=1501,
                       trailer=[away_summary_line(NOW - 20)])
        a = self.act(job)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)
        self.assertAlmostEqual(a["last_output"], NOW - 1500, places=3)

    def test_recap_does_not_restart_the_window_without_a_verdict(self):
        # an interrupted turn on a state file with no tempo: evidence only
        on_disk = {"state": "working", "updatedAt": iso(NOW - 1500)}
        a = self.act(self.job(on_disk, main_age=1500,
                              trailer=[away_summary_line(NOW - 20)]))
        self.assertIs(a["turn_over"], False)
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)

    def test_interrupted_turn_is_idle(self):
        a = self.act(self.job(self.state(state="working")))
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)

    def test_new_turn_on_a_done_job_is_working(self):
        # state still says done for the first seconds of the next turn
        job = self.job(self.state(tempo="active"))
        a = self.act(job)
        self.assertIs(a["turn_over"], False)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        self.assertEqual(helper.effective_state(job, a), "working")

    def test_background_task_in_flight_keeps_the_evidence(self):
        pids = {50: proc(1), 51: proc(50, "/bin/zsh")}
        a = self.act(self.job(self.state(tasks=1, kinds=["local_bash"]),
                              main_age=4000), pids)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        monitor = self.state(tasks=1, drainableMonitors=1)
        self.assertEqual(self.act(self.job(monitor))["level"],
                         helper.ACTIVITY_IDLE)

    def test_scheduled_wake_and_open_subagent_keep_the_evidence(self):
        wake = self.state(wake={"at": 1})
        self.assertEqual(self.act(self.job(wake))["level"],
                         helper.ACTIVITY_ACTIVE)
        fan = dict(self.state(), fan=[{"id": "a", "doneAt": None}])
        self.assertEqual(self.act(self.job(fan))["level"],
                         helper.ACTIVITY_ACTIVE)
        closed = dict(self.state(), fan=[{"id": "a", "doneAt": 5}])
        self.assertEqual(self.act(self.job(closed))["level"],
                         helper.ACTIVITY_IDLE)

    def test_leftover_queued_count_is_ignored(self):
        a = self.act(self.job(self.state(queued=1)))
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)

    def test_output_newer_than_the_state_file_means_the_file_is_behind(self):
        a = self.act(self.job(self.state(updated_age=300), main_age=20))
        self.assertIs(a["turn_over"], False)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)
        slack = helper.STATE_TRUST_SLACK_SECS
        # the end-of-turn bookkeeping lands just after the file is written
        near = self.job(self.state(updated_age=50), main_age=50 - slack + 1)
        self.assertEqual(self.act(near)["level"], helper.ACTIVITY_IDLE)

    def test_state_file_without_tempo_keeps_the_evidence(self):
        on_disk = {"state": "done", "updatedAt": iso(NOW - 20)}
        self.assertEqual(self.act(self.job(on_disk))["level"],
                         helper.ACTIVITY_ACTIVE)

    def test_file_read_now_wins_over_the_last_reload(self):
        stale = self.state(state="working", tempo="active", updated_age=400)
        a = self.act(self.job(self.state(), loaded=stale))
        self.assertEqual(a["level"], helper.ACTIVITY_IDLE)
        fresh = self.state(state="working", tempo="active")
        a = self.act(self.job(fresh, loaded=self.state(updated_age=400)))
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)

    def test_unreadable_file_falls_back_to_the_last_reload(self):
        job = self.job(self.state())
        (self.dir / "state.json").write_text("{nope")
        self.assertEqual(self.act(job)["level"], helper.ACTIVITY_IDLE)

    def test_blocked_and_paused_still_win(self):
        a = self.act(self.job(self.state()), blocked=True)
        self.assertEqual(a["level"], helper.ACTIVITY_BLOCKED)
        pids = {50: proc(1), 51: proc(50, "node", stopped=True)}
        a = self.act(self.job(self.state()), pids)
        self.assertEqual(a["level"], helper.ACTIVITY_PAUSED)

    def test_dead_worker_keeps_its_own_levels(self):
        a = self.act(self.job(self.state()), pids={1: proc(0)})
        self.assertIs(a["turn_over"], False)
        self.assertEqual(a["level"], helper.ACTIVITY_NONE)

    def test_run_stops_counting_when_the_turn_ends(self):
        job = self.job(self.state())
        self.main.write_text("\n".join([
            user_line(NOW - 500), asst_line(NOW - 20),
            away_summary_line(NOW - 5),
        ]) + "\n")
        a = self.act(job)
        self.assertEqual(helper.job_run_secs(job, a, {}, NOW), 480.0)

    def test_devin_job_is_never_judged_by_tempo(self):
        djob = {"_id": "d1", "backend": "devin", "state": "open", "_pid": 77,
                "tempo": "idle", "updatedAt": iso(NOW)}
        procs, children = table({40: proc(10, "devin"), 77: proc(40, "devin")})
        with mock.patch.object(helper, "devin_turn_in_flight",
                               return_value=None):
            a = helper.job_activity(djob, {}, procs, children, now=NOW,
                                    cache={})
        self.assertIs(a["turn_over"], False)
        self.assertEqual(a["level"], helper.ACTIVITY_ACTIVE)


class ClaudeTurnOver(unittest.TestCase):
    def test_reads_tempo_not_state(self):
        over = helper.claude_turn_over
        self.assertTrue(over({"state": "done", "tempo": "idle"}))
        self.assertTrue(over({"state": "working", "tempo": "idle"}))
        self.assertFalse(over({"state": "done", "tempo": "active"}))
        self.assertFalse(over({"state": "blocked", "tempo": "blocked"}))
        self.assertFalse(over({"state": "done"}))

    def test_settled_still_counts_queued(self):
        state = {"state": "done", "tempo": "idle", "inFlight": {"queued": 1}}
        self.assertFalse(helper.claude_state_settled(state))
        self.assertTrue(helper.claude_turn_over(state))

    def test_output_after_the_file_was_written(self):
        state = {"state": "done", "tempo": "idle", "updatedAt": iso(NOW - 100)}
        slack = helper.STATE_TRUST_SLACK_SECS
        self.assertTrue(helper.claude_turn_over(state, NOW - 100 + slack))
        self.assertFalse(helper.claude_turn_over(state, NOW - 99 + slack))
        self.assertTrue(helper.claude_turn_over(state, None))
        self.assertFalse(helper.claude_turn_over(
            {"state": "done", "tempo": "idle"}, NOW))


class JobBlockedNow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def job(self, file_text, dict_state):
        if file_text is not None:
            (Path(self.tmp.name) / "state.json").write_text(file_text)
        return {"_id": "j", "_dir": self.tmp.name, "state": dict_state}

    def test_claude_file_wins_over_dict(self):
        self.assertTrue(helper.job_blocked_now(
            self.job('{"state": "blocked", "tempo": "blocked"}', "working")))
        self.assertFalse(helper.job_blocked_now(
            self.job('{"state": "working", "tempo": "active"}', "blocked")))

    def test_tempo_wins_over_state_field(self):
        # tempo active + state blocked = not blocked (state lags behind tempo)
        self.assertFalse(helper.job_blocked_now(
            self.job('{"state": "blocked", "tempo": "active"}', "working")))
        # tempo blocked + state working = blocked
        self.assertTrue(helper.job_blocked_now(
            self.job('{"state": "working", "tempo": "blocked"}', "working")))
        # tempo idle + state blocked = not blocked
        self.assertFalse(helper.job_blocked_now(
            self.job('{"state": "blocked", "tempo": "idle"}', "working")))

    def test_no_tempo_falls_back_to_state(self):
        self.assertTrue(helper.job_blocked_now(
            self.job('{"state": "blocked"}', "working")))
        self.assertFalse(helper.job_blocked_now(
            self.job('{"state": "working"}', "blocked")))

    def test_claude_unreadable_file_falls_back_to_dict(self):
        self.assertTrue(helper.job_blocked_now(self.job(None, "blocked")))
        self.assertFalse(helper.job_blocked_now(self.job(None, "working")))
        self.assertTrue(helper.job_blocked_now(self.job("{nope", "blocked")))

    def test_devin_uses_sampled_ids(self):
        d1 = {"_id": "d1", "backend": "devin", "state": "open"}
        d2 = {"_id": "d2", "backend": "devin", "state": "blocked"}
        self.assertTrue(helper.job_blocked_now(d1, {"d1"}))
        self.assertFalse(helper.job_blocked_now(d2, {"d1"}))
        self.assertFalse(helper.job_blocked_now(d1, None))
        self.assertTrue(helper.job_blocked_now(d2, None))


class EffectiveState(unittest.TestCase):
    def level(self, name, bg=0):
        return {"level": name, "bg_active": bg, "last_output": None,
                "alive": True}

    def test_mapping(self):
        eff = helper.effective_state
        act, idle = self.level("active"), self.level("idle")
        stale, none = self.level("stale"), self.level("none")
        for raw in ("done", "running", "open", "blocked", "working"):
            self.assertEqual(eff({"state": raw}, act), "working")
        self.assertEqual(eff({"state": "blocked"}, idle), "idle")
        self.assertEqual(eff({"state": "open"}, self.level("blocked")),
                         "blocked")
        for raw in ("running", "done", "working", "open"):
            self.assertEqual(eff({"state": raw}, idle), "idle")
        self.assertEqual(eff({"state": "working"}, stale), "stale")
        self.assertEqual(eff({"state": "done"}, none), "done")

    def test_no_activity_returns_raw(self):
        self.assertEqual(helper.effective_state({"state": "running"}), "running")
        self.assertEqual(helper.effective_state({}), "?")


class IsZombie(unittest.TestCase):
    def test_raw_rules_without_activity(self):
        self.assertTrue(helper.is_zombie({"state": "working"}))
        self.assertTrue(helper.is_zombie({"state": "blocked"}))
        self.assertFalse(helper.is_zombie({"state": "done"}))
        self.assertTrue(helper.is_zombie({"backend": "devin", "state": "open"}))
        self.assertFalse(helper.is_zombie({"backend": "devin",
                                           "state": "stopped"}))

    def test_with_activity(self):
        def lv(name):
            return {"level": name}
        self.assertFalse(helper.is_zombie({"state": "working"}, lv("active")))
        self.assertTrue(helper.is_zombie({"state": "done"}, lv("idle")))
        self.assertTrue(helper.is_zombie({"state": "blocked"}, lv("idle")))
        self.assertTrue(helper.is_zombie({"state": "open"}, lv("blocked")))
        self.assertTrue(helper.is_zombie({"state": "working"}, lv("stale")))
        self.assertFalse(helper.is_zombie({"state": "done"}, lv("none")))
        self.assertFalse(helper.is_zombie(
            {"backend": "devin", "state": "stopped"}, lv("none")))


class FormatAgeFine(unittest.TestCase):
    def test_buckets(self):
        now = time.time()
        f = helper.format_age_fine
        self.assertEqual(f(now - 12), "12s")
        self.assertEqual(f(now - 5 * 60 - 3), "5m")
        self.assertEqual(f(now - 3 * 3600 - 9), "3h")
        self.assertEqual(f(now - 2 * 86400 - 9), "2d")
        self.assertEqual(f(now - 15 * 86400), "2w")
        self.assertEqual(f(now - 95 * 86400), "3mo")
        self.assertEqual(f(iso(now - 3 * 3600 - 9)), "3h")
        self.assertEqual(f(None), "   ")
        self.assertEqual(f("nope"), "   ")


class BuildActivityMap(unittest.TestCase):
    def test_one_pass_returns_activity_cpu_and_mem(self):
        job = {"_id": "job1", "state": "running", "updatedAt": iso(NOW - 9999)}
        procs, children = table({50: proc(1, cpu=3.0, rss=700),
                                 51: proc(50, "node", cpu=1.0, rss=300)})
        with mock.patch.object(helper, "read_roster", return_value={"job1": 50}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=(procs, children)), \
                mock.patch.object(helper, "transcript_path", return_value=None):
            activity, cpu, mem = helper.build_activity_map(
                [job], now=NOW, cache={}
            )
        self.assertEqual(activity["job1"]["level"], "idle")
        self.assertEqual(cpu["job1"][0], 4.0)
        self.assertEqual(mem["job1"], 1000)

    def build(self, jobs, procs):
        procs, children = table(procs)
        with mock.patch.object(helper, "read_roster", return_value={}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=(procs, children)), \
                mock.patch.object(helper, "transcript_path", return_value=None), \
                mock.patch.object(helper, "devin_turn_in_flight",
                                  return_value=True), \
                mock.patch.object(helper, "devin_session_signals",
                                  return_value=({"d1"}, set())) as sig:
            activity, _, _ = helper.build_activity_map(jobs, now=NOW, cache={})
        return activity, sig

    def test_devin_blocked_sampled_once(self):
        jobs = [{"_id": "d1", "backend": "devin", "state": "open", "_pid": 77,
                 "updatedAt": iso(NOW)},
                {"_id": "d2", "backend": "devin", "state": "open", "_pid": 78,
                 "updatedAt": iso(NOW)}]
        activity, sig = self.build(jobs, {40: proc(10, "devin"),
                                          77: proc(40, "devin"),
                                          78: proc(40, "devin")})
        self.assertEqual(activity["d1"]["level"], helper.ACTIVITY_BLOCKED)
        self.assertEqual(activity["d2"]["level"], helper.ACTIVITY_ACTIVE)
        sig.assert_called_once()

    def test_state_file_is_read_once_per_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            on_disk = {"state": "done", "tempo": "idle",
                       "updatedAt": iso(NOW - 5)}
            (Path(tmp) / "state.json").write_text(json.dumps(on_disk))
            job = dict(on_disk, _id="job1", _dir=tmp, state="working",
                       tempo="active")
            procs, children = table({50: proc(1)})
            with mock.patch.object(helper, "read_roster",
                                   return_value={"job1": 50}), \
                    mock.patch.object(helper, "read_process_table",
                                      return_value=(procs, children)), \
                    mock.patch.object(helper, "transcript_path",
                                      return_value=None), \
                    mock.patch.object(helper, "_read_state_file",
                                      wraps=helper._read_state_file) as read:
                activity, _, _ = helper.build_activity_map(
                    [job], now=NOW, cache={})
        self.assertEqual(read.call_count, 1)
        self.assertEqual(activity["job1"]["level"], helper.ACTIVITY_IDLE)

    def test_claude_only_skips_devin_signals(self):
        job = {"_id": "job1", "state": "running", "updatedAt": iso(NOW)}
        procs, children = table({50: proc(1)})
        with mock.patch.object(helper, "read_roster", return_value={"job1": 50}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=(procs, children)), \
                mock.patch.object(helper, "transcript_path", return_value=None), \
                mock.patch.object(helper, "devin_session_signals") as sig:
            helper.build_activity_map([job], now=NOW, cache={})
        sig.assert_not_called()


def user_line(epoch, content="do it", **extra):
    return json.dumps({"type": "user", "timestamp": iso(epoch),
                       "message": {"role": "user", "content": content}, **extra})


def asst_line(epoch, **extra):
    return json.dumps({"type": "assistant", "timestamp": iso(epoch), **extra})


def tool_result_line(epoch):
    return user_line(epoch, [{"type": "tool_result", "content": "ok"}])


class TranscriptTurns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "t.jsonl"

    def write(self, lines, tail=""):
        self.path.write_text("\n".join(lines) + "\n" + tail)

    def test_away_summary_does_not_stretch_the_turn(self):
        self.write([user_line(1000), asst_line(1060), away_summary_line(2500)])
        self.assertEqual(helper.transcript_turns(self.path, now=NOW),
                         (0.0, (1000, 1060)))

    def test_two_turns_closed_plus_open(self):
        self.write([
            user_line(1000), asst_line(1060), asst_line(1100),
            user_line(5000), asst_line(5030),
        ])
        closed, cur = helper.transcript_turns(self.path, now=NOW)
        self.assertEqual(closed, 100)
        self.assertEqual(cur, (5000, 5030))

    def test_no_prompt_means_no_open_turn(self):
        self.write([asst_line(1000)])
        self.assertEqual(helper.transcript_turns(self.path, now=NOW), (0.0, None))

    def test_tool_results_meta_and_sidechain_extend_not_split(self):
        self.write([
            user_line(1000), tool_result_line(1050),
            user_line(1100, isMeta=True),
            user_line(1200, isSidechain=True),
            asst_line(1300),
        ])
        self.assertEqual(
            helper.transcript_turns(self.path, now=NOW), (0.0, (1000, 1300))
        )

    def test_text_block_list_is_a_prompt(self):
        self.write([
            user_line(1000), user_line(2000, [{"type": "text", "text": "hi"}]),
        ])
        self.assertEqual(
            helper.transcript_turns(self.path, now=NOW), (0.0, (2000, 2000))
        )

    def test_slash_command_launch_is_a_boundary(self):
        cmd = ("<command-message>x</command-message>\n"
               "<command-name>/implement-ticket</command-name>")
        self.write([user_line(1000, cmd), asst_line(1500), user_line(2000)])
        closed, cur = helper.transcript_turns(self.path, now=NOW)
        self.assertEqual((closed, cur), (500, (2000, 2000)))

    def test_entries_without_timestamp_skipped(self):
        self.write([
            user_line(1000), json.dumps({"type": "attachment"}),
            "not json", "[1]", asst_line(1200),
        ])
        self.assertEqual(
            helper.transcript_turns(self.path, now=NOW), (0.0, (1000, 1200))
        )

    def test_future_timestamp_ignored(self):
        self.write([user_line(NOW - 100), asst_line(NOW + 10_000)])
        self.assertEqual(
            helper.transcript_turns(self.path, now=NOW), (0.0, (NOW - 100, NOW - 100))
        )

    def test_incremental_append_and_partial_line(self):
        cache = {}
        self.write([user_line(1000), asst_line(1100)])
        helper.transcript_turns(self.path, cache, NOW)
        first_offset = cache[("turns", str(self.path))]["offset"]
        self.assertEqual(first_offset, self.path.stat().st_size)
        partial = user_line(3000)
        with open(self.path, "a") as f:
            f.write(partial[:20])
        self.assertEqual(
            helper.transcript_turns(self.path, cache, NOW), (0.0, (1000, 1100))
        )
        self.assertEqual(cache[("turns", str(self.path))]["offset"], first_offset)
        with open(self.path, "a") as f:
            f.write(partial[20:] + "\n" + asst_line(3050) + "\n")
        self.assertEqual(
            helper.transcript_turns(self.path, cache, NOW), (100, (3000, 3050))
        )
        self.assertGreater(cache[("turns", str(self.path))]["offset"], first_offset)

    def test_truncation_resets(self):
        cache = {}
        self.write([user_line(1000), asst_line(1100), user_line(2000),
                    asst_line(2100)])
        helper.transcript_turns(self.path, cache, NOW)
        self.write([user_line(9000)])
        self.assertEqual(
            helper.transcript_turns(self.path, cache, NOW), (0.0, (9000, 9000))
        )

    def test_missing_file(self):
        self.assertIsNone(helper.transcript_turns(self.path, now=NOW))


class DevinTranscriptTurns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "s.json"

    def write(self, steps):
        self.path.write_text(json.dumps({"steps": [
            {"step_id": i, "timestamp": iso(t), "source": src, "message": "m"}
            for i, (src, t) in enumerate(steps)
        ]}))

    def test_system_before_first_user_ignored(self):
        self.write([("system", 500), ("user", 1000), ("agent", 1090),
                    ("user", 2000), ("agent", 2010), ("system", 2020)])
        self.assertEqual(
            helper.devin_transcript_turns(self.path, now=NOW), (90, (2000, 2020))
        )

    def test_cache_hit_and_bad_file(self):
        self.write([("user", 1000), ("agent", 1010)])
        cache = {}
        helper.devin_transcript_turns(self.path, cache, NOW)
        self.assertIn(("turns", str(self.path)), cache)
        self.path.write_text("{broken")
        self.assertIsNone(helper.devin_transcript_turns(self.path, {}, NOW))


class JobRunSecs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "t.jsonl"
        self.path.write_text("\n".join([
            user_line(1000), asst_line(1100),
            user_line(NOW - 600), asst_line(NOW - 500),
        ]) + "\n")
        self.job = {"_id": "j", "sessionId": "s"}

    def run_secs(self, activity):
        with mock.patch.object(helper, "transcript_path", return_value=self.path):
            return helper.job_run_secs(self.job, activity, {}, NOW)

    def test_active_open_turn_ends_now(self):
        self.assertEqual(self.run_secs({"level": "active"}), 100 + 600)

    def test_idle_open_turn_ends_at_last_entry(self):
        self.assertEqual(self.run_secs({"level": "idle"}), 100 + 100)
        self.assertEqual(self.run_secs(None), 200)

    def test_blocked_open_turn_ends_at_last_entry(self):
        self.assertEqual(self.run_secs({"level": helper.ACTIVITY_BLOCKED}), 200)

    def test_no_transcript_is_none(self):
        with mock.patch.object(helper, "transcript_path", return_value=None):
            self.assertIsNone(helper.job_run_secs(self.job, None, {}, NOW))

    def test_devin_job_uses_devin_transcript(self):
        dpath = Path(self.tmp.name) / "d.json"
        dpath.write_text(json.dumps({"steps": [
            {"timestamp": iso(1000), "source": "user"},
            {"timestamp": iso(1300), "source": "agent"},
        ]}))
        job = {"_id": "d", "backend": "devin", "sessionId": "sid"}
        with mock.patch.object(helper, "find_devin_transcript",
                               return_value=str(dpath)):
            self.assertEqual(helper.job_run_secs(job, {"level": "idle"}, {}, NOW), 300)
        with mock.patch.object(helper, "find_devin_transcript", return_value=None):
            self.assertIsNone(helper.job_run_secs(job, None, {}, NOW))

    def test_build_run_map(self):
        with mock.patch.object(helper, "transcript_path", return_value=self.path):
            got = helper.build_run_map(
                [self.job, {"_id": ""}], {"j": {"level": "idle"}}, {}, NOW
            )
        self.assertEqual(got, {"j": 200})


class FormatDurationShort(unittest.TestCase):
    def test_buckets(self):
        f = helper.format_duration_short
        self.assertEqual(f(None), "-")
        self.assertEqual(f(12), "12s")
        self.assertEqual(f(2700), "45m")
        self.assertEqual(f(3900), "1h05")
        self.assertEqual(f(26 * 3600), "26h")
        self.assertEqual(f(3 * 86400), "3d")

    def test_always_fits_four_chars(self):
        for secs in (0, 59, 60, 3599, 3600, 9 * 3600 + 3599, 10 * 3600,
                     47 * 3600, 48 * 3600, 400 * 86400):
            self.assertLessEqual(len(helper.format_duration_short(secs)), 4, secs)


class DashRunColumn(unittest.TestCase):
    def test_enrich_job_carries_run(self):
        job = {"_id": "job1", "state": "running", "createdAt": "", "updatedAt": ""}
        act = {"level": "idle", "bg_active": 0, "alive": True,
               "last_output": None, "run_secs": 3900}
        e = dash.enrich_job(job, {}, set(), activity_map={"job1": act})
        self.assertEqual((e["run_secs"], e["run"]), (3900, "1h05"))
        self.assertEqual(dash._make_job_row(e)["run"], "1h05")
        bare = dash.enrich_job(job, {}, set())
        self.assertEqual((bare["run_secs"], bare["run"]), (None, "-"))

    def test_sort_by_run_desc_with_attention_first(self):
        items = [
            enriched("done", "1", id="short", run_secs=10),
            enriched("done", "2", id="long", run_secs=999),
            enriched("done", "3", id="none", run_secs=None),
            enriched("blocked", "4", id="b", run_secs=1),
        ]
        got = dash._sort_enriched(items, "run")
        self.assertEqual([e["id"] for e in got], ["b", "long", "short", "none"])

    def test_hidden_run_drops_segment(self):
        ids = [s[2] for s in dash.visible_segments({"run"})]
        self.assertNotIn("run", ids)
        self.assertIn("run", [s[2] for s in dash.visible_segments()])

    def test_activity_view_changes_with_run_secs(self):
        def act(run):
            return {"x": {"level": "active", "bg_active": 0,
                          "last_output": None, "run_secs": run}}

        self.assertNotEqual(dash._activity_view(act(60)), dash._activity_view(act(120)))
        self.assertEqual(dash._activity_view(act(60)), dash._activity_view(act(65)))

    def test_build_live_map_stamps_run_secs(self):
        with mock.patch.object(dash, "build_mem_map", return_value={}), \
                mock.patch.object(
                    helper, "build_activity_map",
                    return_value=({"x": {"level": "idle"}}, {}, {}),
                ), mock.patch.object(helper, "build_run_map",
                                     return_value={"x": 42.0}):
            _, activity, _ = dash.build_live_map([{"_id": "x"}], None, {})
        self.assertEqual(activity["x"]["run_secs"], 42.0)


def enriched(state, created, **kw):
    e = {"id": state, "state": state, "created": created, "current": False,
         "active": False, "pinned": False, "name": state, "category": "",
         "updated": ""}
    e.update(kw)
    return e


class DashEnrich(unittest.TestCase):
    def test_enrich_job_uses_activity(self):
        job = {"_id": "job1", "state": "running", "createdAt": iso(NOW - 9999),
               "updatedAt": iso(NOW - 99999)}
        act = {"level": "active", "bg_active": 2, "alive": True,
               "last_output": time.time() - 30}
        e = dash.enrich_job(job, {}, set(), activity_map={"job1": act})
        self.assertEqual(e["state"], "working")
        self.assertEqual(e["raw_state"], "running")
        self.assertEqual(e["activity"], "active")
        self.assertEqual(e["bg_active"], 2)
        self.assertEqual(e["age"], "30s")
        self.assertTrue(e["alive"])
        row = dash._make_job_row(e)
        self.assertEqual(row["raw_state"], "running")
        self.assertEqual(row["bg_active"], 2)

    def test_enrich_job_without_activity_keeps_raw(self):
        job = {"_id": "job1", "state": "running", "createdAt": "",
               "updatedAt": ""}
        e = dash.enrich_job(job, {}, set())
        self.assertEqual(e["state"], "running")
        self.assertEqual(e["activity"], "")

    def test_filter_matches_raw_state(self):
        job = {"_id": "job1", "state": "running", "name": "alpha",
               "createdAt": "", "updatedAt": ""}
        act = {"level": "idle", "bg_active": 0, "alive": True,
               "last_output": None}
        rows = dash.prepare_rows(
            [job], {}, set(), filter_query="running",
            activity_map={"job1": act},
        )
        self.assertEqual([r["id"] for r in rows], ["job1"])
        self.assertEqual(rows[0]["state"], "idle")


class DashSorting(unittest.TestCase):
    def test_state_rank_order(self):
        order = ["starting", "blocked", "stuck", "working", "idle", "open",
                 "running", "paused", "stale", "done", "failed", "stopped"]
        ranks = [dash.state_rank(s) for s in order]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(dash.state_rank("mystery"), len(order))

    def test_sort_jobs_running_first(self):
        items = [
            enriched("done", "2026-01-05"),
            enriched("stale", "2026-01-04"),
            enriched("idle", "2026-01-01"),
            enriched("idle", "2026-01-03"),
            enriched("blocked", "2026-01-02"),
            enriched("working", "2026-01-01"),
        ]
        got = dash.sort_jobs_running_first(items)
        self.assertEqual(
            [(e["state"], e["created"]) for e in got],
            [("blocked", "2026-01-02"), ("working", "2026-01-01"),
             ("idle", "2026-01-03"), ("idle", "2026-01-01"),
             ("stale", "2026-01-04"), ("done", "2026-01-05")],
        )

    def test_sort_by_state_uses_rank(self):
        items = [enriched("stale", "1"), enriched("done", "2"),
                 enriched("working", "3"), enriched("idle", "4")]
        got = dash._sort_enriched(items, "state")
        self.assertEqual([e["state"] for e in got],
                         ["working", "idle", "stale", "done"])

    def test_attention_rank_order(self):
        order = ["starting", "blocked", "stuck", "working", "idle", "open"]
        ranks = [dash.attention_rank(s) for s in order]
        self.assertEqual(ranks, [0, 1, 2, 3, 4, 5])
        for other in ("done", "stale", "mystery"):
            self.assertEqual(dash.attention_rank(other), len(order))

    def test_sort_by_date_hoists_attention_within_tier(self):
        def pinned(state, created):
            return enriched(state, created, pinned=True,
                            id=f"p-{state}-{created}")

        def plain(state, created):
            return enriched(state, created, id=f"u-{state}-{created}")

        items = [
            plain("done", "2026-01-09"), plain("idle", "2026-01-08"),
            plain("working", "2026-01-07"), plain("blocked", "2026-01-06"),
            plain("done", "2026-01-05"),
            pinned("done", "2026-01-04"), pinned("idle", "2026-01-03"),
            pinned("blocked", "2026-01-02"),
        ]
        got = dash._sort_enriched(items, "date")
        self.assertEqual(
            [e["id"] for e in got],
            ["p-blocked-2026-01-02", "p-idle-2026-01-03",
             "p-done-2026-01-04", "u-blocked-2026-01-06",
             "u-working-2026-01-07", "u-idle-2026-01-08",
             "u-done-2026-01-09", "u-done-2026-01-05"],
        )

    def test_sort_by_age_and_mem_hoist_attention(self):
        items = [
            enriched("working", "1", id="w", last_output=900.0, mem_kb=900),
            enriched("blocked", "2", id="b", last_output=100.0, mem_kb=100),
            enriched("done", "3", id="d", last_output=999.0, mem_kb=999),
        ]
        for key in ("age", "mem"):
            got = dash._sort_enriched(items, key)
            self.assertEqual([e["id"] for e in got], ["b", "w", "d"], key)

    def test_grouping_style_sorts_ignore_attention(self):
        items = [
            enriched("blocked", "2", id="beta", name="Beta",
                     category="Z", prs=[]),
            enriched("done", "1", id="alpha", name="Alpha",
                     category="A", prs=["https://github.com/o/r/pull/1"]),
        ]
        for key in ("name", "category", "prs"):
            got = dash._sort_enriched(items, key)
            self.assertEqual([e["id"] for e in got], ["alpha", "beta"], key)

    def test_sort_by_age_prefers_last_output(self):
        items = [
            enriched("a", "1", last_output=100.0, updated=iso(NOW)),
            enriched("b", "2", last_output=300.0),
            enriched("c", "3", last_output=None, updated=iso(200.0)),
        ]
        got = dash._sort_enriched(items, "age")
        self.assertEqual([e["id"] for e in got], ["b", "c", "a"])


class ActivityRefreshSecs(unittest.TestCase):
    def env(self, **kw):
        base = {k: v for k, v in os.environ.items()
                if k != "SB_AGENTS_ACTIVITY_SECS"}
        base.update(kw)
        return mock.patch.dict(os.environ, base, clear=True)

    def test_default_and_override(self):
        with self.env():
            self.assertEqual(dash.activity_refresh_secs(), 5)
        with self.env(SB_AGENTS_ACTIVITY_SECS="2"):
            self.assertEqual(dash.activity_refresh_secs(), 2)
        with self.env(SB_AGENTS_ACTIVITY_SECS="0"):
            self.assertEqual(dash.activity_refresh_secs(), 0)
        with self.env(SB_AGENTS_ACTIVITY_SECS="-3"):
            self.assertEqual(dash.activity_refresh_secs(), 0)
        with self.env(SB_AGENTS_ACTIVITY_SECS="junk"):
            self.assertEqual(dash.activity_refresh_secs(), 5)


class FakeDash:
    _maybe_auto_refresh = dash.Dashboard._maybe_auto_refresh
    _select_by_id = dash.Dashboard._select_by_id

    def __init__(self, since_activity, since_reload=0.0):
        self.rows = [{"id": "j0", "selectable": True}]
        self.cursor = 0
        self.searching = False
        self.flash_msg = ""
        self.last_reload = time.monotonic() - since_reload
        self._last_activity_poll = time.monotonic() - since_activity
        self.reloads = 0
        self.polls = 0

    def reload(self):
        self.reloads += 1
        self.last_reload = time.monotonic()

    def _start_mem_map(self):
        self.polls += 1
        self._last_activity_poll = time.monotonic()

    def _clamp_scroll(self):
        pass


class MaybeAutoRefreshActivity(unittest.TestCase):
    def setUp(self):
        base = {k: v for k, v in os.environ.items()
                if not k.startswith("SB_AGENTS_")}
        patcher = mock.patch.dict(os.environ, base, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_polls_activity_after_interval_without_reload(self):
        d = FakeDash(since_activity=6)
        self.assertFalse(d._maybe_auto_refresh())
        self.assertEqual(d.polls, 1)
        self.assertEqual(d.reloads, 0)

    def test_no_poll_before_interval(self):
        d = FakeDash(since_activity=1)
        d._maybe_auto_refresh()
        self.assertEqual(d.polls, 0)

    def test_reload_covers_the_poll(self):
        d = FakeDash(since_activity=60, since_reload=60)
        self.assertTrue(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 1)
        self.assertEqual(d.polls, 0)

    def test_no_poll_while_searching_or_disabled(self):
        d = FakeDash(since_activity=60)
        d.searching = True
        d._maybe_auto_refresh()
        self.assertEqual(d.polls, 0)
        d.searching = False
        with mock.patch.dict(os.environ, {"SB_AGENTS_ACTIVITY_SECS": "0"}):
            d._maybe_auto_refresh()
        self.assertEqual(d.polls, 0)


class PollMemMap(unittest.TestCase):
    class Fake:
        _poll_mem_map = dash.Dashboard._poll_mem_map
        _select_by_id = dash.Dashboard._select_by_id

        def __init__(self):
            self.mem_map = {"a": 1}
            self.activity_map = {}
            self._mem_map_thread = None
            self._mem_map_rerun = False
            self._mem_map_result = None
            self.rows = [{"id": "a"}]
            self.cursor = 0
            self.rebuilds = 0

        def _rebuild_rows(self):
            self.rebuilds += 1

        def _clamp_scroll(self):
            pass

    def act(self, level, last=None):
        return {"level": level, "bg_active": 0, "last_output": last}

    def test_unchanged_result_skips_rebuild(self):
        d = self.Fake()
        d.activity_map = {"a": self.act("idle", 100.0)}
        d._mem_map_result = ({"a": 1}, {"a": self.act("idle", 100.0)})
        self.assertFalse(d._poll_mem_map())
        self.assertEqual(d.rebuilds, 0)

    def test_changed_level_rebuilds_and_adopts(self):
        d = self.Fake()
        d.activity_map = {"a": self.act("idle", 100.0)}
        new = {"a": self.act("active", 100.0)}
        d._mem_map_result = ({"a": 1}, new)
        self.assertTrue(d._poll_mem_map())
        self.assertEqual(d.rebuilds, 1)
        self.assertIs(d.activity_map, new)

    def test_changed_mem_rebuilds(self):
        d = self.Fake()
        d._mem_map_result = ({"a": 2}, {})
        self.assertTrue(d._poll_mem_map())
        self.assertEqual(d.mem_map, {"a": 2})


class BuildLiveMap(unittest.TestCase):
    def test_patched_build_mem_map_wins_for_mem(self):
        with mock.patch.object(dash, "build_mem_map", return_value={"x": 9}), \
                mock.patch.object(
                    helper, "build_activity_map",
                    return_value=({"x": {"level": "idle"}}, {"x": (1.0, 2.0)},
                                  {"x": 1}),
                ):
            mem, activity, cpu = dash.build_live_map([{"_id": "x"}], None, {})
        self.assertEqual(mem, {"x": 9})
        self.assertEqual(activity["x"]["level"], "idle")
        self.assertEqual(cpu, {"x": (1.0, 2.0)})

    def test_on_states_fires_before_run_map_and_is_not_mutated(self):
        calls = []
        seen = {}

        def on_states(mem, act):
            calls.append("on_states")
            seen["args"] = (mem, act)

        def run_map(*args, **kwargs):
            calls.append("run_map")
            return {"x": 42}

        with mock.patch.object(dash, "build_mem_map", return_value={"x": 9}), \
                mock.patch.object(
                    helper, "build_activity_map",
                    return_value=({"x": {"level": "idle"}}, {}, {}),
                ), \
                mock.patch.object(helper, "build_run_map", side_effect=run_map):
            mem, activity, _ = dash.build_live_map(
                [{"_id": "x"}], None, {}, on_states=on_states
            )
        self.assertEqual(calls, ["on_states", "run_map"])
        self.assertEqual(seen["args"], ({"x": 9}, {"x": {"level": "idle"}}))
        self.assertEqual(activity["x"]["run_secs"], 42)
        self.assertNotIn("run_secs", seen["args"][1]["x"])
        self.assertEqual(mem, {"x": 9})


class AwaitLiveMap(unittest.TestCase):
    class Fake:
        _poll_mem_map = dash.Dashboard._poll_mem_map
        _await_live_map = dash.Dashboard._await_live_map
        _select_by_id = dash.Dashboard._select_by_id

        def __init__(self):
            self.mem_map = {"a": 1}
            self.activity_map = {}
            self._mem_map_thread = None
            self._mem_map_rerun = False
            self._mem_map_result = None
            self.rows = [{"id": "a"}]
            self.cursor = 0
            self.rebuilds = 0

        def _rebuild_rows(self):
            self.rebuilds += 1

        def _clamp_scroll(self):
            pass

    def act(self, level, last=None):
        return {"level": level, "bg_active": 0, "last_output": last}

    def test_adopts_result_when_thread_finishes_in_time(self):
        d = self.Fake()

        def work():
            d._mem_map_result = ({"a": 1}, {"a": self.act("active", 100.0)})

        d._mem_map_thread = threading.Thread(target=work)
        d._mem_map_thread.start()
        self.assertTrue(d._await_live_map(timeout=5))
        self.assertEqual(d.rebuilds, 1)
        self.assertEqual(d.activity_map["a"]["level"], "active")

    def test_no_thread_is_a_noop(self):
        d = self.Fake()
        self.assertFalse(d._await_live_map())
        self.assertEqual(d.rebuilds, 0)

    def test_gives_up_after_timeout_and_result_lands_later(self):
        d = self.Fake()
        gate = threading.Event()

        def work():
            gate.wait(5)
            d._mem_map_result = ({"a": 1}, {"a": self.act("active", 100.0)})

        thread = threading.Thread(target=work)
        d._mem_map_thread = thread
        thread.start()
        self.assertFalse(d._await_live_map(timeout=0.05))
        self.assertEqual(d.rebuilds, 0)
        gate.set()
        thread.join(5)
        self.assertTrue(d._poll_mem_map())
        self.assertEqual(d.rebuilds, 1)

    def test_startup_rows_reflect_live_state_before_first_draw(self):
        class StartupDash:
            reload = dash.Dashboard.reload
            _start_mem_map = dash.Dashboard._start_mem_map
            _poll_mem_map = dash.Dashboard._poll_mem_map
            _await_live_map = dash.Dashboard._await_live_map
            _select_by_id = dash.Dashboard._select_by_id

            def __init__(self):
                self.jobs_dir = Path("/nonexistent")
                self.sidecar_path = Path("/nonexistent/sidecar.json")
                self.mem_map = {}
                self.activity_map = {}
                self._mem_map_thread = None
                self._mem_map_result = None
                self._mem_map_rerun = False
                self.rows = []
                self.cursor = 0
                self.rebuilds = 0

            def _devin_sessions(self, *args, **kwargs):
                return [], set(), set()

            def _read_current(self, *args, **kwargs):
                return []

            def _read_active(self, *args, **kwargs):
                return []

            def _build_chain_pending_names(self, *args, **kwargs):
                return {}

            def _sync_chain_tiers(self, *args, **kwargs):
                pass

            def _sync_chain_groups(self, *args, **kwargs):
                pass

            def _sync_queue_groups(self, *args, **kwargs):
                pass

            def _recompute_pr_links(self, *args, **kwargs):
                pass

            def _start_pr_link_scan(self, *args, **kwargs):
                pass

            def _clamp_scroll(self):
                pass

            def _rebuild_rows(self):
                self.rebuilds += 1
                self.rows = dash.prepare_rows(
                    self.jobs, self.sidecar, self.pin_set, sort_key="date",
                    group_mode="state", mem_map=self.mem_map,
                    activity_map=self.activity_map, groups=self.groups,
                )

        job = {
            "_id": "j1", "state": "running", "name": "J1",
            "createdAt": "2026-06-15T10:00:00.000Z",
            "updatedAt": "2026-06-15T10:05:00.000Z",
        }
        live = {"j1": {"level": "idle", "bg_active": 0,
                       "last_output": None, "alive": True}}
        d = StartupDash()
        with mock.patch.object(helper, "read_jobs", return_value=[job]), \
                mock.patch.object(helper, "load_sidecar", return_value={}), \
                mock.patch.object(helper, "read_pins", return_value=[]), \
                mock.patch.object(helper, "read_groups", return_value=[]), \
                mock.patch.object(
                    dash, "build_live_map", return_value=({}, live, {})):
            d.reload()
            self.assertIn("running", d.rows[0]["name"])
            self.assertTrue(d._await_live_map(timeout=5))
        self.assertIn("idle", d.rows[0]["name"])
        self.assertEqual(d.rebuilds, 2)

    def test_first_frame_gets_states_while_run_map_is_still_parsing(self):
        class Fake(self.Fake):
            _start_mem_map = dash.Dashboard._start_mem_map

            def __init__(self):
                super().__init__()
                self.jobs = [{"_id": "a"}]
                self.mem_map = {}
                self._ts_cache = None
                self._cpu_sample = None

        d = Fake()
        gate = threading.Event()

        def run_map(*args, **kwargs):
            gate.wait(5)
            return {"a": 7}

        with mock.patch.object(
                helper, "build_activity_map",
                return_value=({"a": self.act("active", 100.0)}, {}, {})), \
                mock.patch.object(dash, "build_mem_map", return_value={}), \
                mock.patch.object(helper, "build_run_map", side_effect=run_map):
            d._start_mem_map()
            try:
                time.sleep(0.2)
                self.assertTrue(d._await_live_map(timeout=0.2))
                self.assertEqual(d.activity_map["a"]["level"], "active")
                self.assertNotIn("run_secs", d.activity_map["a"])
            finally:
                gate.set()
                d._mem_map_thread.join(5)
            self.assertTrue(d._poll_mem_map())
        self.assertEqual(d.activity_map["a"]["run_secs"], 7)
        self.assertEqual(d.rebuilds, 2)


class LiveCachePersistence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.cache_file = self.dir / "live-cache.json"

    def transcript(self):
        path = self.dir / "t.jsonl"
        path.write_text("\n".join([
            user_line(1000), asst_line(1060), user_line(5000), asst_line(5030),
        ]) + "\n")
        return path

    def test_roundtrip_serves_parsers_without_reparsing(self):
        path = self.transcript()
        cache = helper.LiveCache()
        last_ts = helper.transcript_last_ts(path, cache, NOW)
        turns = helper.transcript_turns(path, cache, NOW)
        self.assertTrue(cache.dirty)
        helper.save_live_cache(cache, self.cache_file)
        self.assertFalse(cache.dirty)

        loaded = helper.load_live_cache(self.cache_file)
        self.assertFalse(loaded.dirty)
        self.assertIsInstance(loaded[("turns", str(path))]["stamp"], tuple)
        self.assertIsInstance(loaded[str(path)][0], tuple)
        with mock.patch("builtins.open", side_effect=AssertionError("reparsed")):
            self.assertEqual(helper.transcript_last_ts(path, loaded, NOW), last_ts)
            self.assertEqual(helper.transcript_turns(path, loaded, NOW), turns)
        self.assertFalse(loaded.dirty)

    def test_loaded_open_turn_still_advances_incrementally(self):
        path = self.transcript()
        cache = helper.LiveCache()
        helper.transcript_turns(path, cache, NOW)
        helper.save_live_cache(cache, self.cache_file)
        loaded = helper.load_live_cache(self.cache_file)
        with open(path, "a") as f:
            f.write(asst_line(5100) + "\n")
        self.assertEqual(
            helper.transcript_turns(path, loaded, NOW), (60.0, (5000, 5100))
        )
        self.assertTrue(loaded.dirty)

    def test_save_drops_entries_for_missing_transcripts(self):
        path = self.transcript()
        gone = self.dir / "gone.jsonl"
        cache = helper.LiveCache()
        cache[str(path)] = ((1.0, 2), 3.0)
        cache[str(gone)] = ((1.0, 2), 3.0)
        cache[("turns", str(gone))] = {
            "stamp": (1.0, 2), "offset": 0, "closed": 0.0, "open": None,
        }
        helper.save_live_cache(cache, self.cache_file)
        loaded = helper.load_live_cache(self.cache_file)
        self.assertEqual(list(loaded), [str(path)])

    def test_missing_or_corrupt_file_gives_empty_cache(self):
        loaded = helper.load_live_cache(self.cache_file)
        self.assertEqual((dict(loaded), loaded.dirty), ({}, False))
        for junk in ("{not json", "[]", '{"last_ts": {"p": [1]}}'):
            self.cache_file.write_text(junk)
            loaded = helper.load_live_cache(self.cache_file)
            self.assertEqual((dict(loaded), loaded.dirty), ({}, False))

    def test_cache_from_an_older_parser_is_dropped(self):
        # its stamps were worked out with entries that no longer count
        path = self.transcript()
        cache = helper.LiveCache()
        helper.transcript_last_ts(path, cache, NOW)
        helper.save_live_cache(cache, self.cache_file)
        data = json.loads(self.cache_file.read_text())
        self.assertEqual(data["version"], helper.LIVE_CACHE_VERSION)
        for version in (None, helper.LIVE_CACHE_VERSION - 1):
            data["version"] = version
            if version is None:
                del data["version"]
            self.cache_file.write_text(json.dumps(data))
            loaded = helper.load_live_cache(self.cache_file)
            self.assertEqual((dict(loaded), loaded.dirty), ({}, False))

    def test_setitem_marks_dirty(self):
        cache = helper.LiveCache()
        self.assertFalse(cache.dirty)
        cache["p"] = 1
        self.assertTrue(cache.dirty)


class StartMemMapSavesCache(unittest.TestCase):
    class Fake:
        _start_mem_map = dash.Dashboard._start_mem_map

        def __init__(self, path):
            self.jobs = []
            self._ts_cache = helper.LiveCache()
            self._live_cache_path = path
            self._cpu_sample = None
            self._mem_map_thread = None
            self._mem_map_result = None
            self._mem_map_rerun = False

    def run_pass(self, path, touch_cache):
        d = self.Fake(path)

        def fake_live_map(jobs, prev_cpu, cache, **kwargs):
            if touch_cache:
                cache[str(self.transcript)] = ((1.0, 2), 3.0)
            return {}, {}, {}

        with mock.patch.object(dash, "build_live_map", side_effect=fake_live_map):
            d._start_mem_map()
            d._mem_map_thread.join(5)
        return d

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.transcript = self.dir / "t.jsonl"
        self.transcript.write_text("")

    def test_dirty_cache_is_saved(self):
        path = self.dir / "live.json"
        d = self.run_pass(path, touch_cache=True)
        self.assertTrue(path.exists())
        self.assertFalse(d._ts_cache.dirty)
        self.assertEqual(
            helper.load_live_cache(path)[str(self.transcript)], ((1.0, 2), 3.0)
        )

    def test_clean_cache_is_not_written(self):
        path = self.dir / "live.json"
        self.run_pass(path, touch_cache=False)
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
