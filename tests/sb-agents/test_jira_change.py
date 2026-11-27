#!/usr/bin/env python3
"""Unit tests for the Jira transitions / assignee / keep-visible helpers (no curses).

Writes only ever go to the in-process FakeJira.

Run directly:  python3 tests/sb-agents/test_jira_change.py
"""

import importlib.util
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent.parent / "scripts"
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402

_spec = importlib.util.spec_from_file_location("jira", SCRIPTS_DIR / "sb-agents-jira.py")
jira = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jira)

NOW = jira.parse_jira_time("2026-10-07T13:00:00.000+0000")
ME = fake_jira.ME
RAW = json.loads((HERE / "fixtures" / "jira-transitions-proj.json").read_text())["transitions"]


def norm(**kwargs):
    key = kwargs.pop("key", "PROJ-1")
    return jira.normalize_issue(fake_jira.raw_issue(key, **kwargs), now=NOW)


def person(name="Jane Doe", account="712020:other"):
    return {"accountId": account, "displayName": name}


def entry(to, tid, name=None):
    return {"id": tid, "name": name or to, "to": {"name": to, "statusCategory": {"key": "new"}}}


class DedupeTests(unittest.TestCase):
    def setUp(self):
        self.rows = jira.dedupe_transitions(RAW)
        self.by_to = {r["to"]: r for r in self.rows}

    def test_in_review_keeps_the_exact_name_transition(self):
        self.assertEqual([r["to"] for r in self.rows].count("In Review"), 1)
        self.assertEqual(self.by_to["In Review"]["id"], "91")
        self.assertEqual(self.by_to["In Review"]["via"], "")

    def test_in_progress_shows_via_label(self):
        self.assertEqual(self.by_to["In Progress"]["id"], "191")
        self.assertEqual(self.by_to["In Progress"]["via"], "In Progress (2)")
        self.assertEqual(self.by_to["In Progress"]["category"], "indeterminate")

    def test_order_follows_columns_then_alphabetical(self):
        self.assertEqual(
            [r["to"] for r in self.rows],
            ["In Progress", "In Review", "Deploying", "Done", "Closed",
             "Open", "Pending", "To Do"],
        )

    def test_lowest_numeric_id_fallback(self):
        rows = jira.dedupe_transitions([entry("X", "30", "a"), entry("X", "4", "b")])
        self.assertEqual([r["id"] for r in rows], ["4"])

    def test_non_dict_entries_ignored(self):
        rows = jira.dedupe_transitions(["x", None, entry("Done", "1")])
        self.assertEqual([r["to"] for r in rows], ["Done"])


class SmallHelperTests(unittest.TestCase):
    def test_common_destinations(self):
        a = [{"to": "A"}, {"to": "B"}, {"to": "C"}]
        b = [{"to": "C"}, {"to": "A"}]
        self.assertEqual(jira.common_destinations({"K-1": a, "K-2": b}), ["A", "C"])
        self.assertEqual(jira.common_destinations({"K-1": a, "K-2": [{"to": "Z"}]}), [])
        self.assertEqual(jira.common_destinations({}), [])

    def test_needs_fields_message(self):
        data = {"errorMessages": [], "errors": {"resolution": "required"}}
        self.assertEqual(
            jira.needs_fields_message(data),
            "Needs fields (resolution): o to finish in the browser",
        )
        self.assertIsNone(jira.needs_fields_message({"errorMessages": ["x"], "errors": {}}))
        self.assertIsNone(jira.needs_fields_message("nope"))

    def test_ghost_visible_table(self):
        at = lambda mins: jira.iso_utc(NOW - mins * 60)  # noqa: E731
        cases = [
            ("not a ghost", {}, set(), 10, True),
            ("session", {"K": {"at": "junk"}}, {"K"}, None, True),
            ("ttl none", {"K": {"at": at(1)}}, set(), None, False),
            ("fresh", {"K": {"at": at(5)}}, set(), 10, True),
            ("expired", {"K": {"at": at(11)}}, set(), 10, False),
            ("ttl zero", {"K": {"at": at(0)}}, set(), 0, False),
            ("unparseable", {"K": {"at": "x"}}, set(), 10, False),
        ]
        for name, ghosts, session, ttl, want in cases:
            with self.subTest(name):
                self.assertIs(jira.ghost_visible("K", ghosts, session, ttl, NOW), want)

    def test_hidden_and_prune(self):
        issue = norm(key="PROJ-1")
        self.assertTrue(jira.is_hidden(issue, {"PROJ-1": issue["updated"]}))
        self.assertFalse(jira.is_hidden(issue, {"PROJ-1": "other"}))
        self.assertFalse(jira.is_hidden(issue, None))
        cache = jira.fresh_cache()
        cache["issues"] = {"PROJ-1": issue, "PROJ-2": norm(key="PROJ-2")}
        cache["hidden"] = {
            "PROJ-1": "old", "PROJ-2": cache["issues"]["PROJ-2"]["updated"], "PROJ-3": "x",
        }
        self.assertEqual(sorted(jira.prune_hidden(cache)), ["PROJ-1", "PROJ-3"])
        self.assertEqual(list(cache["hidden"]), ["PROJ-2"])

    def test_push_recent_assignee(self):
        cache = jira.fresh_cache()
        jira.push_recent_assignee(cache, {"accountId": "a", "displayName": "A"})
        jira.push_recent_assignee(cache, {"accountId": "b", "displayName": "B"})
        jira.push_recent_assignee(cache, {"accountId": "a", "displayName": "A2"})
        self.assertEqual([u["accountId"] for u in cache["assignees_recent"]], ["a", "b"])
        self.assertEqual(cache["assignees_recent"][0]["displayName"], "A2")
        jira.push_recent_assignee(cache, {"displayName": "nobody"})
        self.assertEqual(len(cache["assignees_recent"]), 2)
        for i in range(30):
            jira.push_recent_assignee(cache, {"accountId": "u%d" % i})
        self.assertEqual(len(cache["assignees_recent"]), 20)
        self.assertEqual(cache["assignees_recent"][0]["accountId"], "u29")

    def test_first_name(self):
        self.assertEqual(jira.first_name("Jane Doe"), "Jane")
        self.assertEqual(jira.first_name("  "), "")
        self.assertEqual(jira.first_name(None), "")


