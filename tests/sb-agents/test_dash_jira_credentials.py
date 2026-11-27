#!/usr/bin/env python3
"""Unit tests for the Jira credentials workflow: helper writer, dashboard
prompt flow, Enter on the empty Jira tab, and masked editor drawing.

Run directly:  python3 tests/sb-agents/test_dash_jira_credentials.py
"""

import importlib.util
import os
import subprocess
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
_jira = dash._jira


class SaveJiraCredentialsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / ".env"

    def test_writes_both_keys(self):
        written = helper.save_jira_credentials("a@b.c", "tok", self.path)
        self.assertEqual(written, ["JIRA_API_TOKEN", "JIRA_EMAIL"])
        env = helper.read_env_file(self.path)
        self.assertEqual(env["JIRA_EMAIL"], "a@b.c")
        self.assertEqual(env["JIRA_API_TOKEN"], "tok")

    def test_replaces_in_place_preserving_other_lines(self):
        self.path.write_text("x=1\nJIRA_EMAIL=old\ny=2\nJIRA_API_TOKEN=old\n")
        helper.save_jira_credentials("a@b.c", "tok", self.path)
        self.assertEqual(
            self.path.read_text(),
            "x=1\nJIRA_EMAIL=a@b.c\ny=2\nJIRA_API_TOKEN=tok\n",
        )

    def test_none_token_keeps_existing(self):
        self.path.write_text("JIRA_API_TOKEN=old\n")
        written = helper.save_jira_credentials("a@b.c", None, self.path)
        self.assertEqual(written, ["JIRA_EMAIL"])
        env = helper.read_env_file(self.path)
        self.assertEqual(env["JIRA_API_TOKEN"], "old")
        self.assertEqual(env["JIRA_EMAIL"], "a@b.c")


