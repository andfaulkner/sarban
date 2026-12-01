#!/usr/bin/env python3
"""Unit tests for the saved views data layer (scripts/sb-agents-views.py).

Uses temp files only; never touches ~/.claude.

Run directly:  python3 tests/sb-agents/test_views.py
"""

import datetime
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "views_data", SCRIPTS_DIR / "sb-agents-views.py"
)
vw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vw)

HIDEABLE = ["done", "icon", "mem", "group"]
SORTS = ["date", "name", "group", "manual"]
GROUPS = ["none", "chain", "state"]
T0 = datetime.datetime(2026, 11, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)


def settings(**over):
    base = {
        "hidden_columns": ["mem"], "sort_mode": "name", "group_mode": "chain",
        "hide_done": True, "prioritize": True, "flat_view": False,
        "group_clustering": True, "only_chains": False, "only_groups": False, "only_queues": False,
    }
    base.update(over)
    return base


class ViewsTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "views.json"


class TestLoad(ViewsTestBase):
    def test_missing_file_is_empty(self):
        self.assertEqual(vw.load_views(self.path), [])

    def test_empty_file_is_empty(self):
        self.path.write_text("")
        self.assertEqual(vw.load_views(self.path), [])

    def test_corrupt_file_is_empty(self):
        self.path.write_text("{not json")
        self.assertEqual(vw.load_views(self.path), [])

    def test_wrong_shape_is_empty(self):
        for text in ("[]", '{"views": "x"}', '{"version": 1}', "null"):
            self.path.write_text(text)
            self.assertEqual(vw.load_views(self.path), [], text)

    def test_bad_entries_are_skipped(self):
        good = {"name": "Good", "saved_at": "x", "settings": {}}
        self.path.write_text(json.dumps({"views": [
            3, {"name": "", "settings": {}}, {"name": "NoSettings"},
            {"name": "x" * 41, "settings": {}}, good,
            {"name": "good", "settings": {"dup": 1}},
        ]}))
        views = vw.load_views(self.path)
        self.assertEqual([v["name"] for v in views], ["Good"])
        self.assertEqual(views[0]["settings"], {})

    def test_env_override(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_VIEWS": str(self.path)}):
            self.assertEqual(vw.views_path(), self.path)
            vw.save_view("A", settings(), now=T0)
        self.assertTrue(self.path.exists())
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SB_AGENTS_VIEWS", None)
            self.assertEqual(vw.views_path(), vw.DEFAULT_PATH)


class TestSave(ViewsTestBase):
    def test_save_then_load(self):
        entry = vw.save_view("  My   view ", settings(), self.path, now=T0)
        self.assertEqual(entry["name"], "My view")
        self.assertEqual(entry["saved_at"], "2026-11-29T12:00:00Z")
        views = vw.load_views(self.path)
        self.assertEqual(views, [entry])
        self.assertEqual(views[0]["settings"], settings())

    def test_overwrite_keeps_one_entry_and_position(self):
        vw.save_view("One", settings(), self.path, now=T0)
        vw.save_view("Two", settings(), self.path, now=T0)
        vw.save_view("one", settings(sort_mode="date"), self.path, now=T0)
        views = vw.load_views(self.path)
        self.assertEqual([v["name"] for v in views], ["one", "Two"])
        self.assertEqual(views[0]["settings"]["sort_mode"], "date")

    def test_find_is_case_insensitive_and_trimmed(self):
        vw.save_view("Work Day", settings(), self.path, now=T0)
        views = vw.load_views(self.path)
        self.assertEqual(vw.find_view(views, "  work   DAY ")["name"], "Work Day")
        self.assertIsNone(vw.find_view(views, "other"))
        self.assertIsNone(vw.find_view(views, ""))

    def test_name_rules(self):
        self.assertEqual(vw.clean_name("  a  b "), "a b")
        self.assertEqual(vw.clean_name("x" * 40), "x" * 40)
        for bad in ("", "   ", "x" * 41, None, 5):
            self.assertIsNone(vw.clean_name(bad), repr(bad))
            with self.assertRaises(ValueError):
                vw.save_view(bad, settings(), self.path)
        self.assertFalse(self.path.exists())

    def test_atomic_write_leaves_no_temp_file(self):
        vw.save_view("A", settings(), self.path, now=T0)
        vw.save_view("B", settings(), self.path, now=T0)
        self.assertEqual(os.listdir(self.tmp.name), ["views.json"])

    def test_failed_write_leaves_old_file_and_no_temp(self):
        vw.save_view("A", settings(), self.path, now=T0)
        before = self.path.read_text()
        with mock.patch.object(vw.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                vw.save_view("B", settings(), self.path, now=T0)
        self.assertEqual(self.path.read_text(), before)
        self.assertEqual(os.listdir(self.tmp.name), ["views.json"])

    def test_creates_parent_directory(self):
        nested = Path(self.tmp.name) / "a" / "b" / "views.json"
        vw.save_view("A", settings(), nested, now=T0)
        self.assertEqual(len(vw.load_views(nested)), 1)

    def test_delete(self):
        vw.save_view("A", settings(), self.path, now=T0)
        vw.save_view("B", settings(), self.path, now=T0)
        self.assertTrue(vw.delete_view(" a ", self.path))
        self.assertFalse(vw.delete_view("a", self.path))
        self.assertEqual([v["name"] for v in vw.load_views(self.path)], ["B"])


class TestSettings(unittest.TestCase):
    def test_snapshot_from_prefs(self):
        snap = vw.snapshot_settings({
            "hidden_columns": ["mem", "done", "mem", 4], "sort_mode": "age",
            "group_mode": "pr", "hide_done": True, "other": 1,
        })
        self.assertEqual(snap, {
            "hidden_columns": ["done", "mem"], "sort_mode": "age", "group_mode": "pr",
            "hide_done": True, "prioritize": True, "flat_view": False,
            "group_clustering": True, "only_chains": False, "only_groups": False, "only_queues": False,
        })
        self.assertEqual(set(snap), set(vw.SETTING_KEYS))

    def test_snapshot_of_junk(self):
        snap = vw.snapshot_settings(None)
        self.assertEqual(snap["hidden_columns"], [])
        self.assertIsNone(snap["sort_mode"])
        self.assertFalse(snap["hide_done"])

    def clean(self, s):
        return vw.sanitize_settings(s, HIDEABLE, SORTS, GROUPS)

    def test_sanitize_keeps_valid(self):
        s = settings(hidden_columns=["mem", "icon"])
        self.assertEqual(self.clean(s), settings(hidden_columns=["icon", "mem"]))

    def test_sanitize_drops_unknown_columns_and_modes(self):
        out = self.clean(settings(hidden_columns=["mem", "gone", 3, "mem"],
                                  sort_mode="vanished", group_mode="nope"))
        self.assertEqual(out["hidden_columns"], ["mem"])
        self.assertEqual(out["sort_mode"], "date")
        self.assertEqual(out["group_mode"], "none")

    def test_sanitize_bad_types_take_defaults(self):
        out = self.clean({"hidden_columns": "mem", "hide_done": "yes",
                          "flat_view": 1, "group_clustering": None})
        self.assertEqual(out, {
            "hidden_columns": [], "sort_mode": "date", "group_mode": "none",
            "hide_done": False, "prioritize": True, "flat_view": False,
            "group_clustering": True, "only_chains": False, "only_groups": False, "only_queues": False,
        })
        self.assertEqual(self.clean(None)["sort_mode"], "date")

    def test_sort_group_needs_a_group_column(self):
        self.assertEqual(self.clean(settings(sort_mode="group"))["sort_mode"], "date")
        self.assertEqual(
            self.clean(settings(sort_mode="group", group_mode="state"))["sort_mode"], "group")
        self.assertEqual(
            self.clean(settings(sort_mode="group", flat_view=True))["sort_mode"], "group")
        self.assertEqual(
            self.clean(settings(sort_mode="group", group_clustering=False))["sort_mode"],
            "group")
        self.assertEqual(
            self.clean(settings(sort_mode="group", flat_view=True,
                                hidden_columns=["group"]))["sort_mode"], "date")


class TestRender(ViewsTestBase):
    def test_render_lists_views(self):
        vw.save_view("Alpha", settings(), self.path, now=T0)
        text = vw.render(vw.load_views(self.path))
        self.assertIn("Alpha", text)
        self.assertIn("sort=name", text)
        self.assertIn("hidden=mem", text)


if __name__ == "__main__":
    unittest.main()