class BoardKeepVisibleTests(unittest.TestCase):
    def board(self, issues, **kwargs):
        return jira.build_board(issues, jira.default_columns_config(), now=NOW, **kwargs)

    def keys(self, board):
        return [c["key"] for col in board["columns"] for c in col["cards"]]

    def test_ttl_none_keeps_ghost(self):
        board = self.board([norm(key="PROJ-1")], ghosts={"PROJ-1": {"at": "x"}})
        self.assertEqual(self.keys(board), ["PROJ-1"])

    def test_expired_ghost_hidden_and_not_counted(self):
        ghosts = {"PROJ-1": {"at": jira.iso_utc(NOW - 11 * 60)}}
        issues = [norm(key="PROJ-1"), norm(key="PROJ-2")]
        board = self.board(issues, ghosts=ghosts, ghost_ttl_mins=10)
        self.assertEqual(self.keys(board), ["PROJ-2"])
        self.assertEqual(board["total"], 1)
        self.assertEqual(board["counts"]["progress"], 1)

    def test_session_ghost_visible(self):
        ghosts = {"PROJ-1": {"at": jira.iso_utc(NOW - 99 * 60)}}
        board = self.board(
            [norm(key="PROJ-1")], ghosts=ghosts, ghost_ttl_mins=10, ghost_session={"PROJ-1"}
        )
        self.assertEqual(self.keys(board), ["PROJ-1"])

    def test_hidden_keys_stamp(self):
        issue = norm(key="PROJ-1")
        gone = self.board([issue], hidden_keys={"PROJ-1": issue["updated"]})
        back = self.board([issue], hidden_keys={"PROJ-1": "older"})
        self.assertEqual(self.keys(gone), [])
        self.assertEqual(gone["total"], 0)
        self.assertEqual(self.keys(back), ["PROJ-1"])


