#!/usr/bin/env python3
"""Jira checks in `cb-agents-helper doctor`, link / unlink / jira-for, and the
pure watch / notify / hygiene helpers. Jira is the in-process FakeJira.

Run directly:  python3 tests/cb-agents/test_cli_doctor_jira.py
"""

import contextlib
import io
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fake_jira  # noqa: E402
from test_cli_devin import CliTestCase, helper  # noqa: E402

ME = fake_jira.ME
OTHER = fake_jira.OTHER
OLD = "2026-01-01T00:00:00.000+0000"


def stamp(offset=0):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000+0000", time.gmtime(time.time() + offset))


def jira():
    return helper._jira_module()


class JiraCliCase(CliTestCase):
    def setUp(self):
        super().setUp()
        root = Path(self.tmp.name)
        env = mock.patch.dict(os.environ, {
            "CB_AGENTS_JIRA_CACHE": str(root / "jira.json"),
            "CB_AGENTS_ENV_FILE": str(root / "none.env"),
        })
        env.start()
        self.addCleanup(env.stop)
        prefs = mock.patch.object(helper, "DASH_PREFS_FILE", root / "prefs.json")
        prefs.start()
        self.addCleanup(prefs.stop)
        self.sessions = []
        (self.jobs_dir / "pins.json").write_text("[]")
        self.make_claude_job("live1111")

    def run_cmd(self, *argv):
        args = helper.build_parser().parse_args([
            "--jobs-dir", str(self.jobs_dir), "--sidecar", str(self.sidecar),
            "--archive-dir", str(self.archive_dir), "--archive-log", str(self.log),
            *argv,
        ])
        fn = {
            "doctor": helper.cmd_doctor, "link": helper.cmd_link,
            "unlink": helper.cmd_unlink, "jira-for": helper.cmd_jira_for,
        }[args.command]
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                fn(args)
            except SystemExit as exc:
                code = exc.code
        return out.getvalue(), err.getvalue(), code

    def write_cache(self, issues=(), ghosts=None, hidden=None, identity=ME):
        j = jira()
        cache = j.fresh_cache("https://jira.test")
        cache["identity"] = dict(identity)
        cache["synced_at"] = stamp()
        for raw in issues:
            issue = j.normalize_issue(raw, None, "https://jira.test")
            cache["issues"][issue["key"]] = issue
        cache["ghosts"] = dict(ghosts or {})
        cache["hidden"] = dict(hidden or {})
        j.save_jira_cache(cache)
        return cache

    def write_pins(self, **pins):
        data = {"pinned": [], "current": [], "watched": []}
        data.update(pins)
        jira().save_jira_pins(self.jobs_dir, data)

    @contextlib.contextmanager
    def with_client(self, fake):
        j = jira()
        client = j.JiraClient("https://jira.test", "me", "tok", opener=fake)
        with mock.patch.object(helper, "_make_jira_client", return_value=client):
            yield

    def doctor(self, *flags, fake=None):
        if fake is None:
            return self.run_cmd("doctor", *flags)
        with self.with_client(fake):
            return self.run_cmd("doctor", *flags)


def issue_gets(fake):
    return [p for m, p, _q, _b in fake.calls if m == "GET" and p.startswith("/rest/api/2/issue/")]


