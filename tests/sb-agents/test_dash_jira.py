#!/usr/bin/env python3
"""Unit tests for the Jira tab in sb-agents-dash (fake Jira, mocked curses screen).

Never touches the network beyond the in-process FakeJira.

Run directly:  python3 tests/sb-agents/test_dash_jira.py
"""

import os

# These suites assert full-screen menu layouts; test_dash_modal_menus.py covers the modal box.
os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import contextlib
import curses
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent.parent / "scripts"
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402

_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
_jira = dash._jira

_tmp = tempfile.TemporaryDirectory()
TMP = Path(_tmp.name)
_patches = [
    mock.patch.dict(os.environ, {
        "SB_AGENTS_JIRA_CACHE": str(TMP / "jira-cache.json"),
        "SB_AGENTS_JIRA_COLUMNS": str(TMP / "jira-columns.json"),
        "SB_AGENTS_ENV_FILE": str(TMP / "no-such.env"),
        "SB_AGENTS_PRS_CACHE": str(TMP / "prs.json"),
    }),
    mock.patch.object(dash, "DASH_PREFS_FILE", TMP / "prefs.json"),
]


def setUpModule():
    for patch in _patches:
        patch.start()


def tearDownModule():
    for patch in reversed(_patches):
        patch.stop()
    _tmp.cleanup()


def raw_issues():
    mk = fake_jira.raw_issue
    return [
        mk("PROJ-1", summary="Ticket alpha", status="Ready for Development"),
        mk("PROJ-2", summary="Ticket beta", status="In Progress", labels=["urgent"]),
        mk("PROJ-3", summary="Ticket gamma", status="In Progress"),
        mk("PROJ-4", summary="Ticket delta", status="In Progress"),
        mk("PROJ-5", summary="Ticket epsilon", status="In Progress"),
        mk("PROJ-6", summary="Ticket zeta", status="In Review", flagged=True),
        mk("PROJ-7", summary="Ticket eta", status="Staged"),
        mk("PROJ-8", summary="Ticket theta", status="Done", status_category="done"),
        mk("PROJ-9", summary="Ticket iota", status="Backlog", status_category="new"),
        mk("PROJ-10", summary="Ticket kappa", status="In Review"),
    ]


def make_dash(tab=dash.TAB_JIRA, client=True, issues=None, comments=None):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 120)
    d.tab = tab
    d._tab_state = {}
    d.cursor = 0
    d.scroll = 0
    d.selected = set()
    d.search = ""
    d.searching = False
    d.rows = []
    d.jobs = []
    d.prs = {k: [] for k in dash.PR_KINDS}
    d.pr_pinned = []
    d.pr_current = []
    d.jobs_dir = Path(tempfile.mkdtemp(dir=TMP))
    d.prs_fetched_at = 1.0
    d.prs_error = ""
    d.prs_slack_error = ""
    d.prs_data_at = ""
    d._prs_thread = None
    d._prs_result = None
    d._prs_announce = False
    d._prs_cache_loaded = True
    d.zombie_mode = False
    d.flash_msg = ""
    d.sort_idx = d.group_idx = 0
    d.hidden_columns = set()
    d.total_jobs = 0
    d.last_reload = time.monotonic()
    issues = raw_issues() if issues is None else issues
    d.fake = fake = fake_jira.FakeJira(issues=issues, comments=comments)
    opener_client = _jira.JiraClient(
        "https://jira.test", "me@example.com", "tok", opener=fake
    )
    cache = _jira.fresh_cache("https://jira.test")
    cache["identity"] = dict(fake_jira.ME)
    cache["issues"] = {
        raw["key"]: _jira.normalize_issue(raw, base_url="https://jira.test")
        for raw in issues
    }
    cache["synced_at"] = cache["full_synced_at"] = _jira.iso_utc(time.time())
    d.jira = _jira.JiraState(
        cache=cache, columns=_jira.default_columns_config(),
        client=opener_client if client else None,
    )
    d.jira_cursor, d.jira_scroll = 0, 0
    d.jira_expanded, d.jira_ghosts_session = set(), set()
    d._jira_rich_warned = set()
    d._jira_render_memo = {}
    d.jira_hits = []
    real_rebuild = d._rebuild_rows
    d._rebuild_rows = lambda: real_rebuild() if d.tab == dash.TAB_JIRA else None
    d._rebuild_rows()
    return d


def draw_texts(d, h=40, w=120):
    d.scr.getmaxyx.return_value = (h, w)
    d.scr.addnstr.reset_mock()
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_system_ram", return_value=""), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return [c.args[2] for c in d.scr.addnstr.call_args_list]


def wait_sync(d):
    d._jira_thread.join(5)
    return d._poll_jira_sync()


def col_ids(d):
    return [c["id"] for c in d.jira_board["columns"]]


def select(d, key):
    d._jira_select_key(key)
    assert d._jira_cursor_key() == key, (key, d.jira_cursor)


def row_keys(d):
    return [r.card["key"] if r.kind == "ticket" else "#" + r.group.id for r in d.jira_rows]


def keys_in(d, col_id):
    col = next(c for c in d.jira_board["columns"] if c["id"] == col_id)
    return [c["key"] for c in col["cards"]]


class TabTests(unittest.TestCase):
    def test_number_key_and_brackets_reach_jira(self):
        d = make_dash(dash.TAB_JOBS)
        d._handle_key(ord("3"))
        self.assertEqual(d.tab, dash.TAB_JIRA)
        self.assertTrue(d._jira_shown)
        d = make_dash(dash.TAB_JOBS)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("["))
        self.assertEqual(d.tab, dash.TAB_DOCKER)
        d._handle_key(ord("["))
        self.assertEqual(d.tab, dash.TAB_JIRA)
        d = make_dash(dash.TAB_PRS)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_JIRA)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_DOCKER)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_JOBS)

    def test_tab_state_round_trip_keeps_jira_cursor(self):
        d = make_dash()
        select(d, "PROJ-4")
        d.jira_scroll = 2
        d._handle_key(ord("1"))
        self.assertEqual(d.tab, dash.TAB_JOBS)
        d.jira_cursor, d.jira_scroll = 0, 0
        d._handle_key(ord("3"))
        self.assertEqual(d._jira_cursor_key(), "PROJ-4")
        self.assertEqual(d.jira_scroll, 2)

    def test_legacy_four_tuple_state_is_tolerated(self):
        d = make_dash(dash.TAB_JOBS)
        d._tab_state[dash.TAB_JIRA] = (0, 0, set(), "")
        d._switch_tab(dash.TAB_JIRA)
        self.assertEqual((d.jira_cursor, d.jira_scroll), (0, 0))

    def test_switch_without_jira_attrs_is_safe(self):
        d = make_dash(dash.TAB_JOBS)
        d.jira = None
        d._switch_tab(dash.TAB_PRS)
        self.assertEqual(d.tab, dash.TAB_PRS)


class BoardTests(unittest.TestCase):
    def test_columns_in_default_order_and_flagged_is_blocked(self):
        d = make_dash()
        self.assertEqual(
            col_ids(d), ["progress", "blocked", "review", "ready", "stage", "done", "other"]
        )
        self.assertEqual(keys_in(d, "blocked"), ["PROJ-6"])
        card = d.jira_board["columns"][1]["cards"][0]
        self.assertEqual(card["status_badge"], "In Review")
        self.assertEqual(d.rows, [])

    def test_rows_are_headers_then_tickets_with_other_split(self):
        d = make_dash()
        self.assertEqual(row_keys(d), [
            "#progress", "PROJ-2", "PROJ-3", "PROJ-4", "PROJ-5", "#blocked", "PROJ-6",
            "#review", "PROJ-10", "#ready", "PROJ-1", "#stage", "PROJ-7", "#done", "PROJ-8",
            "#other/Backlog", "PROJ-9"])
        self.assertEqual(d.jira_key_w, 8)


