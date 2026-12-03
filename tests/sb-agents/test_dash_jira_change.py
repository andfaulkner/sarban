#!/usr/bin/env python3
"""Unit tests for the Jira tab's status menu, assignee picker, hide and keep-visible rules.

Every write goes to the in-process FakeJira; nothing touches the network.

Run directly:  python3 tests/sb-agents/test_dash_jira_change.py
"""

import copy
import curses
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402
import test_dash_jira as base  # noqa: E402
import test_dash_jira_edit as edit  # noqa: E402

dash = base.dash
_jira = base._jira
drive = edit.drive
drawn = edit.drawn
keys_in = base.keys_in

ESC = 27
ENTER = 10
RAW_TRANSITIONS = fake_jira.default_transitions()
JANE = {"accountId": "712020:other", "displayName": "Jane Doe"}


def setUpModule():
    base.setUpModule()


def tearDownModule():
    for patch in reversed(base._patches):
        patch.stop()


def make(**kwargs):
    d = edit.make(**kwargs)
    d.jira_sprint_join = False
    d.confirms = []

    def confirm(title, items, **_):
        d.confirms.append((title, list(items)))
        return True

    d._confirm = confirm
    return d


def calls(d, method, fragment=""):
    return [c for c in d.fake.calls if c[0] == method and fragment in c[1]]


def bodies(d, method, fragment):
    return [c[3] for c in calls(d, method, fragment)]


def in_col(d, key):
    card = d._jira_card_for(key)
    return card["col"] if card else None


def screen_rows(call_args):
    rows = {}
    for c in call_args:
        y, x, text = c.args[0], c.args[1], c.args[2]
        rows.setdefault(y, []).append((x, text))
    return {y: "".join(t for _, t in sorted(parts)) for y, parts in rows.items()}


def snapshotting(d, keys, snaps):
    for key in keys:
        snaps.append(list(d.scr.addnstr.call_args_list))
        yield key


def person(d, key, who):
    d.jira.cache["issues"][key]["assignee"] = dict(who) if who else None
    d._rebuild_rows()