class _EnvCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.path = tmp / ".env"
        env = {
            "SB_AGENTS_ENV_FILE": str(self.path),
            "SB_AGENTS_JIRA_CACHE": str(tmp / "jira-cache.json"),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("JIRA_EMAIL", None)
        os.environ.pop("JIRA_API_TOKEN", None)
        prefs = mock.patch.object(dash, "DASH_PREFS_FILE", tmp / "prefs.json")
        prefs.start()
        self.addCleanup(prefs.stop)


class DashboardCredentialsTests(_EnvCase):
    def _dash(self, answers):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d.jira = _jira.JiraState(
            cache=_jira.fresh_cache("https://jira.test"),
            columns=_jira.default_columns_config(),
            client=None,
        )
        d.jira_error = ""
        d.jira_cursor, d.jira_scroll = 0, 0
        d.jira_ghosts_session = set()
        d._rebuild_rows = lambda: None
        d.syncs = []
        d._start_jira_sync = lambda kind=None, announce=False, force=False: \
            d.syncs.append((kind, announce, force))
        d.prompts = []
        d.flash_at_prompt = []
        d.opened = []
        d.open_result = "window"
        patcher = mock.patch.object(
            dash, "open_in_logged_in_chrome",
            side_effect=lambda *a: d.opened.append(a) or d.open_result,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        it = iter(answers)

        def prompt(text, **kw):
            d.prompts.append((text, kw))
            d.flash_at_prompt.append(d.flash_msg)
            return next(it)

        d._input_prompt = prompt
        return d

    def test_saves_builds_client_and_syncs(self):
        d = self._dash(["a@b.c", "tok"])
        self.assertTrue(d._settings_jira_credentials())
        env = helper.read_env_file(self.path)
        self.assertEqual(env["JIRA_EMAIL"], "a@b.c")
        self.assertEqual(env["JIRA_API_TOKEN"], "tok")
        self.assertIsInstance(d.jira.client, _jira.JiraClient)
        self.assertEqual(d.jira.client.email, "a@b.c")
        self.assertEqual(d.jira.client.token, "tok")
        self.assertEqual(d.syncs, [("full", True, True)])
        self.assertIn(".env", d.flash_msg)
        self.assertEqual(d.prompts[0][1].get("initial"), "")
        self.assertIs(d.prompts[1][1].get("mask"), True)
        self.assertIs(d.prompts[1][1].get("allow_empty"), True)

    def test_tab_ends_the_email_prompt_like_enter(self):
        d = self._dash([])
        keys = iter([ord(c) for c in "xy"] + [9] + [ord(c) for c in "tok"] + [10])
        d._getch = lambda: next(keys)
        d._paste_buf = None
        d._ac_expand = True
        d._draw_editor = lambda *a, **k: None
        d._keylog = lambda *a, **k: None
        d._editor_width = lambda: 40
        d._read_escape_seq = lambda: ""
        d._input_prompt = dash.Dashboard._input_prompt.__get__(d)
        d._edit_text = dash.Dashboard._edit_text.__get__(d)
        with mock.patch.object(dash.curses, "curs_set"), mock.patch.object(dash.curses, "mousemask"):
            self.assertTrue(d._settings_jira_credentials())
        env = helper.read_env_file(self.path)
        self.assertEqual(env["JIRA_EMAIL"], "xy")
        self.assertEqual(env["JIRA_API_TOKEN"], "tok")

    def test_opens_tokens_page_before_token_prompt(self):
        d = self._dash(["a@b.c", "tok"])
        d._settings_jira_credentials()
        self.assertEqual(
            d.opened, [(dash.ATLASSIAN_TOKENS_URL, dash.ATLASSIAN_WINDOW_HINTS)]
        )
        self.assertIn("Atlassian Chrome window", d.flash_at_prompt[1])

    def test_unopenable_browser_flash_names_url(self):
        d = self._dash(["a@b.c", "tok"])
        d.open_result = None
        d._settings_jira_credentials()
        self.assertIn(dash.ATLASSIAN_TOKENS_URL, d.flash_at_prompt[1])

    def test_escape_at_email(self):
        d = self._dash([None])
        self.assertFalse(d._settings_jira_credentials())
        self.assertEqual(d.opened, [])
        self.assertFalse(self.path.exists())
        self.assertIsNone(d.jira.client)
        self.assertEqual(d.syncs, [])

    def test_escape_at_token(self):
        d = self._dash(["a@b.c", None])
        self.assertFalse(d._settings_jira_credentials())
        self.assertFalse(self.path.exists())
        self.assertIsNone(d.jira.client)
        self.assertEqual(d.syncs, [])

    def test_blank_token_without_stored_token(self):
        d = self._dash(["a@b.c", ""])
        self.assertFalse(d._settings_jira_credentials())
        self.assertEqual(d.flash_msg, "Jira API token is required")
        self.assertFalse(self.path.exists())
        self.assertEqual(d.syncs, [])

    def test_blank_token_keeps_stored_token(self):
        self.path.write_text("JIRA_EMAIL=a@b.c\nJIRA_API_TOKEN=old\n")
        d = self._dash(["a@b.c", ""])
        self.assertTrue(d._settings_jira_credentials())
        self.assertEqual(helper.read_env_file(self.path)["JIRA_API_TOKEN"], "old")
        self.assertEqual(d.jira.client.token, "old")
        self.assertEqual(d.syncs, [("full", True, True)])

    def test_email_change_replaces_cache(self):
        self.path.write_text("JIRA_EMAIL=old@b.c\nJIRA_API_TOKEN=old\n")
        d = self._dash(["new@b.c", ""])
        d.jira.cache["identity"] = {"accountId": "x"}
        d.jira.cache["issues"] = {"K-1": {"key": "K-1"}}
        d._settings_jira_credentials()
        self.assertFalse(d.jira.cache["identity"])
        self.assertFalse(d.jira.cache["issues"])

    def test_token_only_change_keeps_cache(self):
        self.path.write_text("JIRA_EMAIL=a@b.c\nJIRA_API_TOKEN=old\n")
        d = self._dash(["a@b.c", "newtok"])
        d.jira.cache["identity"] = {"accountId": "x"}
        d.jira.cache["issues"] = {"K-1": {"key": "K-1"}}
        d._settings_jira_credentials()
        self.assertEqual(d.jira.cache["identity"], {"accountId": "x"})
        self.assertIn("K-1", d.jira.cache["issues"])
        self.assertEqual(d.jira.client.token, "newtok")

    def test_value_label_never_leaks_token(self):
        self.assertEqual(dash.Dashboard._settings_jira_credentials_value(), "not set")
        d = self._dash(["a@b.c", "supersecret"])
        d._settings_jira_credentials()
        label = dash.Dashboard._settings_jira_credentials_value()
        self.assertEqual(label, "a@b.c · token set")
        self.assertNotIn("supersecret", label)

    def test_exported_env_warns_about_precedence(self):
        os.environ["JIRA_EMAIL"] = "shell@b.c"
        d = self._dash(["a@b.c", "tok"])
        d._settings_jira_credentials()
        self.assertIn("take precedence", d.flash_msg)


class OpenInLoggedInChromeTests(unittest.TestCase):
    URL = dash.ATLASSIAN_TOKENS_URL
    HINTS = dash.ATLASSIAN_WINDOW_HINTS

    def setUp(self):
        p = mock.patch.object(dash.sys, "platform", "darwin")
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def _proc(rc=0, out=""):
        return subprocess.CompletedProcess([], rc, stdout=out, stderr="")

    def _call(self, *results):
        calls = []
        it = iter(results)

        def run(argv, **kw):
            calls.append((argv, kw))
            r = next(it)
            if isinstance(r, Exception):
                raise r
            return r

        return dash.open_in_logged_in_chrome(self.URL, self.HINTS, run=run), calls

    def test_matching_window(self):
        res, calls = self._call(self._proc(0, "window\n"))
        self.assertEqual(res, "window")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], ["osascript", "-", self.URL, *self.HINTS])
        self.assertEqual(calls[0][1]["input"], dash._CHROME_OPEN_IN_MATCHING_WINDOW)

    def test_no_matching_window_opens_chrome(self):
        res, calls = self._call(self._proc(0, "none\n"), self._proc(0))
        self.assertEqual(res, "chrome")
        self.assertEqual(calls[1][0], ["open", "-a", "Google Chrome", self.URL])

    def test_osascript_oserror_falls_back(self):
        res, calls = self._call(OSError("nope"), self._proc(0))
        self.assertEqual(res, "chrome")
        self.assertEqual(calls[1][0][:3], ["open", "-a", "Google Chrome"])

    def test_chrome_failure_falls_back_to_browser(self):
        with mock.patch.object(dash, "open_urls", return_value=1) as ou:
            res, _ = self._call(self._proc(1), self._proc(1))
        self.assertEqual(res, "browser")
        ou.assert_called_once_with([self.URL])
        with mock.patch.object(dash, "open_urls", return_value=0):
            res, _ = self._call(self._proc(1), self._proc(1))
        self.assertIsNone(res)

    def test_non_darwin_uses_open_urls_only(self):
        with mock.patch.object(dash.sys, "platform", "linux"), \
                mock.patch.object(dash, "open_urls", return_value=1) as ou:
            res, calls = self._call()
        self.assertEqual(res, "browser")
        self.assertEqual(calls, [])
        ou.assert_called_once_with([self.URL])


