#!/usr/bin/env python3
"""Unit tests for the sidekick installer (scripts/sb-agents-sidekick.py).

The sidekick agent and its rule are project files of the Sarban workspace.
`sb agents-cli sidekick install` copies them to the user's own Claude Code
folder so sessions in every project have them. These tests cover install,
status, uninstall and the refresh the dashboard runs at start, and that a
file the command did not write is never overwritten or removed.

Every test uses temp folders for the code root, the Claude Code folder and
the config folder. None reads or writes the real ~/.claude.

Run directly:  python3 tests/sb-agents/test_sidekick_install.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sidekick = _load("sb_agents_sidekick", "sb-agents-sidekick.py")

AGENT = "agents/sidekick.md"
RULE = "rules/sidekick.md"


class SidekickInstallTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.code = root / "code"
        self.home = root / "claude-home"
        self.config = root / "config"
        for name, text in ((AGENT, "agent v1\n"), (RULE, "rule v1\n")):
            path = self.code / ".claude" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def tearDown(self):
        self._tmp.cleanup()

    def install(self):
        return sidekick.install(self.config, home=self.home, code_root=self.code)

    def status(self):
        return sidekick.status(self.config, home=self.home, code_root=self.code)

    def states(self):
        return {f["name"]: f["state"] for f in self.status()["files"]}

    def test_shipped_files_exist(self):
        """The real checkout has both files the installer copies."""
        for name in sidekick.FILES:
            self.assertTrue((REPO / ".claude" / name).is_file(), name)

    def test_status_before_install(self):
        info = self.status()
        self.assertFalse(info["installed"])
        self.assertEqual(self.states(), {AGENT: "missing", RULE: "missing"})

    def test_install_copies_both_files_and_records_them(self):
        message, error = self.install()
        self.assertEqual(error, "")
        self.assertIn(str(self.home), message)
        self.assertEqual((self.home / AGENT).read_text(), "agent v1\n")
        self.assertEqual((self.home / RULE).read_text(), "rule v1\n")
        record = json.loads((self.config / sidekick.RECORD_FILE).read_text())
        self.assertEqual(sorted(record["files"]), [AGENT, RULE])
        info = self.status()
        self.assertTrue(info["installed"])
        self.assertTrue(info["current"])

    def test_install_twice_is_safe(self):
        self.install()
        message, error = self.install()
        self.assertEqual(error, "")
        self.assertEqual(self.states(), {AGENT: "current", RULE: "current"})

    def test_install_refuses_a_file_it_did_not_write(self):
        (self.home / "agents").mkdir(parents=True)
        (self.home / AGENT).write_text("my own sidekick\n")
        message, error = self.install()
        self.assertEqual(message, "")
        self.assertIn(str(self.home / AGENT), error)
        self.assertEqual((self.home / AGENT).read_text(), "my own sidekick\n")
        # Nothing was written: not the rule, not the record.
        self.assertFalse((self.home / RULE).exists())
        self.assertFalse((self.config / sidekick.RECORD_FILE).exists())

    def test_install_takes_over_a_file_equal_to_the_source(self):
        (self.home / "agents").mkdir(parents=True)
        (self.home / AGENT).write_text("agent v1\n")
        message, error = self.install()
        self.assertEqual(error, "")
        self.assertTrue(self.status()["installed"])

    def test_install_fails_when_the_code_has_no_sidekick(self):
        (self.code / ".claude" / RULE).unlink()
        message, error = self.install()
        self.assertEqual(message, "")
        self.assertIn(".claude/rules/sidekick.md", error)
        self.assertFalse((self.home / AGENT).exists())

    def test_outdated_copy_is_updated_by_install_and_by_refresh(self):
        self.install()
        (self.code / ".claude" / AGENT).write_text("agent v2\n")
        self.assertEqual(self.states()[AGENT], "outdated")
        info = self.status()
        self.assertTrue(info["installed"])
        self.assertFalse(info["current"])
        wrote = sidekick.refresh_installed(self.config, home=self.home, code_root=self.code)
        self.assertEqual(wrote, [AGENT])
        self.assertEqual((self.home / AGENT).read_text(), "agent v2\n")
        self.assertEqual(self.states(), {AGENT: "current", RULE: "current"})
        # Again: nothing left to do.
        self.assertEqual(
            sidekick.refresh_installed(self.config, home=self.home, code_root=self.code), []
        )

    def test_refresh_does_nothing_when_not_installed(self):
        wrote = sidekick.refresh_installed(self.config, home=self.home, code_root=self.code)
        self.assertEqual(wrote, [])
        self.assertFalse(self.home.exists())

    def test_refresh_leaves_an_edited_copy(self):
        self.install()
        (self.home / RULE).write_text("edited by hand\n")
        (self.code / ".claude" / RULE).write_text("rule v2\n")
        self.assertEqual(self.states()[RULE], "changed")
        wrote = sidekick.refresh_installed(self.config, home=self.home, code_root=self.code)
        self.assertEqual(wrote, [])
        self.assertEqual((self.home / RULE).read_text(), "edited by hand\n")
        # install refuses it too.
        message, error = self.install()
        self.assertIn(str(self.home / RULE), error)

    def test_uninstall_removes_our_copies_and_the_record(self):
        self.install()
        message, error = sidekick.uninstall(self.config, home=self.home)
        self.assertEqual(error, "")
        self.assertIn("removed", message)
        self.assertFalse((self.home / AGENT).exists())
        self.assertFalse((self.home / RULE).exists())
        self.assertFalse((self.config / sidekick.RECORD_FILE).exists())

    def test_uninstall_leaves_an_edited_copy(self):
        self.install()
        (self.home / AGENT).write_text("edited by hand\n")
        message, error = sidekick.uninstall(self.config, home=self.home)
        self.assertEqual(error, "")
        self.assertTrue((self.home / AGENT).exists())
        self.assertFalse((self.home / RULE).exists())
        self.assertIn("left", message)

    def test_uninstall_when_not_installed_touches_nothing(self):
        (self.home / "agents").mkdir(parents=True)
        (self.home / AGENT).write_text("my own sidekick\n")
        message, error = sidekick.uninstall(self.config, home=self.home)
        self.assertEqual(error, "")
        self.assertIn("was not installed", message)
        self.assertEqual((self.home / AGENT).read_text(), "my own sidekick\n")

    def test_a_link_to_the_source_is_left_as_it_is(self):
        (self.home / "agents").mkdir(parents=True)
        (self.home / AGENT).symlink_to(self.code / ".claude" / AGENT)
        message, error = self.install()
        self.assertEqual(error, "")
        self.assertTrue((self.home / AGENT).is_symlink())
        self.assertEqual(self.states(), {AGENT: "linked", RULE: "current"})
        self.assertTrue(self.status()["installed"])
        # uninstall removes only what install wrote.
        sidekick.uninstall(self.config, home=self.home)
        self.assertTrue((self.home / AGENT).is_symlink())
        self.assertFalse((self.home / RULE).exists())

    def test_claude_home_env_override(self):
        self.assertEqual(
            sidekick.claude_home({"SB_AGENTS_CLAUDE_HOME": "/x/y"}), Path("/x/y")
        )
        self.assertEqual(sidekick.claude_home({}), Path.home() / ".claude")


class SidekickCliTests(unittest.TestCase):
    """`sb-agents-helper.py sidekick …` against temp folders."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.home = root / "claude-home"
        self.env = dict(
            os.environ,
            SB_AGENTS_CLAUDE_HOME=str(self.home),
            SBAGENTS_CONFIG_DIR=str(root / "config"),
        )

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-helper.py"), "sidekick", *args],
            env=self.env, capture_output=True, text=True, timeout=60,
        )

    def test_status_install_status_uninstall(self):
        before = self.run_cli()
        self.assertEqual(before.returncode, 1)
        self.assertIn("not installed", before.stdout)

        done = self.run_cli("install")
        self.assertEqual(done.returncode, 0, done.stderr)
        for name in sidekick.FILES:
            self.assertEqual(
                (self.home / name).read_bytes(), (REPO / ".claude" / name).read_bytes()
            )

        after = self.run_cli("status", "--json")
        self.assertEqual(after.returncode, 0)
        info = json.loads(after.stdout)
        self.assertTrue(info["installed"])
        self.assertTrue(info["current"])

        gone = self.run_cli("uninstall")
        self.assertEqual(gone.returncode, 0)
        self.assertFalse((self.home / AGENT).exists())
        self.assertEqual(self.run_cli().returncode, 1)

    def test_install_error_exits_1(self):
        (self.home / "rules").mkdir(parents=True)
        (self.home / RULE).write_text("my own rule\n")
        result = self.run_cli("install")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Error:", result.stderr)
        self.assertEqual((self.home / RULE).read_text(), "my own rule\n")


if __name__ == "__main__":
    unittest.main()