class StatusMenuTests(unittest.TestCase):
    def status(self, d, keys):
        snaps = []
        drive(d, snapshotting(d, keys, snaps), lambda: d._handle_jira_key(ord("s")))
        return snaps

    def test_menu_rows_and_apply(self):
        d = make()
        snaps = self.status(d, [ENTER])
        first = [c.args[2] for c in snaps[0]]
        self.assertEqual(len([t for t in first if "→ In Review" in t]), 1)
        self.assertEqual([t for t in first if "→ In Progress" in t], [])
        self.assertTrue(any("Move PROJ-2 (In Progress) →" in t for t in first))
        self.assertEqual(bodies(d, "POST", "/transitions"), [{"transition": {"id": "91"}}])
        self.assertEqual(in_col(d, "PROJ-2"), "review")
        self.assertEqual(d._jira_cursor_key(), "PROJ-2")
        self.assertEqual(d.flash_msg, "PROJ-2 → In Review")
        idx = d.fake.calls.index(calls(d, "POST", "/transitions")[0])
        self.assertTrue(any(
            c[0] == "GET" and c[1] == "/rest/api/2/issue/PROJ-2" for c in d.fake.calls[idx + 1:]
        ))

    def menu_rows(self, d, dests):
        per_key = {"PROJ-2": [{"to": t, "via": "", "id": str(i)} for i, t in enumerate(dests)]}
        snaps = []
        drive(d, snapshotting(d, [ESC], snaps), lambda: d._jira_status_menu(["PROJ-2"], per_key, dests))
        return [c.args[2] for c in snaps[0] if "→ " in c.args[2] and "Move" not in c.args[2]]

    def test_current_status_is_not_a_destination_unless_it_is_the_only_one(self):
        d = make()
        rows = self.menu_rows(d, ["In Progress", "In Review", "Done"])
        self.assertEqual([r.split("→ ")[1] for r in rows], ["In Review", "Done"])
        rows = self.menu_rows(d, ["In Progress"])
        self.assertEqual([r.split("→ ")[1] for r in rows], ["In Progress"])

    def test_digit_picks_row_then_enter_applies(self):
        d = make()
        self.status(d, [ord("1"), ENTER])
        self.assertEqual(bodies(d, "POST", "/transitions"), [{"transition": {"id": "91"}}])

    def test_escape_changes_nothing(self):
        d = make()
        before = copy.deepcopy(d.jira.cache["issues"])
        self.status(d, [ESC])
        self.assertEqual(calls(d, "POST"), [])
        self.assertEqual(d.jira.cache["issues"], before)

    def test_needs_fields_rolls_back(self):
        d = make()
        d.jira.client.transition = lambda key, tid: (
            400, {"errorMessages": [], "errors": {"resolution": "Resolution is required"}}
        )
        self.status(d, [ENTER])
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["status"], "In Progress")
        self.assertEqual(in_col(d, "PROJ-2"), "progress")
        self.assertEqual(d._jira_cursor_key(), "PROJ-2")
        self.assertEqual(d.flash_msg, "Needs fields (resolution): o to finish in the browser")
        self.assertEqual(calls(d, "GET", "/rest/api/2/issue/PROJ-2"), [
            c for c in d.fake.calls if c[1].endswith("/transitions")
        ])

    def test_transport_error_rolls_back(self):
        d = make()

        def boom(key, tid):
            raise _jira.JiraError("net", "boom")

        d.jira.client.transition = boom
        self.status(d, [ENTER])
        self.assertEqual(in_col(d, "PROJ-2"), "progress")
        self.assertTrue(d.flash_msg.startswith("jira: "))

    def test_ghost_is_refused(self):
        d = make()
        d.jira.cache["ghosts"]["PROJ-2"] = {"to": "Bob", "reason": "reassigned"}
        d.jira_ghosts_session.add("PROJ-2")
        d._rebuild_rows()
        d._jira_select_key("PROJ-2")
        self.status(d, [])
        self.assertEqual(d.flash_msg, "Ghost tickets are read-only (o/y/Y only)")
        self.assertEqual(d.fake.calls, [])

    def test_multi_moves_all_after_one_confirm(self):
        d = make()
        d.selected = {"PROJ-2", "PROJ-3", "PROJ-4"}
        snaps = self.status(d, [curses.KEY_DOWN, ENTER])
        self.assertEqual(len(snaps), 2)
        self.assertEqual(len(calls(d, "GET", "/transitions")), 3)
        self.assertEqual(d.confirms, [
            ("Move 3 tickets → In Review?", ["PROJ-2", "PROJ-3", "PROJ-4"])
        ])
        self.assertEqual(len(calls(d, "POST", "/transitions")), 3)
        self.assertEqual(d.flash_msg, "Moved 3 → In Review")
        for key in ("PROJ-2", "PROJ-3", "PROJ-4"):
            self.assertIn(key, keys_in(d, "review"))

    def test_no_common_transition(self):
        d = make()
        only_done = [t for t in RAW_TRANSITIONS if t["to"]["name"] == "Done"]
        no_done = [t for t in RAW_TRANSITIONS if t["to"]["name"] != "Done"]
        d.fake.transitions = {"PROJ-2": no_done, "PROJ-3": only_done}
        d.selected = {"PROJ-2", "PROJ-3"}
        self.status(d, [])
        self.assertEqual(d.flash_msg, "No common transition for 2 tickets")
        self.assertEqual(calls(d, "POST"), [])
        self.assertEqual(d.confirms, [])

    def test_one_of_three_failing(self):
        d = make()
        real = d.jira.client.transition

        def flaky(key, tid):
            if key == "PROJ-3":
                return 400, {"errorMessages": ["Nope"], "errors": {}}
            return real(key, tid)

        d.jira.client.transition = flaky
        d.selected = {"PROJ-2", "PROJ-3", "PROJ-4"}
        self.status(d, [curses.KEY_DOWN, ENTER])
        self.assertIn("PROJ-2", keys_in(d, "review"))
        self.assertIn("PROJ-4", keys_in(d, "review"))
        self.assertEqual(in_col(d, "PROJ-3"), "progress")
        self.assertIn("failed PROJ-3", d.flash_msg)
        self.assertTrue(d.flash_msg.startswith("Moved 2 → In Review"))


class AssigneePickerTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(dash.Dashboard, "PICK_FETCH_DEBOUNCE_SECS", 0.1)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assign(self, d, keys, key="a"):
        snaps = []
        drive(d, snapshotting(d, keys, snaps), lambda: d._handle_jira_key(ord(key)))
        return snaps

    def test_live_search_debounced_single_request(self):
        d = make()

        def keys():
            for ch in "jan":
                yield ord(ch)
            for _ in range(500):
                if any("Jane Doe" in c.args[2] for c in d.scr.addnstr.call_args_list):
                    break
                thread = d._pick_fetch_thread
                if thread is not None:
                    thread.join(2)
                time.sleep(0.01)
                yield -1
            yield ENTER

        self.assign(d, keys())
        searches = calls(d, "GET", "/user/assignable/search")
        self.assertEqual(
            [c[2] for c in searches],
            [{"issueKey": "PROJ-2", "query": "jan", "maxResults": "20"}],
        )
        self.assertEqual(bodies(d, "PUT", "/assignee"), [{"accountId": "712020:other"}])
        self.assertEqual(d.flash_msg, "PROJ-2 → Jane Doe")
        self.assertEqual(d.jira.cache["ghosts"]["PROJ-2"]["to"], "Jane Doe")
        self.assertIn("PROJ-2", d.jira_ghosts_session)
        self.assertEqual(in_col(d, "PROJ-2"), "progress")
        self.assertTrue(d._jira_card_for("PROJ-2")["ghost"])
        self.assertEqual(d.jira.cache["assignees_recent"][0]["accountId"], "712020:other")
        self.assertTrue(any("↷ Jane" in t for t in base.draw_texts(d, 40, 400)))

    def test_rows_order_and_current_mark(self):
        d = make()
        d.jira.cache["assignees_recent"] = [
            {"accountId": "u%d" % i, "displayName": "Person %d" % i,
             "emailAddress": "p%d@example.com" % i}
            for i in range(12)
        ]
        snaps = self.assign(d, [ESC])
        rows = [r.strip() for y, r in sorted(screen_rows(snaps[0]).items()) if 4 <= y < 40]
        self.assertTrue(rows[0].startswith("✓ ● Me (Test User)"))
        self.assertEqual(rows[1], "○ Unassigned")
        people = [r for r in rows if "Person" in r]
        self.assertEqual(len(people), 10)
        self.assertEqual(rows[2:4][0].split()[0], "Person")
        self.assertEqual(calls(d, "PUT"), [])

    def test_unassign(self):
        d = make()
        self.assign(d, [curses.KEY_DOWN, ENTER])
        self.assertEqual(bodies(d, "PUT", "/assignee"), [{"accountId": None}])
        self.assertEqual(d.jira.cache["ghosts"]["PROJ-2"]["to"], "unassigned")
        self.assertEqual(d.flash_msg, "PROJ-2 → Unassigned")

    def test_failure_restores_everything(self):
        d = make()
        d.jira.client.assign = lambda key, aid: (
            400, {"errors": {"assignee": "User does not exist"}}
        )
        self.assign(d, [curses.KEY_DOWN, ENTER])
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["assignee"]["accountId"], "712020:me")
        self.assertNotIn("PROJ-2", d.jira.cache["ghosts"])
        self.assertNotIn("PROJ-2", d.jira_ghosts_session)
        self.assertEqual(d.flash_msg, "jira: assignee: User does not exist")

    def test_to_me_single(self):
        d = make()
        d._handle_jira_key(ord("A"))
        self.assertEqual(d.flash_msg, "PROJ-2 is already yours")
        self.assertEqual(calls(d, "PUT"), [])
        person(d, "PROJ-2", JANE)
        d._handle_jira_key(ord("A"))
        self.assertEqual(bodies(d, "PUT", "/assignee"), [{"accountId": "712020:me"}])
        self.assertEqual(d.flash_msg, "PROJ-2 → me")

    def test_to_me_bulk_confirms_once(self):
        d = make()
        for key in ("PROJ-2", "PROJ-3", "PROJ-4"):
            person(d, key, JANE)
        d.selected = {"PROJ-2", "PROJ-3", "PROJ-4"}
        d._handle_jira_key(ord("A"))
        self.assertEqual(len(d.confirms), 1)
        self.assertEqual(len(calls(d, "PUT", "/assignee")), 3)

    def test_bulk_picker(self):
        d = make()
        picks = []
        real = d._fuzzy_pick
        d._fuzzy_pick = lambda *a, **k: (picks.append(1), real(*a, **k))[1]
        d.selected = {"PROJ-2", "PROJ-3", "PROJ-4"}
        self.assign(d, [curses.KEY_DOWN, ENTER])
        self.assertEqual(len(picks), 1)
        self.assertEqual(d.confirms, [
            ("Assign 3 tickets → Unassigned?", ["PROJ-2", "PROJ-3", "PROJ-4"])
        ])
        self.assertEqual(len(calls(d, "PUT", "/assignee")), 3)
        self.assertTrue({"PROJ-2", "PROJ-3", "PROJ-4"} <= set(d.jira_ghosts_session))
        self.assertEqual(d.flash_msg, "Assigned 3 → Unassigned")

    def test_pinned_ticket_does_not_ghost(self):
        d = make()
        d.jira.pins["pinned"] = ["PROJ-2"]
        self.assign(d, [curses.KEY_DOWN, ENTER])
        self.assertNotIn("PROJ-2", d.jira.cache["ghosts"])