class DoctorJiraTests(JiraCliCase):
    def test_dead_links_reported_and_fixed(self):
        self.write_cache([fake_jira.raw_issue("PAYM-1")])
        self.write_sidecar({"live1111": {
            "jiraLinks": ["PAYM-1", "PAYM-404"], "jiraUnlinks": ["PAYM-405"], "category": "X"}})
        fake = fake_jira.FakeJira([fake_jira.raw_issue("PAYM-1")])
        out, _, code = self.doctor("--no-fix", fake=fake)
        self.assertEqual(
            issue_gets(fake),
            ["/rest/api/2/issue/PAYM-404", "/rest/api/2/issue/PAYM-405"])
        self.assertIn("2 Jira link(s)", out)
        self.assertIn("[ ] 1. Remove 2 dead Jira link(s)", out)
        self.assertEqual(code, 1)
        self.assertEqual(self.read_sidecar()["live1111"]["jiraLinks"], ["PAYM-1", "PAYM-404"])
        out, _, _ = self.doctor("--fix", fake=fake)
        self.assertIn("applied Remove 2 dead Jira link(s)", out)
        self.assertEqual(
            self.read_sidecar()["live1111"], {"jiraLinks": ["PAYM-1"], "category": "X"})

    def test_emptied_meta_is_dropped(self):
        self.write_cache()
        self.write_sidecar({"live1111": {"jiraUnlinks": ["PAYM-405"]}})
        self.doctor("--fix", fake=fake_jira.FakeJira([]))
        self.assertNotIn("live1111", self.read_sidecar())

    def test_no_credentials_skips(self):
        self.write_cache()
        self.write_sidecar({"live1111": {"jiraLinks": ["PAYM-404"]}})
        fake = fake_jira.FakeJira([])
        with mock.patch.object(helper, "_make_jira_client", return_value=None):
            out, _, _ = self.run_cmd("doctor", "--no-fix")
        self.assertIn("skipped: no credentials", out)
        self.assertNotIn("Jira link(s)", out)
        self.assertEqual(fake.calls, [])

    def test_make_client_needs_both_credentials(self):
        self.assertIsNone(helper._make_jira_client(jira()))
        with mock.patch.dict(os.environ, {"JIRA_EMAIL": "a@b.c", "JIRA_API_TOKEN": "t"}):
            client = helper._make_jira_client(jira())
        self.assertEqual(client.email, "a@b.c")

    def test_stale_ghosts_and_hidden_pruned(self):
        stale = fake_jira.raw_issue("PAYM-9", assignee=OTHER)
        fresh = fake_jira.raw_issue("PAYM-2", assignee=OTHER)
        self.write_cache(
            [stale, fresh],
            ghosts={
                "PAYM-9": {"reason": "reassigned", "to": "Jane", "at": stamp(-3600)},
                "PAYM-2": {"reason": "reassigned", "to": "Jane", "at": stamp(-60)},
            },
            hidden={"PAYM-3": OLD, "PAYM-4": stamp()},
        )
        fake = fake_jira.FakeJira([])
        out, _, code = self.doctor("--no-fix", fake=fake)
        self.assertIn("Jira cache has 1 ghost(s) past the TTL", out)
        self.assertIn("Jira cache has 1 hidden entry older than 30 days", out)
        self.assertIn("[ ] 1. Prune 1 stale Jira ghost(s) / 1 hidden entry", out)
        self.assertEqual(code, 1)
        self.assertIn("PAYM-9", jira().load_jira_cache()["ghosts"])
        self.doctor("--fix", fake=fake)
        cache = jira().load_jira_cache()
        self.assertEqual(set(cache["ghosts"]), {"PAYM-2"})
        self.assertNotIn("PAYM-9", cache["issues"])
        self.assertIn("PAYM-2", cache["issues"])
        self.assertEqual(set(cache["hidden"]), {"PAYM-4"})
        self.assertEqual(fake.calls, [])

    def test_watched_missing_ticket_unwatched(self):
        self.write_cache([fake_jira.raw_issue("PAYM-1")])
        self.write_pins(watched=["PAYM-1", "PAYM-777"])
        fake = fake_jira.FakeJira([fake_jira.raw_issue("PAYM-1")])
        out, _, code = self.doctor("--no-fix", fake=fake)
        self.assertIn("jira-pins.json watches 1 missing ticket(s)", out)
        self.assertIn("[ ] 1. Unwatch 1 missing ticket(s)", out)
        self.assertEqual(code, 1)
        self.assertEqual(issue_gets(fake), ["/rest/api/2/issue/PAYM-777"])
        self.doctor("--fix", fake=fake)
        self.assertEqual(jira().load_jira_pins(self.jobs_dir)["watched"], ["PAYM-1"])

    def test_clean_cache_has_no_jira_lines_or_requests(self):
        self.write_cache([fake_jira.raw_issue("PAYM-1")])
        self.write_pins(watched=["PAYM-1"])
        self.write_sidecar({"live1111": {"jiraLinks": ["PAYM-1"]}})
        fake = fake_jira.FakeJira([])
        out, _, _ = self.doctor("--no-fix", fake=fake)
        self.assertNotIn("Jira", out)
        self.assertEqual(fake.calls, [])

    def test_rate_error_skips(self):
        self.write_cache()
        self.write_sidecar({"live1111": {"jiraLinks": ["PAYM-404"]}})
        fake = fake_jira.FakeJira([])
        fake.rate_limit()
        out, _, _ = self.doctor("--no-fix", fake=fake)
        self.assertIn("Jira link check skipped", out)
        self.assertNotIn("Jira link(s)", out)