class MergeKeepVisibleTests(unittest.TestCase):
    def cached(self):
        cache = jira.fresh_cache()
        cache["issues"] = {
            "PROJ-1": norm(key="PROJ-1"),
            "PROJ-2": norm(key="PROJ-2"),
            "PROJ-3": norm(key="PROJ-3", assignee=person()),
        }
        return cache

    def test_full_sync_keeps_session_ghost(self):
        cache = self.cached()
        cache["ghosts"]["PROJ-3"] = {"reason": "reassigned", "to": "Jane Doe", "at": "x"}
        cache, new = jira.merge_sync(
            cache, [norm(key="PROJ-1")], dict(ME), "full", NOW, session={"PROJ-3"}
        )
        self.assertIn("PROJ-3", cache["issues"])
        self.assertEqual(cache["ghosts"]["PROJ-3"]["at"], "x")
        self.assertNotIn("PROJ-3", new)

    def test_full_sync_drops_ghost_without_session_or_ttl(self):
        cache = self.cached()
        cache["ghosts"]["PROJ-3"] = {"reason": "reassigned", "to": "Jane Doe", "at": "x"}
        cache, _ = jira.merge_sync(cache, [norm(key="PROJ-1")], dict(ME), "full", NOW)
        self.assertNotIn("PROJ-3", cache["issues"])
        self.assertNotIn("PROJ-3", cache["ghosts"])

    def test_full_sync_keeps_ghost_inside_ttl(self):
        cache = self.cached()
        cache["ghosts"]["PROJ-3"] = {"reason": "reassigned", "to": "J", "at": jira.iso_utc(NOW - 60)}
        cache, _ = jira.merge_sync(cache, [], dict(ME), "full", NOW, ttl_mins=10)
        self.assertIn("PROJ-3", cache["issues"])

    def test_protected_behaves_like_watched(self):
        cache = self.cached()
        update = norm(key="PROJ-3", assignee=person("Bob Stone", "712020:bob"))
        cache, new = jira.merge_sync(
            cache, [update], dict(ME), "incremental", NOW, protected={"PROJ-3"}
        )
        self.assertEqual(new, [])
        self.assertNotIn("PROJ-3", cache["ghosts"])
        cache, new = jira.merge_sync(cache, [], dict(ME), "full", NOW, protected={"PROJ-3"})
        self.assertIn("PROJ-3", cache["issues"])

    def test_stale_hidden_pruned_after_merge(self):
        cache = self.cached()
        cache["hidden"] = {
            "PROJ-1": "stale", "PROJ-2": cache["issues"]["PROJ-2"]["updated"],
        }
        cache, _ = jira.merge_sync(cache, [norm(key="PROJ-1")], dict(ME), "incremental", NOW)
        self.assertEqual(list(cache["hidden"]), ["PROJ-2"])

    def test_done_days_lands_in_jql(self):
        cache = self.cached()
        cache, _ = jira.merge_sync(cache, [], dict(ME), "incremental", NOW, done_days=3)
        self.assertIn("-3d", cache["jql"])


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.fake = fake_jira.FakeJira(issues=[fake_jira.raw_issue("PROJ-1")])
        self.client = jira.JiraClient(
            "https://jira.test", "me@example.com", "tok", opener=self.fake, now=lambda: NOW
        )

    def test_transitions(self):
        status, raw = self.client.transitions("PROJ-1")
        self.assertEqual(status, 200)
        self.assertEqual(len(raw), 9)
        self.assertEqual(self.client.transitions("NOPE-1"), (404, None))

    def test_transition_post(self):
        status, _ = self.client.transition("PROJ-1", "91")
        self.assertEqual(status, 204)
        self.assertEqual(
            self.fake.calls[-1],
            ("POST", "/rest/api/2/issue/PROJ-1/transitions", {}, {"transition": {"id": "91"}}),
        )
        self.assertEqual(self.fake.issues[0]["fields"]["status"]["name"], "In Review")
        status, data = self.client.transition("PROJ-1", "999")
        self.assertEqual(status, 400)
        self.assertEqual(data["errorMessages"], ["Transition id is not valid"])

    def test_assign(self):
        status, _ = self.client.assign("PROJ-1", None)
        self.assertEqual(status, 204)
        self.assertEqual(
            self.fake.calls[-1],
            ("PUT", "/rest/api/2/issue/PROJ-1/assignee", {}, {"accountId": None}),
        )
        self.assertIsNone(self.fake.issues[0]["fields"]["assignee"])
        self.assertEqual(self.client.assign("PROJ-1", "712020:other")[0], 204)
        self.assertEqual(self.client.assign("PROJ-1", "nobody")[0], 400)

    def test_assignable_users(self):
        status, users = self.client.assignable_users("PROJ-1", "jan")
        self.assertEqual(status, 200)
        self.assertEqual(
            self.fake.calls[-1][:3],
            ("GET", "/rest/api/2/user/assignable/search",
             {"issueKey": "PROJ-1", "query": "jan", "maxResults": "20"}),
        )
        self.assertEqual(
            users,
            [{"accountId": "712020:other", "displayName": "Jane Doe",
              "emailAddress": "jane@example.com"}],
        )
        self.assertEqual(self.client.assignable_users("NOPE-1", "j"), (404, None))


if __name__ == "__main__":
    unittest.main()