class PickerFetchTests(unittest.TestCase):
    def test_one_request_in_flight_newest_wins(self):
        d = make()
        release = threading.Event()
        started = []

        def fetch(query):
            started.append(query)
            if len(started) == 1:
                release.wait(5)
            return []

        def keys():
            yield ord("j")
            yield ord("a")
            yield -1
            yield ord("n")
            yield -1
            assert started == ["j"], started
            release.set()
            for _ in range(500):
                if len(started) >= 2:
                    break
                time.sleep(0.01)
                yield -1
            yield ESC

        with mock.patch.object(dash.Dashboard, "PICK_FETCH_DEBOUNCE_SECS", 0):
            result = drive(
                d, keys(), lambda: d._fuzzy_pick("t", [], lambda e: "x", lambda e: "", fetch=fetch)
            )
        self.assertIsNone(result)
        self.assertEqual(started, ["j", "jan"])


class HideTests(unittest.TestCase):
    def ghost_jane(self, d):
        person(d, "PROJ-2", JANE)
        d.jira.cache["ghosts"]["PROJ-2"] = {
            "reason": "reassigned", "to": "Jane Doe", "at": _jira.iso_utc(time.time()),
        }
        d.jira_ghosts_session.add("PROJ-2")
        d._rebuild_rows()
        d._jira_select_key("PROJ-2")

    def test_hide_ghost(self):
        d = make()
        self.ghost_jane(d)
        stamp = d.jira.cache["issues"]["PROJ-2"]["updated"]
        d._handle_jira_key(ord("H"))
        self.assertIsNone(d._jira_card_for("PROJ-2"))
        self.assertEqual(d.jira.cache["hidden"]["PROJ-2"], stamp)
        self.assertNotIn("PROJ-2", d.jira.cache["ghosts"])
        self.assertNotIn("PROJ-2", d.jira_ghosts_session)
        self.assertEqual(d.flash_msg, "Hidden PROJ-2 until it changes")
        self.assertEqual(d._jira_cursor_card()["col"], "progress")

    def test_hide_done_and_refuse_plain(self):
        d = make()
        d._jira_select_key("PROJ-3")
        before = keys_in(d, "progress")
        d._handle_jira_key(ord("H"))
        self.assertEqual(d.flash_msg, "H hides ghosts and Done tickets only")
        self.assertEqual(keys_in(d, "progress"), before)
        d._jira_select_key("PROJ-8")
        d._handle_jira_key(ord("H"))
        self.assertIsNone(d._jira_card_for("PROJ-8"))
        self.assertIn("PROJ-8", d.jira.cache["hidden"])

    def test_hidden_returns_when_ticket_changes(self):
        d = make()
        d._jira_select_key("PROJ-8")
        d._handle_jira_key(ord("H"))
        raw = next(i for i in d.fake.issues if i["key"] == "PROJ-8")
        raw["fields"]["updated"] = "2099-01-01T00:00:00.000+0000"
        d.fake.incremental_keys = {"PROJ-8"}
        d._start_jira_sync("incremental", force=True)
        base.wait_sync(d)
        self.assertIn("PROJ-8", keys_in(d, "done"))
        self.assertNotIn("PROJ-8", d.jira.cache["hidden"])