class LinkCommandTests(JiraCliCase):
    def test_link_is_idempotent_and_clears_unlink(self):
        out, _, code = self.run_cmd("link", "live1111", "paym-7")
        self.assertEqual((out.strip(), code), ("Linked live1111 → PAYM-7", 0))
        self.run_cmd("link", "live1111", "PAYM-7")
        self.assertEqual(self.read_sidecar()["live1111"]["jiraLinks"], ["PAYM-7"])
        self.write_sidecar({"live1111": {"jiraLinks": [], "jiraUnlinks": ["PAYM-7", "PAYM-8"]}})
        self.run_cmd("link", "live1111", "PAYM-7")
        meta = self.read_sidecar()["live1111"]
        self.assertEqual(meta["jiraLinks"], ["PAYM-7"])
        self.assertEqual(meta["jiraUnlinks"], ["PAYM-8"])
        self.run_cmd("link", "live1111", "PAYM-8")
        self.assertNotIn("jiraUnlinks", self.read_sidecar()["live1111"])

    def test_unlink_suppresses_auto_link(self):
        self.run_cmd("link", "live1111", "PAYM-7")
        out, _, _ = self.run_cmd("unlink", "live1111", "PAYM-7")
        self.assertEqual(out.strip(), "Unlinked live1111 ✗ PAYM-7")
        meta = self.read_sidecar()["live1111"]
        self.assertNotIn("jiraLinks", meta)
        self.assertEqual(meta["jiraUnlinks"], ["PAYM-7"])
        self.run_cmd("unlink", "live1111", "PAYM-7")
        self.assertEqual(self.read_sidecar()["live1111"]["jiraUnlinks"], ["PAYM-7"])

    def test_bad_key_and_unknown_job_exit_1(self):
        _, err, code = self.run_cmd("link", "live1111", "nope")
        self.assertEqual(code, 1)
        self.assertIn("Not a Jira key: NOPE", err)
        _, err, code = self.run_cmd("unlink", "live1111", "PAYM-7x")
        self.assertEqual(code, 1)
        _, err, code = self.run_cmd("link", "zzzz9999", "PAYM-7")
        self.assertEqual(code, 1)
        self.assertIn("Unknown job: zzzz9999", err)
        self.assertFalse(self.sidecar.exists() and self.read_sidecar())

    def test_jira_for(self):
        self.run_cmd("link", "live1111", "PAYM-7")
        out, _, code = self.run_cmd("jira-for", "live1111")
        self.assertEqual((out.strip(), code), ("PAYM-7", 0))
        self.make_claude_job("named222", name="[PAYM-8] fix")
        out, _, _ = self.run_cmd("jira-for", "named222")
        self.assertEqual(out.strip(), "PAYM-8")
        self.run_cmd("unlink", "named222", "PAYM-8")
        out, _, code = self.run_cmd("jira-for", "named222")
        self.assertEqual((out, code), ("", 0))
        self.write_sidecar({"sess-only": {"backend": "devin", "jiraLinks": ["PAYM-9", "PAYM-10"]}})
        out, _, _ = self.run_cmd("jira-for", "sess-only")
        self.assertEqual(out.strip(), "PAYM-9")

    def test_jira_for_prefers_manual_over_name(self):
        self.make_claude_job("named222", name="[PAYM-8] fix")
        self.run_cmd("link", "named222", "PAYM-30")
        out, _, _ = self.run_cmd("jira-for", "named222")
        self.assertEqual(out.strip(), "PAYM-30")


