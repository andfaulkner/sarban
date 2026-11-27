#!/usr/bin/env python3
"""Unit tests for the Settings → Username item: dotenv writer, save_username,
username() and the dashboard prompt wiring.

Run directly:  python3 tests/sb-agents/test_dash_username.py
"""

import importlib.util
import os
import tempfile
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
dash = _load("dash", "sb-agents-dash.py")


class WriteEnvValuesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / ".env"

    def test_replaces_in_place_preserving_everything_else(self):
        self.path.write_text("# header\n\n# username=commented\nusername=old\nemail=x\n")
        helper.write_env_values(self.path, {"username": "new"})
        self.assertEqual(
            self.path.read_text(),
            "# header\n\n# username=commented\nusername=new\nemail=x\n",
        )

    def test_appends_absent_keys(self):
        self.path.write_text("email=x")
        helper.write_env_values(self.path, {"username": "a", "github_username": "b"})
        self.assertEqual(self.path.read_text(), "email=x\nusername=a\ngithub_username=b\n")

    def test_creates_file_and_parents_with_0600(self):
        path = Path(self._tmp.name) / "a" / "b" / ".env"
        helper.write_env_values(path, {"username": "a"})
        self.assertEqual(path.read_text(), "username=a\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_only_first_duplicate_replaced(self):
        self.path.write_text("username=one\nusername=two\n")
        helper.write_env_values(self.path, {"username": "new"})
        self.assertEqual(self.path.read_text(), "username=new\nusername=two\n")

    def test_existing_file_mode_untouched(self):
        self.path.write_text("email=x\n")
        self.path.chmod(0o644)
        helper.write_env_values(self.path, {"username": "a"})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o644)


class SaveUsernameTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / ".env"

    def _read(self):
        return helper.read_env_file(self.path)

    def test_fills_github_username_when_missing(self):
        written = helper.save_username("andrew", self.path)
        self.assertEqual(written, ["github_username", "username"])
        self.assertEqual(self._read()["github_username"], "andrew")

    def test_fills_empty_github_username(self):
        self.path.write_text("github_username=\n")
        helper.save_username("andrew", self.path)
        self.assertEqual(self._read()["github_username"], "andrew")

    def test_keeps_existing_github_username(self):
        self.path.write_text("github_username=other\n")
        written = helper.save_username("andrew", self.path)
        self.assertEqual(written, ["username"])
        self.assertEqual(self._read()["github_username"], "other")

    def test_strips_whitespace_and_at(self):
        helper.save_username("  @andrew ", self.path)
        self.assertEqual(self._read()["username"], "andrew")

    def test_empty_clears_without_adding_github_username(self):
        written = helper.save_username("", self.path)
        self.assertEqual(written, ["username"])
        self.assertEqual(self.path.read_text(), "username=\n")
        self.assertNotIn("github_username", self._read())


class _EnvCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / ".env"
        patcher = mock.patch.dict(os.environ, {"CB_AGENTS_ENV_FILE": str(self.path)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("username", None)


class UsernameReadTests(_EnvCase):
    def test_reads_env_file_and_strips_at(self):
        self.path.write_text("username=@andrew\n")
        self.assertEqual(helper.username(), "andrew")

    def test_missing_file_is_empty(self):
        self.assertEqual(helper.username(), "")


class DashboardUsernameTests(_EnvCase):
    def _dash(self, prompt):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d._input_prompt = prompt
        return d

    def test_saves_and_flashes(self):
        d = self._dash(lambda *a, **k: "andrew")
        d._settings_username()
        env = helper.read_env_file(self.path)
        self.assertEqual(env["username"], "andrew")
        self.assertEqual(env["github_username"], "andrew")
        self.assertIn("username", d.flash_msg)

    def test_escape_leaves_file_and_flash_alone(self):
        d = self._dash(lambda *a, **k: None)
        d._settings_username()
        self.assertFalse(self.path.exists())
        self.assertEqual(d.flash_msg, "")

    def test_value_label_and_prompt_initial(self):
        self.assertEqual(dash.Dashboard._settings_username_value(), "not set")
        seen = []

        def prompt(*a, **k):
            seen.append(k.get("initial"))
            return "andrew"

        d = self._dash(prompt)
        d._settings_username()
        self.assertEqual(dash.Dashboard._settings_username_value(), "andrew")
        d._settings_username()
        self.assertEqual(seen, ["", "andrew"])


if __name__ == "__main__":
    unittest.main()
