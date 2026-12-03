#!/usr/bin/env python3
"""Unit tests for the turn hook and the job state worked out from it.

A Claude job used to show "working" only on side effects: output in the last
90 s, a shell, cpu. A job that thought, or wrote one long reply, for more than
90 s showed "idle". Now Claude Code's hooks report each turn start and end
(scripts/sb-agents-turn-hook.py writes a record), and the record decides.

Covers the hook's state machine and its file, the records / installer module
(scripts/sb-agents-turns.py), and claude_turn_verdict / job_activity /
why_lines in the helper.

Run directly:  python3 tests/sb-agents/test_turns.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

# No test may read the real records.
_TURNS_TMP = tempfile.TemporaryDirectory()
os.environ["SB_AGENTS_TURNS_DIR"] = _TURNS_TMP.name


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = _load("turn_hook", "sb-agents-turn-hook.py")
turns = _load("turns", "sb-agents-turns.py")
helper = _load("helper", "sb-agents-helper.py")

NOW = 1_800_000_000.0
ACTIVE, IDLE, BLOCKED = (helper.ACTIVITY_ACTIVE, helper.ACTIVITY_IDLE,
                         helper.ACTIVITY_BLOCKED)


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z"
    )


def proc(ppid, comm="claude", cpu=0.0, rss=1000, stopped=False):
    return {"ppid": ppid, "rss": rss, "cpu": cpu, "comm": comm,
            "stopped": stopped}


def table(procs):
    children = {}
    for pid, p in procs.items():
        children.setdefault(p["ppid"], []).append(pid)
    return procs, children


class TmpDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dir = self.root / "turns"


# ── The hook ────────────────────────────────────────────────────────────────

class HookEvents(TmpDir):
    ENV = {"CLAUDE_JOB_DIR": "/home/u/.claude/jobs/abcd1234"}

    def send(self, event, at=NOW, env=None, **fields):
        payload = {"hook_event_name": event, "session_id": "sess-1",
                   "cwd": "/proj", **fields}
        return hook.apply_event(payload, at, env=self.ENV if env is None else env,
                                directory=str(self.dir), pid=77)

    def record(self, name="abcd1234"):
        return json.loads((self.dir / f"{name}.json").read_text())

    def test_a_prompt_starts_a_turn_and_stop_ends_it(self):
        self.send("UserPromptSubmit", at=NOW)
        rec = self.record()
        self.assertEqual((rec["state"], rec["event"], rec["at"]),
                         ("working", "UserPromptSubmit", NOW))
        self.assertEqual(rec["turn_at"], NOW)
        self.send("Stop", at=NOW + 300, background_tasks=[])
        rec = self.record()
        self.assertEqual((rec["state"], rec["event"], rec["at"]),
                         ("idle", "Stop", NOW + 300))

    def test_record_is_named_after_the_job_and_keeps_who_wrote_it(self):
        self.send("UserPromptSubmit")
        rec = self.record("abcd1234")
        self.assertEqual(rec["job"], "abcd1234")
        self.assertEqual(rec["session_id"], "sess-1")
        self.assertEqual(rec["pid"], 77)
        self.assertEqual(rec["v"], hook.VERSION)

    def test_a_session_that_is_not_a_job_is_named_after_its_session(self):
        self.send("UserPromptSubmit", env={})
        self.assertEqual(self.record("sess-1")["job"], "")

    def test_tool_events_keep_the_turn_working_and_move_the_time(self):
        self.send("UserPromptSubmit", at=NOW)
        self.send("PreToolUse", at=NOW + 5, tool_name="Bash")
        self.send("PostToolUse", at=NOW + 9, tool_name="Bash")
        rec = self.record()
        self.assertEqual((rec["state"], rec["at"], rec["turn_at"]),
                         ("working", NOW + 9, NOW))

    def test_a_tool_event_alone_marks_the_turn_running(self):
        # a turn Claude Code went on with after another Stop hook blocked
        self.send("Stop", at=NOW)
        self.send("PreToolUse", at=NOW + 4, tool_name="Bash")
        self.assertEqual(self.record()["state"], "working")

    def test_interrupt_ends_the_turn(self):
        self.send("UserPromptSubmit")
        self.send("Interrupt", at=NOW + 3, source="user", reason="stop")
        rec = self.record()
        self.assertEqual((rec["state"], rec["event"]), ("idle", "Interrupt"))

    def test_api_failure_ends_the_turn(self):
        self.send("UserPromptSubmit")
        self.send("StopFailure", at=NOW + 3, error="invalid_request")
        self.assertEqual(self.record()["state"], "idle")

    def test_an_interrupted_tool_ends_the_turn(self):
        self.send("PreToolUse", tool_name="Bash")
        self.send("PostToolUseFailure", at=NOW + 2, tool_name="Bash",
                  is_interrupt=True)
        self.assertEqual(self.record()["state"], "idle")

    def test_a_failed_tool_is_still_a_running_turn(self):
        self.send("PostToolUseFailure", tool_name="Bash", error="exit 1")
        self.assertEqual(self.record()["state"], "working")

    def test_a_question_tool_blocks_until_it_is_answered(self):
        self.send("UserPromptSubmit", at=NOW)
        self.send("PreToolUse", at=NOW + 2, tool_name="AskUserQuestion")
        self.assertEqual(self.record()["state"], "blocked")
        self.send("PostToolUse", at=NOW + 200, tool_name="AskUserQuestion")
        rec = self.record()
        self.assertEqual(rec["state"], "working")
        self.assertEqual(rec["turn_at"], NOW)  # the same turn went on

    def test_permission_prompt_blocks_a_running_turn(self):
        self.send("PreToolUse", tool_name="Bash")
        self.send("Notification", at=NOW + 6,
                  notification_type="permission_prompt")
        self.assertEqual(self.record()["state"], "blocked")

    def test_other_notifications_change_nothing(self):
        self.send("Stop")
        for kind in ("idle_prompt", "auth_success", "agent_completed",
                     "permission_prompt"):  # nothing is running to be waiting
            self.assertIsNone(self.send("Notification", at=NOW + 60,
                                        notification_type=kind))
        self.assertEqual(self.record()["state"], "idle")

    def test_subagent_events_say_nothing_about_the_session(self):
        self.send("Stop", at=NOW)
        for event in ("PreToolUse", "PostToolUse", "SubagentStop", "Stop"):
            self.assertIsNone(self.send(event, at=NOW + 5, agent_id="a1",
                                        agent_type="general-purpose"))
        rec = self.record()
        self.assertEqual((rec["state"], rec["at"]), ("idle", NOW))

    def test_unknown_events_change_nothing(self):
        self.send("UserPromptSubmit")
        for event in ("PostToolBatch", "SubagentStart", "PreCompact",
                      "PermissionRequest", "TaskCompleted"):
            self.assertIsNone(self.send(event, at=NOW + 5))
        self.assertEqual(self.record()["at"], NOW)

    def test_a_fresh_process_resets_a_turn_left_running(self):
        self.send("UserPromptSubmit")  # then the process was killed
        for source in ("startup", "resume", "clear", "fork"):
            self.send("UserPromptSubmit")
            self.send("SessionStart", at=NOW + 50, source=source)
            self.assertEqual(self.record()["state"], "idle", source)

    def test_compaction_mid_turn_does_not_end_the_turn(self):
        self.send("UserPromptSubmit")
        self.assertIsNone(self.send("SessionStart", at=NOW + 50, source="compact"))
        self.assertEqual(self.record()["state"], "working")

    def test_session_end_removes_the_record(self):
        self.send("UserPromptSubmit")
        self.assertEqual(self.send("SessionEnd", reason="other"), {})
        self.assertFalse((self.dir / "abcd1234.json").exists())
        self.assertIsNone(self.send("SessionEnd", reason="other"))

    def test_stop_counts_the_background_tasks_still_running(self):
        tasks = [
            {"id": "b1", "type": "shell", "status": "running"},
            {"id": "a1", "type": "agent", "status": "running"},
            {"id": "b2", "type": "shell", "status": "completed"},
            {"id": "m1", "type": "monitor", "status": "running"},
            "junk",
        ]
        self.send("Stop", background_tasks=tasks)
        self.assertEqual(self.record()["bg"], 2)

    def test_stop_without_the_list_leaves_the_count_unknown(self):
        self.send("Stop")
        self.assertIsNone(self.record()["bg"])

    def test_a_new_turn_clears_the_background_count(self):
        self.send("Stop", background_tasks=[{"type": "shell", "status": "running"}])
        self.send("UserPromptSubmit", at=NOW + 9)
        self.assertEqual(self.record()["bg"], 0)

    def test_payload_without_a_usable_name_is_dropped(self):
        for sid in ("", None, "../../etc/passwd", "a" * 200):
            self.assertIsNone(hook.apply_event(
                {"hook_event_name": "Stop", "session_id": sid}, NOW, env={},
                directory=str(self.dir)))
        self.assertFalse(self.dir.exists())

    def test_a_record_that_is_not_json_is_replaced(self):
        self.dir.mkdir()
        (self.dir / "abcd1234.json").write_text("{half")
        self.send("UserPromptSubmit")
        self.assertEqual(self.record()["state"], "working")

    def test_no_temp_file_is_left_behind(self):
        self.send("UserPromptSubmit")
        self.send("Stop")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["abcd1234.json"])


class HookProcess(TmpDir):
    """The hook as Claude Code runs it: a payload on stdin, nothing printed."""

    def run_hook(self, payload, **env):
        full = {**os.environ, "SB_AGENTS_TURNS_DIR": str(self.dir),
                "CLAUDE_JOB_DIR": "/x/jobs/feed0001", **env}
        return subprocess.run(
            [sys.executable, "-S", str(SCRIPTS_DIR / "sb-agents-turn-hook.py")],
            input=payload, capture_output=True, text=True, env=full, timeout=20,
        )

    def test_writes_the_record_and_prints_nothing(self):
        done = self.run_hook(json.dumps(
            {"hook_event_name": "UserPromptSubmit", "session_id": "s-9"}))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        rec = json.loads((self.dir / "feed0001.json").read_text())
        self.assertEqual(rec["state"], "working")
        self.assertEqual(rec["pid"], os.getpid())  # the process that ran it

    def test_bad_input_still_exits_zero(self):
        for payload in ("", "not json", "[1, 2]", "{}"):
            done = self.run_hook(payload)
            self.assertEqual((done.returncode, done.stdout, done.stderr),
                             (0, "", ""), payload)
        self.assertFalse(self.dir.exists())

    def test_an_unwritable_folder_still_exits_zero(self):
        blocker = self.root / "file"
        blocker.write_text("x")
        done = self.run_hook(
            json.dumps({"hook_event_name": "Stop", "session_id": "s-9"}),
            SB_AGENTS_TURNS_DIR=str(blocker / "sub"))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_the_event_log_gets_one_line_per_event(self):
        log = self.root / "events.jsonl"
        self.run_hook(json.dumps({"hook_event_name": "PostToolBatch",
                                  "session_id": "s-9"}),
                      SB_AGENTS_TURN_LOG=str(log))
        line = json.loads(log.read_text())
        self.assertEqual((line["hook_event_name"], line["job"]),
                         ("PostToolBatch", "feed0001"))


# ── Records and the installer ───────────────────────────────────────────────

class Records(TmpDir):
    def write(self, name, **fields):
        self.dir.mkdir(exist_ok=True)
        record = {"v": 1, "state": "working", "event": "UserPromptSubmit",
                  "at": NOW, **fields}
        (self.dir / f"{name}.json").write_text(json.dumps(record))

    def test_reads_a_record(self):
        self.write("job1")
        self.assertEqual(turns.read_record("job1", self.dir)["state"], "working")

    def test_no_record_or_a_bad_one_is_none(self):
        self.assertIsNone(turns.read_record("job1", self.dir))
        self.assertIsNone(turns.read_record("", self.dir))
        self.write("old", v=0)
        self.write("odd", state="thinking")
        self.write("notime", at=None)
        self.write("booltime", at=True)
        (self.dir / "half.json").write_text("{")
        (self.dir / "list.json").write_text("[]")
        for name in ("old", "odd", "notime", "booltime", "half", "list"):
            self.assertIsNone(turns.read_record(name, self.dir), name)

    def test_job_record_prefers_the_job_id_then_the_session(self):
        self.write("sess-1", state="idle")
        self.assertEqual(turns.job_record("job1", "sess-1", self.dir)["state"], "idle")
        self.write("job1", state="blocked")
        self.assertEqual(turns.job_record("job1", "sess-1", self.dir)["state"], "blocked")
        self.assertIsNone(turns.job_record("nope", "", self.dir))

    def test_prune_removes_only_old_records(self):
        self.write("old")
        self.write("new")
        os.utime(self.dir / "old.json", (NOW - 30 * 86400,) * 2)
        os.utime(self.dir / "new.json", (NOW - 3600,) * 2)
        self.assertEqual(turns.prune_records(self.dir, now=NOW), 1)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["new.json"])

    def test_hook_and_module_agree_on_events_and_version(self):
        self.assertEqual(hook.HOOK_EVENTS, turns.HOOK_EVENTS)
        self.assertEqual(hook.VERSION, turns.RECORD_VERSION)
        self.assertEqual({hook.WORKING, hook.IDLE, hook.BLOCKED}, set(turns.STATES))


class Install(TmpDir):
    def setUp(self):
        super().setUp()
        self.config = self.root / "config"
        self.settings = self.root / "claude" / "settings.json"

    def install(self):
        return turns.install(self.config, self.settings)

    def read(self):
        return json.loads(self.settings.read_text())

    def test_install_registers_every_event_and_copies_the_hook(self):
        message, error = self.install()
        self.assertEqual(error, "")
        self.assertIn("installed", message)
        data = self.read()
        self.assertEqual(sorted(data["hooks"]), sorted(turns.HOOK_EVENTS))
        dest = self.config / "sb-agents-turn-hook.py"
        self.assertEqual(dest.read_bytes(), turns.HOOK_SOURCE.read_bytes())
        entry = data["hooks"]["Stop"][0]["hooks"][0]
        self.assertEqual(entry["type"], "command")
        self.assertEqual(entry["command"], f"python3 -S {dest}")
        self.assertEqual(entry["timeout"], turns.HOOK_TIMEOUT_SECS)

    def test_install_keeps_everything_else_in_the_file(self):
        self.settings.parent.mkdir(parents=True)
        mine = {"type": "command", "command": "~/bin/my-stop.sh"}
        before = {
            "model": "opus", "permissions": {"allow": ["Bash(ls:*)"]},
            "hooks": {"Stop": [{"matcher": "", "hooks": [mine]}],
                      "PreCompact": [{"hooks": [mine]}]},
        }
        self.settings.write_text(json.dumps(before))
        self.install()
        data = self.read()
        self.assertEqual(data["model"], "opus")
        self.assertEqual(data["permissions"], before["permissions"])
        self.assertEqual(data["hooks"]["PreCompact"], before["hooks"]["PreCompact"])
        self.assertEqual(data["hooks"]["Stop"][0], before["hooks"]["Stop"][0])
        self.assertEqual(len(data["hooks"]["Stop"]), 2)
        # the file as it was is kept beside it, once
        backup = self.settings.with_name("settings.json.before-turn-hooks")
        self.assertEqual(json.loads(backup.read_text()), before)

    def test_installing_twice_changes_nothing(self):
        self.install()
        first = self.settings.read_text()
        self.install()
        self.assertEqual(self.settings.read_text(), first)
        self.assertEqual(len(self.read()["hooks"]["Stop"]), 1)

    def test_install_refuses_a_file_it_cannot_parse(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("{ // my notes\n}")
        message, error = self.install()
        self.assertEqual(message, "")
        self.assertIn("not valid JSON", error)
        self.assertEqual(self.settings.read_text(), "{ // my notes\n}")

    def test_install_keeps_the_file_mode(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("{}")
        os.chmod(self.settings, 0o600)
        self.install()
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o600)

    def test_a_path_with_a_space_is_quoted(self):
        self.config = self.root / "my config"
        self.install()
        command = self.read()["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertEqual(command, f"python3 -S '{self.config}/sb-agents-turn-hook.py'")

    def test_uninstall_takes_out_only_this_hook(self):
        self.settings.parent.mkdir(parents=True)
        mine = {"type": "command", "command": "~/bin/my-stop.sh"}
        self.settings.write_text(json.dumps(
            {"model": "opus", "hooks": {"Stop": [{"hooks": [mine]}]}}))
        self.install()
        self.dir.mkdir()
        (self.dir / "job1.json").write_text("{}")
        message, error = turns.uninstall(self.config, self.settings, self.dir)
        self.assertEqual(error, "")
        self.assertIn("removed", message)
        self.assertEqual(self.read(),
                         {"model": "opus", "hooks": {"Stop": [{"hooks": [mine]}]}})
        self.assertFalse((self.config / "sb-agents-turn-hook.py").exists())
        self.assertEqual(list(self.dir.iterdir()), [])  # no stale records

    def test_uninstall_with_nothing_else_drops_the_hooks_key(self):
        self.install()
        turns.uninstall(self.config, self.settings, self.dir)
        self.assertEqual(self.read(), {})

    def test_uninstall_when_not_installed_says_so(self):
        message, error = turns.uninstall(self.config, self.settings, self.dir)
        self.assertEqual(error, "")
        self.assertIn("was not installed", message)
        self.assertFalse(self.settings.exists())

    def test_status(self):
        info = turns.status(self.config, self.settings, directory=self.dir)
        self.assertFalse(info["installed"])
        self.assertEqual(info["missing_events"], list(turns.HOOK_EVENTS))
        self.install()
        info = turns.status(self.config, self.settings, directory=self.dir)
        self.assertTrue(info["installed"])
        self.assertTrue(info["hook_script_current"])
        self.assertEqual(info["missing_events"], [])

    def test_status_sees_a_half_installed_hook(self):
        self.install()
        data = self.read()
        del data["hooks"]["Interrupt"]
        self.settings.write_text(json.dumps(data))
        info = turns.status(self.config, self.settings, directory=self.dir)
        self.assertFalse(info["installed"])
        self.assertEqual(info["missing_events"], ["Interrupt"])

    def test_refresh_updates_an_installed_copy_only(self):
        self.assertFalse(turns.refresh_installed_hook(self.config))
        self.install()
        self.assertFalse(turns.refresh_installed_hook(self.config))
        dest = self.config / "sb-agents-turn-hook.py"
        dest.write_text("# old\n")
        self.assertFalse(turns.status(self.config, self.settings)["hook_script_current"])
        self.assertTrue(turns.refresh_installed_hook(self.config))
        self.assertEqual(dest.read_bytes(), turns.HOOK_SOURCE.read_bytes())

    def test_the_installed_command_runs_the_hook(self):
        self.install()
        command = self.read()["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
        env = {**os.environ, "SB_AGENTS_TURNS_DIR": str(self.dir),
               "CLAUDE_JOB_DIR": "/x/jobs/cafe0001"}
        done = subprocess.run(
            command, shell=True, env=env, capture_output=True, text=True,
            timeout=20,
            input=json.dumps({"hook_event_name": "UserPromptSubmit",
                              "session_id": "s-1"}),
        )
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual(turns.read_record("cafe0001", self.dir)["state"], "working")


# ── The verdict ─────────────────────────────────────────────────────────────

def state_file(tempo="active", updated_age=0, state="working", **inflight):
    flight = {"tasks": 0, "queued": 0, "kinds": [], "drainableMonitors": 0}
    flight.update(inflight)
    return {"state": state, "tempo": tempo, "inFlight": flight,
            "updatedAt": iso(NOW - updated_age)}


def record(state="working", age=0, event=None, bg=0):
    event = event or {"working": "UserPromptSubmit", "idle": "Stop",
                      "blocked": "PreToolUse"}[state]
    return {"v": 1, "state": state, "event": event, "at": NOW - age, "bg": bg,
            "pid": 51}


class BackgroundTasks(unittest.TestCase):
    def count(self, **inflight):
        return helper.claude_background_tasks(state_file(**inflight))

    def test_counts_shells_and_subagents(self):
        self.assertEqual(self.count(tasks=1, kinds=["local_bash"]), 1)
        self.assertEqual(self.count(tasks=2, kinds=["local_bash", "local_agent"]), 2)

    def test_leaves_out_monitors_and_scheduled_wakes(self):
        self.assertEqual(self.count(tasks=1, kinds=["monitor"], drainableMonitors=1), 0)
        self.assertEqual(self.count(tasks=1, kinds=["session_cron"]), 0)
        self.assertEqual(self.count(tasks=2, kinds=["local_bash", "session_cron"]), 1)

    def test_nothing_in_flight(self):
        self.assertEqual(self.count(), 0)

    def test_unknown_without_the_block(self):
        self.assertIsNone(helper.claude_background_tasks({"tempo": "idle"}))
        self.assertIsNone(helper.claude_background_tasks({"inFlight": None}))


class VerdictWithHook(unittest.TestCase):
    def verdict(self, hook_record, state=None, last_output=None):
        level, why = helper.claude_turn_verdict(
            state_file() if state is None else state, hook_record,
            last_output, NOW)
        self.assertTrue(why)
        return level

    def test_a_running_turn_is_working_however_long_it_is_quiet(self):
        # the bug: 20 minutes of thinking, nothing written, no shell
        rec = record("working", age=1200)
        self.assertEqual(
            self.verdict(rec, state_file("active", updated_age=1200),
                         last_output=NOW - 1200), ACTIVE)

    def test_a_running_turn_does_not_need_the_state_file(self):
        rec = record("working", age=1200)
        for state in ({}, {"tempo": "weird"}, {"state": "done"}):
            self.assertEqual(self.verdict(rec, state), ACTIVE, state)

    def test_stop_is_idle_at_once(self):
        rec = record("idle", age=1)
        self.assertEqual(
            self.verdict(rec, state_file("idle", updated_age=1, state="done"),
                         last_output=NOW - 1), IDLE)

    def test_stop_is_idle_whatever_was_written_after(self):
        # a slash command typed into a finished job writes to its transcript
        rec = record("idle", age=600)
        self.assertEqual(
            self.verdict(rec, state_file("idle", updated_age=600, state="done"),
                         last_output=NOW - 5), IDLE)

    def test_stop_is_idle_with_a_stale_fan_or_wake_in_the_state_file(self):
        state = state_file("idle", updated_age=600, state="done", tasks=1,
                           kinds=["session_cron"], wake={"at": 1})
        state["fan"] = [{"kind": "todo", "doneAt": None}]
        self.assertEqual(self.verdict(record("idle", age=600), state), IDLE)

    def test_permission_prompt_mid_turn_is_blocked(self):
        rec = record("working", age=10, event="PreToolUse")
        self.assertEqual(
            self.verdict(rec, state_file("blocked", updated_age=8)), BLOCKED)

    def test_an_old_blocked_in_the_state_file_does_not_block_a_new_turn(self):
        # the user answered: the hook saw the new turn, the file is behind
        rec = record("working", age=5)
        self.assertEqual(
            self.verdict(rec, state_file("blocked", updated_age=300)), ACTIVE)

    def test_a_turn_that_ended_with_a_question_is_blocked(self):
        rec = record("idle", age=30)
        self.assertEqual(
            self.verdict(rec, state_file("blocked", updated_age=29.8,
                                         state="blocked")), BLOCKED)

    def test_a_question_tool_is_blocked_without_the_state_file(self):
        rec = record("blocked", age=100)
        self.assertEqual(self.verdict(rec, {}), BLOCKED)
        self.assertEqual(self.verdict(rec, state_file("blocked", updated_age=99)),
                         BLOCKED)

    def test_blocked_by_a_prompt_then_answered_is_working(self):
        # Notification said blocked; no hook reports the approval
        rec = record("blocked", age=60, event="Notification")
        self.assertEqual(
            self.verdict(rec, state_file("active", updated_age=20)), ACTIVE)

    def test_a_stop_hook_that_sends_the_job_back_keeps_it_working(self):
        rec = record("idle", age=30)
        self.assertEqual(
            self.verdict(rec, state_file("active", updated_age=200)), ACTIVE)

    def test_that_trust_in_the_state_file_runs_out(self):
        # a state file stuck on "running" cannot hold a finished job working
        rec = record("idle", age=helper.TURN_SETTLE_SECS + 1)
        self.assertEqual(
            self.verdict(rec, state_file("active", updated_age=900),
                         last_output=NOW - 500), IDLE)

    def test_output_long_after_a_stop_with_no_event_leaves_it_to_evidence(self):
        rec = record("idle", age=300)
        self.assertIsNone(
            self.verdict(rec, state_file("active", updated_age=900),
                         last_output=NOW - 20))

    def test_turn_over_with_background_work_is_working(self):
        rec = record("idle", age=400, bg=1)
        state = state_file("idle", updated_age=400, tasks=1, kinds=["local_bash"])
        self.assertEqual(self.verdict(rec, state), ACTIVE)

    def test_background_work_needs_no_state_file(self):
        self.assertEqual(self.verdict(record("idle", age=400, bg=2), {}), ACTIVE)

    def test_background_work_the_state_file_no_longer_counts_goes_to_evidence(self):
        rec = record("idle", age=400, bg=1)
        self.assertIsNone(self.verdict(rec, state_file("idle", updated_age=5)))

    def test_no_background_work_at_stop_is_idle(self):
        rec = record("idle", age=400, bg=0)
        state = state_file("idle", updated_age=400, tasks=1, kinds=["local_bash"])
        self.assertEqual(self.verdict(rec, state), IDLE)

    def test_stop_that_did_not_list_tasks_falls_back_to_the_state_file(self):
        rec = record("idle", age=400, bg=None)
        busy = state_file("idle", updated_age=400, tasks=1, kinds=["local_agent"])
        self.assertEqual(self.verdict(rec, busy), ACTIVE)
        self.assertEqual(self.verdict(rec, state_file("idle", updated_age=400)), IDLE)

    def test_missed_turn_end_is_caught_by_the_state_file_once_quiet(self):
        # Esc before Claude Code 2.1.335: no hook event at all
        rec = record("working", age=300)
        state = state_file("idle", updated_age=60)
        self.assertEqual(self.verdict(rec, state, last_output=NOW - 60), IDLE)

    def test_missed_turn_end_waits_for_the_quiet_period(self):
        rec = record("working", age=300)
        state = state_file("idle", updated_age=helper.TURN_END_QUIET_SECS - 5)
        self.assertEqual(self.verdict(rec, state, last_output=NOW - 10), ACTIVE)

    def test_state_file_written_with_the_hook_event_does_not_end_the_turn(self):
        # at a turn start the file is rewritten (still idle) a moment before
        # it flips to active
        rec = record("working", age=100)
        state = state_file("idle", updated_age=99)
        self.assertEqual(self.verdict(rec, state, last_output=NOW - 100), ACTIVE)

    def test_idle_state_file_with_newer_output_does_not_end_the_turn(self):
        rec = record("working", age=300)
        state = state_file("idle", updated_age=200)
        self.assertEqual(self.verdict(rec, state, last_output=NOW - 30), ACTIVE)

    def test_missed_turn_end_while_blocked(self):
        rec = record("blocked", age=300)
        state = state_file("idle", updated_age=100)
        self.assertEqual(self.verdict(rec, state, last_output=NOW - 100), IDLE)


class VerdictWithoutHook(unittest.TestCase):
    def verdict(self, state, last_output=None):
        return helper.claude_turn_verdict(state, None, last_output, NOW)[0]

    def test_tempo_active_is_working_however_long_it_is_quiet(self):
        self.assertEqual(
            self.verdict(state_file("active", updated_age=1200), NOW - 1200),
            ACTIVE)

    def test_tempo_blocked_is_blocked(self):
        self.assertEqual(self.verdict(state_file("blocked")), BLOCKED)

    def test_state_blocked_without_tempo_is_blocked(self):
        self.assertEqual(self.verdict({"state": "blocked"}), BLOCKED)

    def test_turn_over_and_settled_is_idle(self):
        self.assertEqual(
            self.verdict(state_file("idle", updated_age=20, state="done"),
                         NOW - 20), IDLE)

    def test_turn_over_with_background_tasks_is_working(self):
        state = state_file("idle", updated_age=900, tasks=1, kinds=["local_agent"])
        self.assertEqual(self.verdict(state, NOW - 900), ACTIVE)

    def test_turn_over_waiting_for_a_wake_is_left_to_evidence(self):
        state = state_file("idle", updated_age=900, tasks=1,
                           kinds=["session_cron"], wake={"at": 1})
        self.assertIsNone(self.verdict(state, NOW - 900))

    def test_idle_file_behind_the_transcript_is_left_to_evidence(self):
        self.assertIsNone(
            self.verdict(state_file("idle", updated_age=300), NOW - 5))

    def test_no_tempo_is_left_to_evidence(self):
        self.assertIsNone(self.verdict({"state": "working"}))
        self.assertIsNone(self.verdict({}))


# ── job_activity with a record ──────────────────────────────────────────────

class JobActivityWithHook(TmpDir):
    def setUp(self):
        super().setUp()
        self.main = self.root / "proj" / "sess1.jsonl"
        self.jobdir = self.root / "jobs" / "job1"
        self.jobdir.mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {"SB_AGENTS_TURNS_DIR": str(self.dir)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def job(self, on_disk, quiet=1200):
        self.main.parent.mkdir(parents=True, exist_ok=True)
        self.main.write_text(json.dumps(
            {"type": "assistant", "timestamp": iso(NOW - quiet)}) + "\n")
        (self.jobdir / "state.json").write_text(json.dumps(on_disk))
        job = dict(on_disk)
        job.update({"_id": "job1", "_dir": str(self.jobdir),
                    "linkScanPath": str(self.main), "sessionId": "sess1"})
        return job

    def hook_record(self, name="job1", **fields):
        self.dir.mkdir(exist_ok=True)
        rec = record(**fields)
        (self.dir / f"{name}.json").write_text(json.dumps(rec))
        return rec

    def act(self, job, pids=None, prev_cpu=None, **kw):
        # 50 is the daemon's pty host (the roster pid), 51 the Claude process
        procs, children = table(pids or {50: proc(1), 51: proc(50)})
        return helper.job_activity(job, {"job1": 50}, procs, children,
                                   prev_cpu, now=NOW, cache={}, mono=1000.0,
                                   **kw)

    def test_thinking_for_twenty_minutes_shows_working(self):
        # no output for 20 min, no shell, no cpu: the old logic said idle
        job = self.job(state_file("active", updated_age=1200))
        self.hook_record(state="working", age=1200)
        a = self.act(job)
        self.assertEqual((a["tool_shells"], a["cpu_busy"], a["bg_active"]),
                         (0, False, 0))
        self.assertEqual(a["level"], ACTIVE)
        self.assertEqual(helper.effective_state(job, a), "working")
        self.assertIn("hook: turn running", a["why"])
        self.assertEqual(a["hook"]["state"], "working")

    def test_thinking_without_the_hook_shows_working_from_the_state_file(self):
        job = self.job(state_file("active", updated_age=1200))
        a = self.act(job)
        self.assertEqual(helper.effective_state(job, a), "working")
        self.assertIsNone(a["hook"])
        self.assertIn("no hook record", a["why"])

    def test_finished_turn_is_idle_despite_shell_and_cpu(self):
        job = self.job(state_file("idle", updated_age=30, state="done"), quiet=30)
        self.hook_record(state="idle", age=30)
        pids = {50: proc(1), 51: proc(50, cpu=100.0), 52: proc(51, "/bin/zsh")}
        a = self.act(job, pids, prev_cpu={"job1": (90.0, 990.0)})
        self.assertEqual((a["tool_shells"], a["cpu_busy"]), (1, True))
        self.assertEqual(helper.effective_state(job, a), "idle")
        self.assertIs(a["turn_over"], True)

    def test_record_found_under_the_session_id(self):
        job = self.job(state_file("active", updated_age=1200))
        self.hook_record(name="sess1", state="working", age=1200)
        self.assertEqual(self.act(job)["hook"]["state"], "working")

    def test_record_from_another_process_is_not_used(self):
        # left by an earlier run of the session that was killed mid-turn
        job = self.job(state_file("idle", updated_age=500, state="done"), quiet=500)
        self.dir.mkdir()
        (self.dir / "job1.json").write_text(json.dumps({**record("working", age=900), "pid": 999}))
        a = self.act(job)
        self.assertIsNone(a["hook"])
        self.assertEqual(helper.effective_state(job, a), "idle")
        self.assertIn("hook record ignored", a["why"])

    def test_question_on_screen_is_blocked(self):
        job = self.job(state_file("blocked", updated_age=99))
        self.hook_record(state="blocked", age=100)
        a = self.act(job)
        self.assertEqual(helper.effective_state(job, a), "blocked")
        self.assertIs(a["blocked"], True)

    def test_paused_wins_over_the_record(self):
        job = self.job(state_file("active"))
        self.hook_record(state="working", age=10)
        pids = {50: proc(1), 51: proc(50, stopped=True)}
        a = self.act(job, pids)
        self.assertEqual(helper.effective_state(job, a), "paused")

    def test_dead_process_is_stale_whatever_the_record_says(self):
        job = self.job(state_file("active"))
        self.hook_record(state="working", age=10)
        a = self.act(job, pids={7: proc(1)})
        self.assertEqual(helper.effective_state(job, a), "stale")
        self.assertIsNone(a["hook"])

    def test_waiting_on_a_background_shell_is_working(self):
        job = self.job(state_file("idle", updated_age=900, tasks=1,
                                  kinds=["local_bash"]), quiet=900)
        self.hook_record(state="idle", age=900, bg=1)
        a = self.act(job)
        self.assertEqual(helper.effective_state(job, a), "working")
        self.assertIn("background task", a["why"])

    def test_evidence_still_decides_when_nothing_says(self):
        job = self.job({"state": "working", "updatedAt": iso(NOW - 5)}, quiet=5)
        a = self.act(job)
        self.assertEqual(a["level"], ACTIVE)
        self.assertIn("output in the last", a["why"])

    def test_build_activity_map_uses_the_record(self):
        job = self.job(state_file("active", updated_age=1200))
        self.hook_record(state="working", age=1200)
        procs, children = table({50: proc(1), 51: proc(50)})
        with mock.patch.object(helper, "read_roster", return_value={"job1": 50}), \
                mock.patch.object(helper, "read_process_table",
                                  return_value=(procs, children)):
            activity, _, _ = helper.build_activity_map([job], now=NOW, cache={})
        self.assertEqual(helper.effective_state(job, activity["job1"]), "working")

    def test_devin_sessions_never_read_a_record(self):
        self.hook_record(name="dv1", state="working", age=5)
        job = {"_id": "dv1", "backend": "devin", "_pid": 50, "state": "idle",
               "updatedAt": iso(NOW - 4000), "sessionId": "dv1"}
        procs, children = table({50: proc(1)})
        with mock.patch.object(helper, "devin_turn_in_flight", return_value=False):
            a = helper.job_activity(job, {}, procs, children, now=NOW, cache={},
                                    mono=1000.0)
        self.assertIsNone(a["hook"])
        self.assertEqual(a["level"], IDLE)


class RosterRead(TmpDir):
    """A roster caught half-written must not show every live job as stale."""

    def setUp(self):
        super().setUp()
        self.file = self.root / "roster.json"
        for patcher in (
            mock.patch.object(helper, "roster_path", return_value=self.file),
            mock.patch.object(helper, "_roster_last_good", {}),
            mock.patch.object(helper.time, "sleep"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, workers):
        self.file.write_text(json.dumps({"proto": 1, "workers": workers}))

    def test_reads_the_workers(self):
        self.write({"job1": {"pid": 50}, "job2": {"pid": 60}, "nopid": {}})
        self.assertEqual(helper.read_roster(), {"job1": 50, "job2": 60})

    def test_no_file_is_empty(self):
        self.assertEqual(helper.read_roster(), {})

    def test_a_half_written_file_answers_with_the_last_good_roster(self):
        self.write({"job1": {"pid": 50}})
        self.assertEqual(helper.read_roster(), {"job1": 50})
        self.file.write_text('{"proto": 1, "workers": {"job1": {"pi')
        self.assertEqual(helper.read_roster(), {"job1": 50})
        self.write({"job2": {"pid": 60}})
        self.assertEqual(helper.read_roster(), {"job2": 60})

    def test_a_removed_file_forgets_the_last_roster(self):
        self.write({"job1": {"pid": 50}})
        helper.read_roster()
        self.file.unlink()
        self.assertEqual(helper.read_roster(), {})
        self.file.write_text("{half")
        self.assertEqual(helper.read_roster(), {})

    def test_a_file_that_is_not_an_object_is_unreadable(self):
        self.write({"job1": {"pid": 50}})
        helper.read_roster()
        self.file.write_text("[]")
        self.assertEqual(helper.read_roster(), {"job1": 50})


class WhyLines(unittest.TestCase):
    def test_names_the_state_the_reason_and_each_signal(self):
        job = {"_id": "job1abcd9", "name": "Fix the thing", "state": "working"}
        activity = {
            "level": ACTIVE, "why": "hook: turn running (PreToolUse)",
            "hook": record("working", age=65, event="PreToolUse"),
            "alive": True, "pid": 50, "last_output": NOW - 65,
            "tool_shells": 0, "bg_active": 0, "cpu_busy": False,
        }
        text = "\n".join(helper.why_lines(
            job, activity, state_file("active", updated_age=70), now=NOW))
        self.assertIn("job1abcd  working  Fix the thing", text)
        self.assertIn("because: hook: turn running (PreToolUse)", text)
        self.assertIn("hook record: working since PreToolUse 1m ago", text)
        self.assertIn("state file: state=working tempo=active", text)
        self.assertIn("process: alive, pid 50; last output 1m ago", text)

    def test_background_tasks_are_named_only_for_a_finished_turn(self):
        job = {"_id": "job1abcd9", "state": "working"}
        base = {"level": ACTIVE, "why": "x", "alive": True, "pid": 50,
                "last_output": NOW, "tool_shells": 0, "bg_active": 0,
                "cpu_busy": False}
        idle = "\n".join(helper.why_lines(
            job, {**base, "hook": record("idle", age=30, bg=2)}, {}, now=NOW))
        self.assertIn("idle since Stop 30s ago, 2 background task(s) still running then", idle)
        busy = "\n".join(helper.why_lines(
            job, {**base, "hook": record("working", age=30)}, {}, now=NOW))
        self.assertNotIn("background task", busy)

    def test_says_when_there_is_no_record(self):
        job = {"_id": "job1abcd9", "state": "done"}
        activity = {"level": IDLE, "why": "no hook record; state file: turn over",
                    "hook": None, "alive": True, "pid": 50, "last_output": None,
                    "tool_shells": 0, "bg_active": 0, "cpu_busy": False}
        text = "\n".join(helper.why_lines(job, activity, {"state": "done"}, now=NOW))
        self.assertIn("hook record: none", text)
        self.assertIn("last output -", text)


if __name__ == "__main__":
    unittest.main()
