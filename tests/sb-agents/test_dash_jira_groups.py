#!/usr/bin/env python3
"""Unit tests for local ticket groups on the Jira tab (G / Ctrl-G / Ctrl-R, group sort, g / b).

No network, no real curses: a mocked screen and the in-process FakeJira.

Run directly:  python3 tests/sb-agents/test_dash_jira_groups.py
"""

import curses
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_jira_board as board  # noqa: E402

base = board.base
dash = base.dash
_jira = base._jira
make_dash, focus, keys_in, scripted = board.make_dash, board.focus, board.keys_in, board.scripted

CTRL_G, CTRL_R, ENTER, ESC = 7, 18, 10, 27


def setUpModule():
    board.setUpModule()


def tearDownModule():
    board.tearDownModule()


def seed(d, groups):
    d.jira.groups = list(groups)
    _jira.save_jira_groups(d.jobs_dir, d.jira.groups)
    d._rebuild_rows()


def group(name, keys, gid=None):
    return {"id": gid or name[:8].lower().ljust(8, "0"), "name": name,
            "created": "2026-10-07T13:00:00Z", "keys": list(keys)}


class GroupTests(board.Base):
    def setUp(self):
        super().setUp()
        self.d = make_dash()
        self.d.groups = []
        self.d.group_picker_sort = "created"
        self.prompts = []

    def prompt(self, answer):
        def fake(text, allow_empty=False, initial="", mask=False):
            self.prompts.append((text, initial))
            return answer
        self.d._input_prompt = fake

    def stored(self):
        path = self.d.jobs_dir / "jira-groups.json"
        return json.loads(path.read_text()) if path.exists() else None

    def card_groups(self, key=None):
        cards = {c["key"]: c["group"] for col in self.d.jira_board["columns"]
                 for c in col["cards"]}
        return cards if key is None else cards[key]

    def test_g_with_selection_creates_group(self):
        d = self.d
        focus(d, "progress", "PROJ-4")
        d.selected = {"PROJ-3", "PROJ-2"}
        self.prompt("Focus")
        d._handle_jira_key(ord("G"))
        self.assertEqual(self.prompts, [("New ticket group name", "")])
        data = self.stored()
        self.assertEqual(len(data), 1)
        self.assertEqual((data[0]["name"], data[0]["keys"]), ("Focus", ["PROJ-2", "PROJ-3"]))
        self.assertEqual(self.card_groups("PROJ-2"), "Focus")
        self.assertEqual(self.card_groups("PROJ-3"), "Focus")
        self.assertEqual(self.card_groups("PROJ-4"), "")
        self.assertEqual(d.flash_msg,
                         "Created ticket group 'Focus' (2 tickets) — g sorts by group")
        self.assertEqual(d.selected, set())
        self.assertEqual(d._jira_cursor_key(), "PROJ-4")

    def test_g_on_cursor_only_and_no_tail_when_sorting_by_group(self):
        d = self.d
        d.jira_sort = "group"
        focus(d, "progress", "PROJ-5")
        self.prompt("Solo")
        d._handle_jira_key(ord("G"))
        self.assertEqual(self.stored()[0]["keys"], ["PROJ-5"])
        self.assertEqual(d.flash_msg, "Created ticket group 'Solo' (1 ticket)")

    def test_g_without_ticket_flashes(self):
        d = self.d
        d.jira_cursor = 0
        self.prompt("X")
        d._handle_jira_key(ord("G"))
        self.assertEqual(d.flash_msg, "Select a ticket first")
        self.assertEqual(self.prompts, [])

    def test_blank_name_does_nothing(self):
        d = self.d
        focus(d, "progress", "PROJ-2")
        self.prompt("  ")
        d._handle_jira_key(ord("G"))
        self.assertIsNone(self.stored())

    def test_duplicate_name_refused_case_insensitively(self):
        d = self.d
        seed(d, [group("Focus", ["PROJ-2"])])
        before = (d.jobs_dir / "jira-groups.json").read_text()
        focus(d, "progress", "PROJ-3")
        self.prompt("fOCUS")
        d._handle_jira_key(ord("G"))
        self.assertEqual(d.flash_msg, "A ticket group named 'fOCUS' already exists")
        self.assertEqual((d.jobs_dir / "jira-groups.json").read_text(), before)

    def test_g_moves_keys_and_prunes_emptied_group(self):
        d = self.d
        seed(d, [group("Old", ["PROJ-2"]), group("Keep", ["PROJ-3", "PROJ-4"])])
        focus(d, "progress", "PROJ-2")
        self.prompt("New")
        d._handle_jira_key(ord("G"))
        data = self.stored()
        self.assertEqual([(g["name"], g["keys"]) for g in data],
                         [("Keep", ["PROJ-3", "PROJ-4"]), ("New", ["PROJ-2"])])

    def test_save_failure_flashes_and_keeps_state(self):
        d = self.d
        focus(d, "progress", "PROJ-2")
        self.prompt("Focus")
        with mock.patch.object(_jira, "save_jira_groups", return_value=False):
            d._handle_jira_key(ord("G"))
        self.assertEqual(d.flash_msg, "Could not write jira-groups.json")
        self.assertEqual(d.jira.groups, [])

    def test_ctrl_g_without_groups_goes_straight_to_prompt(self):
        d = self.d
        focus(d, "progress", "PROJ-2")
        self.prompt("Fresh")
        d._pick_group = mock.Mock(side_effect=AssertionError("picker opened"))
        d._handle_jira_key(CTRL_G)
        self.assertEqual(self.stored()[0]["name"], "Fresh")

    def test_ctrl_g_adds_to_chosen_group(self):
        d = self.d
        seed(d, [group("Old", ["PROJ-2"], "old00000"), group("Dest", ["PROJ-5"], "dest0000")])
        focus(d, "progress", "PROJ-3")
        d.selected = {"PROJ-2", "PROJ-3"}
        d._pick_group = mock.Mock(return_value=d.jira.groups[1])
        d._handle_jira_key(CTRL_G)
        kwargs = d._pick_group.call_args.kwargs
        self.assertEqual((kwargs["members_key"], kwargs["unit"]), ("keys", "ticket"))
        self.assertTrue(kwargs["allow_remove"])
        self.assertEqual(d._pick_group.call_args.args[0], "Add 2 tickets to group")
        self.assertEqual([n.split()[0] for n in kwargs["names"]], ["PROJ-2", "PROJ-3"])
        self.assertEqual([(g["name"], g["keys"]) for g in self.stored()],
                         [("Dest", ["PROJ-5", "PROJ-2", "PROJ-3"])])
        self.assertEqual(d.flash_msg, "Added 2 tickets to 'Dest'")
        self.assertEqual(d.selected, set())

    def test_ctrl_g_remove_strips_and_prunes(self):
        d = self.d
        seed(d, [group("Old", ["PROJ-2"]), group("Other", ["PROJ-3", "PROJ-4"])])
        focus(d, "progress", "PROJ-2")
        d.selected = {"PROJ-2", "PROJ-3"}
        d._pick_group = mock.Mock(return_value="remove")
        d._handle_jira_key(CTRL_G)
        self.assertEqual([(g["name"], g["keys"]) for g in self.stored()], [("Other", ["PROJ-4"])])
        self.assertEqual(d.flash_msg, "Removed 2 tickets from 2 group(s)")

    def test_ctrl_g_new_prefills_prompt(self):
        d = self.d
        seed(d, [group("Alpha", ["PROJ-5"])])
        focus(d, "progress", "PROJ-2")
        d._pick_group = mock.Mock(return_value=("new", "Nam"))
        self.prompt("Named")
        d._handle_jira_key(CTRL_G)
        self.assertEqual(self.prompts, [("New ticket group name", "Nam")])
        self.assertEqual([g["name"] for g in self.stored()], ["Alpha", "Named"])

    def test_ctrl_g_cancel_changes_nothing(self):
        d = self.d
        seed(d, [group("Alpha", ["PROJ-5"])])
        focus(d, "progress", "PROJ-2")
        d._pick_group = mock.Mock(return_value=None)
        d._handle_jira_key(CTRL_G)
        self.assertEqual(self.stored()[0]["keys"], ["PROJ-5"])

    def test_real_picker_labels_count_in_tickets(self):
        d = self.d
        groups = [group("One", ["PROJ-5"]), group("Two", ["PROJ-3", "PROJ-4"])]
        scripted(d, [ENTER])
        d.scr.addnstr.reset_mock()
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            choice = d._pick_group("Add 1 ticket to group", groups, members_key="keys",
                                   unit="ticket")
        self.assertEqual(choice["name"], "One")
        texts = [c.args[2] for c in d.scr.addnstr.call_args_list]
        self.assertTrue(any("1 ticket " in t for t in texts))
        self.assertTrue(any("2 tickets" in t for t in texts))

    def test_ctrl_r_renames_cursor_ticket_group(self):
        d = self.d
        seed(d, [group("Old", ["PROJ-2"]), group("Taken", ["PROJ-3"])])
        focus(d, "progress", "PROJ-2")
        d.selected = {"PROJ-3"}
        self.prompt("Shiny")
        d._handle_jira_key(CTRL_R)
        self.assertEqual(self.prompts, [("Rename ticket group", "Old")])
        self.assertEqual([g["name"] for g in self.stored()], ["Shiny", "Taken"])
        self.assertEqual(self.card_groups("PROJ-2"), "Shiny")
        self.assertEqual(d.flash_msg, "Renamed ticket group 'Old' → 'Shiny'")

    def test_ctrl_r_duplicate_and_ungrouped(self):
        d = self.d
        seed(d, [group("Old", ["PROJ-2"]), group("Taken", ["PROJ-3"])])
        focus(d, "progress", "PROJ-2")
        self.prompt("taken")
        d._handle_jira_key(CTRL_R)
        self.assertEqual(d.flash_msg, "A ticket group named 'taken' already exists")
        self.assertEqual([g["name"] for g in self.stored()], ["Old", "Taken"])
        focus(d, "progress", "PROJ-4")
        d._handle_jira_key(CTRL_R)
        self.assertEqual(d.flash_msg, "Ticket is not in a group — G creates one")

    def test_group_sort_clusters_and_current_leads(self):
        d = self.d
        seed(d, [group("Alpha", ["PROJ-4"]), group("Beta", ["PROJ-2"])])
        d._jira_set_sort("group")
        self.assertEqual(keys_in(d, "progress"),
                         ["PROJ-4", "PROJ-2", "PROJ-3", "PROJ-5", "SEC-1"])
        d.jira.pins = {"pinned": [], "current": ["PROJ-5"], "watched": []}
        d._rebuild_rows()
        self.assertEqual(keys_in(d, "progress")[:3], ["PROJ-5", "PROJ-4", "PROJ-2"])

    def test_group_sort_makes_sections_spanning_statuses(self):
        d = self.d
        seed(d, [group("Alpha", ["PROJ-4", "PROJ-10"], "alpha000")])
        d._jira_set_sort("group")
        headers = [r.group.id for r in d.jira_rows if r.kind == "header"]
        self.assertEqual(headers[0], "group/alpha000")
        rows = [r.card["key"] for r in d.jira_rows
                if r.kind == "ticket" and r.group.id == "group/alpha000"]
        self.assertEqual(sorted(rows), ["PROJ-10", "PROJ-4"])
        self.assertEqual(keys_in(d, "review").count("PROJ-10"), 1)
        texts = base.draw_texts(d, 40, 120)
        line = next(t for t in texts if "PROJ-10" in t)
        self.assertIn("· In Review", line)
        self.assertNotIn("▣ Alpha", line)

    def test_group_section_folds_and_persists(self):
        d = self.d
        seed(d, [group("Alpha", ["PROJ-4", "PROJ-10"], "alpha000")])
        d._jira_set_sort("group")
        focus(d, "group/alpha000")
        d._handle_jira_key(ord("x"))
        self.assertTrue(d._jira_cursor_row().group.folded)
        self.assertIn("group/alpha000", self.prefs()["jira_collapsed_columns"])
        self.assertFalse([r for r in d.jira_rows
                          if r.kind == "ticket" and r.group.id == "group/alpha000"])

    def test_row_shows_group_tag(self):
        d = self.d
        seed(d, [group("Focus", ["PROJ-2"])])
        self.assertTrue(any("▣ Focus" in t for t in base.draw_texts(d, 40, 120)))

    def test_g_cycles_and_persists(self):
        d = self.d
        d.jira_sort = "rank"
        seen = []
        for _ in range(5):
            d._handle_jira_key(ord("g"))
            seen.append(d.jira_sort)
        self.assertEqual(seen, ["priority", "updated", "created", "group", "rank"])
        self.assertEqual(self.prefs()["jira_sort"], "rank")

    def test_g_cycles_only_pinned_modes(self):
        d = self.d
        d.jira_sort = "rank"
        d.pinned_jira_sort_modes = ["group", "rank"]
        seen = []
        for _ in range(3):
            d._handle_jira_key(ord("g"))
            seen.append(d.jira_sort)
        self.assertEqual(seen, ["group", "rank", "group"])

    def run_picker(self, keys):
        scripted(self.d, keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.d._handle_jira_key(ord("b"))

    def test_b_picks_group_by_hotkey(self):
        self.run_picker([ord("5")])
        self.assertEqual(self.d.jira_sort, "group")
        self.assertEqual(self.prefs()["jira_sort"], "group")

    def test_b_pin_persists_and_escape_cancels(self):
        self.run_picker([ord("p"), ESC])
        self.assertEqual(self.d.pinned_jira_sort_modes, ["rank"])
        self.assertEqual(self.prefs()["pinned_jira_sort_modes"], ["rank"])
        self.assertEqual(self.d.jira_sort, "rank")

    def test_b_down_then_escape_changes_nothing(self):
        self.run_picker([curses.KEY_DOWN, ESC])
        self.assertEqual(self.d.jira_sort, "rank")
        self.assertNotIn("jira_sort", self.prefs())

    def test_actions_menu_lists_group_entries(self):
        labels = [e[0] for e in dash.jira_action_entries({"key": "PROJ-2"}, 0)]
        for label in ("New ticket group from selection…", "Add to a ticket group… / remove",
                      "Rename ticket group…", "Sort by…", "Cycle sort"):
            self.assertIn(label, labels)

    def test_settings_cycle_toggles_and_persists(self):
        d = self.d
        scripted(d, [ENTER, curses.KEY_DOWN, ENTER, ESC])
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._settings_jira_sort_cycle()
        self.assertEqual(d.pinned_jira_sort_modes, ["rank", "priority"])
        self.assertEqual(self.prefs()["pinned_jira_sort_modes"], ["rank", "priority"])
        self.assertEqual(d._settings_jira_sort_cycle_value(), "rank, priority")

    def test_pinned_pref_loader_filters(self):
        loaded = dash._load_pinned_jira_sort_modes(
            {"pinned_jira_sort_modes": ["group", "bogus", "group", 3, "rank"]})
        self.assertEqual(loaded, ["group", "rank"])
        self.assertEqual(dash._load_pinned_jira_sort_modes({"pinned_jira_sort_modes": "x"}), [])

    def test_generic_mode_helpers(self):
        offered = ("a", "b", "c")
        self.assertEqual(dash.mode_cycle(offered, ["c", "z"]), ["c"])
        self.assertEqual(dash.mode_cycle(offered, []), ["a", "b", "c"])
        self.assertEqual(dash.mode_picker_entries(offered, ["c"]),
                         [("c", True), ("a", False), ("b", False)])
        self.assertEqual(dash.next_mode("c", offered, ["c", "a"]), "a")
        self.assertEqual(dash.next_mode("b", offered, ["c", "a"]), "c")


if __name__ == "__main__":
    unittest.main()