class PureHelperTests(unittest.TestCase):
    def setUp(self):
        self.j = jira()

    def issue(self, key, status="In Progress", assignee=ME):
        return self.j.normalize_issue(
            fake_jira.raw_issue(key, status=status, assignee=assignee), None, "https://jira.test")

    def test_extract_jira_key(self):
        for text in ("PAYM-17456", "paym-17456", "  paym-17456 ",
                     "https://cloudbeds.atlassian.net/browse/PAYM-17456",
                     "PAYM-17456?focused=x"):
            self.assertEqual(self.j.extract_jira_key(text), "PAYM-17456", text)
        for text in ("", "garbage", "12-34", None):
            self.assertIsNone(self.j.extract_jira_key(text))

    def test_notifications_for(self):
        before = {k: self.issue(k) for k in ("A-1", "A-2", "A-3", "A-4")}
        after = {
            "A-1": self.issue("A-1", status="Staged"),
            "A-2": self.issue("A-2", assignee=OTHER),
            "A-3": self.issue("A-3", status="Done", assignee=None),
            "A-4": self.issue("A-4"),
            "A-5": self.issue("A-5"),
        }
        got = self.j.notifications_for(before, after, {"A-4", "A-3", "A-1", "A-2", "A-5", "A-6"})
        self.assertEqual(got, [
            ("A-1", "In Progress → Staged"),
            ("A-2", "assigned to Jane Doe"),
            ("A-3", "In Progress → Done · unassigned"),
        ])
        self.assertEqual(self.j.notifications_for(before, after, {"A-1"}), got[:1])

    def test_notification_title(self):
        self.assertEqual(
            self.j.notification_title("PAYM-1", "In Progress → Staged"), "PAYM-1 → Staged")
        self.assertEqual(
            self.j.notification_title("PAYM-1", "In Progress → Done · unassigned"),
            "PAYM-1 → Done")
        self.assertEqual(
            self.j.notification_title("PAYM-1", "assigned to Jane Doe"),
            "PAYM-1 assigned to Jane Doe")

    def test_throttle(self):
        sent = {"A-1": 1000}
        deliver, new = self.j.throttle_notifications(
            [("A-1", "x"), ("A-2", "y")], sent, 1300)
        self.assertEqual(deliver, [("A-2", "y")])
        self.assertEqual(sent, {"A-1": 1000})
        self.assertEqual(new, {"A-1": 1000, "A-2": 1300})
        deliver, new = self.j.throttle_notifications([("A-1", "x")], new, 1600)
        self.assertEqual(deliver, [("A-1", "x")])
        self.assertEqual(new["A-1"], 1600)

    def test_hygiene_helpers(self):
        now = time.time()
        iso = self.j.iso_utc
        cache = self.j.fresh_cache("https://jira.test")
        cache["identity"] = dict(ME)
        for key, assignee in (("A-1", OTHER), ("A-2", OTHER), ("A-3", ME), ("A-4", OTHER)):
            cache["issues"][key] = self.issue(key, assignee=assignee)
        cache["ghosts"] = {k: {"at": iso(now - 7200)} for k in ("A-1", "A-2", "A-3")}
        cache["ghosts"]["A-4"] = {"at": iso(now)}
        cache["hidden"] = {"H-1": OLD, "H-2": "junk", "H-3": iso(now)}
        self.assertEqual(self.j.stale_ghost_keys(cache, 10, now), ["A-1", "A-2", "A-3"])
        self.assertEqual(self.j.stale_hidden_keys(cache, now), ["H-1", "H-2"])
        self.j.prune_cache_keys(
            cache, ["A-1", "A-2", "A-3"], ["H-1", "H-2"], watched=["A-1"], protected=[])
        self.assertEqual(set(cache["ghosts"]), {"A-4"})
        self.assertEqual(set(cache["issues"]), {"A-1", "A-3", "A-4"})
        self.assertEqual(set(cache["hidden"]), {"H-3"})

    def test_sprint_helpers(self):
        now = time.time()
        cache = self.j.fresh_cache("https://jira.test")
        self.assertEqual(self.j.cached_sprint(cache, "PAYM", now), (False, None))
        self.j.remember_sprint(cache, "PAYM", {"id": 5, "name": "S"}, now)
        self.assertEqual(self.j.cached_sprint(cache, "PAYM", now), (True, {"id": 5, "name": "S"}))
        self.assertEqual(self.j.cached_sprint(cache, "PAYM", now + 3601), (False, None))
        self.j.remember_sprint(cache, "RG", None, now)
        self.assertEqual(self.j.cached_sprint(cache, "RG", now), (True, None))
        self.assertEqual(self.j.column_id_for_status("in review", self.j.default_columns_config()),
                         "review")
        self.assertIsNone(self.j.column_id_for_status("Nope", self.j.default_columns_config()))

    def test_flags(self):
        with mock.patch.dict(os.environ, {"CB_AGENTS_JIRA_NOTIFY": "0"}):
            self.assertFalse(self.j.jira_notify_enabled({"jira_notify_watched": True}))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CB_AGENTS_JIRA_NOTIFY", None)
            self.assertTrue(self.j.jira_notify_enabled(None))
            self.assertFalse(self.j.jira_notify_enabled({"jira_notify_watched": False}))
        self.assertTrue(self.j.jira_sprint_join(None))
        self.assertFalse(self.j.jira_sprint_join({"jira_sprint_join": False}))


if __name__ == "__main__":
    unittest.main()
