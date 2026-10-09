#!/usr/bin/env python3
"""Unit tests for the Jira tab in cb-agents-dash (fake Jira, mocked curses screen).

Never touches the network beyond the in-process FakeJira.

Run directly:  python3 tests/cb-agents/test_dash_jira.py
"""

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

_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "cb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
_jira = dash._jira

_tmp = tempfile.TemporaryDirectory()
TMP = Path(_tmp.name)
_patches = [
    mock.patch.dict(os.environ, {
        "CB_AGENTS_JIRA_CACHE": str(TMP / "jira-cache.json"),
        "CB_AGENTS_JIRA_COLUMNS": str(TMP / "jira-columns.json"),
        "CB_AGENTS_ENV_FILE": str(TMP / "no-such.env"),
        "CB_AGENTS_PRS_CACHE": str(TMP / "prs.json"),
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
        mk("PAYM-1", summary="Ticket alpha", status="Ready for Development"),
        mk("PAYM-2", summary="Ticket beta", status="In Progress", labels=["urgent"]),
        mk("PAYM-3", summary="Ticket gamma", status="In Progress"),
        mk("PAYM-4", summary="Ticket delta", status="In Progress"),
        mk("PAYM-5", summary="Ticket epsilon", status="In Progress"),
        mk("PAYM-6", summary="Ticket zeta", status="In Review", flagged=True),
        mk("PAYM-7", summary="Ticket eta", status="Staged"),
        mk("PAYM-8", summary="Ticket theta", status="Done", status_category="done"),
        mk("PAYM-9", summary="Ticket iota", status="Backlog", status_category="new"),
        mk("PAYM-10", summary="Ticket kappa", status="In Review"),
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
    d.jira_row, d.jira_vscroll = {}, {}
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
        d._handle_key(ord("["))
        self.assertEqual(d.tab, dash.TAB_JIRA)
        d = make_dash(dash.TAB_PRS)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_JIRA)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_JOBS)

    def test_tab_state_round_trip_keeps_jira_cursor(self):
        d = make_dash()
        d.jira_col = 2
        d.jira_row = {"progress": 2}
        d._handle_key(ord("1"))
        self.assertEqual(d.tab, dash.TAB_JOBS)
        d.jira_col, d.jira_row = 0, {}
        d._handle_key(ord("3"))
        self.assertEqual((d.jira_col, d.jira_row), (2, {"progress": 2}))

    def test_legacy_four_tuple_state_is_tolerated(self):
        d = make_dash(dash.TAB_JOBS)
        d._tab_state[dash.TAB_JIRA] = (0, 0, set(), "")
        d._switch_tab(dash.TAB_JIRA)
        self.assertEqual((d.jira_col, d.jira_row), (0, {}))

    def test_switch_without_jira_attrs_is_safe(self):
        d = make_dash(dash.TAB_JOBS)
        d.jira = None
        d._switch_tab(dash.TAB_PRS)
        self.assertEqual(d.tab, dash.TAB_PRS)


class BoardTests(unittest.TestCase):
    def test_columns_in_default_order_and_flagged_is_blocked(self):
        d = make_dash()
        self.assertEqual(
            col_ids(d), ["ready", "progress", "blocked", "review", "stage", "done", "other"]
        )
        self.assertEqual(keys_in(d, "blocked"), ["PAYM-6"])
        card = d.jira_board["columns"][2]["cards"][0]
        self.assertEqual(card["status_badge"], "In Review")
        self.assertEqual(d.rows, [])


class NavigationTests(unittest.TestCase):
    def test_down_up_stop_at_ends(self):
        d = make_dash()
        d.jira_col = 1
        for _ in range(10):
            d._handle_jira_key(curses.KEY_DOWN)
        self.assertEqual(d.jira_row["progress"], 3)
        for _ in range(10):
            d._handle_jira_key(curses.KEY_UP)
        self.assertEqual(d.jira_row["progress"], 0)

    def test_horizontal_move_lands_on_nearest_row(self):
        d = make_dash()
        d.jira_col = 1
        d.jira_row = {"progress": 3}
        d._handle_jira_key(curses.KEY_RIGHT)
        self.assertEqual((d.jira_col, d.jira_row["blocked"]), (2, 0))
        d._handle_jira_key(curses.KEY_LEFT)
        self.assertEqual((d.jira_col, d.jira_row["progress"]), (1, 0))

    def test_horizontal_move_uses_screen_position_with_vscroll(self):
        d = make_dash()
        d.jira_col = 1
        d.jira_row = {"progress": 3}
        d.jira_vscroll = {"progress": 2, "review": 0}
        d._jira_move_col(1)
        self.assertEqual(d.jira_row["blocked"], 0)

    def test_columns_do_not_wrap(self):
        d = make_dash()
        d._handle_jira_key(curses.KEY_LEFT)
        self.assertEqual(d.jira_col, 0)
        for _ in range(20):
            d._handle_jira_key(curses.KEY_RIGHT)
        self.assertEqual(d.jira_col, 6)

    def test_tab_key_equals_right(self):
        d = make_dash()
        d._handle_jira_key(9)
        self.assertEqual(d.jira_col, 1)
        d._handle_jira_key(curses.KEY_BTAB)
        self.assertEqual(d.jira_col, 0)

    def test_home_end_and_paging(self):
        d = make_dash()
        d.jira_col = 1
        d._handle_jira_key(curses.KEY_END)
        self.assertEqual(d.jira_row["progress"], 3)
        d._handle_jira_key(curses.KEY_HOME)
        self.assertEqual(d.jira_row["progress"], 0)
        d._handle_jira_key(curses.KEY_NPAGE)
        self.assertEqual(d.jira_row["progress"], 3)

    def test_space_selects_cursor_stays_and_targets_order(self):
        d = make_dash()
        d.jira_col = 1
        d._handle_jira_key(curses.KEY_DOWN)
        d._handle_jira_key(ord(" "))
        self.assertEqual(d.selected, {"PAYM-3"})
        self.assertEqual(d.jira_row["progress"], 1)
        d.jira_row["progress"] = 3
        d._handle_jira_key(ord(" "))
        d.jira_row["progress"] = 0
        d._handle_jira_key(ord(" "))
        self.assertEqual([c["key"] for c in d._jira_targets()], ["PAYM-2", "PAYM-3", "PAYM-5"])
        d._handle_jira_key(ord(" "))
        self.assertEqual(d.selected, {"PAYM-3", "PAYM-5"})

    def test_targets_default_to_cursor_card(self):
        d = make_dash()
        d.jira_col = 1
        d.jira_row = {"progress": 2}
        self.assertEqual([c["key"] for c in d._jira_targets()], ["PAYM-4"])

    def test_bare_escape_clears_selection(self):
        d = make_dash()
        d.selected = {"PAYM-1"}
        d._read_escape_seq = lambda: ""
        self.assertTrue(d._handle_key(27))
        self.assertEqual(d.selected, set())
        self.assertFalse(d._handle_key(27))


class ActionTests(unittest.TestCase):
    def test_open_uses_cursor_url_and_selection(self):
        d = make_dash()
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_jira_key(ord("o"))
            opener.assert_called_once_with(["https://jira.test/browse/PAYM-1"])
            self.assertEqual(d.flash_msg, "Opened 1 ticket(s) in browser")
            d.selected = {"PAYM-1", "PAYM-6"}
            opener.reset_mock(return_value=True)
            opener.return_value = 2
            d._handle_jira_key(ord("o"))
            urls = opener.call_args.args[0]
        self.assertEqual(urls, ["https://jira.test/browse/PAYM-1", "https://jira.test/browse/PAYM-6"])

    def test_copy_key_and_url(self):
        d = make_dash()
        d.selected = {"PAYM-1", "PAYM-6"}
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as copy:
            d._handle_jira_key(ord("y"))
            self.assertEqual(copy.call_args.args[0], "PAYM-1\nPAYM-6")
            self.assertEqual(d.flash_msg, "Copied 2 key(s)")
            d._handle_jira_key(ord("Y"))
            self.assertEqual(
                copy.call_args.args[0],
                "https://jira.test/browse/PAYM-1\nhttps://jira.test/browse/PAYM-6",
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
        self.assertNotIn("PAYM-1", sum((keys_in(d, c) for c in col_ids(d)), []))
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
        d.jira_col = 1
        d.jira_row = {"progress": 2}
        d._handle_jira_key(ord("r"))
        self.assertEqual(d.flash_msg, "Syncing Jira…")
        self.assertTrue(wait_sync(d))
        search = [c for c in d.fake.calls if c[1] == "/rest/api/2/search/jql"]
        self.assertIn("updated >= -", search[-1][2]["jql"])
        self.assertEqual(d._jira_cursor_key(), "PAYM-4")
        self.assertTrue(d.flash_msg.startswith("Jira synced"))
        self.assertIsNotNone(d.jira_synced_mono)

    def test_full_sync_turns_vanished_ticket_into_ghost_card(self):
        d = make_dash()
        d.fake.issues = [i for i in d.fake.issues if i["key"] != "PAYM-4"]
        d._handle_jira_key(ord("R"))
        self.assertEqual(d.flash_msg, "Full Jira sync…")
        self.assertTrue(wait_sync(d))
        search = [c for c in d.fake.calls if c[1] == "/rest/api/2/search/jql"]
        self.assertIn("resolution = Unresolved", search[-1][2]["jql"])
        self.assertNotIn("updated >=", search[-1][2]["jql"])
        self.assertIn("PAYM-4", d.jira.cache["ghosts"])
        self.assertIn("PAYM-4", d.jira_ghosts_session)
        card = next(c for c in d.jira_board["columns"][1]["cards"] if c["key"] == "PAYM-4")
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
        self.assertEqual(d.jira.hidden, {"ready"})
        self.assertNotIn("ready", col_ids(d))
        prefs = json.loads((TMP / "prefs.json").read_text())
        self.assertEqual(prefs["jira_hidden_columns"], ["ready"])
        keys = iter([ord(" "), 27])
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._settings_jira_columns()
        self.assertEqual(d.jira.hidden, set())
        self.assertEqual(json.loads((TMP / "prefs.json").read_text())["jira_hidden_columns"], [])
        self.assertIn("ready", col_ids(d))

    def test_settings_menu_lists_jira_columns(self):
        d = make_dash()
        called = []
        d._settings_jira_columns = lambda: called.append(1)
        d._read_escape_seq = lambda: ""
        keys = iter([curses.KEY_DOWN] * 5 + [10, ord("q")])
        d._getch = lambda: next(keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(called, [1])

    def test_help_covers_every_footer_key(self):
        d = make_dash()
        help_keys = [k for _, rows in d._help_sections() for k, _ in rows]
        special = {
            "1/2/3": ["1 / 2 / 3"],
            "←→↑↓": ["↑ / ↓", "← / →"],
            "Enter": ["Enter"],
            "y/Y": ["y", "Y"],
        }
        for token in dash.JIRA_FOOTER.split("  "):
            token = token.strip()
            if not token:
                continue
            key = token.split("=", 1)[0]
            for candidate in special.get(key, [key]):
                self.assertTrue(any(candidate in k for k in help_keys), candidate)

    def test_help_only_documents_phase_one_keys_and_tabs_row(self):
        d = make_dash()
        sections = d._help_sections()
        self.assertEqual(sections[0][1][0], ("1 / 2 / 3", "Jobs tab / PRs tab / Jira tab"))
        d.tab = dash.TAB_JOBS
        self.assertEqual(d._help_sections()[1:], dash.Dashboard.HELP_JOBS_SECTIONS)


class DrawSmokeTests(unittest.TestCase):
    def test_draw_at_widths(self):
        for w in (80, 120, 260):
            d = make_dash()
            texts = draw_texts(d, 40, w)
            self.assertTrue(any("3:Jira" in t for t in texts), w)
            slots, _l, _r = d._jira_layout(w)
            for col in [d.jira_board["columns"][ci] for ci, _x, _cw in slots]:
                self.assertTrue(
                    any(f"{col['title']} ({len(col['cards'])})" in t for t in texts),
                    (w, col["title"]),
                )
            foot = texts[-1]
            self.assertTrue(foot.startswith(" 1/2/3=tabs"))
            if w >= 260:
                self.assertIn("r=sync", foot)
            self.assertTrue(any("PAYM-1" in t for t in texts))

    def test_title_counts_and_opts(self):
        d = make_dash()
        texts = draw_texts(d)
        self.assertTrue(any("1 ready  4 in progress  1 blocked" in t for t in texts))
        self.assertTrue(any("cached" in t for t in draw_texts(d, 40, 200)))
        d.jira_synced_mono = time.monotonic()
        self.assertTrue(any("synced 0s ago" in t for t in draw_texts(d, 40, 200)))

    def test_narrow_width_shows_scroll_marker_and_hscroll_follows_cursor(self):
        d = make_dash()
        texts = draw_texts(d, 40, 80)
        self.assertTrue(any("›" in t for t in texts))
        self.assertFalse(any("‹" in t for t in texts))
        for _ in range(3):
            d._handle_jira_key(curses.KEY_RIGHT)
        texts = draw_texts(d, 40, 80)
        self.assertEqual(d.jira_hscroll, 1)
        self.assertTrue(any("‹" in t for t in texts))

    def test_vscroll_keeps_cursor_card_visible(self):
        d = make_dash()
        d.jira_col = 1
        d.jira_row = {"progress": 3}
        draw_texts(d, 10, 120)
        self.assertGreaterEqual(d.jira_vscroll["progress"], 2)

    def test_empty_board_messages(self):
        d = make_dash()
        d.jira.cache["issues"] = {}
        d._rebuild_rows()
        self.assertTrue(any("press r to sync" in t for t in draw_texts(d)))
        d.search = "zzz"
        d._rebuild_rows()
        self.assertTrue(any("No tickets match" in t for t in draw_texts(d)))

    def test_selected_card_shows_marker(self):
        d = make_dash()
        d.selected = {"PAYM-1"}
        texts = draw_texts(d)
        self.assertTrue(any("●" in t and "PAYM-1" in t for t in texts))


class MouseTests(unittest.TestCase):
    def test_header_click_moves_column(self):
        d = make_dash()
        draw_texts(d)
        d._on_mouse(52, 2, curses.BUTTON1_CLICKED)
        self.assertEqual(d.jira_col, 2)

    def test_wheel_moves_row_in_column_under_pointer(self):
        d = make_dash()
        draw_texts(d)
        wheel_down = getattr(curses, "BUTTON5_PRESSED", 0) or curses.REPORT_MOUSE_POSITION
        d._on_mouse(26, 10, wheel_down)
        self.assertEqual((d.jira_col, d.jira_row["progress"]), (1, 3))
        d._on_mouse(26, 10, curses.BUTTON4_PRESSED)
        self.assertEqual(d.jira_row["progress"], 0)

    def test_card_click_opens_modal(self):
        d = make_dash()
        draw_texts(d)
        d._jira_modal = mock.Mock()
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._on_mouse(26, 6, curses.BUTTON1_CLICKED)
        self.assertEqual((d.jira_col, d.jira_row["progress"]), (1, 1))
        d._jira_modal.assert_called_once_with("PAYM-3")
        opener.assert_not_called()

    def test_hscroll_arrow_click_shifts_view(self):
        d = make_dash()
        draw_texts(d, 40, 80)
        d._on_mouse(79, 2, curses.BUTTON1_CLICKED)
        self.assertEqual(d.jira_hscroll, 1)
        self.assertEqual(d.jira_col, 1)


class RenderCliTests(unittest.TestCase):
    def run_main(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["cb-agents-dash.py", *argv]), \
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
        self.assertIn("\x1b]8;;https://jira.test/browse/PAYM-1\x1b\\PAYM-1\x1b]8;;\x1b\\", out)
        out, _ = self.run_main(*base, "--hyperlinks", "never", "--filter", "alpha")
        self.assertIn("PAYM-1", out)
        self.assertNotIn("PAYM-2", out)

    def test_json_render_keys_are_column_ids(self):
        self.write_cache()
        out, _ = self.run_main("--render-json", "--tab", "jira", "--jira-from-cache")
        data = json.loads(out)
        self.assertEqual(list(data)[:3], ["ready", "progress", "blocked"])
        self.assertEqual(len(data["progress"]), 4)

    def test_empty_cache_prints_hint_to_stderr(self):
        Path(os.environ["CB_AGENTS_JIRA_CACHE"]).unlink(missing_ok=True)
        out, err = self.run_main("--render", "--tab", "jira", "--jira-from-cache", "--hyperlinks", "never")
        self.assertEqual(out, "")
        self.assertIn("No Jira cache yet", err)

    def test_live_render_without_credentials_exits_1(self):
        with self.assertRaises(SystemExit) as ctx:
            self.run_main("--render", "--tab", "jira", env={"JIRA_EMAIL": "", "JIRA_API_TOKEN": ""})
        self.assertEqual(ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