class EnterWiringTests(_EnvCase):
    def _dash(self, client):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 120)
        d.jira_card_lines = 2
        d.jira = _jira.JiraState(
            cache=_jira.fresh_cache("https://jira.test"),
            columns=_jira.default_columns_config(),
            client=mock.Mock() if client else None,
        )
        d.calls = []
        d._settings_jira_credentials = lambda: d.calls.append("creds")
        d._jira_cursor_card = lambda: None
        return d

    def test_enter_without_client_starts_workflow(self):
        d = self._dash(client=False)
        d._handle_jira_key(10)
        self.assertEqual(d.calls, ["creds"])

    def test_enter_with_client_and_no_card_flashes(self):
        d = self._dash(client=True)
        d._handle_jira_key(10)
        self.assertEqual(d.calls, [])
        self.assertEqual(d.flash_msg, "Select a ticket first")


class MaskedDrawTests(unittest.TestCase):
    def _drawn(self, mask):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.draw = lambda **k: None
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (24, 80)
        texts = []
        d._safe_addstr = lambda y, x, s, *a: texts.append(s)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_editor("Token", "secret", 6, False, "", mask=mask)
        return texts

    def test_masked_hides_text(self):
        texts = self._drawn(True)
        self.assertFalse(any("secret" in t for t in texts))
        self.assertTrue(any("••••••" in t for t in texts))

    def test_unmasked_shows_text(self):
        self.assertTrue(any("secret" in t for t in self._drawn(False)))


if __name__ == "__main__":
    unittest.main()