class KeepVisibleTests(unittest.TestCase):
    def test_ghost_matrix(self):
        now = time.time()
        rows = [
            ("session fresh", dict(session=True, age=5), True),
            ("no session fresh", dict(age=5), True),
            ("no session expired", dict(age=30), False),
            ("session expired", dict(session=True, age=30), True),
            ("session fresh hidden", dict(session=True, age=5, hidden=True), False),
            ("restart fresh", dict(restart=True, age=5), True),
            ("restart expired", dict(restart=True, age=30), False),
            ("restart fresh hidden", dict(restart=True, age=5, hidden=True), False),
        ]
        for name, opts, visible in rows:
            with self.subTest(name):
                d = base.make_dash()
                cache = d.jira.cache
                person(d, "PROJ-2", JANE)
                cache["ghosts"]["PROJ-2"] = {
                    "reason": "reassigned", "to": "Jane Doe",
                    "at": _jira.iso_utc(now - opts["age"] * 60),
                }
                if opts.get("hidden"):
                    cache["hidden"]["PROJ-2"] = cache["issues"]["PROJ-2"]["updated"]
                if opts.get("session"):
                    d.jira_ghosts_session.add("PROJ-2")
                if opts.get("restart"):
                    path = base.TMP / "restart-cache.json"
                    _jira.save_jira_cache(cache, path)
                    d = base.make_dash()
                    d.jira.cache = _jira.load_jira_cache(path)
                d._rebuild_rows()
                self.assertIs(d._jira_card_for("PROJ-2") is not None, visible)

    def full_sync(self, d):
        d.fake.issues = [i for i in d.fake.issues if i["key"] != "PROJ-2"]
        d._start_jira_sync("full", force=True)
        base.wait_sync(d)

    def test_full_sync_keeps_session_ghost(self):
        d = make()
        person(d, "PROJ-2", JANE)
        d.jira.cache["ghosts"]["PROJ-2"] = {
            "reason": "reassigned", "to": "Jane Doe", "at": "x",
        }
        d.jira_ghosts_session.add("PROJ-2")
        d._rebuild_rows()
        self.full_sync(d)
        self.assertTrue(d._jira_card_for("PROJ-2")["ghost"])

    def test_full_sync_drops_expired_ghost_without_session(self):
        d = make()
        person(d, "PROJ-2", JANE)
        d.jira.cache["ghosts"]["PROJ-2"] = {
            "reason": "reassigned", "to": "Jane Doe",
            "at": _jira.iso_utc(time.time() - 3600),
        }
        d._rebuild_rows()
        self.full_sync(d)
        self.assertIsNone(d._jira_card_for("PROJ-2"))
        self.assertNotIn("PROJ-2", d.jira.cache["issues"])


class SettingsTests(unittest.TestCase):
    def prefs(self):
        path = base.TMP / "prefs.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def test_ghost_ttl(self):
        d = make()
        d._input_prompt = lambda *a, **k: "25"
        d._settings_jira_ghost_ttl()
        self.assertEqual(self.prefs()["jira_ghost_ttl_mins"], 25)
        self.assertEqual(d.jira_ghost_ttl, 25)
        self.assertEqual(d.flash_msg, "Ghost TTL: 25 min")
        d._input_prompt = lambda *a, **k: "x"
        d._settings_jira_ghost_ttl()
        self.assertEqual(self.prefs()["jira_ghost_ttl_mins"], 25)
        self.assertEqual(d.flash_msg, "Enter a whole number of minutes")

    def test_done_window_starts_full_sync_once(self):
        d = make()
        d._input_prompt = lambda *a, **k: "7"
        d._settings_jira_done_days()
        self.assertEqual(self.prefs()["jira_done_days"], 7)
        self.assertEqual(d.jira_done_days, 7)
        base.wait_sync(d)
        self.assertTrue(any(
            "-7d" in c[2].get("jql", "") for c in calls(d, "GET", "/search/jql")
        ))
        thread = d._jira_thread
        d._settings_jira_done_days()
        self.assertIs(d._jira_thread, thread)
        self.assertEqual(d.flash_msg, "Done window: 7 days")

    def test_menu_reaches_both_items(self):
        d = make()
        called = []
        d._settings_jira_ghost_ttl = lambda: called.append("ttl")
        d._settings_jira_done_days = lambda: called.append("done")
        d._read_escape_seq = lambda: ""
        # Jira tab: General(16) + Model(3) + Jira(Cred, Col, Warn, Ghost TTL=22)
        keys = iter([curses.KEY_DOWN] * 22 + [ENTER, curses.KEY_DOWN, ENTER, ord("q")])
        d._getch = lambda: next(keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(called, ["ttl", "done"])


class HelpTests(unittest.TestCase):
    def test_change_section_lists_keys(self):
        d = make()
        sections = dict(d._help_sections())
        keys = [k for k, _ in sections["Change"]]
        for expected in ("s / click [Status]", "a", "A", "H"):
            self.assertIn(expected, keys)
        footer_keys = {h.key for h in dash.JIRA_FOOTER_HINTS}
        self.assertTrue({"s", "a"} <= footer_keys)
        menu_keys = {e[1] for e in dash.jira_action_entries({"key": "PROJ-1"}, 0)}
        self.assertTrue({"A", "H"} <= menu_keys)


if __name__ == "__main__":
    unittest.main()