class NavigationTests(unittest.TestCase):
    def test_down_up_stop_at_ends(self):
        d = make_dash()
        for _ in range(40):
            d._handle_jira_key(curses.KEY_DOWN)
        self.assertEqual(d.jira_cursor, len(d.jira_rows) - 1)
        for _ in range(40):
            d._handle_jira_key(curses.KEY_UP)
        self.assertEqual(d.jira_cursor, 0)

    def test_up_at_top_focuses_the_tab_strip(self):
        d = make_dash()
        d._handle_jira_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, dash.TABS.index(dash.TAB_JIRA))

    def test_tab_and_shift_tab_land_on_headers(self):
        d = make_dash()
        d._handle_jira_key(9)
        self.assertEqual(d._jira_cursor_row().group.id, "blocked")
        self.assertEqual(d._jira_cursor_row().kind, "header")
        d._handle_jira_key(9)
        self.assertEqual(d._jira_cursor_row().group.id, "review")
        d._handle_jira_key(curses.KEY_BTAB)
        d._handle_jira_key(curses.KEY_BTAB)
        self.assertEqual(d.jira_cursor, 0)
        d._handle_jira_key(curses.KEY_BTAB)
        self.assertEqual(d.jira_cursor, 0)
        select(d, "PROJ-7")
        d._handle_jira_key(curses.KEY_BTAB)
        self.assertEqual(d._jira_cursor_row().group.id, "stage")

    def test_right_unfolds_folded_header_and_enters_open_header(self):
        d = make_dash()
        d._jira_fold(True)
        self.assertTrue(d._jira_cursor_row().group.folded)
        d._handle_jira_key(curses.KEY_RIGHT)
        self.assertFalse(d._jira_cursor_row().group.folded)
        self.assertEqual(d._jira_cursor_row().kind, "header")
        d._handle_jira_key(curses.KEY_RIGHT)
        self.assertEqual(d._jira_cursor_key(), "PROJ-2")
        d._handle_jira_key(curses.KEY_RIGHT)
        self.assertEqual(d._jira_cursor_key(), "PROJ-2")

    def test_left_folds_and_lands_on_header_after_collapsing_expanded_first(self):
        d = make_dash()
        select(d, "PROJ-3")
        d.jira_expanded = {"PROJ-3"}
        d._handle_jira_key(curses.KEY_LEFT)
        self.assertEqual(d.jira_expanded, set())
        self.assertEqual(d._jira_cursor_key(), "PROJ-3")
        d._handle_jira_key(curses.KEY_LEFT)
        row = d._jira_cursor_row()
        self.assertEqual((row.kind, row.group.id, row.group.folded), ("header", "progress", True))
        self.assertNotIn("PROJ-3", row_keys(d))

    def test_x_toggles_and_persists_pref_id(self):
        d = make_dash()
        select(d, "PROJ-9")
        d._handle_jira_key(ord("x"))
        self.assertEqual(json.loads((TMP / "prefs.json").read_text())["jira_collapsed_columns"], ["other"])
        self.assertEqual(d._jira_cursor_row().group.id, "other/Backlog")
        self.assertTrue(d._jira_cursor_row().group.folded)
        self.assertEqual(d.flash_msg, "Folded Backlog")
        d._handle_jira_key(ord("x"))
        self.assertEqual(json.loads((TMP / "prefs.json").read_text())["jira_collapsed_columns"], [])
        self.assertFalse(d._jira_cursor_row().group.folded)
        self.assertEqual(d._jira_cursor_row().kind, "header")

    def test_select_key_inside_folded_group_lands_on_header(self):
        d = make_dash()
        select(d, "PROJ-7")
        d._jira_fold(True)
        d._jira_select_key("PROJ-7")
        self.assertEqual((d._jira_cursor_row().kind, d._jira_cursor_row().group.id), ("header", "stage"))
        d._jira_fold(False)

    def test_home_end_and_paging(self):
        d = make_dash()
        d._handle_jira_key(curses.KEY_END)
        self.assertEqual(d.jira_cursor, len(d.jira_rows) - 1)
        d._handle_jira_key(curses.KEY_HOME)
        self.assertEqual(d.jira_cursor, 0)
        d.scr.getmaxyx.return_value = (14, 160)
        d._handle_jira_key(curses.KEY_NPAGE)
        self.assertEqual(d.jira_cursor, 6)
        d._handle_jira_key(curses.KEY_PPAGE)
        self.assertEqual(d.jira_cursor, 0)
        d.jira_card_lines = 2
        d._handle_jira_key(curses.KEY_NPAGE)
        self.assertEqual(d.jira_cursor, 3)
        d.jira_card_lines = 1
        d.scr.getmaxyx.return_value = (14, 120)
        d._handle_jira_key(curses.KEY_HOME)
        d._handle_jira_key(curses.KEY_NPAGE)
        self.assertEqual(d.jira_cursor, 3)

    def test_space_selects_ticket_only_and_targets_follow_list_order(self):
        d = make_dash()
        d._handle_jira_key(ord(" "))
        self.assertEqual(d.selected, set())
        select(d, "PROJ-3")
        d._handle_jira_key(ord(" "))
        self.assertEqual(d.selected, {"PROJ-3"})
        self.assertEqual(d._jira_cursor_key(), "PROJ-3")
        select(d, "PROJ-5")
        d._handle_jira_key(ord(" "))
        select(d, "PROJ-2")
        d._handle_jira_key(ord(" "))
        self.assertEqual([c["key"] for c in d._jira_targets()], ["PROJ-2", "PROJ-3", "PROJ-5"])
        d._handle_jira_key(ord(" "))
        self.assertEqual(d.selected, {"PROJ-3", "PROJ-5"})

    def test_targets_default_to_cursor_card(self):
        d = make_dash()
        self.assertEqual(d._jira_targets(), [])
        select(d, "PROJ-4")
        self.assertEqual([c["key"] for c in d._jira_targets()], ["PROJ-4"])

    def test_bare_escape_clears_selection(self):
        d = make_dash()
        d.selected = {"PROJ-1"}
        d._read_escape_seq = lambda: ""
        self.assertTrue(d._handle_key(27))
        self.assertEqual(d.selected, set())
        d._confirm_quit = mock.Mock(return_value=False)
        self.assertFalse(d._handle_key(27))
        d._confirm_quit.assert_called_once_with()

    def test_escape_clears_filter_before_quit(self):
        d = make_dash()
        d._confirm_quit = mock.Mock(return_value=False)
        d._read_escape_seq = lambda: ""
        d.search = "uploads"
        d._rebuild_rows = mock.Mock()
        self.assertTrue(d._handle_key(27))
        self.assertEqual(d.search, "")
        self.assertEqual(d.flash_msg, "Filter cleared")
        d._rebuild_rows.assert_called_once_with()
        d._confirm_quit.assert_not_called()

    def test_expand_works_again_after_escape_collapsed_it(self):
        d = make_dash()
        select(d, "PROJ-2")
        d._read_escape_seq = lambda: ""
        d._handle_jira_key(ord("e"))
        self.assertEqual(d.jira_expanded, {"PROJ-2"})
        self.assertTrue(d._handle_key(27))
        self.assertEqual(d.jira_expanded, set())
        d._handle_jira_key(ord("e"))
        self.assertEqual(d.jira_expanded, {"PROJ-2"})

    def test_escape_collapses_expanded_cards_before_quit(self):
        d = make_dash()
        d._confirm_quit = mock.Mock(return_value=False)
        d._read_escape_seq = lambda: ""
        d.jira_expanded = frozenset({"PROJ-1"})
        self.assertTrue(d._handle_key(27))
        self.assertEqual(d.jira_expanded, frozenset())
        d._confirm_quit.assert_not_called()


class ActionTests(unittest.TestCase):
    def test_open_uses_cursor_url_and_selection(self):
        d = make_dash()
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            select(d, "PROJ-2")
            d._handle_jira_key(ord("o"))
            opener.assert_called_once_with(["https://jira.test/browse/PROJ-2"])
            self.assertEqual(d.flash_msg, "Opened 1 ticket(s) in browser")
            d.selected = {"PROJ-2", "PROJ-6"}
            opener.reset_mock(return_value=True)
            opener.return_value = 2
            d._handle_jira_key(ord("o"))
            urls = opener.call_args.args[0]
        self.assertEqual(urls, ["https://jira.test/browse/PROJ-2", "https://jira.test/browse/PROJ-6"])

    def test_copy_key_and_url(self):
        d = make_dash()
        d.selected = {"PROJ-2", "PROJ-6"}
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as copy:
            d._handle_jira_key(ord("y"))
            self.assertEqual(copy.call_args.args[0], "PROJ-2\nPROJ-6")
            self.assertEqual(d.flash_msg, "Copied 2 key(s)")
            d._handle_jira_key(ord("Y"))
            self.assertEqual(
                copy.call_args.args[0],
                "https://jira.test/browse/PROJ-2\nhttps://jira.test/browse/PROJ-6",
            )
            self.assertEqual(d.flash_msg, "Copied 2 URL(s)")
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=False):
            d._handle_jira_key(ord("y"))
        self.assertEqual(d.flash_msg, "Copy failed (pbcopy unavailable)")

    def test_filter_and_exclusion(self):
        d = make_dash()
        d._handle_jira_key(ord("/"))
        self.assertTrue(d.searching)
        for ch in "ticket -alpha":
            d._handle_search_key(ord(ch))
        self.assertEqual(d.jira_board["total"], 9)
        self.assertNotIn("PROJ-1", sum((keys_in(d, c) for c in col_ids(d)), []))
        for _ in range(len(" -alpha")):
            d._handle_search_key(127)
        for ch in " urgent":
            d._handle_search_key(ord(ch))
        self.assertEqual(d.jira_board["total"], 1)
        d._handle_search_key(10)
        self.assertFalse(d.searching)
        self.assertEqual(d.search, "ticket urgent")


