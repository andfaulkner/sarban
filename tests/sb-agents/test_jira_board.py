#!/usr/bin/env python3
"""Unit tests for the Jira board data layer in sb-agents-jira (no network, no curses).

Run directly:  python3 tests/sb-agents/test_jira_board.py
"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent.parent / "scripts"
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402

_spec = importlib.util.spec_from_file_location("jira", SCRIPTS_DIR / "sb-agents-jira.py")
jira = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jira)

NOW = jira.parse_jira_time("2026-10-07T13:00:00.000+0000")
ME = fake_jira.ME
FIXTURE = json.loads((HERE / "fixtures" / "jira-issue-v2.json").read_text())


def norm(**kwargs):
    key = kwargs.pop("key", "PROJ-1")
    return jira.normalize_issue(fake_jira.raw_issue(key, **kwargs), now=NOW)


def person(name="Jane Doe", account="712020:other"):
    return {"accountId": account, "displayName": name}


class NormalizeTests(unittest.TestCase):
    def test_fixture_fields(self):
        issue = jira.normalize_issue(FIXTURE, now=NOW)
        self.assertEqual(issue["key"], "PROJ-17456")
        self.assertEqual(issue["id"], "373994")
        self.assertEqual(issue["project"], "PROJ")
        self.assertEqual(issue["summary"], "Add retry handling to the sample payments flow")
        self.assertEqual(issue["status"], "In Progress")
        self.assertEqual(issue["status_category"], "indeterminate")
        self.assertEqual(issue["type"], "Bug")
        self.assertEqual(issue["priority"], "Major")
        self.assertEqual(issue["labels"], ["backend", "payments"])
        self.assertEqual(issue["assignee"]["displayName"], "Jane Doe")
        self.assertEqual(issue["reporter"]["displayName"], "John Roe")
        self.assertTrue(issue["created"].startswith("2026-08-24"))
        self.assertIsNotNone(issue["updated"])
        self.assertIsNone(issue["resolved"])
        self.assertEqual(issue["parent"], {"key": "PROJ-17495", "summary": "Sample parent epic"})
        self.assertEqual(issue["sprint"], {"id": 1234, "name": "PROJ 2026-20", "state": "active"})
        self.assertTrue(issue["flagged"])
        self.assertEqual(issue["feature_flag"], "payments.example-flag")
        self.assertTrue(issue["description"].startswith("h2. Context"))
        self.assertEqual(issue["url"], "https://cloudbeds.atlassian.net/browse/PROJ-17456")
        self.assertEqual(issue["fetched_at"], jira.iso_utc(NOW))

    def test_assignee_only_has_id_and_name(self):
        issue = jira.normalize_issue(FIXTURE, now=NOW)
        self.assertEqual(set(issue["assignee"]), {"accountId", "displayName"})

    def test_sprint_falls_back_to_last_and_tolerates_junk(self):
        closed = [{"id": 1, "name": "A", "state": "closed"}, {"id": 2, "name": "B", "state": "closed"}]
        self.assertEqual(norm(sprint=closed)["sprint"]["name"], "B")
        self.assertIsNone(norm(sprint=[])["sprint"])
        self.assertIsNone(norm(sprint=None)["sprint"])
        self.assertIsNone(norm(sprint=["com.atlassian...Sprint@1[id=1]"])["sprint"])

    def test_adf_description_and_missing_optionals(self):
        issue = norm(description=None, assignee=None, flagged=False)
        self.assertEqual(issue["description"], "")
        self.assertIsNone(issue["assignee"])
        self.assertFalse(issue["flagged"])
        raw = fake_jira.raw_issue("PROJ-2")
        raw["fields"]["description"] = {"type": "doc", "content": []}
        self.assertEqual(jira.normalize_issue(raw, now=NOW)["description"], "")

    def test_custom_field_ids_and_base_url(self):
        ids = {"flagged": "customfield_1", "sprint": "customfield_2", "feature_flag": "customfield_3"}
        raw = fake_jira.raw_issue("PROJ-3", flagged=True, feature_flag="x.y", field_ids=ids)
        issue = jira.normalize_issue(raw, field_ids=ids, base_url="https://j.test/", now=NOW)
        self.assertTrue(issue["flagged"])
        self.assertEqual(issue["feature_flag"], "x.y")
        self.assertEqual(issue["url"], "https://j.test/browse/PROJ-3")

    def test_jira_fields_string(self):
        fields = jira.jira_fields().split(",")
        self.assertIn("description", fields)
        self.assertEqual(fields[-3:], ["customfield_10100", "customfield_10105", "customfield_12021"])
        custom = jira.jira_fields({"flagged": "customfield_9"}).split(",")
        self.assertIn("customfield_9", custom)


class TimeTests(unittest.TestCase):
    def test_parse_variants(self):
        expected = 1791376496.0
        for text in (
            "2026-10-07T12:34:56.000+0000", "2026-10-07T12:34:56.000Z",
            "2026-10-07T12:34:56+00:00", "2026-10-07T12:34:56Z", "2026-10-07T12:34:56",
        ):
            self.assertEqual(jira.parse_jira_time(text), expected, text)
        self.assertEqual(jira.parse_jira_time("2026-10-07T05:34:56.000-0700"), expected)

    def test_parse_unparseable(self):
        for text in ("", None, "yesterday", 12):
            self.assertIsNone(jira.parse_jira_time(text))

    def test_age_text(self):
        def at(delta):
            return jira.age_text(jira.iso_utc(NOW - delta), NOW)
        self.assertEqual(at(5), "now")
        self.assertEqual(at(12 * 60), "12m")
        self.assertEqual(at(5 * 3600 + 10), "5h")
        self.assertEqual(at(3 * 86400), "3d")
        self.assertEqual(at(-100), "now")
        self.assertEqual(jira.age_text("garbage", NOW), "")
        self.assertEqual(jira.age_text(NOW - 7200, NOW), "2h")

    def test_iso_utc(self):
        self.assertEqual(jira.iso_utc(0), "1970-01-01T00:00:00Z")


class ColumnTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()

    def test_every_default_status_maps_to_its_column(self):
        for col in jira.DEFAULT_COLUMNS:
            for status in col["statuses"]:
                for variant in (status, status.upper()):
                    issue = norm(status=variant)
                    self.assertEqual(jira.column_for(issue, self.config), col["id"], variant)

    def test_flagged_goes_to_blocked_with_real_status_badge(self):
        board = jira.build_board([norm(status="In Review", flagged=True)], self.config)
        self.assertEqual([c["id"] for c in board["columns"]], ["blocked"])
        card = board["columns"][0]["cards"][0]
        self.assertEqual(card["status_badge"], "In Review")

    def test_blocked_by_flag_false_keeps_status_column(self):
        self.config["blocked_by_flag"] = False
        issue = norm(status="In Review", flagged=True)
        self.assertEqual(jira.column_for(issue, self.config), "review")
        board = jira.build_board([issue], self.config)
        self.assertEqual(board["columns"][0]["cards"][0]["status_badge"], "")

    def test_unknown_done_category_goes_to_done(self):
        issue = norm(status="Won't Fix", status_category="done")
        self.assertEqual(jira.column_for(issue, self.config), "done")

    def test_unknown_other_goes_to_other_with_badge(self):
        board = jira.build_board([norm(status="Product Definition", status_category="new")], self.config)
        self.assertEqual(board["columns"][0]["id"], "other")
        self.assertEqual(board["columns"][0]["cards"][0]["status_badge"], "Product Definition")

    def test_load_columns_override_order_statuses_and_backfill(self):
        data = {
            "columns": [
                {"id": "review", "title": "Review!", "statuses": ["In Review", "Peer Review"]},
                {"id": "mine", "statuses": ["Weird"]},
                {"id": "ready", "statuses": ["Ready for Development", "To Do"]},
                {"id": "progress"},
            ],
            "blocked_by_flag": False,
            "field_ids": {"sprint": "customfield_777"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cols.json"
            path.write_text(json.dumps(data))
            config = jira.load_columns_config(path)
        ids = [c["id"] for c in config["columns"]]
        self.assertEqual(ids[:4], ["review", "mine", "ready", "progress"])
        self.assertEqual(ids[4:], [i for i in jira.REQUIRED_COLUMN_IDS if i not in ids[:4]])
        by_id = {c["id"]: c for c in config["columns"]}
        self.assertEqual(by_id["review"]["title"], "Review!")
        self.assertEqual(by_id["mine"]["title"], "Mine")
        self.assertEqual(by_id["ready"]["title"], "Ready")
        self.assertEqual(by_id["progress"]["statuses"], ["In Progress", "In Development"])
        self.assertFalse(config["blocked_by_flag"])
        self.assertEqual(config["field_ids"]["sprint"], "customfield_777")
        self.assertEqual(config["field_ids"]["flagged"], "customfield_10100")
        self.assertEqual(jira.column_for(norm(status="To Do"), config), "ready")
        self.assertEqual(jira.column_for(norm(status="weird"), config), "mine")

    def test_load_columns_corrupt_missing_and_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json")
            self.assertEqual(jira.load_columns_config(bad), jira.default_columns_config())
            bad.write_text("[1, 2]")
            self.assertEqual(jira.load_columns_config(bad), jira.default_columns_config())
            self.assertEqual(
                jira.load_columns_config(Path(tmp) / "missing.json"), jira.default_columns_config()
            )
            good = Path(tmp) / "env.json"
            good.write_text(json.dumps({"columns": [{"id": "ready", "title": "Todo"}]}))
            with mock.patch.dict(os.environ, {"CB_AGENTS_JIRA_COLUMNS": str(good)}):
                self.assertEqual(jira.jira_columns_path(), good)
                self.assertEqual(jira.load_columns_config()["columns"][0]["title"], "Todo")

    def test_default_columns_is_a_copy(self):
        cols = jira.default_columns()
        cols[0]["statuses"].append("x")
        self.assertNotIn("x", jira.DEFAULT_COLUMNS[0]["statuses"])


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()
        self.issues = [
            norm(key="PROJ-1", status="In Progress", summary="Alpha thing"),
            norm(key="PROJ-2", status="In Progress", summary="Beta thing", labels=["urgent"]),
            norm(key="PROJ-3", status="In Progress", summary="Gamma"),
            norm(key="PROJ-4", status="Done", status_category="done", summary="Delta"),
        ]

    def keys(self, board, col):
        return [c["key"] for c in next(c for c in board["columns"] if c["id"] == col)["cards"]]

    def test_ordering_current_pinned_then_input(self):
        pins = {"current": ["PROJ-3"], "pinned": ["PROJ-2"], "watched": []}
        board = jira.build_board(self.issues, self.config, pins=pins)
        self.assertEqual(self.keys(board, "progress"), ["PROJ-3", "PROJ-2", "PROJ-1"])
        tiers = [c["tier"] for c in board["columns"][0]["cards"]]
        self.assertEqual(tiers, [2, 1, 0])

    def test_hidden_columns_and_counts(self):
        board = jira.build_board(self.issues, self.config, hidden={"progress"})
        self.assertEqual([c["id"] for c in board["columns"]], ["done"])
        self.assertEqual(board["counts"]["progress"], 3)
        self.assertEqual(board["total"], 4)
        self.assertEqual(set(board["counts"]), {c["id"] for c in self.config["columns"]})

    def test_hide_empty_toggle(self):
        shown = jira.build_board(self.issues, self.config, hide_empty=False)
        self.assertEqual(len(shown["columns"]), len(self.config["columns"]))
        hidden = jira.build_board(self.issues, self.config)
        self.assertEqual([c["id"] for c in hidden["columns"]], ["progress", "done"])

    def test_filter_free_text_and_exclusion(self):
        board = jira.build_board(self.issues, self.config, filter_query="thing")
        self.assertEqual(board["total"], 2)
        board = jira.build_board(self.issues, self.config, filter_query="thing -urgent")
        self.assertEqual(self.keys(board, "progress"), ["PROJ-1"])
        board = jira.build_board(self.issues, self.config, filter_query="BETA urgent")
        self.assertEqual(board["total"], 1)
        self.assertEqual(board["counts"]["done"], 0)
        board = jira.build_board(self.issues, self.config, filter_query="- gamma")
        self.assertEqual(board["total"], 1)

    def test_filter_haystack_fields(self):
        card = norm(
            key="PROJ-9", assignee=person("Ada Lovelace"), parent=("PROJ-5", "Epic"),
            sprint=[{"id": 1, "name": "Sprint Nine", "state": "active"}], issue_type="Bug",
        )
        for query in ("ada", "proj-5", "nine", "bug", "major", "proj", "in progress"):
            self.assertTrue(jira.filter_matches(card, query), query)
        self.assertFalse(jira.filter_matches(card, "-ada"))

    def test_filter_matches_reporter(self):
        card = norm(key="PROJ-9", assignee=person("Ada Lovelace"), reporter=person("Jane Doe"))
        self.assertTrue(jira.filter_matches(card, "jane"))
        self.assertFalse(jira.filter_matches(norm(key="PROJ-9", assignee=person("Ada Lovelace"),
                                                   reporter=person("Bob Ray")), "jane"))

    def test_ghost_attached_to_card(self):
        ghost = {"reason": "reassigned", "to": "Jane Doe", "at": "x"}
        board = jira.build_board(self.issues, self.config, ghosts={"PROJ-1": ghost})
        self.assertEqual(board["columns"][0]["cards"][0]["ghost"], ghost)
        self.assertIsNone(board["columns"][0]["cards"][1]["ghost"])


def list_card(**overrides):
    card = dict(norm(key="PROJ-17456", issue_type="Bug", priority="Major", flagged=False,
                     summary="Fix the retry handling for declined cards in the flow",
                     updated=days_ago(3)))
    card.update({"col": "progress", "tier": 0, "ghost": None, "status_badge": "",
                 "watched": False, "mine": True, "links": None})
    card.update(overrides)
    return card


def kitchen_card(**overrides):
    base = dict(key="PROJ-207", tier=2, type="Bug", priority="Blocker", updated=days_ago(12),
                summary="Checkout widget retries the charge with a stale idempotency token",
                links={"prs": [("MPW#547✓A", "url")], "jobs": 2, "blocked": 1})
    base.update(overrides)
    return list_card(**base)


def ticket_row(card, group_id=None):
    group = jira.Group(group_id or card["col"], group_id or card["col"], "Group", [card],
                       False, (), 0)
    return jira.Row("ticket", group, card, 0)


def row_text(card, width, key_w=None, selected=False, **kwargs):
    key_w = key_w or max(8, min(14, len(card["key"])))
    segs = jira.row_segments(ticket_row(card), jira.row_layout(width, key_w), selected, NOW, **kwargs)
    return "".join(t for t, _ in segs), segs


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()
        self.issues = [
            norm(key="PROJ-1", status="In Progress", updated=jira.iso_utc(NOW - 9 * 86400)),
            norm(key="PROJ-2", status="In Progress", updated=jira.iso_utc(NOW - 3600)),
            norm(key="PROJ-3", status="In Review"), norm(key="PROJ-4", status="In Review"),
            norm(key="PROJ-5", status="Ready for Development"),
            norm(key="PROJ-6", status="Staged"),
            norm(key="PROJ-7", status="Backlog"), norm(key="PROJ-8", status="Backlog"),
            norm(key="PROJ-9", status="In Refinement"),
            norm(key="PROJ-10", status="Done", status_category="done"),
        ]

    def board(self, **kwargs):
        links = {"PROJ-3": {"prs": [("MC#1✓A", "u")], "jobs": 0}}
        return jira.build_board(self.issues, self.config, now=NOW, links=links, **kwargs)

    def groups(self, collapsed=(), pins=None):
        return jira.build_groups(self.board(collapsed=collapsed, pins=pins), NOW, 5)

    def test_config_order_and_other_split(self):
        groups = self.groups()
        self.assertEqual([g.id for g in groups], [
            "progress", "review", "ready", "stage", "done",
            "other/Backlog", "other/In Refinement"])
        self.assertEqual({g.pref_id for g in groups if g.id.startswith("other/")}, {"other"})
        self.assertEqual([g.title for g in groups[-2:]], ["Backlog", "In Refinement"])

    def test_other_ties_sort_by_title(self):
        self.issues.append(norm(key="PROJ-11", status="Another"))
        titles = [g.title for g in self.groups() if g.pref_id == "other"]
        self.assertEqual(titles, ["Backlog", "Another", "In Refinement"])

    def test_empty_groups_dropped_even_when_folded(self):
        groups = self.groups(collapsed={"deploying", "blocked"})
        self.assertNotIn("deploying", [g.id for g in groups])
        self.assertNotIn("blocked", [g.id for g in groups])

    def test_folded_follows_collapsed_and_other_folds_together(self):
        groups = {g.id: g for g in self.groups(collapsed={"stage", "other"})}
        self.assertTrue(groups["stage"].folded)
        self.assertTrue(groups["other/Backlog"].folded and groups["other/In Refinement"].folded)
        self.assertFalse(groups["progress"].folded)

    def test_facts_only_when_nonzero(self):
        groups = {g.id: g for g in self.groups()}
        self.assertEqual(groups["progress"].facts, ("1 stale",))
        self.assertEqual(groups["review"].facts, ("1 no PR",))
        self.assertEqual(groups["ready"].facts, ())
        self.issues[0] = norm(key="PROJ-1", status="In Progress", updated=jira.iso_utc(NOW - 3600))
        self.assertEqual({g.id: g for g in self.groups()}["progress"].facts, ())

    def test_tier_count(self):
        groups = {g.id: g for g in self.groups(pins={"current": ["PROJ-10"], "pinned": ["PROJ-2"]})}
        self.assertEqual(groups["done"].tier_count, 1)
        self.assertEqual(groups["progress"].tier_count, 1)
        self.assertEqual(groups["review"].tier_count, 0)

    def test_flatten_rows_folded_group_is_header_only(self):
        rows = jira.flatten_rows(self.groups(collapsed={"stage"}))
        stage = [r for r in rows if r.group.id == "stage"]
        self.assertEqual([r.kind for r in stage], ["header"])
        progress = [r for r in rows if r.group.id == "progress"]
        self.assertEqual([r.kind for r in progress], ["header", "ticket", "ticket"])
        self.assertEqual([r.index for r in progress], [0, 0, 1])
        self.assertIsNone(progress[0].card)

    def test_default_columns_order_and_folded_defaults(self):
        self.assertEqual([c["id"] for c in jira.DEFAULT_COLUMNS], [
            "progress", "blocked", "review", "ready", "stage", "deploying", "deployed", "done",
            "other"])
        self.assertEqual(jira.jira_collapsed_pref({}), {"stage", "deployed", "done", "other"})
        self.assertEqual(jira.jira_collapsed_pref({"jira_collapsed_columns": []}), set())
        self.assertEqual(jira.jira_collapsed_pref({"jira_collapsed_columns": ["x"]}), {"x"})
        self.assertEqual(jira.jira_card_lines_pref({"jira_card_lines": 3}), 2)
        self.assertEqual(jira.jira_card_lines_pref({}), 1)
        self.assertEqual(jira.jira_card_lines_pref({"jira_card_lines": 2}), 2)


class RowLayoutTests(unittest.TestCase):
    def test_bands(self):
        for width in (40, 45, 55, 56, 60, 71, 72, 80, 99, 100, 120, 200):
            layout = jira.row_layout(width, 9)
            self.assertEqual(layout.links_x + layout.links_w, width - 1, width)
            self.assertGreater(layout.summary_w, 0, width)
            self.assertEqual(layout.summary_x, 4 + 9 + 2)
            self.assertEqual(layout.tp_merged, 56 <= width <= 71, width)
            self.assertEqual(layout.age_x is None, width < 56, width)
            self.assertEqual(layout.compact_links, width < 72, width)
        self.assertEqual(jira.row_layout(80, 9).links_w, 14)
        self.assertEqual(jira.row_layout(120, 9).links_w, 16)
        self.assertEqual(jira.row_layout(60, 9).links_w, 8)

    def test_meta_inline_bands(self):
        for width in (130, 160):
            layout = jira.row_layout(width, 9)
            self.assertTrue(layout.meta_inline, width)
            self.assertEqual(layout.prio_w, 10)
            self.assertIsNotNone(layout.reporter_x)
            self.assertIsNotNone(layout.filed_x)
            self.assertGreater(layout.summary_w, 0)
            self.assertLess(layout.summary_x + layout.summary_w, layout.type_x)
            self.assertLessEqual(layout.prio_x + layout.prio_w, layout.reporter_x)
            self.assertLessEqual(layout.reporter_x + jira.REPORTER_W, layout.filed_x)
            self.assertLessEqual(layout.filed_x + jira.FILED_W, layout.age_x)
            self.assertLessEqual(layout.age_x + jira.AGE_W, layout.links_x)
        for width in (129, 120, 80, 60, 50):
            layout = jira.row_layout(width, 9)
            self.assertFalse(layout.meta_inline, width)
            self.assertEqual(layout.prio_w, 3)
            self.assertIsNone(layout.reporter_x)
            self.assertIsNone(layout.filed_x)

    def test_cells_do_not_overlap(self):
        for width in (60, 80, 120, 200):
            layout = jira.row_layout(width, 10)
            self.assertLess(layout.summary_x + layout.summary_w, layout.type_x)
            self.assertLess(layout.prio_x + (4 if layout.tp_merged else 3), layout.age_x + 1)
            self.assertLessEqual(layout.age_x + jira.AGE_W, layout.links_x)


class RowSegmentsTests(unittest.TestCase):
    def test_kitchen_sink_at_80(self):
        text, _segs = row_text(kitchen_card(), 80)
        self.assertEqual(jira.text_width(text), 79)
        self.assertTrue(text.startswith("🔥"))
        for token in ("MPW#547✓A ⚙2!", "✹", "!!!", "◷12d", "PROJ-207"):
            self.assertIn(token, text)

    def test_meta_inline_cells_at_160(self):
        card = list_card(priority="Standard", reporter=person("Jane Doe"), created=days_ago(12))
        layout = jira.row_layout(160, 10)
        text, _ = row_text(card, 160, 10)
        self.assertIn("Standard", text)
        self.assertIn("Jane", text)
        self.assertNotIn("Doe", text)
        self.assertEqual(text[layout.filed_x:layout.filed_x + jira.FILED_W].strip(), "12d")
        self.assertEqual(text[layout.age_x:layout.age_x + jira.AGE_W].strip(), "3d")
        _, segs = row_text(kitchen_card(), 160, 10)
        self.assertIn(("Blocker", "key.urgent"), [(t.strip(), tone) for t, tone in segs])
        self.assertNotIn("!!!", row_text(kitchen_card(), 160, 10)[0])
        text, segs = row_text(kitchen_card(flagged=True), 160, 10)
        self.assertIn(("⚑ Blocker", "blocked"), [(t.strip(), tone) for t, tone in segs])
        text, _ = row_text(card, 120, 10)
        self.assertNotIn("Jane", text)
        self.assertIn("!!!", row_text(kitchen_card(), 120, 10)[0])

    def test_widths_are_exact_in_every_band(self):
        for width in (40, 45, 60, 80, 120, 130, 160, 200):
            for card in (kitchen_card(), list_card(), kitchen_card(ghost={"reason": "reassigned", "to": "Jane Doe", "at": ""})):
                self.assertEqual(jira.text_width(row_text(card, width)[0]), width - 1, width)

    def test_compact_band(self):
        text, _ = row_text(kitchen_card(), 60)
        self.assertIn("PR✓ ⚙2!", text)
        self.assertIn("✹!!!", text)
        text, _ = row_text(kitchen_card(), 45)
        self.assertNotIn("12d", text)
        self.assertIn("PR✓ ⚙2!", text)

    def test_ghost_suffix_is_mandatory_and_summary_truncates(self):
        ghost = {"reason": "reassigned", "to": "", "at": ""}
        card = list_card(ghost=ghost, summary="x" * 60)
        text, segs = row_text(card, 80)
        layout = jira.row_layout(80, 9)
        cell = text[layout.summary_x:layout.summary_x + layout.summary_w].rstrip()
        self.assertTrue(cell.endswith("↷ unassigned"), cell)
        self.assertIn("…", cell)
        self.assertTrue(all(tone == "ghost" for t, tone in segs if t.strip()))

    def test_watched_not_mine_and_blocked_status_suffixes(self):
        text, _ = row_text(list_card(watched=True, mine=False, assignee=person("Jane Doe")), 120)
        self.assertIn("@Jane", text)
        text, _ = row_text(list_card(watched=True, mine=False, assignee=None), 120)
        self.assertIn("@unassigned", text)
        text, _ = row_text(list_card(col="blocked", flagged=True, status="In Review"), 120)
        self.assertIn("⚑", text)
        self.assertIn(" · In Review", text)

    def test_optional_suffixes_yield_to_summary(self):
        card = list_card(col="blocked", status="In Review", summary="y" * 80)
        text, _ = row_text(card, 80)
        self.assertNotIn("In Review", text)
        self.assertIn("…", text)

    def test_no_per_row_no_pr_marker(self):
        for col in ("review", "progress"):
            self.assertNotIn("no PR", row_text(list_card(col=col), 80)[0])
            self.assertNotIn("no PR", row_text(list_card(col=col, links={"prs": [], "jobs": 0}), 80)[0])

    def test_watched_suffix_is_mandatory(self):
        card = list_card(key="PROJ-901", watched=True, mine=False, assignee=person("Jane Doe"),
                         summary="Watched: Jane's chargeback dashboard")
        layout = jira.row_layout(80, 9)
        text, segs = row_text(card, 80, key_w=9)
        cell = text[layout.summary_x:layout.summary_x + layout.summary_w].rstrip()
        self.assertTrue(cell.endswith("@Jane"), cell)
        self.assertIn("…", cell)
        self.assertEqual([t for t, tone in segs if tone == "watch"], [" @Jane"])

    def test_wrap_breaks_at_a_word_boundary(self):
        card = list_card(summary="In-progress item 1: webhook retry handling")
        wrapped = jira.summary_split(card, 36, wrap=True)
        self.assertEqual("".join(t for t, _ in wrapped.segments).rstrip(), "In-progress item 1: webhook retry")
        self.assertEqual(wrapped.remainder, "handling")
        plain = jira.summary_split(card, 36)
        self.assertTrue("".join(t for t, _ in plain.segments).rstrip().endswith("…"))
        self.assertTrue(plain.remainder)

    def test_wrap_falls_back_for_long_words_and_cjk(self):
        for summary in ("x" * 60, "日本語のサマリーテスト決済ウィジェットの長い文章" * 2):
            split = jira.summary_split(list_card(summary=summary), 20, wrap=True)
            self.assertTrue("".join(t for t, _ in split.segments).rstrip().endswith("…"), summary)
            self.assertTrue(split.remainder)
        text, _ = row_text(list_card(summary="y " * 40), 80, wrap=True)
        self.assertEqual(jira.text_width(text), 79)

    def test_selected_marker(self):
        text, _ = row_text(list_card(), 80, selected=True)
        self.assertEqual(text[2], "●")
        text, _ = row_text(list_card(tier=1), 80, selected=True)
        self.assertTrue(text.startswith("📌●"))
        self.assertEqual(row_text(list_card(), 80)[0][:3], "   ")

    def test_flag_replaces_priority_marks(self):
        text, _ = row_text(list_card(flagged=True, priority="Blocker"), 80)
        self.assertIn("⚑", text)
        self.assertNotIn("!!!", text)

    def test_wide_characters_count_double(self):
        text, _ = row_text(list_card(summary="日本語のサマリー テスト 決済ウィジェット" * 3), 80)
        self.assertEqual(jira.text_width(text), 79)

    def test_summary_split_remainder(self):
        card = list_card(summary="Checkout widget retries the charge with a stale idempotency token")
        split = jira.summary_split(card, 20)
        self.assertEqual(jira.text_width("".join(t for t, _ in split.segments)), 20)
        self.assertTrue(split.remainder)
        self.assertTrue(card["summary"].endswith(split.remainder))
        self.assertEqual(jira.summary_split(list_card(summary="short"), 20).remainder, "")

    def test_line2_segments(self):
        layout = jira.row_layout(80, 9)
        card = list_card(sprint={"id": 1, "name": "PROJ 2026-20", "state": "active"},
                         labels=["a", "b"], parent={"key": "PROJ-90", "summary": "e"},
                         priority=None, reporter=None, created=None)
        line = jira.line2_segments(card, layout, "rest of summary")
        text = "".join(t for t, _ in line)
        self.assertEqual(jira.text_width(text), 79)
        self.assertEqual(text[layout.summary_x:].rstrip(),
                         "rest of summary · PROJ 2026-20 · a, b · ↑ PROJ-90")
        self.assertTrue(all(tone == "muted" for t, tone in line if t.strip()))
        bare = jira.line2_segments(list_card(reporter=None, created=None, updated=None, priority=None),
                                   layout, "")
        self.assertEqual("".join(t for t, _ in bare).strip(), "")

    def test_line2_meta_wins_over_long_remainder(self):
        card = kitchen_card(reporter=person("Jane Doe"), created=days_ago(12))
        layout = jira.row_layout(80, 9)
        split = jira.summary_split(card, layout.summary_w, True)
        text = "".join(t for t, _ in jira.line2_segments(card, layout, split.remainder, NOW))
        line = text[layout.summary_x:].rstrip()
        self.assertTrue(line.endswith("Blocker · Jane Doe · filed 12d ago"), line)
        self.assertIn("… · Blocker", line)
        self.assertEqual(jira.text_width(text), 79)
        tiny = jira.line2_segments(card, layout, "x" * 200, NOW)
        self.assertTrue("".join(t for t, _ in tiny).rstrip().endswith("filed 12d ago"))

    def test_line2_meta_by_layout(self):
        card = list_card(sprint={"id": 1, "name": "PROJ 2026-20", "state": "active"},
                         labels=["a", "b"], parent={"key": "PROJ-90", "summary": "e"},
                         reporter=person("Jane Doe"), created=days_ago(12))

        def line2(width, remainder=""):
            layout = jira.row_layout(width, 9)
            text = "".join(t for t, _ in jira.line2_segments(card, layout, remainder, NOW))
            return text[layout.summary_x:].rstrip()

        self.assertEqual(
            line2(100, "rest of summary"),
            "rest of summary · Major · Jane Doe · filed 12d ago · PROJ 2026-20 · a, b · ↑ PROJ-90")
        self.assertNotIn("updated", line2(80))
        card.update(priority=None, reporter=None)
        self.assertTrue(line2(50).startswith("filed 12d ago · updated 3d ago"))
        self.assertNotIn("updated", line2(56))
        self.assertEqual(line2(160), "PROJ 2026-20 · a, b · ↑ PROJ-90")
        partial = jira.line2_segments(list_card(reporter=None, created=None),
                                      jira.row_layout(80, 9), "", NOW)
        self.assertEqual("".join(t for t, _ in partial).strip(), "Major")

    def test_header_segments(self):
        group = jira.Group("progress", "progress", "In Progress", list(range(34)), False,
                           ("1 stale",), 0)
        text = "".join(t for t, _ in jira.header_segments(group, 80))
        self.assertTrue(text.startswith("▾ In Progress (34)  · 1 stale"))
        self.assertEqual(jira.text_width(text), 79)
        folded = jira.Group("done", "done", "Done", [1, 2, 3], True, (), 1)
        self.assertTrue("".join(t for t, _ in jira.header_segments(folded, 80)).startswith("▸ Done (3)  🔥 1"))
        plain = jira.Group("done", "done", "Done", [1, 2, 3], True, (), 0)
        self.assertNotIn("🔥", "".join(t for t, _ in jira.header_segments(plain, 80)))

    def test_links_cell(self):
        flat = lambda cell: "".join(t for t, _ in cell)
        links = {"prs": [("MPW#547✓A", "u")], "jobs": 2, "blocked": 1}
        self.assertEqual(flat(jira.links_cell(links, 16)).rstrip(), "MPW#547✓A ⚙2!")
        self.assertEqual(flat(jira.links_cell(links, 8)).rstrip(), "PR✓ ⚙2!")
        self.assertEqual(flat(jira.links_cell({"prs": [("MC#1", "u")], "jobs": 0}, 8)).rstrip(), "PR")
        self.assertEqual(flat(jira.links_cell({"prs": [], "jobs": 1}, 8)).rstrip(), "⚙1")
        self.assertEqual(flat(jira.links_cell(None, 8)).strip(), "")
        self.assertEqual(flat(jira.links_cell({"prs": [], "jobs": 0}, 8)).strip(), "")
        self.assertEqual(jira.text_width(flat(jira.links_cell(links, 10))), 10)
        self.assertIn("⚙2!", flat(jira.links_cell({"prs": [("VERYLONGREPO#12345✓A", "u")], "jobs": 2, "blocked": 1}, 14)))


class FooterHintsTests(unittest.TestCase):
    H = (jira.FooterHint("Enter", "view"), jira.FooterHint("s", "status"),
         jira.FooterHint("a", "assign"), jira.FooterHint("n", "implement"),
         jira.FooterHint("/", "filter"), jira.FooterHint("F", "presets", "preset"),
         jira.FooterHint(".", "actions", "menu"), jira.FooterHint("Space", "select"))

    def test_fits_and_keeps_tail_at_every_width(self):
        for width in (40, 60, 80, 100, 120, 200):
            text = jira.footer_hints_text(self.H, width)
            self.assertLessEqual(jira.text_width(text), width, width)
            self.assertTrue(text.endswith("?=help"), width)
            self.assertTrue(text.startswith(" Enter=view"), width)

    def test_exact_strings(self):
        self.assertEqual(jira.footer_hints_text(self.H, 60),
                         " Enter=view  s=status  a=assign  n=implement  ?=help")
        eighty = jira.footer_hints_text(self.H, 80)
        self.assertEqual(eighty, " Enter=view  s=status  a=assign  n=implement  /=filter  "
                                 "F=preset  .=menu  ?=help")
        self.assertEqual(jira.text_width(eighty), 80)

    def test_long_labels_from_threshold_and_prefix_only(self):
        wide = jira.footer_hints_text(self.H, 120)
        self.assertIn("F=presets", wide)
        self.assertIn(".=actions", wide)
        self.assertIn("Space=select", wide)
        self.assertNotIn("F=preset ", jira.footer_hints_text(self.H, 100))
        narrow = jira.footer_hints_text(self.H, 30)
        self.assertEqual(narrow, " Enter=view  s=status  ?=help")

    def test_tail_alone_truncates(self):
        self.assertEqual(jira.text_width(jira.footer_hints_text(self.H, 4)), 4)


class SyncPlanTests(unittest.TestCase):
    def cache(self, full_ago=None, synced_ago=None):
        cache = jira.fresh_cache()
        if full_ago is not None:
            cache["full_synced_at"] = jira.iso_utc(NOW - full_ago)
        if synced_ago is not None:
            cache["synced_at"] = jira.iso_utc(NOW - synced_ago)
        return cache

    def plan(self, cache, visible=True, **kwargs):
        return jira.plan_sync(cache, NOW, visible, refresh_secs=kwargs.get("refresh", 120),
                              offtab_secs=kwargs.get("offtab", 600), full_secs=kwargs.get("full", 900))

    def test_empty_cache_is_full(self):
        self.assertEqual(self.plan(jira.fresh_cache()), "full")

    def test_stale_full_is_full(self):
        self.assertEqual(self.plan(self.cache(full_ago=1000, synced_ago=10)), "full")

    def test_visible_vs_offtab_intervals(self):
        cache = self.cache(full_ago=500, synced_ago=300)
        self.assertEqual(self.plan(cache, visible=True), "incremental")
        self.assertIsNone(self.plan(cache, visible=False))
        cache = self.cache(full_ago=800, synced_ago=700)
        self.assertEqual(self.plan(cache, visible=False), "incremental")
        self.assertIsNone(self.plan(self.cache(full_ago=500, synced_ago=60)))

    def test_zero_interval_disables(self):
        cache = self.cache(full_ago=500, synced_ago=10000)
        self.assertIsNone(self.plan(cache, refresh=0))
        self.assertIsNone(self.plan(cache, visible=False, offtab=0))

    def test_auth_error_blocks_sync(self):
        cache = jira.record_sync_error(jira.fresh_cache(), "auth", "401", NOW)
        self.assertIsNone(self.plan(cache))

    def test_retry_at_future_and_past(self):
        cache = jira.record_sync_error(jira.fresh_cache(), "rate", "rate", NOW, retry_after=30)
        self.assertIsNone(jira.plan_sync(cache, NOW + 10, True))
        self.assertEqual(jira.plan_sync(cache, NOW + 31, True), "full")

    def test_env_readers(self):
        env = {"CB_AGENTS_JIRA_REFRESH_SECS": "30", "CB_AGENTS_JIRA_FULL_SYNC_SECS": "-5",
               "CB_AGENTS_JIRA_DONE_DAYS": "3", "CB_AGENTS_JIRA_GHOST_TTL_MINS": "abc"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(jira.jira_refresh_secs(), 30)
            self.assertEqual(jira.jira_full_sync_secs(), 0)
            self.assertEqual(jira.jira_offtab_refresh_secs(), 600)
            self.assertEqual(jira.jira_done_days(), 3)
            self.assertEqual(jira.jira_done_days({"jira_done_days": 7}), 7)
            self.assertEqual(jira.jira_ghost_ttl_mins(), 10)
            self.assertEqual(jira.jira_ghost_ttl_mins({"jira_ghost_ttl_mins": 2}), 2)

    def test_credentials(self):
        env = {"JIRA_EMAIL": " a@b.c ", "JIRA_API_TOKEN": "tok"}
        self.assertEqual(jira.jira_credentials(lambda k: env.get(k, "")), ("a@b.c", "tok"))
        self.assertEqual(jira.jira_credentials(lambda k: ""), ("", ""))


class ErrorBackoffTests(unittest.TestCase):
    def test_backoff_doubles_and_caps(self):
        cache = jira.fresh_cache()
        seen = []
        for _ in range(5):
            jira.record_sync_error(cache, "net", "down", NOW)
            seen.append(cache["error"]["backoff_secs"])
        self.assertEqual(seen, [120, 240, 480, 900, 900])
        self.assertEqual(cache["error"]["retry_at"], jira.iso_utc(NOW + 900))

    def test_backoff_restarts_after_other_kind_and_resets_on_success(self):
        cache = jira.fresh_cache()
        jira.record_sync_error(cache, "net", "down", NOW)
        jira.record_sync_error(cache, "net", "down", NOW)
        jira.record_sync_error(cache, "rate", "rate", NOW, retry_after=10)
        jira.record_sync_error(cache, "net", "down", NOW)
        self.assertEqual(cache["error"]["backoff_secs"], 120)
        jira.record_sync_error(cache, "net", "down", NOW)
        jira.merge_sync(cache, [], dict(ME), "full", NOW)
        self.assertIsNone(cache["error"])
        jira.record_sync_error(cache, "net", "down", NOW)
        self.assertEqual(cache["error"]["backoff_secs"], 120)

    def test_rate_default_and_auth_have_expected_retry_at(self):
        cache = jira.record_sync_error(jira.fresh_cache(), "rate", "x", NOW)
        self.assertEqual(cache["error"]["retry_at"], jira.iso_utc(NOW + 60))
        cache = jira.record_sync_error(jira.fresh_cache(), "auth", "x", NOW)
        self.assertIsNone(cache["error"]["retry_at"])

    def test_error_status_text(self):
        self.assertEqual(jira.error_status_text(None, NOW), "")
        self.assertEqual(
            jira.error_status_text({"kind": "auth", "msg": "401 - check JIRA_API_TOKEN"}, NOW),
            "jira: 401 — check JIRA_API_TOKEN  (Enter=set credentials · r=retry)",
        )
        self.assertIn("403 —", jira.error_status_text({"kind": "auth", "msg": "403 - check"}, NOW))
        rate = {"kind": "rate", "msg": "x", "retry_at": jira.iso_utc(NOW + 42)}
        self.assertEqual(jira.error_status_text(rate, NOW), "jira: rate limited — retry in 42s")
        self.assertEqual(
            jira.error_status_text({"kind": "net", "msg": "[Errno 61] Connection refused"}, NOW),
            "jira: Jira unreachable (connection refused)  (r=retry)",
        )
        self.assertEqual(
            jira.error_status_text({"kind": "net", "msg": "timed out"}, NOW),
            "jira: Jira unreachable (timed out)  (r=retry)",
        )
        self.assertEqual(
            jira.error_status_text({"kind": "net", "msg": "HTTP 503"}, NOW),
            "jira: HTTP 503  (r=retry)",
        )

    def test_backoff_seconds(self):
        self.assertEqual(jira.backoff_seconds(None, NOW), 0)
        self.assertEqual(jira.backoff_seconds({"retry_at": jira.iso_utc(NOW - 5)}, NOW), 0)
        self.assertEqual(jira.backoff_seconds({"retry_at": jira.iso_utc(NOW + 42)}, NOW), 42)


class MergeTests(unittest.TestCase):
    def cached(self):
        cache = jira.fresh_cache()
        cache["issues"] = {
            "PROJ-1": norm(key="PROJ-1"),
            "PROJ-2": norm(key="PROJ-2"),
            "PROJ-3": norm(key="PROJ-3", assignee=person()),
            "PROJ-4": norm(key="PROJ-4", resolved="2026-10-06T10:00:00.000+0000"),
        }
        return cache

    def test_full_vanished_mine_becomes_ghost_and_others_dropped(self):
        cache = self.cached()
        fetched = [norm(key="PROJ-1"), norm(key="PROJ-9")]
        cache, new = jira.merge_sync(cache, fetched, dict(ME), "full", NOW)
        self.assertEqual(list(cache["issues"])[:2], ["PROJ-1", "PROJ-9"])
        self.assertIn("PROJ-2", cache["issues"])
        self.assertNotIn("PROJ-3", cache["issues"])
        self.assertEqual(sorted(new), ["PROJ-2", "PROJ-4"])
        self.assertEqual(cache["ghosts"]["PROJ-2"]["reason"], "reassigned")
        self.assertEqual(cache["ghosts"]["PROJ-4"]["reason"], "resolved")
        self.assertEqual(cache["full_synced_at"], jira.iso_utc(NOW))
        self.assertEqual(cache["synced_at"], jira.iso_utc(NOW))
        self.assertEqual(cache["identity"], ME)
        self.assertIn("ORDER BY Rank ASC", cache["jql"])
        self.assertIsNone(cache["error"])

    def test_full_watched_vanished_is_kept(self):
        cache = self.cached()
        cache, new = jira.merge_sync(cache, [], dict(ME), "full", NOW, watched=["PROJ-3"])
        self.assertIn("PROJ-3", cache["issues"])
        self.assertIn("PROJ-3", new)

    def test_full_keeps_existing_ghost_once_and_clears_returned(self):
        cache = self.cached()
        jira.merge_sync(cache, [], dict(ME), "full", NOW)
        stamp = cache["ghosts"]["PROJ-2"]["at"]
        cache, new = jira.merge_sync(cache, [], dict(ME), "full", NOW + 100)
        self.assertEqual(new, [])
        self.assertEqual(cache["ghosts"]["PROJ-2"]["at"], stamp)
        cache, _ = jira.merge_sync(cache, [norm(key="PROJ-2")], dict(ME), "full", NOW + 200)
        self.assertNotIn("PROJ-2", cache["ghosts"])

    def test_incremental_reassigned_becomes_ghost_with_to(self):
        cache = self.cached()
        update = norm(key="PROJ-1", assignee=person("Jane Doe"))
        cache, new = jira.merge_sync(cache, [update], dict(ME), "incremental", NOW)
        self.assertEqual(new, ["PROJ-1"])
        self.assertEqual(cache["ghosts"]["PROJ-1"]["to"], "Jane Doe")
        self.assertEqual(cache["ghosts"]["PROJ-1"]["reason"], "reassigned")
        self.assertEqual(cache["issues"]["PROJ-1"]["assignee"]["displayName"], "Jane Doe")
        self.assertNotIn("full_synced_at", {k for k, v in cache.items() if v and k == "full_synced_at"})

    def test_incremental_unassigned_to_text(self):
        cache = self.cached()
        cache, _ = jira.merge_sync(cache, [norm(key="PROJ-1", assignee=None)], dict(ME), "incremental", NOW)
        self.assertEqual(cache["ghosts"]["PROJ-1"]["to"], "unassigned")

    def test_incremental_mine_again_clears_ghost(self):
        cache = self.cached()
        cache["ghosts"]["PROJ-1"] = {"reason": "reassigned", "to": "Jane Doe", "at": "x"}
        cache, new = jira.merge_sync(cache, [norm(key="PROJ-1")], dict(ME), "incremental", NOW)
        self.assertEqual(new, [])
        self.assertNotIn("PROJ-1", cache["ghosts"])

    def test_incremental_new_key_appended_and_watched_not_ghost(self):
        cache = self.cached()
        fetched = [norm(key="PROJ-7"), norm(key="PROJ-8", assignee=person())]
        cache, new = jira.merge_sync(cache, fetched, dict(ME), "incremental", NOW, watched=["PROJ-8"])
        self.assertEqual(list(cache["issues"])[-2:], ["PROJ-7", "PROJ-8"])
        self.assertEqual(new, [])
        self.assertEqual(cache["ghosts"], {})
        self.assertEqual(cache["full_synced_at"], "")


class JqlTests(unittest.TestCase):
    def test_base_jql(self):
        self.assertEqual(
            jira.base_jql(),
            "(assignee = currentUser()) AND (resolution = Unresolved OR resolutiondate >= -14d)"
            " ORDER BY Rank ASC",
        )
        self.assertEqual(
            jira.base_jql(["PROJ-1", "CAB-2"], 7),
            "(assignee = currentUser() OR key in (PROJ-1, CAB-2)) AND"
            " (resolution = Unresolved OR resolutiondate >= -7d) ORDER BY Rank ASC",
        )
        self.assertEqual(
            jira.base_jql([], 0),
            "(assignee = currentUser()) AND resolution = Unresolved ORDER BY Rank ASC",
        )

    def test_incremental_jql(self):
        since = NOW - 300
        self.assertEqual(
            jira.incremental_jql(["PROJ-1", "PROJ-2"], since, NOW, ["PROJ-2", "SEC-3"]),
            "(assignee = currentUser() OR key in (PROJ-1, PROJ-2, SEC-3))"
            " AND updated >= -7m ORDER BY Rank ASC",
        )
        self.assertEqual(
            jira.incremental_jql([], NOW - 61, NOW),
            "(assignee = currentUser()) AND updated >= -4m ORDER BY Rank ASC",
        )
        self.assertIn("updated >= -2m", jira.incremental_jql([], NOW, NOW))
        self.assertIn("updated >= -1m", jira.incremental_jql([], NOW + 500, NOW))


class CacheTests(unittest.TestCase):
    def test_fresh_cache_shape(self):
        cache = jira.fresh_cache("https://x.test")
        self.assertEqual(cache["version"], 1)
        self.assertEqual(cache["base_url"], "https://x.test")
        for key in ("issues", "ghosts", "hidden", "editmeta", "comments"):
            self.assertEqual(cache[key], {})
        self.assertEqual(cache["assignees_recent"], [])
        self.assertIsNone(cache["error"])

    def test_round_trip_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "jira.json"
            cache = jira.fresh_cache()
            cache["issues"]["PROJ-1"] = norm(key="PROJ-1")
            self.assertTrue(jira.save_jira_cache(cache, path))
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["jira.json"])
            self.assertEqual(jira.load_jira_cache(path), cache)

    def test_corrupt_or_wrong_shape_is_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jira.json"
            self.assertEqual(jira.load_jira_cache(path)["issues"], {})
            for text in ("{broken", "[]", '{"issues": []}'):
                path.write_text(text)
                self.assertEqual(jira.load_jira_cache(path)["issues"], {})

    def test_partial_cache_is_backfilled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jira.json"
            path.write_text(json.dumps({"issues": {"PROJ-1": {"key": "PROJ-1"}}}))
            cache = jira.load_jira_cache(path)
            self.assertEqual(cache["ghosts"], {})
            self.assertEqual(cache["version"], 1)
            self.assertIn("PROJ-1", cache["issues"])

    def test_save_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            self.assertFalse(jira.save_jira_cache(jira.fresh_cache(), blocker / "sub" / "c.json"))

    def test_cache_path_env(self):
        with mock.patch.dict(os.environ, {"CB_AGENTS_JIRA_CACHE": "/tmp/x/jira.json"}):
            self.assertEqual(jira.jira_cache_path(), Path("/tmp/x/jira.json"))

    def test_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                jira.load_jira_pins(tmp),
                {"pinned": [], "current": [], "active": [], "watched": []},
            )
            (Path(tmp) / "jira-pins.json").write_text(
                json.dumps({"pinned": ["A-1"], "current": "bad", "watched": ["B-2", 3]})
            )
            self.assertEqual(
                jira.load_jira_pins(tmp),
                {"pinned": ["A-1"], "current": [], "active": [], "watched": ["B-2"]},
            )
            (Path(tmp) / "jira-pins.json").write_text("nope")
            self.assertEqual(jira.load_jira_pins(tmp)["pinned"], [])


def plain_text(board, width=None, stale_days=5, **kwargs):
    groups = [g._replace(folded=False) for g in jira.build_groups(board, NOW, stale_days)]
    longest = max((len(c["key"]) for g in groups for c in g.cards), default=0)
    return jira.format_list_plain(groups, max(8, min(14, longest)), width=width, now=NOW,
                                  stale_days=stale_days, **kwargs)


class PlainFormatTests(unittest.TestCase):
    def board(self, **kwargs):
        config = jira.default_columns_config()
        issues = [
            norm(key="PROJ-1", summary="First", issue_type="Bug", priority="Major",
                 updated=jira.iso_utc(NOW - 3 * 86400)),
            norm(key="PROJ-22", summary="Flagged one", status="In Review", flagged=True,
                 issue_type="Task", priority="Minor", updated=jira.iso_utc(NOW - 600)),
            norm(key="PROJ-3", summary="Improve it", issue_type="Improvement", priority="Blocker",
                 updated=jira.iso_utc(NOW - 3 * 86400)),
            norm(key="PROJ-4", summary="Plain task", issue_type="Task", priority="Major",
                 updated=jira.iso_utc(NOW - 3 * 86400)),
        ]
        ghosts = {"PROJ-1": {"reason": "reassigned", "to": "Jane Doe", "at": ""}}
        links = {"PROJ-4": {"prs": [("MPW#547✓A", "u")], "jobs": 2, "blocked": 0}}
        return jira.build_board(issues, config, ghosts=ghosts, links=links, now=NOW, **kwargs)

    def line(self, text, key):
        return next(l for l in text.splitlines() if key in l)

    def test_groups_and_rows(self):
        text = plain_text(self.board())
        self.assertIn("## In Progress (3)", text)
        self.assertIn("## Blocked (1)", text)
        self.assertIn("First ↷ Jane", self.line(text, "PROJ-1 "))
        self.assertIn("✹ Major", self.line(text, "PROJ-1 "))
        self.assertIn("Jane", self.line(text, "PROJ-1 "))
        blocked = self.line(text, "PROJ-22")
        self.assertIn("⚑", blocked)
        self.assertIn("· In Review", blocked)
        self.assertEqual(self.line(text, "PROJ-4").count("MPW#547✓A ⚙2"), 1)

    def test_width_80_equals_the_tui_row(self):
        board = self.board()
        text = plain_text(board, width=80)
        group = next(g for g in jira.build_groups(board, NOW, 5) if g.id == "progress")
        card = next(c for c in group.cards if c["key"] == "PROJ-4")
        segs = jira.row_segments(jira.Row("ticket", group, card, 0), jira.row_layout(80, 8), False, NOW, 5)
        self.assertEqual(self.line(text, "PROJ-4"), "".join(t for t, _ in segs).rstrip())
        self.assertTrue(all(jira.text_width(l) <= 79 for l in text.splitlines()))

    def test_narrow_plain_adds_a_line_two_per_ticket(self):
        text = plain_text(self.board(), width=80).splitlines()
        i = next(n for n, l in enumerate(text) if "PROJ-4" in l)
        self.assertIn("filed", text[i + 1])
        self.assertNotIn("PROJ", text[i + 1].split("filed")[0].replace("PROJ-", ""))
        wide = plain_text(self.board(), width=160).splitlines()
        j = next(n for n, l in enumerate(wide) if "PROJ-4" in l)
        self.assertNotIn("filed", wide[j + 1])

    def test_unlimited_width_never_truncates(self):
        issues = [norm(key="PROJ-5", summary="word " * 80, updated=jira.iso_utc(NOW - 3 * 86400))]
        board = jira.build_board(issues, jira.default_columns_config(), now=NOW)
        text = plain_text(board)
        self.assertNotIn("…", text)
        self.assertIn(("word " * 80).strip(), text)

    def test_columns_align_across_issue_types(self):
        text = plain_text(self.board(), width=100)
        ends = {key: self.line(text, key).rstrip().find("3d") for key in ("PROJ-1 ", "PROJ-3", "PROJ-4")}
        self.assertEqual(len(set(ends.values())), 1, ends)

    def test_osc8_wraps_only_the_key_and_keeps_visible_width(self):
        plain = plain_text(self.board(), width=80)
        text = plain_text(self.board(), width=80, hyperlinks=True)
        link = "\x1b]8;;https://cloudbeds.atlassian.net/browse/PROJ-4\x1b\\PROJ-4\x1b]8;;\x1b\\"
        self.assertIn(link, text)
        self.assertEqual(text.count("\x1b]8;;\x1b\\"), 4)
        stripped = text
        for key in ("PROJ-1", "PROJ-22", "PROJ-3", "PROJ-4"):
            url = "https://cloudbeds.atlassian.net/browse/" + key
            stripped = stripped.replace("\x1b]8;;%s\x1b\\" % url, "").replace("\x1b]8;;\x1b\\", "")
        self.assertEqual(stripped, plain)


class StateTests(unittest.TestCase):
    def test_jira_state_defaults(self):
        state = jira.JiraState(jira.fresh_cache(), jira.default_columns_config(), hidden=["done"])
        self.assertEqual(state.hidden, {"done"})
        self.assertEqual(state.collapsed, set())
        self.assertEqual(state.pins, {"pinned": [], "current": [], "watched": []})
        self.assertIsNone(state.client)


class RenderWikiTests(unittest.TestCase):
    def render(self, text, width=40):
        return jira.render_wiki_lines(text, width)

    def test_heading_is_one_bold_line(self):
        self.assertEqual(self.render("h2. Title"), [[("Title", "emphasis")]])

    def test_bold_mid_sentence_drops_stars(self):
        self.assertEqual(
            self.render("Some *bold* text"),
            [[("Some ", ""), ("bold", "emphasis"), (" text", "")]],
        )

    def test_star_without_boundary_stays_literal(self):
        self.assertEqual(self.render("a*b"), [[("a*b", "")]])

    def test_monospace_is_dim(self):
        self.assertEqual(self.render("{{mono}}"), [[("mono", "muted")]])

    def test_code_block_is_indented_dim_without_tag_lines(self):
        self.assertEqual(
            self.render("{code:java}\nx = 1\n{code}"), [[("  x = 1", "muted")]]
        )

    def test_noformat_block_matches_code(self):
        self.assertEqual(
            self.render("{noformat}\nx = 1\n{noformat}"), [[("  x = 1", "muted")]]
        )

    def test_one_line_code_block(self):
        self.assertEqual(self.render("{code}foo{code}"), [[("  foo", "muted")]])

    def test_unterminated_code_runs_to_end(self):
        self.assertEqual(
            self.render("{code}\na *b*\nc"),
            [[("  a *b*", "muted")], [("  c", "muted")]],
        )

    def test_links_underline_their_visible_text(self):
        self.assertEqual(self.render("[Docs|https://x]"), [[("Docs", "underline")]])
        self.assertEqual(self.render("[https://x]"), [[("https://x", "underline")]])

    def test_list_markers_kept_verbatim(self):
        self.assertEqual(self.render("* item"), [[("* item", "")]])
        self.assertEqual(self.render("# item"), [[("# item", "")]])
        self.assertEqual(
            self.render("** *x*"), [[("** ", ""), ("x", "emphasis")]]
        )

    def test_rule_fills_width(self):
        self.assertEqual(self.render("----", 10), [[("─" * 10, "muted")]])

    def test_blank_runs_collapse_and_edges_drop(self):
        lines = self.render("\n\na\n\n\n\nb\n\n")
        self.assertEqual([jira.line_text(l) for l in lines], ["a", "", "b"])

    def test_empty_description_placeholder(self):
        for text in ("", None, "  \n"):
            self.assertEqual(self.render(text), [[("(no description)", "muted")]])

    def test_color_tags_dropped(self):
        self.assertEqual(self.render("{color:red}hot{color}"), [[("hot", "")]])

    def test_wrap_at_spaces_without_leading_spaces(self):
        text = "this is a forty char sentence for wrap"
        lines = self.render(text, 16)
        self.assertGreater(len(lines), 1)
        for line in lines:
            row = jira.line_text(line)
            self.assertLessEqual(jira.text_width(row), 16)
            self.assertFalse(row.startswith(" "))
        self.assertEqual(" ".join(jira.line_text(l) for l in lines), text)

    def test_bold_run_spanning_a_wrap_keeps_style_on_both_rows(self):
        lines = self.render("x *one two three four five* y", 12)
        bold_rows = [l for l in lines if any(st == "emphasis" for _, st in l)]
        self.assertGreaterEqual(len(bold_rows), 2)

    def test_long_unbroken_word_hard_wraps(self):
        lines = self.render("a" * 25, 10)
        self.assertEqual([jira.text_width(jira.line_text(l)) for l in lines], [10, 10, 5])

    def test_has_rich_blocks(self):
        for text in ("!img.png!", "see !img.png|thumbnail! ok", "{panel}x{panel}",
                     "{adf:display=block}", "{expand:t}x{expand}"):
            self.assertTrue(jira.has_rich_blocks(text), text)
        for text in ("plain text!", "{code}x{code}", "wow! really!", "", None):
            self.assertFalse(jira.has_rich_blocks(text), text)

    def test_write_error_message(self):
        self.assertEqual(
            jira.write_error_message(400, {"errorMessages": ["bad"], "errors": {}}), "bad"
        )
        self.assertEqual(
            jira.write_error_message(400, {"errorMessages": [], "errors": {"description": "no"}}),
            "description: no",
        )
        self.assertEqual(jira.write_error_message(500, None), "HTTP 500")
        self.assertEqual(jira.write_error_message(500, ["x"]), "HTTP 500")
        self.assertEqual(jira.write_error_message(400, {}), "HTTP 400")

    def test_normalize_comment(self):
        raw = fake_jira.raw_comment(7, "hi")
        self.assertEqual(
            jira.normalize_comment(raw),
            {
                "id": "7", "author": {"accountId": "712020:other", "displayName": "Jane Doe"},
                "body": "hi", "created": "2026-10-07T10:00:00.000+0000",
                "updated": "2026-10-07T10:00:00.000+0000",
            },
        )
        self.assertIsNone(jira.normalize_comment({"id": 1, "body": None})["author"])

    def test_comments_fresh_ttl_boundary(self):
        entry = {"fetched_at": jira.iso_utc(1000)}
        self.assertTrue(jira.comments_fresh(entry, 1299))
        self.assertFalse(jira.comments_fresh(entry, 1301))
        self.assertFalse(jira.comments_fresh(None, 1000))
        self.assertFalse(jira.comments_fresh({"fetched_at": "junk"}, 1000))


CF = {
    "flagged": "customfield_10100", "qc": "customfield_11659", "red": "customfield_12525",
    "resp": "customfield_11813", "ff": "customfield_12021", "points": "customfield_10102",
    "epic": "customfield_10101", "release": "customfield_11837", "sprint": "customfield_10105",
}


def descs_by_id(meta=None):
    meta = fake_jira.default_editmeta() if meta is None else meta
    return {d["id"]: d for d in jira.editable_fields(meta)}


class EditmetaWidgetTests(unittest.TestCase):
    def test_widget_for_every_fixture_field(self):
        meta = fake_jira.default_editmeta()
        expected = {
            "issuetype": "readonly", "parent": "readonly", "summary": "text",
            "description": "text", "assignee": "readonly", "priority": "radio",
            "labels": "labels", "customfield_10100": "checkboxes",
            "customfield_11659": "checkboxes", "customfield_12525": "radio",
            "customfield_11813": "picker", "customfield_12021": "text",
            "customfield_10102": "number", "customfield_10101": "labels",
            "customfield_11837": "readonly", "customfield_11996": "readonly",
            "customfield_11639": "readonly", "customfield_10105": "readonly",
            "components": "readonly", "timetracking": "readonly",
        }
        self.assertEqual(set(meta), set(expected))
        for fid, widget in expected.items():
            self.assertEqual(jira.widget_for(fid, meta[fid]), widget, fid)

    def test_widget_for_missing_operations_is_readonly(self):
        self.assertEqual(jira.widget_for("x", {"schema": {"type": "string"}}), "readonly")

    def test_editable_fields_order_and_flags(self):
        descs = jira.editable_fields(fake_jira.default_editmeta())
        ids = [d["id"] for d in descs]
        self.assertEqual(ids[:7], list(jira.JIRA_FIXED_FIELDS))
        self.assertEqual(
            [d["widget"] for d in descs[:7]],
            ["text", "status", "assignee", "radio", "labels", "readonly", "description"],
        )
        self.assertEqual(ids[7:10], [CF["flagged"], CF["qc"], CF["red"]])
        for skipped in jira.JIRA_MODAL_SKIP:
            self.assertNotIn(skipped, ids)
        by_id = {d["id"]: d for d in descs}
        self.assertEqual(by_id["parent"]["readonly_reason"], "(read-only)")
        self.assertEqual(by_id[CF["release"]]["readonly_reason"], "(edit in browser)")
        self.assertEqual(by_id[CF["sprint"]]["readonly_reason"], "(edit in browser)")
        self.assertTrue(by_id[CF["resp"]]["required"])
        self.assertFalse(by_id[CF["ff"]]["required"])
        self.assertEqual(by_id[CF["resp"]]["name"], "Responsibility")
        self.assertTrue(all(d["fixed"] for d in descs[:7]))
        self.assertFalse(any(d["fixed"] for d in descs[7:]))

    def test_priority_options_from_editmeta_and_defaults(self):
        with_meta = descs_by_id()["priority"]["options"]
        self.assertEqual([o["id"] for o in with_meta],
                         ["Blocker", "Critical", "Major", "Standard", "Minor", "Trivial"])
        self.assertEqual(with_meta[0], {"id": "Blocker", "value": "Blocker"})
        meta = fake_jira.default_editmeta()
        meta["priority"]["allowedValues"] = [{"name": "High", "id": "1"}]
        self.assertEqual(descs_by_id(meta)["priority"]["options"],
                         [{"id": "High", "value": "High"}])
        defaults = jira.editable_fields(None)
        self.assertEqual(len(defaults), 7)
        self.assertEqual([o["id"] for o in defaults[3]["options"]],
                         jira.JIRA_PRIORITY_DEFAULT)

    def test_option_list_and_extra_fields(self):
        by_id = descs_by_id()
        self.assertEqual(by_id[CF["red"]]["options"],
                         [{"id": "13450", "value": "Yes"}, {"id": "13451", "value": "No"}])
        descs = list(by_id.values())
        extras = jira.extra_fields_for(descs)
        self.assertEqual(extras, sorted(extras))
        self.assertIn(CF["qc"], extras)
        self.assertIn("components", extras)
        for fid in ("summary", "status", "assignee", "parent", "labels", "description"):
            self.assertNotIn(fid, extras)

    def test_current_and_display_values(self):
        by_id = descs_by_id()
        issue = norm(custom={
            CF["flagged"]: [{"value": "Impediment", "id": "10000"}],
            CF["qc"]: [{"value": "Duplicate", "id": "12401"}, {"value": "Invalid request", "id": "12344"}],
            CF["red"]: {"value": "Yes", "id": "13450"},
            CF["epic"]: ["alpha", "beta"], CF["points"]: 3.0, CF["ff"]: "pay.flag",
            CF["release"]: "2026-11-01", CF["sprint"]: [{"name": "S1"}, {"name": "S2"}],
        }, labels=["a", "b"], parent=("PROJ-9", "Parent"), assignee=None)
        self.assertEqual(jira.current_value(issue, by_id[CF["flagged"]]), ["10000"])
        self.assertEqual(jira.display_value(by_id[CF["flagged"]], ["10000"]), "Impediment")
        self.assertEqual(jira.current_value(issue, by_id[CF["qc"]]), ["12344", "12401"])
        self.assertEqual(jira.display_value(by_id[CF["qc"]], ["12344", "12401"]),
                         "Invalid request, Duplicate")
        self.assertEqual(jira.current_value(issue, by_id[CF["red"]]), "13450")
        self.assertEqual(jira.display_value(by_id[CF["red"]], "13450"), "Yes")
        self.assertEqual(jira.display_value(by_id[CF["red"]], None), "")
        self.assertIsNone(jira.current_value(issue, by_id[CF["resp"]]))
        self.assertEqual(jira.current_value(issue, by_id[CF["epic"]]), ["alpha", "beta"])
        self.assertEqual(jira.display_value(by_id[CF["epic"]], ["alpha", "beta"]), "alpha, beta")
        self.assertEqual(jira.current_value(issue, by_id[CF["points"]]), 3.0)
        self.assertEqual(jira.display_value(by_id[CF["points"]], 3.0), "3")
        self.assertEqual(jira.display_value(by_id[CF["points"]], 2.5), "2.5")
        self.assertEqual(jira.display_value(by_id[CF["points"]], None), "")
        self.assertEqual(jira.current_value(issue, by_id[CF["ff"]]), "pay.flag")
        self.assertEqual(jira.current_value(issue, by_id[CF["release"]]), "2026-11-01")
        self.assertEqual(jira.current_value(issue, by_id[CF["sprint"]]), "S1, S2")
        self.assertEqual(jira.current_value(issue, by_id["labels"]), ["a", "b"])
        self.assertEqual(jira.current_value(issue, by_id["parent"]), "PROJ-9  Parent")
        self.assertEqual(jira.current_value(issue, by_id["assignee"]), "Unassigned")
        self.assertEqual(jira.current_value(issue, by_id["priority"]), "Major")

    def test_current_value_empty_custom(self):
        by_id = descs_by_id()
        issue = norm()
        self.assertEqual(jira.current_value(issue, by_id[CF["flagged"]]), [])
        self.assertEqual(jira.current_value(issue, by_id[CF["ff"]]), "")
        self.assertIsNone(jira.current_value(issue, by_id[CF["points"]]))
        self.assertEqual(jira.current_value(issue, by_id["parent"]), "")

    def test_raw_display_shapes(self):
        self.assertEqual(jira.raw_display(None), "")
        self.assertEqual(jira.raw_display("x"), "x")
        self.assertEqual(jira.raw_display(5), "5")
        self.assertEqual(jira.raw_display(5.0), "5")
        self.assertEqual(jira.raw_display(2.5), "2.5")
        self.assertEqual(jira.raw_display({"id": "1", "name": "N"}), "N")
        self.assertEqual(jira.raw_display({"value": "V", "name": "N"}), "V")
        self.assertEqual(jira.raw_display({"displayName": "D"}), "D")
        self.assertEqual(jira.raw_display({"key": "K"}), "K")
        self.assertEqual(jira.raw_display({"id": "7"}), "7")
        self.assertEqual(jira.raw_display([{"name": "a"}, "b", 3]), "a, b, 3")

    def test_parse_number(self):
        self.assertEqual(jira.parse_number("5"), 5)
        self.assertIsInstance(jira.parse_number("5.0"), int)
        self.assertEqual(jira.parse_number("2.5"), 2.5)
        self.assertIsNone(jira.parse_number(""))
        self.assertIsNone(jira.parse_number("  "))
        with self.assertRaises(ValueError):
            jira.parse_number("abc")

    def test_parse_labels(self):
        self.assertEqual(jira.parse_labels("a, b  c,,a ,d"), ["a", "b", "c", "d"])
        self.assertEqual(jira.parse_labels(""), [])

    def test_editmeta_key_and_fresh(self):
        self.assertEqual(jira.editmeta_key({"project": "PROJ", "type": "Task"}), "PROJ/Task")
        entry = {"fetched_at": jira.iso_utc(1000), "fields": {}}
        self.assertTrue(jira.editmeta_fresh(entry, 1000 + jira.JIRA_EDITMETA_TTL_SECS - 1))
        self.assertFalse(jira.editmeta_fresh(entry, 1000 + jira.JIRA_EDITMETA_TTL_SECS + 1))
        self.assertFalse(jira.editmeta_fresh(None, 1000))

    def test_normalize_exposes_custom(self):
        issue = norm(custom={CF["red"]: {"id": "13450", "value": "Yes"}}, flagged=True)
        self.assertEqual(issue["custom"][CF["red"]], {"id": "13450", "value": "Yes"})
        self.assertEqual(issue["custom"][CF["flagged"]], [{"value": "Impediment", "id": "10000"}])
        self.assertIsNone(issue["custom"][CF["ff"]])
        self.assertNotIn("summary", issue["custom"])


class UpdateBodyTests(unittest.TestCase):
    def body(self, pending, original=None):
        return jira.build_update_body(pending, list(descs_by_id().values()), original or {})

    def test_empty_pending(self):
        self.assertEqual(self.body({}), {})

    def test_each_widget(self):
        self.assertEqual(self.body({"summary": "New"}), {"fields": {"summary": "New"}})
        self.assertEqual(self.body({CF["ff"]: "x.y"}), {"fields": {CF["ff"]: "x.y"}})
        self.assertEqual(self.body({CF["points"]: 5}), {"fields": {CF["points"]: 5}})
        self.assertEqual(self.body({"priority": "Minor"}),
                         {"fields": {"priority": {"name": "Minor"}}})
        self.assertEqual(self.body({CF["red"]: "13451"}),
                         {"fields": {CF["red"]: {"id": "13451"}}})
        self.assertEqual(self.body({CF["qc"]: ["12339", "12401"]}),
                         {"fields": {CF["qc"]: [{"id": "12339"}, {"id": "12401"}]}})
        self.assertEqual(self.body({"description": "t"}), {"fields": {"description": "t"}})

    def test_clearing(self):
        self.assertEqual(self.body({CF["ff"]: ""}), {"fields": {CF["ff"]: None}})
        self.assertEqual(self.body({"summary": ""}), {"fields": {"summary": ""}})
        self.assertEqual(self.body({CF["points"]: None}), {"fields": {CF["points"]: None}})
        self.assertEqual(self.body({CF["red"]: None}), {"fields": {CF["red"]: None}})
        self.assertEqual(self.body({CF["resp"]: None}), {"fields": {CF["resp"]: None}})
        self.assertEqual(self.body({CF["flagged"]: []}), {"fields": {CF["flagged"]: []}})

    def test_labels_diff(self):
        body = self.body({"labels": ["other", "new"]}, {"labels": ["urgent"]})
        self.assertEqual(
            body,
            {"update": {"labels": [{"add": "other"}, {"add": "new"}, {"remove": "urgent"}]}},
        )
        self.assertEqual(self.body({"labels": ["a"]}, {"labels": ["a"]}), {})
        self.assertEqual(self.body({"labels": ["a"]}, {}), {"update": {"labels": [{"add": "a"}]}})
        body = self.body({CF["epic"]: ["x"]}, {CF["epic"]: ["y"]})
        self.assertEqual(body, {"update": {CF["epic"]: [{"add": "x"}, {"remove": "y"}]}})

    def test_no_field_in_both_sections(self):
        body = self.body(
            {"summary": "S", "labels": ["n"], CF["epic"]: ["e"], CF["qc"]: [], "priority": "Minor"},
            {"labels": ["o"], CF["epic"]: []},
        )
        self.assertEqual(set(body), {"fields", "update"})
        self.assertFalse(set(body["fields"]) & set(body["update"]))

    def test_field_error_text(self):
        descs = list(descs_by_id().values())
        data = {"errorMessages": [], "errors": {CF["red"]: "Option id 'x' is not valid"}}
        self.assertEqual(jira.error_field_ids(data), [CF["red"]])
        self.assertEqual(jira.field_error_text(400, data, descs),
                         "Red Alert?: Option id 'x' is not valid")
        unknown = {"errors": {"customfield_1": "bad"}}
        self.assertEqual(jira.field_error_text(400, unknown, descs), "customfield_1: bad")
        boom = {"errorMessages": ["boom"], "errors": {}}
        self.assertEqual(jira.error_field_ids(boom), [])
        self.assertEqual(jira.field_error_text(500, boom, descs), "boom")
        self.assertEqual(jira.field_error_text(502, None, descs), "HTTP 502")
        self.assertEqual(jira.error_field_ids(None), [])


def days_ago(days):
    return jira.iso_utc(NOW - days * 86400)


def board_keys(board, col):
    return [c["key"] for c in next(c for c in board["columns"] if c["id"] == col)["cards"]]


class SortTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()
        self.issues = [
            norm(key="PROJ-1", priority="Minor", updated=days_ago(3), created=days_ago(9)),
            norm(key="PROJ-2", priority="Blocker", updated=days_ago(1), created=days_ago(5)),
            norm(key="PROJ-3", priority="Trivial", updated=days_ago(2), created=days_ago(7)),
            norm(key="PROJ-4", priority="Major", updated=days_ago(5), created=days_ago(1)),
            norm(key="PROJ-5", priority="Critical", updated=days_ago(4), created=days_ago(3)),
        ]

    def test_tier_hoist_every_mode(self):
        pins = {"current": ["PROJ-3"], "pinned": ["PROJ-1"], "watched": []}
        for mode in jira.JIRA_SORT_MODES:
            board = jira.build_board(self.issues, self.config, pins=pins, sort_mode=mode)
            keys = board_keys(board, "progress")
            self.assertEqual(keys[:2], ["PROJ-3", "PROJ-1"], mode)
            self.assertEqual(sorted(keys[2:]), ["PROJ-2", "PROJ-4", "PROJ-5"], mode)

    def test_rank_is_input_order(self):
        board = jira.build_board(self.issues, self.config)
        self.assertEqual(board_keys(board, "progress"), ["PROJ-%d" % i for i in range(1, 6)])

    def test_priority_order_and_stable_ties(self):
        issues = self.issues + [
            norm(key="PROJ-6", priority="Standard"), norm(key="PROJ-7", priority="Major"),
            norm(key="PROJ-8", priority="Mystery"),
        ]
        board = jira.build_board(issues, self.config, sort_mode="priority")
        self.assertEqual(board_keys(board, "progress"), [
            "PROJ-2", "PROJ-5", "PROJ-4", "PROJ-7", "PROJ-6", "PROJ-8", "PROJ-1", "PROJ-3",
        ])

    def test_updated_and_created_newest_first_none_last(self):
        cards = [dict(i) for i in self.issues]
        cards.append({"key": "NONE-1", "updated": None, "created": None, "tier": 0})
        by_updated = [c["key"] for c in jira.sort_cards(cards, "updated")]
        self.assertEqual(by_updated, ["PROJ-2", "PROJ-3", "PROJ-1", "PROJ-5", "PROJ-4", "NONE-1"])
        by_created = [c["key"] for c in jira.sort_cards(cards, "created")]
        self.assertEqual(by_created, ["PROJ-4", "PROJ-5", "PROJ-2", "PROJ-3", "PROJ-1", "NONE-1"])

    def test_unknown_mode_is_rank_and_input_untouched(self):
        cards = [dict(i, tier=0) for i in self.issues]
        before = [c["key"] for c in cards]
        self.assertEqual([c["key"] for c in jira.sort_cards(cards, "bogus")], before)
        self.assertEqual([c["key"] for c in cards], before)

    def test_pref_readers(self):
        self.assertEqual(jira.jira_sort_mode({"jira_sort": "bogus"}), "rank")
        self.assertEqual(jira.jira_sort_mode({"jira_sort": "updated"}), "updated")
        self.assertEqual(jira.jira_sort_mode(), "rank")
        self.assertEqual(jira.jira_card_lines_pref({"jira_card_lines": 3}), 2)
        self.assertEqual(jira.jira_card_lines_pref({"jira_card_lines": 7}), 2)
        self.assertEqual(jira.jira_card_lines_pref({"jira_card_lines": True}), 2)
        self.assertTrue(jira.jira_hide_empty())
        self.assertFalse(jira.jira_hide_empty({"jira_hide_empty_columns": False}))
        self.assertEqual(jira.jira_stale_days({"jira_stale_days": 9}), 9)
        with mock.patch.dict(os.environ, {"CB_AGENTS_JIRA_STALE_DAYS": "7"}):
            self.assertEqual(jira.jira_stale_days({}), 7)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CB_AGENTS_JIRA_STALE_DAYS", None)
            self.assertEqual(jira.jira_stale_days(), 5)


class CollapsedTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()
        self.issues = [norm(key="PROJ-1"), norm(key="PROJ-2", status="Done", status_category="done")]

    def test_collapsed_flag_keeps_cards(self):
        board = jira.build_board(self.issues, self.config, collapsed={"progress"})
        flags = {c["id"]: c["collapsed"] for c in board["columns"]}
        self.assertEqual(flags, {"progress": True, "done": False})
        self.assertEqual(board_keys(board, "progress"), ["PROJ-1"])

    def test_empty_collapsed_column_survives_hide_empty(self):
        board = jira.build_board(self.issues, self.config, collapsed={"review"})
        ids = [c["id"] for c in board["columns"]]
        self.assertIn("review", ids)
        review = next(c for c in board["columns"] if c["id"] == "review")
        self.assertEqual((review["cards"], review["collapsed"]), ([], True))
        self.assertNotIn("blocked", ids)

    def test_user_hidden_column_still_dropped(self):
        board = jira.build_board(self.issues, self.config, hidden={"progress"}, collapsed={"progress"})
        self.assertNotIn("progress", [c["id"] for c in board["columns"]])


class FilterTokenTests(unittest.TestCase):
    def card(self, **kwargs):
        defaults = dict(key="PROJ-9", summary="Retry flow", issue_type="Sub-task", priority="Major",
                        labels=["Backend"], assignee=ME, feature_flag="pay.retry-flag",
                        sprint=[{"id": 1, "name": "PROJ 2026-20", "state": "active"}])
        defaults.update(kwargs)
        card = dict(norm(**defaults))
        card.update({"col": "progress", "tier": 0, "ghost": None, "links": None})
        return card

    def check(self, card, query, expected, **kwargs):
        self.assertEqual(jira.filter_matches(card, query, **kwargs), expected, query)

    def test_type_and_prefix_form(self):
        card = self.card()
        self.check(card, "type:sub-task", True)
        self.check(card, "type:SUB", True)
        self.check(card, "type:bug", False)
        self.check(card, "-type:bug", True)
        self.check(card, "-type:sub", False)

    def test_priority(self):
        card = self.card()
        self.check(card, "pri:maj", True)
        self.check(card, "pri:Major", True)
        self.check(card, "pri:minor", False)

    def test_label_exact_case_insensitive(self):
        card = self.card()
        self.check(card, "label:backend", True)
        self.check(card, "label:back", False)
        self.check(card, "-label:backend", False)

    def test_project(self):
        card = self.card()
        self.check(card, "proj:proj", True)
        self.check(card, "proj:SEC", False)
        self.check(card, "proj:PAY", False)

    def test_sprint_tokens(self):
        card = self.card()
        self.check(card, "sprint:active", True)
        self.check(card, "sprint:future", False)
        self.check(card, "sprint:none", False)
        self.check(card, "sprint:2026-20", True)
        self.check(card, "sprint:nope", False)
        self.check(card, 'sprint:"PROJ 2026-20"', True)
        self.check(card, 'sprint:"PROJ 2027"', False)
        future = self.card(sprint=[{"id": 2, "name": "Next", "state": "future"}])
        self.check(future, "sprint:future", True)
        self.check(future, "sprint:active", False)
        bare = self.card(sprint=None)
        self.check(bare, "sprint:none", True)
        self.check(bare, "sprint:active", False)
        self.check(bare, "sprint:Next", False)

    def test_pr_and_job(self):
        card = self.card()
        self.check(card, "pr:none", True)
        self.check(card, "pr:any", False)
        self.check(card, "job:none", True)
        self.check(card, "job:any", False)
        card["links"] = {"prs": [("MC#1", "u")], "jobs": 2}
        self.check(card, "pr:any", True)
        self.check(card, "pr:none", False)
        self.check(card, "job:any", True)
        self.check(card, "job:none", False)
        self.check(card, "-pr:any", False)

    def test_flag(self):
        card = self.card()
        self.check(card, "flag:any", True)
        self.check(card, "flag:none", False)
        self.check(card, "flag:retry", True)
        self.check(card, "flag:other", False)
        plain = self.card(feature_flag="")
        self.check(plain, "flag:none", True)
        self.check(plain, "flag:any", False)
        self.check(plain, "flag:retry", False)

    def test_is_tokens(self):
        card = self.card()
        self.check(card, "is:mine", True, identity=dict(ME))
        self.check(card, "is:mine", False, identity={"accountId": "other"})
        self.check(card, "is:mine", False)
        self.check(card, "is:watched", True, watched={"PROJ-9"})
        self.check(card, "is:watched", False, watched={"PROJ-1"})
        self.check(card, "is:ghost", False)
        card["ghost"] = {"reason": "resolved"}
        self.check(card, "is:ghost", True)
        self.check(card, "is:all", True)
        self.check(card, "-is:ghost", False)

    def test_unknown_prefix_is_a_word(self):
        card = self.card(summary="see jira:link and foo:bar")
        self.check(card, "foo:bar", True)
        self.check(card, "jira:", True)
        self.check(card, "zzz:bar", False)
        self.check(card, "-foo:bar", False)
        self.check(card, "type:", True)

    def test_combinations_and_free_text(self):
        card = self.card()
        self.check(card, "proj:PROJ sprint:active -label:x", True)
        self.check(card, "proj:PROJ sprint:active -label:backend", False)
        self.check(card, "retry proj:PROJ", True)
        self.check(card, "nothing proj:PROJ", False)
        self.check(card, "retry -type:bug pri:maj", True)

    def test_parse_filter(self):
        self.assertEqual(
            jira.parse_filter('a -b type:Bug sprint:"PROJ 20"'),
            [(False, None, "a"), (True, None, "b"), (False, "type", "Bug"),
             (False, "sprint", "PROJ 20")],
        )
        self.assertEqual(jira.parse_filter("- -type:x"), [(True, "type", "x")])
        self.assertEqual(jira.parse_filter('sprint:"unbalanced x'), [(False, "sprint", "unbalanced x")])
        self.assertEqual(jira.parse_filter(""), [])

    def test_preset_helpers(self):
        search = 'foo proj:PROJ sprint:"A B" type:Bug is:mine -type:x'
        self.assertEqual(jira.preset_tokens(search), 'proj:PROJ sprint:"A B" type:Bug is:mine')
        self.assertEqual(jira.strip_prefix(search, "sprint:"), "foo proj:PROJ type:Bug is:mine -type:x")
        self.assertEqual(jira.set_token(search, "proj:SEC"),
                         'foo sprint:"A B" type:Bug is:mine -type:x proj:SEC')
        self.assertEqual(jira.set_token("foo", "type:Bug"), "foo type:Bug")
        self.assertEqual(jira.set_token("foo is:mine", "is:all"), "foo")
        self.assertEqual(jira.clear_presets(search), "foo -type:x")

    def test_preset_sections(self):
        issues = [
            norm(key="PROJ-1", project="PROJ", issue_type="Bug", assignee=ME,
                 sprint=[{"id": 1, "name": "PROJ 2026-20", "state": "active"}]),
            norm(key="PROJ-2", project="PROJ", issue_type="Bug", assignee=person()),
            norm(key="SEC-3", project="SEC", issue_type="Task", assignee=ME,
                 sprint=[{"id": 2, "name": "Alpha", "state": "future"}]),
        ]
        sections = jira.preset_sections(
            {i["key"]: i for i in issues}, {"watched": ["SEC-3"]}, {"PROJ-2": {}}, dict(ME))
        self.assertEqual([t for t, _ in sections], ["Project", "Sprint", "Type", "Scope"])
        rows = dict(sections)
        self.assertEqual(rows["Project"], [("proj:PROJ", "PROJ", 2), ("proj:SEC", "SEC", 1)])
        self.assertEqual(rows["Sprint"], [
            ("sprint:active", "active", 1), ("sprint:future", "future", 1), ("sprint:none", "none", 1),
            ("sprint:Alpha", "Alpha", 1), ('sprint:"PROJ 2026-20"', "PROJ 2026-20", 1),
        ])
        self.assertEqual(rows["Type"], [("type:Bug", "Bug", 2), ("type:Task", "Task", 1)])
        self.assertEqual(rows["Scope"], [
            ("is:mine", "mine", 2), ("is:watched", "watched", 1), ("is:ghost", "ghosts", 1),
            ("is:all", "all", 3),
        ])

    def test_preset_sections_empty_keeps_fixed_rows(self):
        rows = dict(jira.preset_sections([], {}, {}, None))
        self.assertEqual(rows["Project"], [])
        self.assertEqual([r[0] for r in rows["Sprint"]], ["sprint:active", "sprint:future", "sprint:none"])
        self.assertEqual([r[2] for r in rows["Scope"]], [0, 0, 0, 0])

    def test_build_board_applies_tokens(self):
        config = jira.default_columns_config()
        issues = [norm(key="PROJ-1", assignee=ME), norm(key="PROJ-2", assignee=person())]
        board = jira.build_board(issues, config, filter_query="is:mine", identity=dict(ME))
        self.assertEqual((board["total"], board_keys(board, "progress")), (1, ["PROJ-1"]))
        board = jira.build_board(issues, config, filter_query="is:watched",
                                 pins={"watched": ["PROJ-2"]})
        self.assertEqual(board_keys(board, "progress"), ["PROJ-2"])
        board = jira.build_board(issues, config, filter_query="is:ghost",
                                 ghosts={"PROJ-2": {"reason": "resolved", "to": "", "at": ""}})
        self.assertEqual(board_keys(board, "progress"), ["PROJ-2"])
        board = jira.build_board(issues, config, filter_query="pr:any",
                                 links={"PROJ-1": {"prs": [("MC#1", "u")], "jobs": 0}})
        self.assertEqual(board_keys(board, "progress"), ["PROJ-1"])


class ToneTests(unittest.TestCase):
    def card(self, **overrides):
        overrides.setdefault("updated", days_ago(3))
        return list_card(**overrides)

    def segs(self, card, width=120, **kwargs):
        return row_text(card, width, **kwargs)[1]

    def tone_of(self, line, text):
        for seg_text, tone in line:
            if text in seg_text:
                return tone
        self.fail("%r not in %r" % (text, line))

    def test_key_tone_per_priority(self):
        expected = {"Blocker": "key.urgent", "Critical": "key.urgent", "Major": "key.major",
                    "Standard": "", "Minor": "key.low", "Trivial": "key.low", "Mystery": ""}
        for priority, tone in expected.items():
            line = self.segs(self.card(priority=priority))
            self.assertEqual(self.tone_of(line, "PROJ-17456"), tone, priority)

    def test_ghost_row_is_ghost_throughout(self):
        ghost = {"reason": "reassigned", "to": "Jane Doe", "at": ""}
        line = self.segs(self.card(ghost=ghost))
        for text in ("PROJ-17456", "✹", "↷ Jane", "!", "3d"):
            self.assertEqual(self.tone_of(line, text), "ghost", text)

    def test_priority_mark_tones(self):
        for priority, mark, tone in (("Blocker", "!!!", "key.urgent"), ("Critical", "!!", "key.urgent"),
                                     ("Major", "!", "key.major")):
            line = self.segs(self.card(priority=priority))
            self.assertEqual(self.tone_of(line, mark), tone, priority)
        text, _ = row_text(self.card(priority="Minor"), 120)
        self.assertNotIn("!", text)

    def test_flag_is_blocked(self):
        for col in ("blocked", "progress"):
            line = self.segs(self.card(flagged=True, col=col))
            self.assertEqual(self.tone_of(line, "⚑"), "blocked")

    def test_stale_marker(self):
        def text(**kw):
            card = self.card(**{k: v for k, v in kw.items() if k != "stale_days"})
            extra = {"stale_days": kw["stale_days"]} if "stale_days" in kw else {}
            return row_text(card, 120, **extra)[0]
        self.assertNotIn("◷", text(updated=jira.iso_utc(NOW - 4.9 * 86400)))
        self.assertIn("◷", text(updated=jira.iso_utc(NOW - 5.1 * 86400)))
        self.assertIn("◷", text(updated=jira.iso_utc(NOW - 5.1 * 86400), col="review"))
        self.assertNotIn("◷", text(updated=days_ago(30), col="blocked"))
        self.assertNotIn("◷", text(updated=days_ago(30), col="done"))
        self.assertNotIn("◷", text(updated=days_ago(30), stale_days=0))
        self.assertNotIn("◷", text(updated=days_ago(8), stale_days=10))
        self.assertEqual(self.tone_of(self.segs(self.card(updated=days_ago(6))), "◷6d"), "age.stale")

    def test_is_stale(self):
        card = self.card(updated=days_ago(6))
        self.assertTrue(jira.is_stale(card, NOW, 5))
        self.assertFalse(jira.is_stale(card, NOW, 0))
        self.assertFalse(jira.is_stale(dict(card, col="other"), NOW, 5))
        self.assertFalse(jira.is_stale(dict(card, updated=None), NOW, 5))

    def test_age_tone(self):
        self.assertEqual(jira.age_tone(days_ago(1), NOW, False), "age.fresh")
        self.assertEqual(jira.age_tone(days_ago(3), NOW, False), "")
        self.assertEqual(jira.age_tone(days_ago(8), NOW, False), "age.old")
        self.assertEqual(jira.age_tone(days_ago(8), NOW, True), "age.stale")
        self.assertEqual(jira.age_tone(None, NOW, False), "")
        self.assertEqual(self.tone_of(self.segs(self.card(updated=days_ago(8))), "8d"), "age.stale")
        self.assertEqual(self.tone_of(self.segs(self.card(updated=days_ago(8), col="done")), "8d"), "age.old")

    def test_pr_and_job_tones(self):
        for glyph, tone in (("✓", "ci.pass"), ("✗", "ci.fail"), ("●", "ci.pending"), ("⇡", "ci.merged"), ("", "")):
            label = "MC#2674%sA" % glyph
            line = self.segs(self.card(links={"prs": [(label, "u")], "jobs": 0}))
            self.assertEqual(self.tone_of(line, label), tone, glyph)
        line = self.segs(self.card(links={"prs": [], "jobs": 2, "blocked": 1}))
        self.assertEqual(self.tone_of(line, "⚙2!"), "blocked")
        line = self.segs(self.card(links={"prs": [], "jobs": 2, "blocked": 0}))
        self.assertEqual(self.tone_of(line, "⚙2"), "")

    def test_header_tones(self):
        group = jira.Group("progress", "progress", "In Progress", [1], False, ("1 stale",), 0)
        line = jira.header_segments(group, 60)
        self.assertEqual(self.tone_of(line, "In Progress"), "emphasis")
        self.assertEqual(self.tone_of(line, "1 stale"), "muted")

    def test_adjacent_segments_have_distinct_tones(self):
        card = kitchen_card(ghost={"reason": "reassigned", "to": "Jane Doe", "at": ""})
        for width in (45, 60, 80, 120):
            segs = row_text(card, width)[1]
            for a, b in zip(segs, segs[1:]):
                self.assertNotEqual(a[1], b[1])


class SemanticToneTests(unittest.TestCase):
    def test_every_token_has_an_ansi_entry_and_colourless_ones_are_hueless(self):
        import re
        for token, style in jira.JIRA_TONES.items():
            self.assertIn(token, jira.TONE_ANSI)
            if style.color is None:
                self.assertIsNone(re.search(r"3[0-7]", jira.ansi("x", token)), token)
        self.assertEqual(jira.TONE_ANSI["key.urgent"], "1;31")
        self.assertEqual(jira.TONE_ANSI["ghost"], "2")

    def test_cues_survive_without_tones(self):
        cases = (
            (kitchen_card(links={"prs": [("MC#1✗A", "u")], "jobs": 1, "blocked": 1}), ("◷", "!!!", "✹", "✗", "⚙1!")),
            (list_card(col="blocked", flagged=True), ("⚑",)),
            (list_card(ghost={"reason": "reassigned", "to": "Jane", "at": ""}), ("↷",)),
            (list_card(watched=True, mine=False, assignee=person("Jane Doe")), ("@",)),
        )
        for card, cues in cases:
            text, _ = row_text(card, 80)
            for cue in cues:
                self.assertIn(cue, text, (card["key"], cue))

    def test_all_emitted_tones_are_tokens(self):
        allowed = set(jira.JIRA_TONES) | {""}
        cards = [
            kitchen_card(), list_card(), list_card(col="blocked", flagged=True, status="In Review"),
            list_card(ghost={"reason": "reassigned", "to": "Jane", "at": ""}),
            list_card(watched=True, mine=False, assignee=person("Jane Doe")),
            list_card(col="review", priority="Minor", links={"prs": [("MC#1⇡A", "u")], "jobs": 0}),
            list_card(priority="Critical", updated=days_ago(9)),
        ]
        for width in (40, 60, 80, 120, 200):
            layout = jira.row_layout(width, 9)
            for card in cards:
                for wrap in (False, True):
                    segs = jira.row_segments(ticket_row(card), layout, True, NOW, wrap=wrap)
                    self.assertLessEqual({t for _x, t in segs}, allowed, (width, card["key"]))
                self.assertLessEqual(
                    {t for _x, t in jira.line2_segments(kitchen_card(sprint={"name": "S"}, labels=["a"]), layout, "rest")},
                    allowed)
            group = jira.Group("progress", "progress", "In Progress", [1], True, ("1 stale",), 1)
            self.assertLessEqual({t for _x, t in jira.header_segments(group, width)}, allowed)
        for lines in (jira.render_wiki_lines("h2. T\n*b* {{m}} [a|u]\n----\n{code}x{code}", 40),
                      jira.render_wiki_lines("", 40)):
            for line in lines:
                self.assertLessEqual({t for _x, t in line}, allowed | {"underline"})

    def test_cell_width_follows_the_dash_rule(self):
        self.assertEqual(jira.cell_width("👁"), 1)
        self.assertEqual(jira.cell_width("🔥"), 2)
        self.assertEqual(jira.cell_width("✹"), 1)
        self.assertEqual(jira.cell_width("日"), 2)
        self.assertEqual(jira.cell_width("\n"), 0)

    def test_glyph_audit(self):
        for glyph in list(jira.ROW_TYPE_GLYPH.values()) + list("⚑◷⚙↷▸▾…●"):
            self.assertEqual(jira.cell_width(glyph), 1, glyph)
        for glyph in "🔥📌":
            self.assertEqual(jira.cell_width(glyph), 2, glyph)

    def test_no_eye_glyph_in_the_source(self):
        self.assertNotIn("👁", (SCRIPTS_DIR / "sb-agents-jira.py").read_text())


ANSI_RE = __import__("re").compile(r"\x1b\[[0-9;]*m")


class AnsiRenderTests(unittest.TestCase):
    def board(self, **kwargs):
        config = jira.default_columns_config()
        issues = [
            norm(key="PROJ-1", priority="Blocker", updated=days_ago(1)),
            norm(key="PROJ-2", priority="Major", updated=days_ago(9)),
            norm(key="PROJ-3", priority="Minor", updated=days_ago(3)),
        ]
        return jira.build_board(issues, config, now=NOW, **kwargs)

    def test_ansi_tones(self):
        text = plain_text(self.board(), ansi=True, stale_days=0, width=80)
        self.assertIn("\x1b[1;31mPROJ-1\x1b[0m", text)
        self.assertIn("\x1b[33mPROJ-2\x1b[0m", text)
        self.assertIn("\x1b[2mPROJ-3\x1b[0m", text)
        self.assertIn("\x1b[33m9d\x1b[0m", text)
        self.assertIn("\x1b[2m1d\x1b[0m", text)
        self.assertIn("\x1b[1;31m!!!\x1b[0m", text)
        self.assertIn("\x1b[33m!\x1b[0m", text)

    def test_stale_age_has_marker(self):
        text = plain_text(self.board(), ansi=True, width=80)
        self.assertIn("\x1b[1;31m◷9d\x1b[0m", text)
        self.assertIn("◷9d", plain_text(self.board(), width=80))
        self.assertNotIn("◷", plain_text(self.board(), stale_days=0, width=80))

    def test_pr_and_ghost_tones(self):
        board = self.board(links={"PROJ-1": {"prs": [("MC#1✓A", "u")], "jobs": 0}},
                           ghosts={"PROJ-2": {"reason": "reassigned", "to": "Jane Doe", "at": ""}})
        text = plain_text(board, ansi=True, width=80)
        self.assertIn("\x1b[32mMC#1✓A\x1b[0m", text)
        ghost = next(l for l in text.splitlines() if "PROJ-2" in l)
        self.assertIn("\x1b[2m", ghost)
        self.assertIn("↷ Jane", ghost)

    def test_osc8_inside_ansi(self):
        text = plain_text(self.board(), hyperlinks=True, ansi=True, width=80)
        link = "\x1b]8;;https://cloudbeds.atlassian.net/browse/PROJ-1\x1b\\PROJ-1\x1b]8;;\x1b\\"
        self.assertIn("\x1b[1;31m" + link + "\x1b[0m", text)

    def test_ansi_strips_to_the_plain_text(self):
        fresh = self.board()
        expected = plain_text(fresh, width=80)
        self.assertNotIn("\x1b", expected)
        self.assertEqual(ANSI_RE.sub("", plain_text(fresh, ansi=True, width=80)), expected)

    def test_ansi_helper(self):
        self.assertEqual(jira.ansi("x", "blocked"), "\x1b[31mx\x1b[0m")
        self.assertEqual(jira.ansi("x", ""), "x")
        self.assertEqual(jira.ansi("", "blocked"), "")
        self.assertEqual(jira.ansi("x", "nope"), "x")

    def test_group_facts_are_muted(self):
        text = plain_text(self.board(), ansi=True, width=80)
        self.assertIn("## In Progress (3)\x1b[2m  · 1 stale\x1b[0m", text)


class PinsFileTests(unittest.TestCase):
    def test_round_trip_with_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            pins = {"pinned": ["A-1"], "current": ["B-2"], "active": [], "watched": ["C-3"],
                    "seen": {"A-1": "2026-10-07T13:00:00Z"}}
            self.assertTrue(jira.save_jira_pins(tmp, pins))
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["jira-pins.json"])
            self.assertEqual(jira.load_jira_pins(tmp), pins)

    def test_seen_is_filtered_and_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "jira-pins.json").write_text(
                json.dumps({"pinned": ["A-1"], "seen": {"A-1": "x", "B-2": 5, "C-3": None}}))
            self.assertEqual(jira.load_jira_pins(tmp)["seen"], {"A-1": "x"})
            self.assertEqual(jira.load_jira_pins(tmp)["pinned"], ["A-1"])

    def test_save_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            self.assertFalse(jira.save_jira_pins(blocker / "sub", {"pinned": []}))

    def test_prune(self):
        cache = jira.fresh_cache()
        cache["issues"]["A-1"] = {"key": "A-1"}
        pins = {
            "pinned": ["A-1", "NEW-1", "OLD-1"], "current": ["OLD-1"], "watched": ["EDGE-1"],
            "seen": {
                "A-1": jira.iso_utc(NOW - 90 * 86400),
                "OLD-1": jira.iso_utc(NOW - 31 * 86400),
                "EDGE-1": jira.iso_utc(NOW - 29 * 86400),
                "GONE-1": jira.iso_utc(NOW - 1 * 86400),
            },
        }
        out, dropped = jira.prune_jira_pins(pins, cache, NOW)
        self.assertEqual(dropped, ["OLD-1"])
        self.assertEqual(out["pinned"], ["A-1", "NEW-1"])
        self.assertEqual(out["current"], [])
        self.assertEqual(out["watched"], ["EDGE-1"])
        self.assertEqual(out["seen"], {
            "A-1": jira.iso_utc(NOW), "NEW-1": jira.iso_utc(NOW),
            "EDGE-1": jira.iso_utc(NOW - 29 * 86400),
        })
        self.assertEqual(pins["current"], ["OLD-1"])

    def test_prune_no_pins(self):
        out, dropped = jira.prune_jira_pins({}, jira.fresh_cache(), NOW)
        self.assertEqual((dropped, out["seen"]), ([], {}))

    def test_pin_tier(self):
        pins = {"current": ["A-1"], "pinned": ["A-1", "B-2"], "watched": ["C-3"]}
        self.assertEqual([jira.pin_tier(pins, k) for k in ("A-1", "B-2", "C-3", "Z-9")], [2, 1, 0, 0])


class ColumnsFileTests(unittest.TestCase):
    def test_round_trip_after_status_edit(self):
        config = jira.default_columns_config()
        config["columns"][0]["statuses"] = jira.parse_status_list("Todo, Triage")
        config["blocked_by_flag"] = False
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "columns.json"
            self.assertTrue(jira.save_columns_config(config, path))
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["columns.json"])
            self.assertEqual(jira.load_columns_config(path), config)

    def test_default_round_trip_and_env_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "c.json"
            with mock.patch.dict(os.environ, {"CB_AGENTS_JIRA_COLUMNS": str(target)}):
                self.assertTrue(jira.save_columns_config(jira.default_columns_config()))
                self.assertEqual(jira.load_columns_config(), jira.default_columns_config())
            self.assertTrue(target.exists())

    def test_save_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            self.assertFalse(jira.save_columns_config(jira.default_columns_config(), blocker / "s" / "c.json"))

    def test_parse_status_list(self):
        self.assertEqual(jira.parse_status_list("In Progress, in progress ,  Code Review,"),
                         ["In Progress", "Code Review"])
        self.assertEqual(jira.parse_status_list(""), [])
        self.assertEqual(jira.parse_status_list(" , ,"), [])


class JiraGroupsFileTests(unittest.TestCase):
    def write(self, tmp, data):
        (Path(tmp) / "jira-groups.json").write_text(
            data if isinstance(data, str) else json.dumps(data))

    def test_load_missing_corrupt_and_non_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(jira.load_jira_groups(tmp), [])
            self.write(tmp, "{not json")
            self.assertEqual(jira.load_jira_groups(tmp), [])
            self.write(tmp, {"id": "a", "name": "n", "keys": []})
            self.assertEqual(jira.load_jira_groups(tmp), [])

    def test_load_drops_invalid_entries_and_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, [
                "junk", {"id": "a1", "name": "Ok", "keys": ["A-1", 5, "A-1", "A-2"]},
                {"id": "", "name": "No id", "keys": []}, {"id": "b2", "name": "", "keys": []},
                {"id": "c3", "name": "No keys list", "keys": "A-9"},
                {"id": 7, "name": "Int id", "keys": []},
            ])
            groups = jira.load_jira_groups(tmp)
            self.assertEqual([(g["id"], g["keys"]) for g in groups], [("a1", ["A-1", "A-2"])])

    def test_duplicate_key_stays_in_first_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, [
                {"id": "a1", "name": "One", "keys": ["A-1", "A-2"]},
                {"id": "b2", "name": "Two", "keys": ["A-2", "A-3"]},
            ])
            groups = jira.load_jira_groups(tmp)
            self.assertEqual([g["keys"] for g in groups], [["A-1", "A-2"], ["A-3"]])
            self.assertEqual(jira.jira_group_of(groups)["A-2"]["id"], "a1")

    def test_save_round_trip_and_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            groups = [jira.new_jira_group("Focus", ["A-1", "A-2"], now=NOW)]
            self.assertTrue(jira.save_jira_groups(tmp, groups))
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["jira-groups.json"])
            self.assertEqual(jira.load_jira_groups(tmp), groups)
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            self.assertFalse(jira.save_jira_groups(blocker / "sub", groups))

    def test_new_group_shape(self):
        group = jira.new_jira_group("Focus", ["A-2", "A-1", "A-2"], now=NOW)
        self.assertRegex(group["id"], r"^[0-9a-f]{8}$")
        self.assertEqual(group["created"], "2026-10-07T13:00:00Z")
        self.assertEqual((group["name"], group["keys"]), ("Focus", ["A-2", "A-1"]))
        self.assertNotEqual(group["id"], jira.new_jira_group("Focus", [])["id"])

    def test_prune_empty(self):
        groups = [{"id": "a", "name": "A", "keys": ["X-1"]}, {"id": "b", "name": "B", "keys": []}]
        kept, dropped = jira.prune_empty_jira_groups(groups)
        self.assertEqual(([g["id"] for g in kept], dropped), (["a"], ["b"]))


def visible_segments(card, width):
    return [seg for seg in jira.summary_split(card, width).segments if seg[0].strip()]


class JiraGroupsBoardTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()
        self.issues = [norm(key="PROJ-%d" % i, summary="Summary %d" % i) for i in range(1, 6)]
        self.groups = [
            {"id": "b2", "name": "beta", "keys": ["PROJ-4"]},
            {"id": "a1", "name": "Alpha", "keys": ["PROJ-2", "PROJ-5"]},
        ]

    def keys(self, **kwargs):
        board = jira.build_board(self.issues, self.config, groups=self.groups, **kwargs)
        return board, board_keys(board, "progress")

    def test_cards_carry_group_fields(self):
        board, _ = self.keys()
        cards = {c["key"]: c for c in next(c for c in board["columns"]
                                           if c["id"] == "progress")["cards"]}
        self.assertEqual((cards["PROJ-2"]["group"], cards["PROJ-2"]["group_id"]), ("Alpha", "a1"))
        self.assertEqual((cards["PROJ-4"]["group"], cards["PROJ-4"]["group_id"]), ("beta", "b2"))
        self.assertEqual((cards["PROJ-1"]["group"], cards["PROJ-1"]["group_id"]), ("", ""))

    def test_group_sort_clusters_a_to_z_ungrouped_last_rank_kept(self):
        _, keys = self.keys(sort_mode="group")
        self.assertEqual(keys, ["PROJ-2", "PROJ-5", "PROJ-4", "PROJ-1", "PROJ-3"])

    def test_group_sort_tier_outranks_group(self):
        pins = {"current": ["PROJ-3"], "pinned": ["PROJ-4"], "watched": []}
        _, keys = self.keys(sort_mode="group", pins=pins)
        self.assertEqual(keys, ["PROJ-3", "PROJ-4", "PROJ-2", "PROJ-5", "PROJ-1"])

    def sections(self, board):
        return jira.build_groups(board, NOW, 5)

    def test_group_mode_emits_ticket_group_sections_first(self):
        board, _ = self.keys(sort_mode="group")
        sections = self.sections(board)
        self.assertEqual([s.id for s in sections[:2]], ["group/a1", "group/b2"])
        self.assertEqual([s.title for s in sections[:2]], ["▣ Alpha", "▣ beta"])
        by_id = {s.id: [c["key"] for c in s.cards] for s in sections}
        self.assertEqual(by_id["group/a1"], ["PROJ-2", "PROJ-5"])
        self.assertEqual(by_id["progress"], ["PROJ-1", "PROJ-3"])
        self.assertEqual(board_keys(board, "progress"),
                         ["PROJ-2", "PROJ-5", "PROJ-4", "PROJ-1", "PROJ-3"])
        for mode in ("rank", "priority", "updated", "created"):
            other, _ = self.keys(sort_mode=mode)
            self.assertEqual(other["ticket_groups"], [])
            self.assertFalse([s for s in self.sections(other) if s.id.startswith("group/")])

    def test_group_section_spans_statuses_and_hoists_tier(self):
        self.issues[4] = norm(key="PROJ-5", status="In Review")
        pins = {"current": ["PROJ-5"], "pinned": [], "watched": []}
        board, _ = self.keys(sort_mode="group", pins=pins)
        by_id = {s.id: [c["key"] for c in s.cards] for s in self.sections(board)}
        self.assertEqual(by_id["group/a1"], ["PROJ-5", "PROJ-2"])
        self.assertNotIn("review", by_id)
        self.assertEqual(board_keys(board, "review"), ["PROJ-5"])

    def test_group_section_cards_show_status_not_tag(self):
        board, _ = self.keys(sort_mode="group")
        card = board["ticket_groups"][0]["cards"][0]
        segments = jira.summary_split(card, 80).segments
        self.assertIn((" · In Progress", "muted"), segments)
        self.assertFalse([t for t, _ in segments if "▣" in t])
        plain = dict(card, in_group_section=False, group="")
        self.assertEqual(jira._summary_need(card) - jira._summary_need(plain),
                         jira.text_width(" · In Progress"))

    def test_group_section_folds_via_collapsed(self):
        pins = {"current": ["PROJ-2"], "pinned": [], "watched": []}
        board, _ = self.keys(sort_mode="group", collapsed={"group/a1"}, pins=pins)
        section = self.sections(board)[0]
        self.assertEqual(section.id, "group/a1")
        self.assertTrue(section.folded)
        self.assertEqual(section.tier_count, 1)

    def test_filter_tokens(self):
        def hit(query):
            board, _ = self.keys(filter_query=query)
            return sorted(c["key"] for col in board["columns"] for c in col["cards"])

        self.assertEqual(hit("group:none"), ["PROJ-1", "PROJ-3"])
        self.assertEqual(hit("group:any"), ["PROJ-2", "PROJ-4", "PROJ-5"])
        self.assertEqual(hit("group:ALP"), ["PROJ-2", "PROJ-5"])
        self.assertEqual(hit("-group:any"), ["PROJ-1", "PROJ-3"])
        self.assertTrue(jira.filter_matches({"group": "Focus"}, "group:foc"))
        self.assertFalse(jira.filter_matches({"group": ""}, "group:foc"))

    def test_summary_tag_and_truncation(self):
        card = list_card(group="Focus", group_id="x")
        self.assertEqual(visible_segments(card, 60)[-1], (" ▣ Focus", "muted"))
        long = list_card(group="A very long group name indeed")
        segments = visible_segments(long, 80)
        self.assertEqual(segments[-1][0], " ▣ " + jira._truncate_cells(long["group"], 16)[0])
        self.assertEqual(jira.text_width(segments[-1][0]), 3 + 16)

    def test_tag_follows_watch_segment_and_survives_narrow_width(self):
        card = list_card(group="Focus", watched=True, mine=False)
        texts = [t for t, _ in visible_segments(card, 40)]
        self.assertEqual(texts[-1], " ▣ Focus")
        self.assertTrue(texts[-2].startswith(" @"))
        self.assertEqual(visible_segments(list_card(group="Focus"), 12)[-1][0], " ▣ Focus")

    def test_summary_need_includes_tag(self):
        plain = list_card()
        grouped = list_card(group="Focus")
        self.assertEqual(jira._summary_need(grouped) - jira._summary_need(plain),
                         jira.text_width(" ▣ Focus"))


class StateGroupsTests(unittest.TestCase):
    def test_state_keeps_groups(self):
        groups = [{"id": "a", "name": "A", "keys": ["X-1"]}]
        state = jira.JiraState(cache={}, columns=[], groups=groups)
        self.assertEqual(state.groups, groups)
        self.assertEqual(jira.JiraState(cache={}, columns=[]).groups, [])


if __name__ == "__main__":
    unittest.main()
