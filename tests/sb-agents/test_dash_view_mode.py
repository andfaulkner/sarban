#!/usr/bin/env python3
"""Unit tests for sort/group mode persistence in sb-agents-dash.

Opening a job exits and relaunches the dashboard, so sort and group mode
are written to the prefs file when they change and read back in __init__.

Run directly:  python3 tests/sb-agents/test_dash_view_mode.py
"""

import curses
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _make_dash():
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d.selected = set()
    d._rebuild_rows = mock.Mock()
    d.flash_msg = ""
    d.rows = []
    d.tab = dash.TAB_JOBS
    d.zombie_mode = False
    d.pinned_group_modes = []
    d.pinned_sort_modes = []
    d.sort_idx = 0
    d.group_idx = 0
    d.hidden_columns = set()
    d._show_group_column = lambda: False
    d._is_wheel_down = lambda bstate: False
    return d


class PrefsFileTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        for p in (
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs),
        ):
            p.start()
            self.addCleanup(p.stop)

    def stored(self):
        return json.loads(self.prefs.read_text())


class LoadViewModeTests(unittest.TestCase):
    def test_defaults_when_unset(self):
        self.assertEqual(dash._load_view_mode({}), ("date", "none"))

    def test_reads_stored(self):
        prefs = {"sort_mode": "name", "group_mode": "pr"}
        self.assertEqual(dash._load_view_mode(prefs), ("name", "pr"))

    def test_unknown_values_fall_back(self):
        prefs = {"sort_mode": "bogus", "group_mode": 3}
        self.assertEqual(dash._load_view_mode(prefs), ("date", "none"))

    def test_group_sort_needs_group_column_mode(self):
        self.assertEqual(
            dash._load_view_mode({"sort_mode": "group", "group_mode": "state"}),
            ("group", "state"),
        )
        self.assertEqual(
            dash._load_view_mode({"sort_mode": "group", "group_mode": "none"}),
            ("date", "none"),
        )

    def test_group_sort_kept_without_clustering(self):
        prefs = {"sort_mode": "group", "group_mode": "none",
                 "group_clustering": False}
        self.assertEqual(dash._load_view_mode(prefs), ("group", "none"))
        prefs["group_clustering"] = True
        self.assertEqual(dash._load_view_mode(prefs), ("date", "none"))


class GroupClusteringPrefTests(unittest.TestCase):
    def test_defaults_to_on(self):
        self.assertTrue(dash._load_group_clustering({}))

    def test_non_bool_falls_back_to_on(self):
        for junk in ("false", 0, None, []):
            self.assertTrue(dash._load_group_clustering({"group_clustering": junk}))

    def test_stored_false(self):
        self.assertFalse(dash._load_group_clustering({"group_clustering": False}))

    def test_group_column_shown(self):
        self.assertTrue(dash.group_column_shown("none", False))
        self.assertFalse(dash.group_column_shown("none", True))
        self.assertTrue(dash.group_column_shown("state", True))


class SaveViewModeTests(PrefsFileTestCase):
    def test_writes_both_keys(self):
        dash._save_view_mode("mem", "state")
        self.assertEqual(self.stored()["sort_mode"], "mem")
        self.assertEqual(self.stored()["group_mode"], "state")

    def test_preserves_other_prefs(self):
        self.prefs.write_text(json.dumps({"expanded_chains": ["x"]}))
        dash._save_view_mode("mem", "state")
        self.assertEqual(self.stored()["expanded_chains"], ["x"])


class PersistOnChangeTests(PrefsFileTestCase):
    def test_s_key_persists_sort(self):
        d = _make_dash()
        d._handle_key(ord("s"))
        self.assertEqual(self.stored()["sort_mode"], "name")
        self.assertEqual(dash._load_view_mode(), ("name", "none"))

    def test_tab_key_leaves_the_sort_alone(self):
        # Tab used to cycle the sort as s does. It is the panel key now.
        d = _make_dash()
        d._handle_key(9)
        self.assertEqual(d.sort_idx, 0)
        self.assertFalse(self.prefs.exists())
        d._rebuild_rows.assert_not_called()
        self.assertEqual(d.flash_msg, dash.TAB_NO_PANEL_MSG)

    def test_set_group_mode_persists_group(self):
        d = _make_dash()
        d._set_group_mode("chain")
        self.assertEqual(self.stored()["group_mode"], "chain")
        self.assertEqual(dash._load_view_mode(), ("date", "chain"))

    def test_header_click_persists_sort(self):
        d = _make_dash()
        with mock.patch.object(dash, "sort_key_at_x", return_value="age"):
            d._on_mouse(10, dash.HEADER_Y, curses.BUTTON1_CLICKED)
        self.assertEqual(self.stored()["sort_mode"], "age")

    def test_round_trip_after_sort_and_group(self):
        d = _make_dash()
        d._handle_key(ord("s"))
        d._set_group_mode("pr")
        sort_key, group_mode = dash._load_view_mode()
        self.assertEqual(dash.SORT_MODES.index(sort_key), d.sort_idx)
        self.assertEqual(dash.GROUP_MODES.index(group_mode), d.group_idx)

    def test_leaving_group_column_resets_group_sort(self):
        d = _make_dash()
        d.sort_idx = dash.SORT_MODES.index("group")
        d._show_group_column = lambda: False
        d._set_group_mode("none")
        self.assertEqual(d.sort_idx, 0)
        self.assertEqual(self.stored()["sort_mode"], "date")
        self.assertIn("date", d.flash_msg)

    def test_s_key_offers_group_only_with_group_column(self):
        d = _make_dash()
        d.sort_idx = dash.SORT_MODES.index("opened")
        d._show_group_column = lambda: True
        d._handle_key(ord("s"))
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "group")
        d.sort_idx = dash.SORT_MODES.index("opened")
        d._show_group_column = lambda: False
        d._handle_key(ord("s"))
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "manual")

    def test_persist_swallows_oserror(self):
        d = _make_dash()
        with mock.patch.object(dash, "_save_view_mode", side_effect=OSError):
            d._persist_view_mode()


if __name__ == "__main__":
    unittest.main()