class SyncTests(unittest.TestCase):
    def test_r_runs_incremental_and_keeps_cursor(self):
        d = make_dash()
        select(d, "PROJ-4")
        d._handle_jira_key(ord("r"))
        self.assertEqual(d.flash_msg, "Syncing Jira…")
        self.assertTrue(wait_sync(d))
        search = [c for c in d.fake.calls if c[1] == "/rest/api/2/search/jql"]
        self.assertIn("updated >= -", search[-1][2]["jql"])
        self.assertEqual(d._jira_cursor_key(), "PROJ-4")
        self.assertTrue(d.flash_msg.startswith("Jira synced"))
        self.assertIsNotNone(d.jira_synced_mono)

    def test_full_sync_turns_vanished_ticket_into_ghost_card(self):
        d = make_dash()
        d.fake.issues = [i for i in d.fake.issues if i["key"] != "PROJ-4"]
        d._handle_jira_key(ord("R"))
        self.assertEqual(d.flash_msg, "Full Jira sync…")
        self.assertTrue(wait_sync(d))
        search = [c for c in d.fake.calls if c[1] == "/rest/api/2/search/jql"]
        self.assertIn("resolution = Unresolved", search[-1][2]["jql"])
        self.assertNotIn("updated >=", search[-1][2]["jql"])
        self.assertIn("PROJ-4", d.jira.cache["ghosts"])
        self.assertIn("PROJ-4", d.jira_ghosts_session)
        card = next(c for c in d.jira_board["columns"][0]["cards"] if c["key"] == "PROJ-4")
        self.assertEqual(card["ghost"]["reason"], "reassigned")

    def test_no_client_makes_no_call_and_shows_hint(self):
        d = make_dash(client=False)
        d._start_jira_sync()
        d._start_jira_sync("full", force=True)
        d._handle_jira_key(ord("r"))
        self.assertIsNone(d._jira_thread)
        self.assertEqual(d.fake.calls, [])
        texts = draw_texts(d)
        self.assertTrue(any("JIRA_EMAIL" in t for t in texts))
        d.jira.cache["issues"] = {}
        d._rebuild_rows()
        self.assertTrue(any("press Enter" in t for t in draw_texts(d)))

    def test_empty_cache_with_client_plans_full_sync_on_tab_entry(self):
        d = make_dash(dash.TAB_JOBS)
        d.jira.cache = _jira.fresh_cache("https://jira.test")
        d._switch_tab(dash.TAB_JIRA)
        self.assertTrue(wait_sync(d))
        self.assertEqual(d.fake.calls[0][1], "/rest/api/2/myself")
        self.assertEqual(len(d.jira.cache["issues"]), 10)
        self.assertTrue(d.jira.cache["full_synced_at"])

    def test_auth_error_blocks_until_forced_retry(self):
        d = make_dash()
        d.fake.fail_next(401, {"message": "no"})
        d._start_jira_sync("full", force=True)
        wait_sync(d)
        self.assertIn("check JIRA_API_TOKEN", d.jira_error)
        self.assertIsNone(_jira.plan_sync(d.jira.cache, time.time() + 10 ** 6, True))
        calls = len(d.fake.calls)
        d._start_jira_sync()
        d._maybe_auto_refresh()
        self.assertEqual(len(d.fake.calls), calls)
        texts = draw_texts(d)
        self.assertTrue(any("check JIRA_API_TOKEN" in t for t in texts))
        d._handle_jira_key(ord("r"))
        self.assertTrue(wait_sync(d))
        self.assertGreater(len(d.fake.calls), calls)
        self.assertEqual(d.jira_error, "")

    def test_auth_error_title_says_retry_with_r_and_drops_auto(self):
        d = make_dash()
        title = lambda: next(t for t in draw_texts(d, 24, 120) if "sort:" in t)
        self.assertIn("auto:120s", title())
        d.jira.cache["error"] = {"kind": "auth", "msg": "401 - check JIRA_API_TOKEN",
                                 "retry_at": None, "backoff_secs": 0}
        text = title()
        self.assertRegex(text, r"cached .* ago · retry: r")
        self.assertNotIn("auto:", text)
        self.assertIsNone(_jira.plan_sync(d.jira.cache, time.time() + 10 ** 6, True))

    def test_rate_limit_shows_countdown_and_blocks_auto_refresh(self):
        d = make_dash()
        d.fake.rate_limit(42)
        d._start_jira_sync("incremental", force=True)
        wait_sync(d)
        self.assertIn("retry in", d.jira_error)
        calls = len(d.fake.calls)
        d._jira_shown = True
        d.jira.cache["synced_at"] = _jira.iso_utc(time.time() - 10 ** 5)
        d._maybe_auto_refresh()
        self.assertFalse(d._jira_sync_in_flight())
        self.assertEqual(len(d.fake.calls), calls)

    def test_poll_waits_while_searching(self):
        d = make_dash()
        d._jira_result = {"ok": True, "kind": "incremental", "issues": [], "identity": fake_jira.ME}
        d.searching = True
        self.assertFalse(d._poll_jira_sync())
        d.searching = False
        self.assertTrue(d._poll_jira_sync())

    def test_off_tab_sync_only_after_shown_or_cached(self):
        d = make_dash(dash.TAB_JOBS)
        d.jira.cache["synced_at"] = ""
        d.jira.cache["full_synced_at"] = ""
        d._jira_shown = False
        d._maybe_auto_refresh()
        self.assertEqual(d.fake.calls, [])
        d.jira.cache["synced_at"] = _jira.iso_utc(time.time() - 1000)
        d.jira.cache["full_synced_at"] = _jira.iso_utc(time.time() - 100)
        d._maybe_auto_refresh()
        self.assertTrue(wait_sync(d))

    def test_auto_refresh_tolerates_dashboards_without_jira(self):
        d = make_dash(dash.TAB_JOBS)
        d.jira = None
        d._maybe_auto_refresh()


