#!/usr/bin/env python3
"""Unit tests for scripts/sb-agents-awake.py (the keep-awake backend).

Run directly:  python3 tests/sb-agents/test_awake.py

Nothing here runs the real caffeinate, sudo or a package manager: tool
lookups go through a fake `which`, installs through a fake `run`, and the
start/stop tests point SB_AGENTS_AWAKE_BIN at a tiny sleep script.
"""

import importlib.util
import json
import os
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "awake", SCRIPTS_DIR / "sb-agents-awake.py"
)
awake = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(awake)


def fake_which(*present):
    """A shutil.which stand-in that finds only the named binaries."""
    return lambda name: f"/fake/bin/{name}" if name in present else None


class _TempState(unittest.TestCase):
    """Points the state file at a temp dir and clears the tool override."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_file = Path(self.tmp.name) / "awake.json"
        env = {"SB_AGENTS_AWAKE_STATE": str(self.state_file)}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        os.environ.pop("SB_AGENTS_AWAKE_BIN", None)
        try:
            self._real_mtime = awake.AWAKE_STATE_FILE.stat().st_mtime
        except OSError:
            self._real_mtime = None

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        self.assertFalse(
            awake.AWAKE_STATE_FILE.exists() and self._real_mtime_changed(),
            "test touched the real state file",
        )

    def _real_mtime_changed(self):
        try:
            return awake.AWAKE_STATE_FILE.stat().st_mtime != self._real_mtime
        except OSError:
            return False


class ParseDurationTests(unittest.TestCase):
    def test_accepted_forms(self):
        cases = {
            "90m": 5400, "3h": 10800, "1.5h": 5400, "2h30m": 9000,
            "1h 30m": 5400, "2H30M": 9000, "4": 14400, "0.5": 1800,
            " 45m ": 2700, "2d": 172800, "1h30m15s": 5415, "120s": 120,
            ".5h": 1800,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(awake.parse_duration(text), want)

    def test_rejects_junk(self):
        for text in ("", "   ", "abc", "h", "3x", "1h1h", "-2h", "3h-",
                     "m30", "1..5h", "two hours", "1h:30"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    awake.parse_duration(text)

    def test_limits(self):
        self.assertEqual(awake.parse_duration("1m"), awake.MIN_SECONDS)
        self.assertEqual(awake.parse_duration("168"), awake.MAX_SECONDS)
        with self.assertRaisesRegex(ValueError, "Too short"):
            awake.parse_duration("30s")
        with self.assertRaisesRegex(ValueError, "Too long"):
            awake.parse_duration("8d")
        with self.assertRaisesRegex(ValueError, "Too short"):
            awake.parse_duration("0")


class FormatRemainingTests(unittest.TestCase):
    def test_formats(self):
        cases = {
            0: "0s", 45: "45s", 60: "1m", 61: "2m", 3599: "1h00m",
            3600: "1h00m", 11520: "3h12m", 86399: "1d00h",
            90000: "1d01h", 172800: "2d00h",
        }
        for secs, want in cases.items():
            with self.subTest(secs=secs):
                self.assertEqual(awake.format_remaining(secs), want)

    def test_menu_durations(self):
        self.assertEqual(
            [s for _, s in awake.MENU_DURATIONS],
            [h * 3600 for h in (1, 2, 4, 8, 12, 24, 48)],
        )
        self.assertEqual(awake.MENU_DURATIONS[0][0], "1 hour")
        self.assertEqual(awake.MENU_DURATIONS[-1][0], "48 hours")


class ToolSelectionTests(_TempState):
    def test_macos_uses_caffeinate(self):
        tool = awake.find_tool("darwin", fake_which("caffeinate"))
        self.assertEqual(tool.name, "caffeinate")
        self.assertEqual(
            awake.tool_argv(tool, 3600),
            ["/fake/bin/caffeinate", "-dimsu", "-t", "3600"],
        )

    def test_macos_without_caffeinate(self):
        self.assertIsNone(awake.find_tool("darwin", fake_which()))

    def test_linux_prefers_systemd_inhibit(self):
        which = fake_which("systemd-inhibit", "gnome-session-inhibit")
        tool = awake.find_tool("linux", which)
        self.assertEqual(tool.name, "systemd-inhibit")
        argv = awake.tool_argv(tool, 7200)
        self.assertEqual(argv[0], "/fake/bin/systemd-inhibit")
        self.assertIn("--what=idle:sleep", argv)
        self.assertEqual(argv[-2:], ["sleep", "7200"])

    def test_linux_fallbacks(self):
        tool = awake.find_tool("linux", fake_which("elogind-inhibit"))
        self.assertEqual((tool.name, tool.kind), ("elogind-inhibit", "inhibit"))
        tool = awake.find_tool("linux", fake_which("gnome-session-inhibit"))
        self.assertEqual(tool.kind, "gnome")
        self.assertEqual(awake.tool_argv(tool, 60)[-2:], ["sleep", "60"])
        self.assertIsNone(awake.find_tool("linux", fake_which()))

    def test_real_sys_platform_is_used(self):
        with mock.patch.object(awake.sys, "platform", "linux"):
            tool = awake.find_tool(which=fake_which("systemd-inhibit"))
        self.assertEqual(tool.name, "systemd-inhibit")
        with mock.patch.object(awake.sys, "platform", "darwin"):
            tool = awake.find_tool(which=fake_which("caffeinate"))
        self.assertEqual(tool.name, "caffeinate")
        with mock.patch.object(awake.sys, "platform", "win32"):
            self.assertIsNone(awake.find_tool(which=fake_which("caffeinate")))

    def test_shutil_which_is_the_default(self):
        with mock.patch.object(awake.shutil, "which", fake_which("caffeinate")):
            tool = awake.find_tool("darwin")
        self.assertEqual(tool.path, "/fake/bin/caffeinate")

    def test_bin_override(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_AWAKE_BIN": "/x/fake-awake"}):
            tool = awake.find_tool("darwin", fake_which())
        self.assertEqual((tool.name, tool.kind), ("fake-awake", "generic"))
        self.assertEqual(awake.tool_argv(tool, 90), ["/x/fake-awake", "90"])


class InstallPlanTests(_TempState):
    def test_macos_cannot_install(self):
        plan = awake.install_plan("darwin", fake_which())
        self.assertFalse(plan.installable)
        self.assertIn("ships with macOS", plan.hint)

    def test_package_manager_commands(self):
        cases = {
            "apt-get": "sudo apt-get install -y systemd",
            "dnf": "sudo dnf install -y systemd",
            "pacman": "sudo pacman -S --noconfirm systemd",
            "zypper": "sudo zypper --non-interactive install systemd",
            "apk": "sudo apk add elogind",
        }
        for mgr, want in cases.items():
            with self.subTest(mgr=mgr):
                plan = awake.install_plan("linux", fake_which(mgr), is_root=False)
                self.assertTrue(plan.installable)
                self.assertEqual(plan.hint, want)

    def test_root_skips_sudo(self):
        plan = awake.install_plan("linux", fake_which("dnf"), is_root=True)
        self.assertEqual(plan.command, ["dnf", "install", "-y", "systemd"])

    def test_no_package_manager(self):
        plan = awake.install_plan("linux", fake_which(), is_root=False)
        self.assertFalse(plan.installable)
        self.assertIn("No supported package manager", awake.install_hint(
            "linux", fake_which(), is_root=False))

    def test_install_without_passwordless_sudo_runs_nothing(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 1)

        res = awake.install_tool("linux", fake_which("apt-get"),
                                 is_root=False, run=run)
        self.assertFalse(res["ok"])
        self.assertFalse(res["ran"])
        self.assertEqual(res["command"], "sudo apt-get install -y systemd")
        self.assertEqual(calls, [["sudo", "-n", "true"]])
        self.assertTrue(awake.load_state()["install_checked"])

    def test_install_with_passwordless_sudo(self):
        calls = []
        have = set()

        def run(argv, **kw):
            calls.append(argv)
            if argv[:3] == ["sudo", "-n", "pacman"]:
                have.add("systemd-inhibit")
            return subprocess.CompletedProcess(argv, 0, "", "")

        def which(name):
            return f"/fake/bin/{name}" if name in have | {"pacman"} else None

        res = awake.install_tool("linux", which, is_root=False, run=run)
        self.assertTrue(res["ok"], res)
        self.assertEqual(
            calls[1], ["sudo", "-n", "pacman", "-S", "--noconfirm", "systemd"]
        )

    def test_install_failure_reports_last_line(self):
        def run(argv, **kw):
            if argv == ["sudo", "-n", "true"]:
                return subprocess.CompletedProcess(argv, 0)
            return subprocess.CompletedProcess(argv, 100, "", "a\nE: no net\n")

        res = awake.install_tool("linux", fake_which("apt-get"),
                                 is_root=False, run=run)
        self.assertFalse(res["ok"])
        self.assertTrue(res["ran"])
        self.assertIn("E: no net", res["message"])

    def test_install_on_macos_runs_nothing(self):
        run = mock.Mock()
        res = awake.install_tool("darwin", fake_which(), run=run)
        self.assertFalse(res["ok"])
        run.assert_not_called()

    def test_first_run_check(self):
        res = awake.first_run_check("linux", fake_which("apt-get"), is_root=False)
        self.assertTrue(res["needed"])
        self.assertTrue(res["plan"].installable)
        # Not marked yet: only install_tool / mark_install_checked do that.
        self.assertFalse(awake.load_state().get("install_checked"))
        awake.mark_install_checked()
        res = awake.first_run_check("linux", fake_which("apt-get"), is_root=False)
        self.assertFalse(res["needed"])

    def test_first_run_check_marks_when_tool_present(self):
        res = awake.first_run_check("darwin", fake_which("caffeinate"))
        self.assertFalse(res["needed"])
        self.assertEqual(res["tool"].name, "caffeinate")
        self.assertTrue(awake.load_state()["install_checked"])


class StateFileTests(_TempState):
    def test_missing_and_corrupt(self):
        self.assertEqual(awake.load_state(), {})
        self.state_file.write_text("{nope")
        self.assertEqual(awake.load_state(), {})
        self.state_file.write_text("[1, 2]")
        self.assertEqual(awake.load_state(), {})

    def test_round_trip_is_atomic(self):
        awake.save_state({"install_checked": True, "active": {"pid": 1}})
        self.assertEqual(
            json.loads(self.state_file.read_text()),
            {"install_checked": True, "active": {"pid": 1}},
        )
        leftovers = [p for p in os.listdir(self.tmp.name) if p != "awake.json"]
        self.assertEqual(leftovers, [])

    def test_default_path(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(awake.state_path(), awake.AWAKE_STATE_FILE)
        self.assertEqual(awake.AWAKE_STATE_FILE.name, "aiw-agents-awake.json")

    def test_stale_pid_is_cleared(self):
        proc = subprocess.Popen(["true"])
        proc.wait()
        awake.save_state({"install_checked": True, "active": {
            "pid": proc.pid, "tool": "fake-awake", "seconds": 3600,
            "started_at": time.time(), "ends_at": time.time() + 3600,
        }})
        self.assertEqual(awake.status(), {"active": False})
        self.assertEqual(awake.load_state(), {"install_checked": True})

    def test_reused_pid_is_not_trusted(self):
        # Our own pid is alive but is not the keep-awake tool.
        awake.save_state({"active": {
            "pid": os.getpid(), "tool": "fake-awake-not-me", "seconds": 60,
            "started_at": time.time(), "ends_at": time.time() + 60,
        }})
        with mock.patch.object(awake, "_process_args",
                               return_value="python3 test_awake.py"):
            self.assertFalse(awake.status()["active"])
        self.assertNotIn("active", awake.load_state())

    def test_unreadable_command_line_trusts_live_pid(self):
        with mock.patch.object(awake, "_process_args", return_value=None):
            self.assertTrue(awake.pid_matches(os.getpid(), "anything"))
        with mock.patch.object(awake, "_process_args", return_value=""):
            self.assertFalse(awake.pid_matches(os.getpid(), "anything"))

    def test_process_args_names_the_process(self):
        args = awake._process_args(os.getpid())
        if args is None:
            self.skipTest("ps cannot run here (sandbox)")
        self.assertIn("test_awake", args)

    def test_garbage_active_entry(self):
        awake.save_state({"active": {"pid": "x"}})
        self.assertFalse(awake.status()["active"])
        self.assertFalse(awake.stop())


class StartStopTests(_TempState):
    def setUp(self):
        super().setUp()
        self.fake = Path(self.tmp.name) / "fake-awake"
        # No exec: the shell keeps "fake-awake" in its command line, the way
        # caffeinate / systemd-inhibit stay the recorded pid.
        self.fake.write_text('#!/bin/sh\nsleep "$1"\n')
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        os.environ["SB_AGENTS_AWAKE_BIN"] = str(self.fake)

    def tearDown(self):
        # Before super() restores the env: stop() must read the temp state.
        awake.stop()
        super().tearDown()

    def _alive(self, pid):
        return awake.pid_matches(pid, "fake-awake")

    def test_start_status_stop(self):
        st = awake.start(3600)
        self.assertTrue(st["active"])
        self.assertEqual(st["seconds"], 3600)
        self.assertEqual(st["tool"], "fake-awake")
        self.assertGreaterEqual(st["remaining"], 3599)
        saved = awake.load_state()["active"]
        self.assertEqual(saved["pid"], st["pid"])
        self.assertAlmostEqual(saved["ends_at"] - saved["started_at"], 3600)
        pid = st["pid"]
        time.sleep(0.2)  # let the shell exec into sleep
        self.assertTrue(awake.status()["active"])
        self.assertTrue(awake.stop())
        self.assertFalse(self._alive(pid))
        self.assertFalse(awake.status()["active"])
        self.assertFalse(awake.stop())

    def test_start_replaces_running(self):
        first = awake.start(3600)["pid"]
        time.sleep(0.2)
        second = awake.start(7200)
        self.assertNotEqual(first, second["pid"])
        self.assertEqual(second["seconds"], 7200)
        self.assertFalse(self._alive(first))
        self.assertTrue(awake.status()["active"])

    def test_past_end_time_is_cleared(self):
        st = awake.start(60)
        pid = st["pid"]
        time.sleep(0.2)
        self.assertFalse(awake.status(now=time.time() + 120)["active"])
        self.assertFalse(self._alive(pid))

    def test_start_rejects_bad_durations(self):
        for bad in (0, 59, awake.MAX_SECONDS + 1, "x", None):
            with self.subTest(bad=bad):
                with self.assertRaises(awake.AwakeError):
                    awake.start(bad)
        self.assertNotIn("active", awake.load_state())

    def test_missing_tool(self):
        os.environ.pop("SB_AGENTS_AWAKE_BIN")
        with mock.patch.object(awake, "find_tool", return_value=None):
            with self.assertRaisesRegex(awake.AwakeError, "No keep-awake tool"):
                awake.start(3600)

    def test_unlaunchable_tool(self):
        os.environ["SB_AGENTS_AWAKE_BIN"] = str(Path(self.tmp.name) / "missing")
        with self.assertRaisesRegex(awake.AwakeError, "Could not start"):
            awake.start(3600)


if __name__ == "__main__":
    unittest.main()