class SettingsAndHelpTests(unittest.TestCase):
    def test_settings_toggle_persists_and_hides_column(self):
        d = make_dash()
        keys = iter([ord(" "), ord(" "), ord("q")])
        d._getch = lambda: next(keys)
        d._read_escape_seq = lambda: ""
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._settings_jira_columns()
        self.assertEqual(d.jira.hidden, {"progress"})
        self.assertNotIn("progress", col_ids(d))
        prefs = json.loads((TMP / "prefs.json").read_text())
        self.assertEqual(prefs["jira_hidden_columns"], ["progress"])
        keys = iter([ord(" "), 27])
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._settings_jira_columns()
        self.assertEqual(d.jira.hidden, set())
        self.assertEqual(json.loads((TMP / "prefs.json").read_text())["jira_hidden_columns"], [])
        self.assertIn("progress", col_ids(d))

    def test_settings_menu_lists_jira_columns(self):
        d = make_dash()
        called = []
        d._settings_jira_columns = lambda: called.append(1)
        d._read_escape_seq = lambda: ""
        # Jira tab: Jira leads (Credentials, Columns=1)
        keys = iter([curses.KEY_DOWN] * 1 + [10, ord("q")])
        d._getch = lambda: next(keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(called, [1])

    def test_every_jira_setting_shows_a_value(self):
        d = make_dash()
        seen = {}
        original = dash.filter_settings_items

        def spy(sections, query):
            entries = original(sections, query)
            seen["entries"] = entries
            return entries

        keys = iter([ord("q")])
        d._getch = lambda: next(keys)
        d._read_escape_seq = lambda: ""
        with mock.patch.object(dash, "filter_settings_items", spy), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        jira_items = [item for name, item in seen["entries"] if name == "Jira"]
        self.assertGreaterEqual(len(jira_items), 11)
        for item in jira_items:
            self.assertGreater(len(item), 2, item[0])
            self.assertTrue(str(item[2]()).strip(), item[0])
        values = {item[0].split(" (")[0]: item[2]() for item in jira_items}
        self.assertEqual(values["Card lines"], "1 row")
        self.assertEqual(values["Done window"], "14 days")
        self.assertEqual(values["Ghost TTL"], "10 min")
        self.assertEqual(values["Stale after N days"], "5 days")
        self.assertEqual(values["Sort within group"], "rank")
        self.assertEqual(values["Hide empty groups"], "on")

    def test_help_covers_every_footer_key(self):
        d = make_dash()
        help_keys = [k for _, rows in d._help_sections() for k, _ in rows]
        special = {"↑↓": ["↑ / ↓"], "[/]": ["["]}
        hints = dash.JIRA_FOOTER_HINTS + dash.JIRA_MODAL_FOOTER_HINTS
        for hint in hints:
            for candidate in special.get(hint.key, [hint.key]):
                self.assertTrue(any(candidate in k for k in help_keys), candidate)

    def test_help_only_documents_phase_one_keys_and_tabs_row(self):
        d = make_dash()
        sections = d._help_sections()
        self.assertEqual(sections[0][1][0], ("1 / 2 / 3 / 4", "Jobs tab / PRs tab / Jira tab / Docker tab"))
        d.tab = dash.TAB_JOBS
        self.assertEqual(d._help_sections()[1:], dash.Dashboard.HELP_JOBS_SECTIONS)


class NoColorTests(unittest.TestCase):
    def pairs(self, env):
        calls = []
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(dash.curses, "start_color"), \
                mock.patch.object(dash.curses, "use_default_colors"), \
                mock.patch.object(dash.curses, "init_pair", side_effect=lambda *a: calls.append(a)):
            os.environ.pop("NO_COLOR", None) if "NO_COLOR" not in env else None
            dash._init_colors()
        return {a[0]: a[1:] for a in calls}

    def test_no_color_makes_every_hue_pair_default_but_keeps_inverse(self):
        pairs = self.pairs({"NO_COLOR": "1"})
        for pair, (fg, bg) in pairs.items():
            if pair == dash.C_BLACK_ON_WHITE:
                self.assertEqual((fg, bg), (curses.COLOR_BLACK, curses.COLOR_WHITE))
            else:
                self.assertEqual((fg, bg), (-1, -1), pair)
        self.assertEqual(len(pairs), 8)

    def test_colour_survives_without_no_color(self):
        pairs = self.pairs({})
        self.assertEqual(pairs[dash.C_RED], (curses.COLOR_RED, -1))


class DrawSmokeTests(unittest.TestCase):
    HEADS = {
        40: ("KEY", "SUMMARY", "LINKS"),
        60: ("KEY", "SUMMARY", "TP", "UPD", "LINKS"),
        80: ("KEY", "SUMMARY", "T P", "UPD", "LINKS"),
        120: ("KEY", "SUMMARY", "T P", "UPD", "LINKS"),
        200: ("KEY", "SUMMARY", "T", "PRIORITY", "REPORTER", "FILED", "UPD", "LINKS"),
    }

    def test_draw_at_widths(self):
        for w in (40, 60, 80, 120, 200):
            d = make_dash()
            texts = draw_texts(d, 40, w)
            self.assertTrue(any("3:Jira" in t for t in texts), w)
            for head in self.HEADS[w]:
                self.assertIn(head, texts, (w, head))
            if w < 56:
                self.assertNotIn("UPD", texts)
            self.assertTrue(any("▾ In Progress (4)" in t for t in texts), w)
            self.assertTrue(any(t.strip() == "PROJ-2" or "PROJ-2" in t for t in texts), w)
            self.assertFalse(any(("‹" in t or "›" in t) for t in texts), w)
            self.assertTrue(any(t.strip() == "1/17" for t in texts), w)
            foot = texts[-1]
            self.assertTrue(foot.startswith(" Enter=view"))
            self.assertTrue(foot.rstrip().endswith("?=help"), w)
            self.assertLessEqual(len(foot.rstrip()), w)
            if w >= 300:
                self.assertIn("r=sync", foot)

    def test_title_counts_and_opts(self):
        d = make_dash()
        texts = draw_texts(d)
        self.assertTrue(any("10 tickets · 4 in progress · 1 blocked" in t for t in texts))
        self.assertTrue(any("cached" in t for t in draw_texts(d, 40, 200)))
        d.jira_synced_mono = time.monotonic()
        self.assertTrue(any("synced 0s ago" in t for t in draw_texts(d, 40, 200)))

    def test_rule_row_carries_position(self):
        d = make_dash()
        select(d, "PROJ-3")
        draw_texts(d, 40, 80)
        calls = [(c.args[0], c.args[1], c.args[2]) for c in d.scr.addnstr.call_args_list]
        self.assertIn((dash.PLAIN_LAYOUT.sep_y, 80 - 1 - len(" 3/17 "), " 3/17 "), calls)

    def test_scroll_follows_cursor_in_a_short_terminal(self):
        d = make_dash()
        select(d, "PROJ-8")
        draw_texts(d, 12, 120)
        self.assertGreater(d.jira_scroll, 0)
        self.assertLessEqual(d.jira_scroll, d.jira_cursor)
        d.jira_card_lines = 2
        draw_texts(d, 12, 120)
        self.assertGreater(d.jira_scroll, 0)

    def test_expanded_row_pushes_the_next_rows_down(self):
        d = make_dash()
        select(d, "PROJ-2")
        d.jira_expanded = {"PROJ-2"}
        row = d._jira_cursor_row()
        self.assertGreater(d._jira_row_height(row), 1)

    def test_empty_board_messages(self):
        d = make_dash()
        d.jira.cache["issues"] = {}
        d._rebuild_rows()
        self.assertTrue(any("No tickets assigned to you — W watches one by key, r syncs again" in t
                            for t in draw_texts(d)))
        d.search = "zzz"
        d._rebuild_rows()
        self.assertTrue(any("No tickets match — Esc clears the filter" in t for t in draw_texts(d)))

    def test_no_credentials_says_it_once_with_a_context_footer(self):
        d = make_dash(client=False, issues=[])
        texts = draw_texts(d, 24, 80)
        self.assertEqual(d._jira_state(), "nocreds")
        self.assertIn(" No Jira credentials — press Enter to set JIRA_EMAIL / JIRA_API_TOKEN", texts)
        self.assertIn(" (saved to .env)", texts)
        wide = draw_texts(d, 24, 120)
        self.assertIn(
            " No Jira credentials — press Enter to set JIRA_EMAIL / JIRA_API_TOKEN (saved to .env)",
            wide)
        self.assertEqual(sum("JIRA_EMAIL" in t for t in texts), 1)
        self.assertTrue(texts[-1].startswith(" Enter=set credentials  S=settings  q=quit"))
        self.assertTrue(texts[-1].rstrip().endswith("?=help"))

    def test_first_sync_body_shows_elapsed_after_two_seconds(self):
        d = make_dash(issues=[])
        d.jira.cache["issues"] = {}
        d._rebuild_rows()
        with mock.patch.object(d, "_jira_sync_in_flight", return_value=True):
            d._jira_sync_started_mono = time.monotonic()
            fresh = draw_texts(d, 24, 80)
            d._jira_sync_started_mono = time.monotonic() - 5
            later = draw_texts(d, 24, 80)
            self.assertEqual(d._jira_state(), "syncing")
        self.assertIn(" Syncing your tickets…", fresh)
        self.assertIn(" Syncing your tickets… 5s", later)
        self.assertTrue(later[-1].startswith(" r=sync  S=settings  q=quit"))

    def test_empty_and_filtered_footers(self):
        d = make_dash(issues=[])
        self.assertEqual(d._jira_state(), "empty")
        self.assertTrue(draw_texts(d, 24, 80)[-1].startswith(" W=watch key  r=sync  S=settings  q=quit"))
        d = make_dash()
        d.search = "zzz"
        d._rebuild_rows()
        self.assertEqual(d._jira_state(), "filtered")
        self.assertTrue(draw_texts(d, 24, 80)[-1].startswith(" Enter=view"))

    def set_error(self, d, error):
        d.jira.cache["error"] = error
        d.jira_error = _jira.error_status_text(error, time.time())

    def test_error_texts_reach_the_message_row(self):
        d = make_dash()
        for error, expected in (
            ({"kind": "auth", "msg": "401 - check JIRA_API_TOKEN"},
             " jira: 401 — check JIRA_API_TOKEN  (Enter=set credentials · r=retry)"),
            ({"kind": "rate", "msg": "rate limited", "retry_at": _jira.iso_utc(time.time() + 42)},
             " jira: rate limited — retry in 4"),
            ({"kind": "net", "msg": "[Errno 61] Connection refused"},
             " jira: Jira unreachable (connection refused)  (r=retry)"),
        ):
            self.set_error(d, error)
            texts = draw_texts(d, 24, 80)
            self.assertTrue(any(t.startswith(expected) for t in texts), expected)
            self.assertFalse(any("Errno" in t for t in texts))

    def test_backoff_title_drops_the_auto_suffix(self):
        d = make_dash()
        title = lambda: next(t for t in draw_texts(d, 24, 120) if "sort:" in t)
        self.assertIn("auto:120s", title())
        self.set_error(d, {"kind": "rate", "msg": "x", "retry_at": _jira.iso_utc(time.time() + 60)})
        text = title()
        self.assertRegex(text, r"cached .* ago · retry in \d+s")
        self.assertNotIn("auto:", text)

    def test_stale_cache_age_uses_the_warning_tone(self):
        d = make_dash()
        d.jira.cache["synced_at"] = _jira.iso_utc(time.time() - 3600)
        d.scr.getmaxyx.return_value = (24, 120)
        d.scr.addnstr.reset_mock()
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        warn = [c.args for c in d.scr.addnstr.call_args_list if c.args[2].startswith("cached ")]
        self.assertEqual(len(warn), 1)
        self.assertEqual(warn[0][2], "cached 1h ago")
        self.assertEqual(warn[0][4], dash.C_YELLOW << 8)
        d.jira.cache["synced_at"] = _jira.iso_utc(time.time() - 30)
        d.scr.addnstr.reset_mock()
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        self.assertFalse([c for c in d.scr.addnstr.call_args_list if c.args[2].startswith("cached ")])

    def test_too_small_message_names_the_needed_size(self):
        d = make_dash()
        self.assertIn("Terminal too small — need 40×9", draw_texts(d, 8, 80))

    def test_selected_card_shows_marker(self):
        d = make_dash()
        d.selected = {"PROJ-1"}
        texts = draw_texts(d)
        self.assertTrue(any("●" in t and "PROJ-1" in t for t in texts))


class MouseTests(unittest.TestCase):
    def y_of(self, d, key):
        for y0, y1, x0, x1, kind, payload in d.jira_hits:
            row = d.jira_rows[payload] if isinstance(payload, int) else None
            if kind == "ticket" and row.card["key"] == key:
                return y0
            if kind == "header" and key == "#" + row.group.id:
                return y0
        raise AssertionError(key)

    def test_header_click_folds_its_group(self):
        d = make_dash()
        draw_texts(d)
        d._on_mouse(5, self.y_of(d, "#stage"), curses.BUTTON1_CLICKED)
        self.assertEqual(d._jira_cursor_row().group.id, "stage")
        self.assertTrue(d._jira_cursor_row().group.folded)

    def test_wheel_moves_three_rows(self):
        d = make_dash()
        draw_texts(d)
        wheel_down = getattr(curses, "BUTTON5_PRESSED", 0) or curses.REPORT_MOUSE_POSITION
        d._on_mouse(26, 12, wheel_down)
        self.assertEqual(d.jira_cursor, 3)
        d._on_mouse(26, 12, curses.BUTTON4_PRESSED)
        self.assertEqual(d.jira_cursor, 0)

    def test_row_click_moves_cursor_and_double_click_opens_modal(self):
        d = make_dash()
        draw_texts(d)
        d._jira_modal = mock.Mock()
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._on_mouse(30, self.y_of(d, "PROJ-3"), curses.BUTTON1_CLICKED)
            self.assertEqual(d._jira_cursor_key(), "PROJ-3")
            d._jira_modal.assert_not_called()
            d._on_mouse(30, self.y_of(d, "PROJ-4"), curses.BUTTON1_DOUBLE_CLICKED)
        d._jira_modal.assert_called_once_with("PROJ-4")
        opener.assert_not_called()

    def test_pr_label_click_opens_url(self):
        d = make_dash()
        card = d.jira_board["columns"][0]["cards"][0]
        card["links"] = {"prs": [("MC#2674✓A", "https://gh/pr/1")], "jobs": 0}
        d._jira_build_list()
        draw_texts(d, 40, 120)
        hit = next(h for h in d.jira_hits if h[4] == "pr")
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._on_mouse(hit[2], hit[0], curses.BUTTON1_CLICKED)
        opener.assert_called_once_with(["https://gh/pr/1"])

    def test_compact_band_has_no_pr_hit(self):
        d = make_dash()
        d.jira_board["columns"][0]["cards"][0]["links"] = {"prs": [("MC#1✓A", "u")], "jobs": 1}
        d._jira_build_list()
        draw_texts(d, 40, 60)
        self.assertFalse([h for h in d.jira_hits if h[4] == "pr"])
        self.assertTrue([h for h in d.jira_hits if h[4] == "jobs"])


class ViewBlockDrawTests(unittest.TestCase):
    def drawn(self, d):
        draw_texts(d)
        return [(c.args[0], c.args[1], c.args[2]) for c in d.scr.addnstr.call_args_list]

    def test_jobs_tab_draws_sort_and_group_boxes(self):
        d = make_dash(tab=dash.TAB_JOBS)
        calls = self.drawn(d)
        row = lambda y: "".join(t for yy, _x, t in calls if yy == y)
        self.assertIn(" sort: ", row(dash.VIEW_Y))
        self.assertIn("date", row(dash.VIEW_Y))
        self.assertIn(" group: ", row(dash.VIEW_Y))
        self.assertIn("╭", row(dash.VIEW_TOP_Y))
        self.assertIn("╮", row(dash.VIEW_TOP_Y))
        self.assertIn("┴", row(dash.TABLE_TOP_Y))
        self.assertEqual(
            [a for _x0, _x1, a in d._view_items],
            # The emoji chips fold at this width, so every box fits.
            ["_action_pick_sort_mode", "_action_pick_group_mode",
             "_action_toggle_hide_done", "_toggle_prioritize",
             "_action_toggle_only_chains", "_toggle_flat_view",
             "_action_toggle_only_queues", "_action_show_legend",
             "_action_save_view", "_action_load_view"],
        )
        tabs_row = row(dash.TABS_Y)
        self.assertNotIn("sort:", tabs_row)
        self.assertNotIn("group:", tabs_row)

    def test_focused_box_is_highlighted(self):
        d = make_dash(tab=dash.TAB_JOBS)
        d._view_focus = 1
        draw_texts(d)
        attrs = [
            c.args[-1] for c in d.scr.addnstr.call_args_list
            if c.args[0] == dash.VIEW_Y and "group:" in c.args[2]
        ]
        self.assertTrue(attrs)
        self.assertTrue(attrs[0] & curses.A_BOLD)

    def test_prs_tab_has_no_view_block(self):
        d = make_dash(tab=dash.TAB_PRS)
        calls = self.drawn(d)
        self.assertEqual(d._view_items, ())
        self.assertFalse([
            t for y, _x, t in calls if y > dash.MSG_Y and ("╭" in t or "┴" in t)
        ])
        self.assertTrue(any(
            y == dash.PLAIN_LAYOUT.sep_y and t.startswith("─") for y, _x, t in calls
        ))


class ModelsRowTests(unittest.TestCase):
    LABELS = ("Claude ", "Devin ")

    def drawn(self, d):
        draw_texts(d)
        return [(c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list]

    def test_models_drawn_on_their_own_row(self):
        with mock.patch.object(dash, "_get_model", return_value="claude-opus-4-6"):
            d = make_dash(tab=dash.TAB_JOBS)
            calls = self.drawn(d)
            ys = {y for y, t in calls if t in self.LABELS}
            self.assertEqual(ys, {dash.MODELS_Y})
            tab_rows = (dash.TABS_TOP_Y, dash.TABS_Y, dash.TABS_BASE_Y)
            self.assertFalse(
                [t for y, t in calls if y in tab_rows and t in self.LABELS]
            )
            self.assertTrue(d._topbar_items)
            self.assertTrue(all(x0 >= 1 for x0, _x1, _a in d._topbar_items))

    def test_models_hidden_on_prs_and_jira_tabs(self):
        for tab in (dash.TAB_PRS, dash.TAB_JIRA):
            with self.subTest(tab=tab), mock.patch.object(
                dash, "_get_model", return_value="claude-opus-4-6"
            ):
                d = make_dash(tab=tab)
                calls = self.drawn(d)
                self.assertFalse([t for _y, t in calls if t in self.LABELS])
                self.assertFalse([t for y, t in calls if y == dash.MODELS_Y])
                self.assertEqual(d._topbar_items, ())

    def test_tabs_sit_above_everything_else(self):
        self.assertEqual(dash.TABS_TOP_Y, 0)
        self.assertEqual(dash.TABS_Y, 1)
        self.assertEqual(dash.TABS_BASE_Y, 2)
        self.assertLess(dash.TABS_BASE_Y, dash.MODELS_Y)
        self.assertLess(dash.MODELS_Y, dash.MSG_Y)
        self.assertLess(dash.MSG_Y, dash.PLAIN_LAYOUT.header_y)
        self.assertLess(dash.PLAIN_LAYOUT.header_y, dash.PLAIN_LAYOUT.sep_y)
        self.assertLess(dash.PLAIN_LAYOUT.sep_y, dash.PLAIN_LAYOUT.rows_y)

    def test_click_on_models_row_opens_picker(self):
        d = make_dash(tab=dash.TAB_JOBS)
        draw_texts(d)
        d._action_pick_devin_model = mock.Mock()
        x0, _x1, _a = next(
            i for i in d._topbar_items if i[2] == "_action_pick_devin_model"
        )
        d._on_mouse(x0, dash.MODELS_Y, curses.BUTTON1_CLICKED)
        d._action_pick_devin_model.assert_called_once()
        d._on_mouse(x0, dash.TABS_BASE_Y, curses.BUTTON1_CLICKED)
        d._action_pick_devin_model.assert_called_once()

    def test_click_on_models_row_is_inert_on_jira_tab(self):
        d = make_dash(tab=dash.TAB_JIRA)
        draw_texts(d)
        d._action_pick_devin_model = mock.Mock()
        d._on_mouse(10, dash.MODELS_Y, curses.BUTTON1_CLICKED)
        d._action_pick_devin_model.assert_not_called()


class TabRowTests(unittest.TestCase):
    LABELS = ("1:Jobs", "2:PRs", "3:Jira", "4:Docker")

    def draw_calls(self, d):
        draw_texts(d)
        return [(c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list]

    def span_of(self, d, name):
        return next(s for s in d._tab_spans if s[2] == name)

    def test_tabs_drawn_on_their_own_row(self):
        for tab in (dash.TAB_JOBS, dash.TAB_JIRA):
            with self.subTest(tab=tab):
                d = make_dash(tab=tab)
                d.flash_msg = "hello"
                calls = self.draw_calls(d)
                boxed = [f"│ {label} │" for label in self.LABELS]
                tab_ys = {y for y, t in calls if t in boxed}
                self.assertEqual(tab_ys, {dash.TABS_Y})
                self.assertEqual([t for y, t in calls if t in boxed], boxed)
                counts = "jobs" if tab == dash.TAB_JOBS else d._jira_title_counts().strip()
                self.assertTrue(any(
                    y == dash.TABS_BASE_Y and counts in t for y, t in calls
                ))
                self.assertIn((dash.MSG_Y, " hello"), calls)
                active = self.LABELS[0] if tab == dash.TAB_JOBS else self.LABELS[2]
                cap = "╭" + "─" * (len(active) + 2) + "╮"
                self.assertIn((dash.TABS_TOP_Y, cap), calls)
                base = "".join(t for y, t in calls if y == dash.TABS_BASE_Y)
                self.assertEqual(base.count("╯"), 1)
                self.assertEqual(base.count("╰"), 1)
                self.assertEqual(base.count("┴"), 6)

    def test_zombie_mode_draws_no_tabs(self):
        d = make_dash(tab=dash.TAB_JOBS)
        d.zombie_mode = True
        calls = self.draw_calls(d)
        self.assertFalse([t for _y, t in calls if t in self.LABELS])
        self.assertEqual(d._tab_spans, [])

    def test_click_routes_to_tab(self):
        for tab in (dash.TAB_JOBS, dash.TAB_JIRA):
            with self.subTest(tab=tab):
                d = make_dash(tab=tab)
                draw_texts(d)
                d._switch_tab = mock.Mock()
                x0, x1, _ = self.span_of(d, dash.TAB_PRS)
                d._on_mouse(x0 + 1, dash.TABS_Y, curses.BUTTON1_CLICKED)
                d._switch_tab.assert_called_once_with(dash.TAB_PRS)

                for y in (dash.TABS_TOP_Y, dash.TABS_BASE_Y):
                    d._switch_tab.reset_mock()
                    d._on_mouse(x0, y, curses.BUTTON1_CLICKED)
                    d._switch_tab.assert_called_once_with(dash.TAB_PRS)

                d._switch_tab.reset_mock()
                ax0, _, _ = self.span_of(d, tab)
                d._on_mouse(ax0, dash.TABS_Y, curses.BUTTON1_CLICKED)
                last_end = max(s[1] for s in d._tab_spans)
                d._on_mouse(last_end + 5, dash.TABS_Y, curses.BUTTON1_CLICKED)
                d._on_mouse(x1 - 1, dash.TABS_Y, curses.BUTTON4_PRESSED)
                d._switch_tab.assert_not_called()


class RenderCliTests(unittest.TestCase):
    def run_main(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["sb-agents-dash.py", *argv]), \
                mock.patch.dict(os.environ, env or {}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            dash.main()
        return out.getvalue(), err.getvalue()

    def write_cache(self):
        cache = _jira.fresh_cache("https://jira.test")
        cache["synced_at"] = _jira.iso_utc(time.time())
        for raw in raw_issues():
            issue = _jira.normalize_issue(raw, base_url="https://jira.test")
            cache["issues"][issue["key"]] = issue
        _jira.save_jira_cache(cache)

    def test_text_render_and_hyperlinks(self):
        self.write_cache()
        base = ["--render", "--tab", "jira", "--jira-from-cache"]
        out, err = self.run_main(*base, "--hyperlinks", "never")
        self.assertIn("## In Progress (4)", out)
        self.assertIn("## Blocked (1)", out)
        self.assertNotIn("\x1b]8", out)
        self.assertEqual(err, "")
        out, _ = self.run_main(*base, "--hyperlinks", "always")
        self.assertIn("\x1b]8;;https://jira.test/browse/PROJ-1\x1b\\PROJ-1\x1b]8;;\x1b\\", out)
        plain, _ = self.run_main(*base, "--hyperlinks", "never", "--width", "80")
        self.assertIn("    PROJ-2  ", plain)
        self.assertTrue(all(len(line) <= 79 for line in plain.splitlines()))
        unlimited, _ = self.run_main(*base, "--hyperlinks", "never")
        self.assertNotIn("…", unlimited)
        out, _ = self.run_main(*base, "--hyperlinks", "never", "--filter", "alpha")
        self.assertIn("PROJ-1", out)
        self.assertNotIn("PROJ-2", out)

    def test_render_carries_pr_labels_and_job_counts(self):
        self.write_cache()
        jobs_dir = TMP / "render-jobs"
        (jobs_dir / "jobaaaa1").mkdir(parents=True, exist_ok=True)
        (jobs_dir / "jobaaaa1" / "state.json").write_text(json.dumps({
            "name": "implement beta", "state": "working", "backend": "claude",
            "createdAt": _jira.iso_utc(time.time()), "updatedAt": _jira.iso_utc(time.time()),
            "sessionId": "jobaaaa1", "cwd": str(TMP),
        }))
        sidecar = TMP / "render-sidecar.json"
        sidecar.write_text(json.dumps({"jobaaaa1": {"jiraLinks": ["PROJ-2"]}}))
        url = "https://github.com/my-org/my-web-app/pull/547"
        pr = {"id": url, "url": url, "repo": "my-org/my-web-app",
              "repo_short": "my-web-app", "number": 547, "title": "fix: PROJ-2 retry",
              "author": "me", "is_draft": False, "is_issue": False, "created": "", "updated": "",
              "kind": "mine", "ci": "SUCCESS", "review_decision": "APPROVED", "head_ref": "x"}
        prs = {k: [] for k in dash.PR_KINDS}
        prs["mine"] = [pr]
        env = {"SB_AGENTS_JOBS_DIR": str(jobs_dir), "SB_AGENTS_SIDECAR": str(sidecar)}
        with mock.patch.object(dash, "load_prs_cache", return_value=(prs, "")):
            out, _ = self.run_main("--render", "--tab", "jira", "--jira-from-cache",
                                   "--hyperlinks", "never", "--width", "100", env=env)
        row = next(line for line in out.splitlines() if "PROJ-2 " in line)
        self.assertIn("MWA#547✓A ⚙1", row)

    def test_no_color_env_turns_ansi_off_unless_forced(self):
        self.write_cache()
        base = ["--render", "--tab", "jira", "--jira-from-cache", "--hyperlinks", "never"]
        class Tty(io.StringIO):
            def isatty(self):
                return True
        def run(color, env):
            out, err = Tty(), io.StringIO()
            with mock.patch.object(sys, "argv", ["sb-agents-dash.py", *base, "--color", color]), \
                    mock.patch.dict(os.environ, env), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                dash.main()
            return out.getvalue()
        os.environ.pop("NO_COLOR", None)
        self.assertIn("\x1b[", run("auto", {}))
        self.assertNotIn("\x1b[", run("auto", {"NO_COLOR": "1"}))
        self.assertIn("\x1b[", run("always", {"NO_COLOR": "1"}))

    def test_json_render_keys_are_column_ids(self):
        self.write_cache()
        out, _ = self.run_main("--render-json", "--tab", "jira", "--jira-from-cache")
        data = json.loads(out)
        self.assertEqual(list(data)[:3], ["progress", "blocked", "review"])
        self.assertEqual(len(data["progress"]), 4)

    def test_empty_cache_prints_hint_to_stderr(self):
        Path(os.environ["SB_AGENTS_JIRA_CACHE"]).unlink(missing_ok=True)
        out, err = self.run_main("--render", "--tab", "jira", "--jira-from-cache", "--hyperlinks", "never")
        self.assertEqual(out, "")
        self.assertIn("No Jira cache yet", err)

    def test_live_render_without_credentials_exits_1(self):
        with self.assertRaises(SystemExit) as ctx:
            self.run_main("--render", "--tab", "jira", env={"JIRA_EMAIL": "", "JIRA_API_TOKEN": ""})
        self.assertEqual(ctx.exception.code, 1)


def jane_issue(key="PROJ-11", **kw):
    kw.setdefault("summary", "Ticket from Jane")
    kw.setdefault("assignee", fake_jira.OTHER)
    return fake_jira.raw_issue(key, **kw)


def make_with(*extra, **kw):
    (TMP / "prefs.json").unlink(missing_ok=True)
    d = make_dash(issues=raw_issues() + list(extra), **kw)
    d.jira_error = ""
    return d


def issue_gets(d, key):
    return [c for c in d.fake.calls if c[0] == "GET" and c[1] == "/rest/api/2/issue/" + key]


def search_calls(d):
    return [c for c in d.fake.calls if c[1] == "/rest/api/2/search/jql"]


def agile_calls(d):
    return [c for c in d.fake.calls if "/rest/agile/" in c[1]]


def set_status(d, key, name, category="indeterminate"):
    raw = next(i for i in d.fake.issues if i["key"] == key)
    raw["fields"]["status"] = {"name": name, "statusCategory": {"key": category}}


def set_assignee(d, key, person):
    raw = next(i for i in d.fake.issues if i["key"] == key)
    raw["fields"]["assignee"] = None if person is None else {
        k: v for k, v in person.items() if k != "emailAddress"
    }


def disk_pins(d):
    return _jira.load_jira_pins(d.jobs_dir)


class WatchTests(unittest.TestCase):
    def test_w_watches_then_unwatches_with_ghost(self):
        d = make_with(jane_issue())
        d._jira_select_key("PROJ-11")
        d._handle_jira_key(ord("w"))
        self.assertEqual(d.flash_msg, "Watching PROJ-11")
        self.assertEqual(disk_pins(d)["watched"], ["PROJ-11"])
        self.assertIsNotNone(d._jira_thread)
        self.assertIn("@" + _jira.first_name("Jane Doe"), " ".join(draw_texts(d, 40, 400)))
        wait_sync(d)
        d._handle_jira_key(ord("w"))
        self.assertEqual(d.flash_msg, "Unwatched PROJ-11")
        ghost = d.jira.cache["ghosts"]["PROJ-11"]
        self.assertEqual((ghost["reason"], ghost["to"]), ("unwatched", "Jane Doe"))
        self.assertIn("PROJ-11", d.jira_ghosts_session)
        self.assertEqual(disk_pins(d)["watched"], [])
        card = d._jira_card_for("PROJ-11")
        self.assertTrue(card["ghost"])
        self.assertIn("↷", " ".join(draw_texts(d, 40, 400)))

    def test_unwatch_of_mine_creates_no_ghost(self):
        d = make_with()
        d.jira.pins["watched"] = ["PROJ-2"]
        d._jira_select_key("PROJ-2")
        d._handle_jira_key(ord("w"))
        self.assertEqual(d.flash_msg, "Unwatched PROJ-2")
        self.assertNotIn("PROJ-2", d.jira.cache["ghosts"])
        self.assertNotIn("PROJ-2", d.jira_ghosts_session)

    def test_w_on_ghost_converts_to_watch(self):
        d = make_with(jane_issue())
        d.jira.cache["ghosts"]["PROJ-11"] = {"reason": "reassigned", "to": "Jane Doe",
                                             "at": _jira.iso_utc(time.time())}
        d.jira_ghosts_session = {"PROJ-11"}
        d._rebuild_rows()
        d._jira_select_key("PROJ-11")
        d._handle_jira_key(ord("w"))
        self.assertNotIn("PROJ-11", d.jira.cache["ghosts"])
        self.assertNotIn("PROJ-11", d.jira_ghosts_session)
        self.assertEqual(disk_pins(d)["watched"], ["PROJ-11"])
        self.assertFalse(d._jira_card_for("PROJ-11")["ghost"])

    def test_multi_select_watch(self):
        d = make_with(jane_issue(), jane_issue("PROJ-12"))
        d.selected = {"PROJ-11", "PROJ-12"}
        d._handle_jira_key(ord("w"))
        self.assertEqual(d.flash_msg, "Watching 2 ticket(s)")
        self.assertEqual(set(disk_pins(d)["watched"]), {"PROJ-11", "PROJ-12"})
        self.assertEqual(d.selected, set())

    def test_w_without_target_flashes(self):
        d = make_with()
        d._jira_cursor_card = lambda: None
        d._handle_jira_key(ord("w"))
        self.assertEqual(d.flash_msg, "Select a ticket first")

    def test_watch_key_by_url_validates_with_one_get(self):
        d = make_with()
        d.fake.issues.append(jane_issue("PROJ-12"))
        d._input_prompt = lambda *a, **k: "https://jira.test/browse/PROJ-12"
        d._handle_jira_key(ord("W"))
        self.assertEqual(d.flash_msg, "Watching PROJ-12")
        self.assertEqual(len(issue_gets(d, "PROJ-12")), 1)
        self.assertIn("PROJ-12", keys_in(d, "progress"))
        self.assertEqual(disk_pins(d)["watched"], ["PROJ-12"])
        wait_sync(d)
        calls = d.fake.calls
        self.assertLess(calls.index(issue_gets(d, "PROJ-12")[0]), calls.index(search_calls(d)[0]))
        self.assertEqual(len(issue_gets(d, "PROJ-12")), 1)
        d._handle_jira_key(ord("W"))
        self.assertEqual(d.flash_msg, "Already watching PROJ-12")

    def test_watch_key_rejections(self):
        d = make_with()
        for text, want in (("PROJ-999", "PROJ-999 not found on Jira"),
                           ("garbage", "Not a Jira key: garbage")):
            d._input_prompt = lambda *a, text=text, **k: text
            d._handle_jira_key(ord("W"))
            self.assertEqual(d.flash_msg, want)
            self.assertEqual(disk_pins(d)["watched"], [])
        d.flash_msg = ""
        d._input_prompt = lambda *a, **k: None
        n = len(d.fake.calls)
        d._handle_jira_key(ord("W"))
        self.assertEqual((d.flash_msg, len(d.fake.calls)), ("", n))

    def test_watch_key_without_credentials(self):
        d = make_with(client=False)
        d._input_prompt = lambda *a, **k: self.fail("prompted")
        d._handle_jira_key(ord("W"))
        self.assertIn("JIRA_EMAIL", d.flash_msg)

    def test_watched_key_enters_full_sync_jql_and_filter(self):
        d = make_with(jane_issue())
        d._jira_select_key("PROJ-11")
        d._handle_jira_key(ord("w"))
        wait_sync(d)
        d._start_jira_sync("full", force=True)
        wait_sync(d)
        self.assertIn("key in (PROJ-11)", search_calls(d)[-1][2]["jql"])
        d.search = "is:watched"
        d._rebuild_rows()
        shown = [c["key"] for col in d.jira_board["columns"] for c in col["cards"]]
        self.assertEqual(shown, ["PROJ-11"])


class NotifyTests(unittest.TestCase):
    def setUp(self):
        self.d = d = make_with(jane_issue())
        self.sent = []
        d._jira_notifier = lambda *a: self.sent.append(a)
        d.jira.pins["watched"] = ["PROJ-11"]
        d.fake.incremental_keys = {"PROJ-11"}

    def sync(self):
        self.d._start_jira_sync("incremental", force=True)
        wait_sync(self.d)

    def test_status_change_notifies_once(self):
        set_status(self.d, "PROJ-11", "Staged")
        self.sync()
        self.assertEqual(self.sent, [(
            "PROJ-11 → Staged", "Ticket from Jane", "https://jira.test/browse/PROJ-11")])
        self.sync()
        self.assertEqual(len(self.sent), 1)

    def test_throttle_per_ticket(self):
        set_status(self.d, "PROJ-11", "Staged")
        self.sync()
        set_assignee(self.d, "PROJ-11", {"accountId": "712020:bob", "displayName": "Bob Stone"})
        self.sync()
        self.assertEqual(len(self.sent), 1)
        self.d._jira_notified["PROJ-11"] -= 601
        set_assignee(self.d, "PROJ-11", None)
        self.sync()
        self.assertEqual([s[0] for s in self.sent], ["PROJ-11 → Staged", "PROJ-11 unassigned"])

    def test_status_and_assignee_in_one_notification(self):
        set_status(self.d, "PROJ-11", "Staged")
        set_assignee(self.d, "PROJ-11", {"accountId": "712020:bob", "displayName": "Bob Stone"})
        self.sync()
        self.assertEqual([s[0] for s in self.sent], ["PROJ-11 → Staged"])

    def test_only_watched_or_pinned_tickets(self):
        d = self.d
        d.fake.incremental_keys = {"PROJ-11", "PROJ-3", "PROJ-4"}
        d.jira.pins["pinned"] = ["PROJ-3"]
        for key in ("PROJ-3", "PROJ-4"):
            set_status(d, key, "In Review")
        self.sync()
        self.assertEqual([s[0] for s in self.sent], ["PROJ-3 → In Review"])

    def test_disabled(self):
        self.d.jira_notify = False
        set_status(self.d, "PROJ-11", "Staged")
        self.sync()
        self.assertEqual(self.sent, [])

    def test_failed_sync_does_not_notify(self):
        set_status(self.d, "PROJ-11", "Staged")
        self.d.fake.fail_next(500, {"errorMessages": ["boom"]})
        self.sync()
        self.assertEqual(self.sent, [])

    def test_env_silences(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_NOTIFY": "0"}):
            self.assertFalse(_jira.jira_notify_enabled({"jira_notify_watched": True}))

    def test_default_delivery_prefers_terminal_notifier(self):
        with mock.patch.object(dash.shutil, "which", return_value="/bin/tn"), \
                mock.patch.object(dash.subprocess, "Popen") as popen:
            dash._deliver_jira_notification("T", "S", "U")
        self.assertEqual(popen.call_args.args[0],
                         ["terminal-notifier", "-title", "T", "-subtitle", "S", "-open", "U"])
        with mock.patch.object(dash.shutil, "which", return_value=None), \
                mock.patch.object(dash, "_osascript") as osa:
            dash._deliver_jira_notification("T", "S", "U")
        self.assertIn('display notification "S" with title "T"', osa.call_args.args[0])

    def test_render_never_notifies(self):
        cache = _jira.fresh_cache("https://jira.test")
        cache["synced_at"] = _jira.iso_utc(time.time())
        for raw in raw_issues():
            issue = _jira.normalize_issue(raw, base_url="https://jira.test")
            cache["issues"][issue["key"]] = issue
        _jira.save_jira_cache(cache)
        argv = ["sb-agents-dash.py", "--render", "--tab", "jira", "--jira-from-cache"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(dash, "_deliver_jira_notification") as deliver, \
                contextlib.redirect_stdout(io.StringIO()):
            dash.main()
        deliver.assert_not_called()


class SprintJoinTests(unittest.TestCase):
    ENTRY = {"id": "91", "name": "In Review", "to": "In Review",
             "category": "indeterminate", "via": ""}
    ACTIVE = [{"id": 1234, "name": "PROJ 2026-20", "state": "active"}]
    CLOSED = [{"id": 99, "name": "PROJ 2026-19", "state": "closed"}]

    def make(self, *extra, answer=True):
        d = make_with(*extra)
        d.confirms = []

        def confirm(title, items, **_):
            d.confirms.append(title)
            return answer

        d._confirm = confirm
        d._jira_sprint_notes = []
        return d

    def move(self, d, key="PROJ-2", entry=None):
        return d._jira_apply_transition(key, entry or self.ENTRY, key)

    def posts(self, d):
        return [c for c in agile_calls(d) if c[0] == "POST"]

    def test_own_active_sprint_skips_agile(self):
        d = self.make(fake_jira.raw_issue("PROJ-20", sprint=self.ACTIVE))
        d.fake.issues = [i for i in d.fake.issues if i["key"] != "PROJ-2"] + [
            fake_jira.raw_issue("PROJ-2", status="In Progress", sprint=self.ACTIVE)]
        d.jira.cache["issues"]["PROJ-2"] = _jira.normalize_issue(
            d.fake.issues[-1], base_url="https://jira.test")
        self.assertIsNone(self.move(d))
        self.assertEqual(agile_calls(d), [])
        self.assertEqual(d._jira_sprint_notes, [])

    def test_sibling_sprint_posts_without_board_lookup(self):
        d = self.make(fake_jira.raw_issue("PROJ-20", sprint=self.ACTIVE))
        d.jira.cache["issues"]["PROJ-2"]["sprint"] = {"id": 99, "name": "old", "state": "closed"}
        self.assertIsNone(self.move(d))
        self.assertEqual([(c[1], c[3]) for c in agile_calls(d)],
                         [("/rest/agile/1.0/sprint/1234/issue", {"issues": ["PROJ-2"]})])
        self.assertEqual(d._jira_sprint_notes, ["added to PROJ 2026-20"])

    def test_board_lookup_cached_for_next_ticket(self):
        d = self.make()
        self.move(d)
        self.assertEqual([c[1] for c in agile_calls(d)], [
            "/rest/agile/1.0/board", "/rest/agile/1.0/board/7/sprint",
            "/rest/agile/1.0/sprint/1234/issue"])
        self.assertEqual(d.jira.cache["sprints"]["PROJ"]["id"], 1234)
        d.jira.cache["issues"]["PROJ-2"]["sprint"] = None
        d.fake.calls.clear()
        self.move(d, "PROJ-3")
        self.assertEqual([c[1] for c in agile_calls(d)], ["/rest/agile/1.0/sprint/1234/issue"])

    def test_no_active_sprint_note_and_negative_cache(self):
        d = self.make()
        d.fake.sprints = {7: []}
        self.assertIsNone(self.move(d))
        self.assertEqual(d._jira_sprint_notes, ["sprint: no active sprint for PROJ"])
        n = len(agile_calls(d))
        self.move(d, "PROJ-3")
        self.assertEqual(len(agile_calls(d)), n)

    def test_failure_only_flashes_and_keeps_status(self):
        d = self.make()
        d.jira.client.add_to_sprint = lambda sid, keys: (
            400, {"errorMessages": ["Issue cannot be added"]})
        self.assertIsNone(self.move(d))
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["status"], "In Review")
        raw = next(i for i in d.fake.issues if i["key"] == "PROJ-2")
        self.assertEqual(raw["fields"]["status"]["name"], "In Review")
        self.assertEqual(d._jira_sprint_notes, ["sprint: Issue cannot be added"])

    def test_disabled(self):
        d = self.make()
        d.jira_sprint_join = False
        self.move(d)
        self.assertEqual(agile_calls(d), [])
        self.assertEqual(d.confirms, [])

    def test_declined_once_stays_off_for_session(self):
        d = self.make(answer=False)
        self.move(d)
        self.assertEqual(agile_calls(d), [])
        self.assertEqual(d._jira_sprint_notes, ["sprint join off for this session"])
        self.move(d, "PROJ-3")
        self.assertEqual(len(d.confirms), 1)
        self.assertEqual(agile_calls(d), [])

    def test_accepted_once_asks_once(self):
        d = self.make()
        self.move(d)
        self.move(d, "PROJ-3")
        self.assertEqual(len(d.confirms), 1)
        self.assertIn("PROJ-2", d.confirms[0])
        self.assertEqual(len(self.posts(d)), 2)

    def test_done_transition_ignored(self):
        d = self.make()
        entry = dict(self.ENTRY, to="Done", name="Done", category="done")
        self.move(d, entry=entry)
        self.assertEqual(agile_calls(d), [])
        self.assertEqual(d.confirms, [])

    def test_no_notes_list_is_tolerated(self):
        d = self.make()
        d._jira_sprint_notes = None
        self.assertIsNone(self.move(d))

    def test_status_menu_flash(self):
        d = self.make()
        d._jira_select_key("PROJ-2")
        keys = iter([10])
        d._getch = lambda: next(keys)
        d._read_escape_seq = lambda: ""
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._handle_jira_key(ord("s"))
        self.assertEqual(d.flash_msg, "PROJ-2 → In Review · added to PROJ 2026-20")

    def test_settings_toggle(self):
        d = self.make()
        d._jira_sprint_join_session = True
        d._settings_jira_sprint_join()
        self.assertFalse(d.jira_sprint_join)
        self.assertIsNone(d._jira_sprint_join_session)
        self.assertEqual(d.flash_msg, "Sprint join off")
        self.assertFalse(json.loads((TMP / "prefs.json").read_text())["jira_sprint_join"])

    def test_notify_settings_toggle(self):
        d = self.make()
        with mock.patch.dict(os.environ):
            os.environ.pop("SB_AGENTS_JIRA_NOTIFY", None)
            d._settings_jira_notify()
            self.assertFalse(d.jira_notify)
            self.assertEqual(d.flash_msg, "Jira notifications off")
            self.assertFalse(json.loads((TMP / "prefs.json").read_text())["jira_notify_watched"])
            d._settings_jira_notify()
            self.assertTrue(d.jira_notify)
            os.environ["SB_AGENTS_JIRA_NOTIFY"] = "0"
            d._settings_jira_notify()
            self.assertFalse(d.jira_notify)
            self.assertIn("SB_AGENTS_JIRA_NOTIFY=0", d.flash_msg)


class WatchHelpTests(unittest.TestCase):
    def test_help_and_footer_list_watch_keys(self):
        d = make_dash()
        help_keys = [k for _, rows in d._help_sections() for k, _ in rows]
        self.assertIn("w", help_keys)
        self.assertIn("W", help_keys)
        menu_keys = {e[1] for e in dash.jira_action_entries({"key": "PROJ-1"}, 0)}
        self.assertTrue({"w", "W"} <= menu_keys)


if __name__ == "__main__":
    unittest.main()
