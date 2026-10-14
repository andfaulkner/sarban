#!/usr/bin/env python3
"""Unit tests for the Jira tab's prioritise / colour / presets / board ergonomics.

No network, no real curses: a mocked screen and the in-process FakeJira.

Run directly:  python3 tests/cb-agents/test_dash_jira_board.py
"""

import contextlib
import curses
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402
import test_dash_jira as base  # noqa: E402

dash = base.dash
_jira = base._jira
TMP = base.TMP
PREFS = TMP / "prefs.json"

BUTTON = curses.BUTTON1_CLICKED
DOUBLE = curses.BUTTON1_DOUBLE_CLICKED
ENTER, ESC = 10, 27


def setUpModule():
    base.setUpModule()


def tearDownModule():
    base.tearDownModule()


def ago(days=0, hours=0):
    return _jira.iso_utc(time.time() - days * 86400 - hours * 3600)


def raw_issues():
    mk = fake_jira.raw_issue
    fresh = ago(hours=1)

    def issue(key, **kw):
        kw.setdefault("updated", fresh)
        kw.setdefault("created", ago(days=20))
        return mk(key, **kw)

    return [
        issue("PAYM-1", summary="Ticket alpha", status="Ready for Development",
              priority="Standard", updated=ago(days=8)),
        issue("PAYM-2", summary="Ticket beta", status="In Progress", priority="Blocker",
              issue_type="Bug"),
        issue("PAYM-3", summary="Ticket gamma", status="In Progress", priority="Major",
              updated=ago(days=6)),
        issue("PAYM-4", summary="Ticket delta", status="In Progress", priority="Minor",
              updated=ago(hours=3)),
        issue("PAYM-5", summary="Ticket epsilon", status="In Progress", priority="Trivial",
              updated=ago(days=4),
              sprint=[{"id": 1, "name": "PAYM 2026-20", "state": "active"}]),
        issue("PAYM-6", summary="Ticket zeta", status="In Review", flagged=True,
              priority="Critical"),
        issue("PAYM-7", summary="Ticket eta", status="Staged", issue_type="Bug"),
        issue("PAYM-8", summary="Ticket theta", status="Done", status_category="done"),
        issue("PAYM-9", summary="Ticket iota", status="Backlog", status_category="new"),
        issue("PAYM-10", summary="Ticket kappa", status="In Review"),
        issue("SEC-1", summary="Ticket sec", status="In Progress", project="SEC"),
    ]


def make_dash(tab=dash.TAB_JIRA, issues=None):
    d = base.make_dash(tab=tab, issues=raw_issues() if issues is None else issues)
    d.jira.pins = {"pinned": [], "current": [], "watched": []}
    d._rebuild_rows()
    return d


def col_index(d, col_id):
    return col_ids(d).index(col_id)


def col_ids(d):
    return base.col_ids(d)


def keys_in(d, col_id):
    return base.keys_in(d, col_id)


def focus(d, col_id, key=None):
    d.jira_col = col_index(d, col_id)
    if key:
        d._jira_select_key(key)


def draw_calls(d, h=40, w=120, color_pair=lambda n: n << 8):
    d.scr.getmaxyx.return_value = (h, w)
    d.scr.addnstr.reset_mock()
    with mock.patch.object(dash.curses, "color_pair", side_effect=color_pair), \
            mock.patch.object(dash, "_get_system_ram", return_value=""), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return [(c.args[0], c.args[1], c.args[2], c.args[4]) for c in d.scr.addnstr.call_args_list]


def scripted(d, keys):
    it = iter(keys)
    d._getch = lambda: next(it)
    d._read_escape_seq = lambda: ""


def run_screen(fn, *args):
    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        return fn(*args)


class Base(unittest.TestCase):
    def setUp(self):
        PREFS.write_text("{}")
        Path(os.environ["CB_AGENTS_JIRA_COLUMNS"]).unlink(missing_ok=True)

    def prefs(self):
        return json.loads(PREFS.read_text())


class PinTests(Base):
    def pins_file(self, d):
        return json.loads((d.jobs_dir / "jira-pins.json").read_text())

    def test_q_asks_before_quitting(self):
        d = make_dash()
        d.tab = dash.TAB_JIRA
        d._confirm = lambda title, items: False
        self.assertTrue(d._handle_key(ord("q")))
        d._confirm = lambda title, items: True
        self.assertFalse(d._handle_key(ord("q")))

    def test_c_t_p_plus_minus_hoist_and_persist(self):
        d = make_dash()
        focus(d, "progress", "PAYM-4")
        d._handle_jira_key(ord("c"))
        self.assertEqual(keys_in(d, "progress"), ["PAYM-4", "PAYM-2", "PAYM-3", "PAYM-5", "SEC-1"])
        self.assertEqual(d.flash_msg, "Marked 1 as current")
        self.assertEqual(d._jira_cursor_key(), "PAYM-4")
        self.assertEqual(self.pins_file(d)["current"], ["PAYM-4"])
        d._jira_select_key("PAYM-5")
        d._handle_jira_key(ord("t"))
        self.assertEqual(d.flash_msg, "Pinned 1 ticket(s) — moved to top")
        d._jira_select_key("PAYM-3")
        d._handle_jira_key(ord("p"))
        self.assertEqual(keys_in(d, "progress"),
                         ["PAYM-4", "PAYM-3", "PAYM-5", "PAYM-2", "SEC-1"])
        self.assertEqual(self.pins_file(d)["pinned"], ["PAYM-5", "PAYM-3"])
        self.assertEqual(d._jira_cursor_key(), "PAYM-3")
        d._jira_select_key("PAYM-2")
        d._handle_jira_key(ord("+"))
        self.assertEqual(d.flash_msg, "Promoted 1 to pinned")
        self.assertEqual(keys_in(d, "progress"),
                         ["PAYM-4", "PAYM-2", "PAYM-3", "PAYM-5", "SEC-1"])
        d._jira_select_key("PAYM-4")
        d._handle_jira_key(ord("-"))
        self.assertEqual(d.flash_msg, "Demoted 1 to pinned")
        self.assertEqual(keys_in(d, "progress"),
                         ["PAYM-2", "PAYM-3", "PAYM-4", "PAYM-5", "SEC-1"])
        self.assertEqual(self.pins_file(d)["current"], [])
        self.assertEqual(d._jira_cursor_key(), "PAYM-4")
        d._handle_jira_key(ord("t"))
        self.assertEqual(d.flash_msg, "Unpinned 1 ticket(s)")

    def test_selection_and_edges(self):
        d = make_dash()
        focus(d, "progress")
        d.selected = {"PAYM-3", "PAYM-5"}
        d._handle_jira_key(ord("c"))
        self.assertEqual(d.flash_msg, "Marked 2 as current")
        self.assertEqual(d.selected, set())
        self.assertEqual(keys_in(d, "progress")[:2], ["PAYM-3", "PAYM-5"])
        d.selected = {"PAYM-3", "PAYM-5"}
        d._handle_jira_key(ord("+"))
        self.assertEqual(d.flash_msg, "Already current")
        d._handle_jira_key(ord("c"))
        self.assertEqual(d.flash_msg, "Unmarked 2 current")
        d.selected = {"PAYM-2"}
        d._handle_jira_key(ord("-"))
        self.assertEqual(d.flash_msg, "Already standard")

    def test_no_target_flash(self):
        d = make_dash(issues=[])
        for key in "ctp+-":
            d.flash_msg = ""
            d._handle_jira_key(ord(key))
            self.assertEqual(d.flash_msg, "Select a ticket first", key)

    def test_persistence_across_dashboards(self):
        d = make_dash()
        focus(d, "progress", "PAYM-5")
        d._handle_jira_key(ord("c"))
        d._jira_select_key("PAYM-4")
        d._handle_jira_key(ord("t"))
        d2 = make_dash()
        d2.jira.pins = _jira.load_jira_pins(d.jobs_dir)
        d2._rebuild_rows()
        self.assertEqual(keys_in(d2, "progress"), ["PAYM-5", "PAYM-4", "PAYM-2", "PAYM-3", "SEC-1"])

    def test_pinned_ghost_is_never_dropped_by_sync(self):
        issues = raw_issues()
        issues[3] = fake_jira.raw_issue(
            "PAYM-4", summary="Ticket delta", status="In Progress", assignee=fake_jira.OTHER,
            updated=ago(hours=3),
        )
        d = make_dash(issues=issues)
        d.jira.cache["issues"]["PAYM-4"] = _jira.normalize_issue(
            issues[3], base_url="https://jira.test")
        d._rebuild_rows()
        focus(d, "progress", "PAYM-4")
        d._handle_jira_key(ord("t"))
        self.assertIn("PAYM-4", d._jira_protected_keys())
        others = [i for i in d.jira.cache["issues"].values() if i["key"] != "PAYM-4"]
        d._jira_result = {"ok": True, "kind": "full", "issues": others,
                          "identity": dict(fake_jira.ME)}
        self.assertTrue(d._poll_jira_sync())
        self.assertIn("PAYM-4", d.jira.cache["issues"])
        self.assertIn("PAYM-4", d.jira.cache["ghosts"])
        card = next(c for c in d.jira_board["columns"][1]["cards"] if c["key"] == "PAYM-4")
        self.assertTrue(card["ghost"])
        self.assertEqual(card["tier"], 1)
        d._jira_select_key("PAYM-4")
        d._handle_jira_key(ord("t"))
        self.assertEqual(d.flash_msg, "Unpinned 1 ticket(s)")

    def test_poll_prunes_stale_pin_and_rewrites_file(self):
        d = make_dash()
        d.jira.pins = {
            "pinned": ["GONE-1", "PAYM-2"], "current": [], "watched": [],
            "seen": {"GONE-1": _jira.iso_utc(time.time() - 31 * 86400)},
        }
        _jira.save_jira_pins(d.jobs_dir, d.jira.pins)
        d._jira_result = {"ok": True, "kind": "incremental", "issues": [],
                          "identity": dict(fake_jira.ME)}
        self.assertTrue(d._poll_jira_sync())
        self.assertEqual(d.jira.pins["pinned"], ["PAYM-2"])
        on_disk = self.pins_file(d)
        self.assertEqual(on_disk["pinned"], ["PAYM-2"])
        self.assertEqual(list(on_disk["seen"]), ["PAYM-2"])

    def test_poll_without_pins_does_not_write_file(self):
        d = make_dash()
        d._jira_result = {"ok": True, "kind": "incremental", "issues": [],
                          "identity": dict(fake_jira.ME)}
        d._poll_jira_sync()
        self.assertFalse((d.jobs_dir / "jira-pins.json").exists())


class ToneDrawTests(Base):
    def calls_for(self, d, text, **kw):
        return [c for c in draw_calls(d, **kw) if c[2] == text]

    def test_blocker_major_and_cursor(self):
        d = make_dash()
        focus(d, "progress", "PAYM-4")
        calls = draw_calls(d)
        red_bold = (dash.C_RED << 8) | curses.A_BOLD
        yellow = dash.C_YELLOW << 8
        self.assertIn(red_bold, [c[3] for c in calls if c[2] == "PAYM-2"])
        self.assertIn(yellow, [c[3] for c in calls if c[2] == "PAYM-3"])
        focus(d, "progress", "PAYM-2")
        attrs = [c[3] for c in draw_calls(d) if c[2] == "PAYM-2"]
        self.assertIn(red_bold | curses.A_REVERSE, attrs)
        self.assertTrue(all(a & curses.A_REVERSE for a in attrs))

    def test_stale_and_old_ages(self):
        d = make_dash()
        focus(d, "progress", "PAYM-4")
        calls = draw_calls(d)
        self.assertIn(dash.C_RED << 8, [c[3] for c in calls if c[2] == "6d"])
        self.assertTrue(any(c[2] == "◷" and c[3] == dash.C_RED << 8 for c in calls))
        self.assertIn(dash.C_YELLOW << 8, [c[3] for c in calls if c[2] == "8d"])
        self.assertFalse([c for c in calls if c[2] == "4d" and c[3]])
        lines = [c[2] for c in calls if "PAYM-3" in c[2] and len(c[2]) > 8]
        self.assertTrue(any("◷" in t for t in lines))


class CollapseTests(Base):
    def draw_texts(self, d, w=80):
        return base.draw_texts(d, 40, w)

    def test_collapse_expand_and_layout(self):
        d = make_dash()
        d.scr.getmaxyx.return_value = (40, 80)
        before = len(d._jira_layout(80)[0])
        focus(d, "progress")
        d._handle_jira_key(ord("x"))
        self.assertEqual(d.flash_msg, "Collapsed In Progress")
        col = d.jira_board["columns"][1]
        self.assertTrue(col["collapsed"])
        self.assertEqual(len(col["cards"]), 5)
        self.assertEqual(self.prefs()["jira_collapsed_columns"], ["progress"])
        self.assertEqual(d.jira_col, 1)
        slots, _l, _r = d._jira_layout(80)
        self.assertGreater(len(slots), before)
        texts = self.draw_texts(d)
        self.assertIn("│5│", texts)
        self.assertFalse(any(t.startswith("In Progress (5)") for t in texts))
        self.assertNotIn("PAYM-2", texts)
        d._handle_jira_key(ord("x"))
        self.assertEqual(d.flash_msg, "Expanded In Progress")
        self.assertEqual(self.prefs()["jira_collapsed_columns"], [])
        self.assertTrue(any(t.startswith("In Progress (5)") for t in self.draw_texts(d)))

    def test_dividers_between_columns(self):
        d = make_dash()
        slots, _l, _r = d._jira_layout(120)
        self.assertGreaterEqual(len(slots), 2)
        drawn = [(y, x, t) for y, x, t, _a in draw_calls(d, 40, 120)]
        for (_ci, x0, cw), (_nci, nx, _nw) in zip(slots, slots[1:]):
            gutter = x0 + cw
            self.assertEqual(nx, gutter + 1)
            self.assertIn((dash.PLAIN_LAYOUT.header_y, gutter, "│"), drawn)
            self.assertIn((dash.PLAIN_LAYOUT.sep_y, gutter, "┼"), drawn)
            self.assertIn((dash.PLAIN_LAYOUT.rows_y, gutter, "│"), drawn)
            self.assertIn((40 - 2 - 1, gutter, "│"), drawn)
        _ci, last_x, last_w = slots[-1]
        self.assertNotIn((dash.PLAIN_LAYOUT.rows_y, last_x + last_w, "│"), drawn)

    def test_no_double_divider_beside_collapsed_strip(self):
        d = make_dash()
        d.scr.getmaxyx.return_value = (40, 80)
        focus(d, "progress")
        d._handle_jira_key(ord("x"))
        slots, _l, _r = d._jira_layout(80)
        drawn = [(y, x, t) for y, x, t, _a in draw_calls(d, 40, 80)]
        cols = d._jira_visible_columns()
        touched = 0
        for (ci, x0, cw), (nci, _nx, _nw) in zip(slots, slots[1:]):
            if cols[ci].get("collapsed") or cols[nci].get("collapsed"):
                touched += 1
                self.assertNotIn((dash.PLAIN_LAYOUT.rows_y, x0 + cw, "│"), drawn)
        self.assertGreater(touched, 0)

    def test_cursor_card_is_none_on_collapsed_column(self):
        d = make_dash()
        focus(d, "progress")
        d._jira_toggle_collapse()
        self.assertIsNone(d._jira_cursor_card())

    def test_cursor_always_inside_slots_and_markers(self):
        d = make_dash()
        d.scr.getmaxyx.return_value = (40, 80)
        focus(d, "progress")
        d._handle_jira_key(ord("x"))
        d.jira_col = 0
        texts = self.draw_texts(d)
        self.assertTrue(any("›" in t for t in texts))
        self.assertFalse(any("‹" in t for t in texts))
        for _ in range(len(col_ids(d)) - 1):
            d._handle_jira_key(curses.KEY_RIGHT)
            slots, _l, _r = d._jira_layout(80)
            self.assertIn(d.jira_col, [ci for ci, _x, _w in slots])
        texts = self.draw_texts(d)
        self.assertTrue(any("‹" in t for t in texts))
        self.assertFalse(any("›" in t for t in texts))

    def test_layout_never_drops_cursor(self):
        for w in (80, 100, 120):
            for n_collapsed in (0, 1, 3):
                d = make_dash()
                d.scr.getmaxyx.return_value = (40, w)
                d.jira.collapsed = set(["progress", "done", "other"][:n_collapsed])
                d._rebuild_rows()
                for cursor in range(len(col_ids(d))):
                    d.jira_col = cursor
                    slots, _l, _r = d._jira_layout(w)
                    self.assertIn(cursor, [ci for ci, _x, _w in slots], (w, n_collapsed, cursor))
                    self.assertLessEqual(max(x + cw for _c, x, cw in slots), w)

    def test_mouse_header_strip_and_double_click(self):
        d = make_dash()
        focus(d, "progress")
        d._handle_jira_key(ord("x"))
        base.draw_texts(d, 40, 120)
        hit = next(h for h in d.jira_hits if h[4] == "header" and h[5] == 1)
        d._on_mouse(hit[2], dash.PLAIN_LAYOUT.header_y, BUTTON)
        self.assertEqual(d.jira.collapsed, set())
        base.draw_texts(d, 40, 120)
        hit = next(h for h in d.jira_hits if h[4] == "header" and h[5] == 0)
        d._on_mouse(hit[2], dash.PLAIN_LAYOUT.header_y, BUTTON)
        self.assertEqual((d.jira_col, d.jira.collapsed), (0, set()))
        d._on_mouse(hit[2], dash.PLAIN_LAYOUT.header_y, DOUBLE)
        self.assertEqual(d.jira.collapsed, {"ready"})
        base.draw_texts(d, 40, 120)
        strip = next(h for h in d.jira_hits if h[4] == "strip" and h[5] == 0)
        self.assertEqual((strip[0], strip[2]), (dash.PLAIN_LAYOUT.rows_y, 0))
        d._on_mouse(strip[2], strip[0] + 2, BUTTON)
        self.assertEqual(d.jira.collapsed, set())
        self.assertEqual(d.jira_col, 0)


class OpenCurrentTests(Base):
    def test_opens_current_tickets_or_flashes(self):
        d = make_dash()
        with mock.patch.object(dash, "open_urls") as opener:
            d._handle_jira_key(ord("O"))
        opener.assert_not_called()
        self.assertEqual(d.flash_msg, "No current ticket - press c to mark one")
        focus(d, "progress", "PAYM-2")
        d._handle_jira_key(ord("c"))
        url = d.jira.cache["issues"]["PAYM-2"]["url"]
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_jira_key(ord("O"))
        opener.assert_called_once_with([url])
        self.assertEqual(d.flash_msg, "Opened PAYM-2 in browser")
        d.jira.pins["current"] = ["PAYM-2", "PAYM-3"]
        d._rebuild_rows()
        with mock.patch.object(dash, "open_urls", return_value=2) as opener:
            d._handle_jira_key(ord("O"))
        self.assertEqual(opener.call_args.args[0], [url, d.jira.cache["issues"]["PAYM-3"]["url"]])
        self.assertEqual(d.flash_msg, "Opened 2 current ticket(s) in browser")

    def test_falls_back_to_browse_url_when_key_not_cached(self):
        d = make_dash()
        d.jira.pins["current"] = ["PAYM-999"]
        with mock.patch.object(dash, "open_urls", return_value=1) as opener, \
                mock.patch.object(_jira, "jira_base_url", return_value="https://x.atlassian.net/"):
            d._handle_jira_key(ord("O"))
        opener.assert_called_once_with(["https://x.atlassian.net/browse/PAYM-999"])


class PresetTests(Base):
    def flat(self, d):
        sections = _jira.preset_sections(
            d.jira.cache["issues"], d.jira.pins, d.jira.cache.get("ghosts"),
            d.jira.cache.get("identity"))
        return [row[0] for _t, rows in sections for row in rows]

    def pick(self, d, token):
        idx = self.flat(d).index(token)
        scripted(d, [curses.KEY_DOWN] * idx + [ENTER])
        run_screen(d._action_jira_presets)

    def test_pick_accumulates_and_replaces(self):
        d = make_dash()
        self.pick(d, "proj:PAYM")
        self.assertEqual(d.search, "proj:PAYM")
        self.assertEqual(self.prefs()["jira_filters"], "proj:PAYM")
        self.assertNotIn("SEC-1", keys_in(d, "progress"))
        self.assertEqual(d.flash_msg, "Filter: proj:PAYM")
        self.pick(d, "sprint:active")
        self.pick(d, "type:Bug")
        self.assertEqual(d.search, "proj:PAYM sprint:active type:Bug")
        self.assertEqual(d.jira_board["total"], 0)
        self.pick(d, "proj:SEC")
        self.assertEqual(d.search, "sprint:active type:Bug proj:SEC")
        self.assertEqual(self.prefs()["jira_filters"], d.search)

    def test_quoted_sprint_token_filters_board(self):
        d = make_dash()
        self.pick(d, 'sprint:"PAYM 2026-20"')
        self.assertEqual(d.search, 'sprint:"PAYM 2026-20"')
        self.assertEqual(self.prefs()["jira_filters"], 'sprint:"PAYM 2026-20"')
        self.assertEqual(keys_in(d, "progress"), ["PAYM-5"])
        self.assertEqual(d.jira_board["total"], 1)

    def test_current_marker_and_rows_drawn(self):
        d = make_dash()
        d.search = 'proj:PAYM sprint:"PAYM 2026-20"'
        scripted(d, [ord("q")])
        run_screen(d._action_jira_presets)
        texts = [c.args[2] for c in d.scr.addnstr.call_args_list]
        self.assertIn(" Filter presets", texts)
        self.assertIn("── Project ──", texts)
        self.assertEqual(sum("◂ current" in t for t in texts), 2)
        self.assertTrue(any(t.startswith(" PAYM ") for t in texts))
        self.assertIn(
            " ↑/↓=move  Enter=apply  click=apply  c=clear presets  Esc/q=cancel", texts)

    def test_escape_and_q_keep_c_clears(self):
        d = make_dash()
        d.search = "free proj:PAYM"
        scripted(d, [ord("q")])
        run_screen(d._action_jira_presets)
        self.assertEqual(d.search, "free proj:PAYM")
        scripted(d, [ESC])
        run_screen(d._action_jira_presets)
        self.assertEqual(d.search, "free proj:PAYM")
        scripted(d, [ord("c")])
        run_screen(d._action_jira_presets)
        self.assertEqual(d.search, "free")
        self.assertEqual(self.prefs()["jira_filters"], "")
        d.search = "proj:PAYM"
        scripted(d, [ord("c")])
        run_screen(d._action_jira_presets)
        self.assertEqual(d.search, "")
        self.assertEqual(d.flash_msg, "Presets cleared")

    def test_click_applies_row(self):
        d = make_dash()
        events = iter([(0, 5, 4, 0, BUTTON)])
        scripted(d, [curses.KEY_MOUSE])
        with mock.patch.object(dash.curses, "getmouse", side_effect=lambda: next(events)):
            run_screen(d._action_jira_presets)
        self.assertEqual(d.search, "proj:PAYM")

    def test_search_confirm_remembers_presets(self):
        d = make_dash()
        d.searching = True
        d.search = "proj:SEC beta"
        d._handle_search_key(ENTER)
        self.assertEqual(self.prefs()["jira_filters"], "proj:SEC")
        self.assertEqual(d.jira_preset, "proj:SEC")

    def test_preset_reapplied_on_start(self):
        PREFS.write_text(json.dumps({"jira_filters": "proj:PAYM"}))
        d = base.make_dash(dash.TAB_JOBS)
        d._tab_state = {}
        d._init_jira()
        self.assertEqual(d.jira_preset, "proj:PAYM")
        d._switch_tab(dash.TAB_JIRA)
        self.assertEqual(d.search, "proj:PAYM")


class SortTests(Base):
    def test_priority_order_with_tiers_and_title(self):
        d = make_dash()
        d._jira_set_sort("priority")
        self.assertEqual(keys_in(d, "progress"),
                         ["PAYM-2", "PAYM-3", "SEC-1", "PAYM-4", "PAYM-5"])
        d.jira.pins = {"pinned": ["PAYM-4"], "current": ["PAYM-5"], "watched": []}
        d._rebuild_rows()
        self.assertEqual(keys_in(d, "progress")[:2], ["PAYM-5", "PAYM-4"])
        self.assertEqual(d.flash_msg, "Sort within column: priority")
        self.assertTrue(any("sort:priority" in t for t in base.draw_texts(d, 40, 200)))

    def test_title_click_cycles_and_persists(self):
        d = make_dash()
        base.draw_texts(d, 40, 200)
        span = d._jira_sort_span
        self.assertEqual(d._jira_title_opts()[:len("  sort:rank")], "  sort:rank")
        d._on_mouse(span[0], base.dash.TABS_Y, BUTTON)
        self.assertEqual(d.jira_sort, "priority")
        self.assertEqual(self.prefs()["jira_sort"], "priority")
        d._on_mouse(span[1] + 3, base.dash.TABS_Y, BUTTON)
        self.assertEqual(d.jira_sort, "priority")
        for expected in ("updated", "created", "rank"):
            base.draw_texts(d, 40, 200)
            d._on_mouse(d._jira_sort_span[0], base.dash.TABS_Y, BUTTON)
            self.assertEqual(d.jira_sort, expected)

    def test_settings_picker_sets_mode(self):
        d = make_dash()
        d._fuzzy_pick = mock.Mock(return_value="updated")
        d._settings_jira_sort()
        self.assertEqual(d.jira_sort, "updated")
        self.assertEqual(self.prefs()["jira_sort"], "updated")
        label = d._fuzzy_pick.call_args.kwargs["label"]
        self.assertEqual((label("updated"), label("rank")), ("✓ updated", "  rank"))
        d._fuzzy_pick = mock.Mock(return_value=None)
        d._settings_jira_sort()
        self.assertEqual(d.jira_sort, "updated")


class SettingsTests(Base):
    def run_columns(self, keys):
        d = self.d
        snaps = []
        it = iter(keys)

        def getch():
            snaps.append((set(d.jira.hidden), set(d.jira.collapsed)))
            return next(it)

        d._getch = getch
        d._read_escape_seq = lambda: ""
        run_screen(d._settings_jira_columns)
        return snaps

    def test_columns_cycle_and_persist(self):
        self.d = make_dash()
        snaps = self.run_columns([ord(" "), ord(" "), ENTER, ord("q")])
        self.assertEqual(snaps, [
            (set(), set()), (set(), {"ready"}), ({"ready"}, set()), (set(), set()),
        ])
        self.assertEqual(self.prefs()["jira_collapsed_columns"], [])
        self.run_columns([ord(" "), ord("q")])
        self.assertEqual(self.prefs()["jira_collapsed_columns"], ["ready"])
        self.assertEqual(self.prefs()["jira_hidden_columns"], [])
        self.run_columns([ord(" "), ESC])
        self.assertEqual(self.prefs()["jira_hidden_columns"], ["ready"])
        self.assertEqual(self.prefs()["jira_collapsed_columns"], [])

    def test_columns_screen_shows_marks_and_status_preview(self):
        d = self.d = make_dash()
        d.jira.collapsed = {"progress"}
        d.jira.hidden = {"ready"}
        self.run_columns([ord("q")])
        texts = [c.args[2] for c in d.scr.addnstr.call_args_list]
        joined = "\n".join(texts)
        self.assertIn("[ ] Ready", joined)
        self.assertIn("[-] In Progress", joined)
        self.assertIn("[✓] Blocked", joined)
        self.assertIn("In Progress", [t for t in texts if t.startswith("In Progress")][0])
        self.assertIn(" ↑/↓=navigate  Space=cycle ✓/-/hidden  e=edit statuses  Esc/q=back", texts)

    def test_edit_statuses_round_trip_and_regroup(self):
        d = self.d = make_dash()
        extra = fake_jira.raw_issue("PAYM-20", summary="Dev ticket", status="Dev",
                                    updated=ago(hours=1))
        d.jira.cache["issues"]["PAYM-20"] = _jira.normalize_issue(
            extra, base_url="https://jira.test")
        d._rebuild_rows()
        self.assertNotIn("PAYM-20", keys_in(d, "progress"))
        d._input_prompt = mock.Mock(return_value="In Progress, Dev")
        self.run_columns([curses.KEY_DOWN, ord("e"), ord("q")])
        self.assertEqual(d._input_prompt.call_args.kwargs["initial"],
                         ", ".join(_jira.DEFAULT_COLUMNS[1]["statuses"]))
        self.assertTrue(d._input_prompt.call_args.kwargs["allow_empty"])
        loaded = _jira.load_columns_config()
        self.assertEqual(loaded["columns"][1]["statuses"], ["In Progress", "Dev"])
        defaults = _jira.default_columns_config()
        for i, col in enumerate(loaded["columns"]):
            if i != 1:
                self.assertEqual(col, defaults["columns"][i])
        self.assertIn("PAYM-20", keys_in(d, "progress"))
        self.assertEqual(d.flash_msg, "Statuses for In Progress: 2")

    def test_edit_cancelled_changes_nothing(self):
        d = self.d = make_dash()
        d._input_prompt = mock.Mock(return_value=None)
        self.run_columns([ord("e"), ord("q")])
        self.assertFalse(Path(os.environ["CB_AGENTS_JIRA_COLUMNS"]).exists())
        self.assertEqual(d.jira.columns["columns"][0]["statuses"],
                         _jira.DEFAULT_COLUMNS[0]["statuses"])

    def test_edit_write_failure_flashes(self):
        d = self.d = make_dash()
        d._input_prompt = mock.Mock(return_value="X")
        with mock.patch.object(_jira, "save_columns_config", return_value=False):
            self.run_columns([ord("e"), ord("q")])
        self.assertEqual(d.flash_msg, "jira: could not write columns file")

    def test_stale_days_setting(self):
        d = make_dash()
        lines = [c for c in draw_calls(d) if "PAYM-5" in c[2] and len(c[2]) > 8]
        self.assertFalse(any("◷" in c[2] for c in lines))
        d._input_prompt = mock.Mock(return_value="3")
        d._settings_jira_stale_days()
        self.assertEqual(d.jira_stale_days, 3)
        self.assertEqual(self.prefs()["jira_stale_days"], 3)
        self.assertEqual(d.flash_msg, "Stale after: 3 days")
        lines = [c for c in draw_calls(d) if "PAYM-5" in c[2] and len(c[2]) > 8]
        self.assertTrue(any("◷" in c[2] for c in lines))
        d._input_prompt = mock.Mock(return_value="0")
        d._settings_jira_stale_days()
        self.assertFalse(any("◷" in c[2] for c in draw_calls(d)))
        d._input_prompt = mock.Mock(return_value="x")
        d._settings_jira_stale_days()
        self.assertEqual(d.jira_stale_days, 0)

    def test_card_lines_cycle_and_height(self):
        d = make_dash()
        card = d._jira_cursor_card()
        heights = []
        for expected in (3, 1, 2):
            d._settings_jira_card_lines()
            self.assertEqual(d.jira_card_lines, expected)
            self.assertEqual(self.prefs()["jira_card_lines"], expected)
            heights.append(d._jira_card_height(card, 24))
        self.assertEqual(heights, [4, 1, 3])
        d.jira_card_lines = 1
        d.jira_expanded = {card["key"]}
        self.assertEqual(d._jira_card_base_height(card), 3)

    def drawn_text(self, d, w=80):
        return "\n".join(c[2] for c in draw_calls(d, h=24, w=w, color_pair=lambda n: 0))

    def test_orphan_links_row_only_when_mode_three_or_expanded_with_links(self):
        d = make_dash()
        d.jira_card_lines = 2
        self.assertNotIn("(no PRs or jobs)", self.drawn_text(d))
        d.jira_card_lines = 3
        self.assertIn("(no PRs or jobs)", self.drawn_text(d))
        d.jira_card_lines = 2
        card = d._jira_cursor_card()
        card["links"] = {"prs": [], "jobs": 1, "working": 1, "blocked": 0}
        d.jira_expanded = {card["key"]}
        self.assertIn("jobs: 1", self.drawn_text(d))
        self.assertNotIn("(no PRs or jobs)", self.drawn_text(d))

    def test_card_lines_drawn_height(self):
        d = make_dash()
        focus(d, "progress")
        d.jira_card_lines = 1
        calls = draw_calls(d, color_pair=lambda n: 0)
        ys = sorted({c[0] for c in calls if "PAYM-2" in c[2] or "PAYM-3" in c[2]})
        self.assertEqual(ys[1] - ys[0], 1)
        d.jira_card_lines = 3
        calls = draw_calls(d, color_pair=lambda n: 0)
        ys = sorted({c[0] for c in calls if "PAYM-2" in c[2] and len(c[2]) > 8})
        self.assertEqual(d._jira_card_height(d.jira_board["columns"][1]["cards"][0], 24), 4)
        self.assertEqual(ys[0] + 4, sorted({c[0] for c in calls if "PAYM-3" in c[2] and len(c[2]) > 8})[0])

    def test_hide_empty_toggle(self):
        d = make_dash()
        d.search = "PAYM-2"
        d._rebuild_rows()
        self.assertEqual(col_ids(d), ["progress"])
        d._settings_jira_hide_empty()
        self.assertFalse(d.jira_hide_empty)
        self.assertEqual(self.prefs()["jira_hide_empty_columns"], False)
        self.assertEqual(len(col_ids(d)), len(d.jira.columns["columns"]))
        self.assertEqual(d.flash_msg, "Hide empty columns off")
        d._settings_jira_hide_empty()
        self.assertEqual(col_ids(d), ["progress"])
        self.assertEqual(d.flash_msg, "Hide empty columns on")

    def test_menu_reaches_new_items(self):
        d = make_dash()
        called = []
        for name in ("sort", "stale_days", "card_lines", "hide_empty"):
            setattr(d, f"_settings_jira_{name}", lambda n=name: called.append(n))
        scripted(d, [curses.KEY_DOWN] * 21 + [ENTER, curses.KEY_DOWN, ENTER,
                                             curses.KEY_DOWN, ENTER, curses.KEY_DOWN, ENTER,
                                             ord("q")])
        run_screen(d._action_settings)
        self.assertEqual(called, ["sort", "stale_days", "card_lines", "hide_empty"])


class InitTests(Base):
    def test_prefs_are_read(self):
        PREFS.write_text(json.dumps({
            "jira_sort": "updated", "jira_stale_days": 9, "jira_card_lines": 3,
            "jira_hide_empty_columns": False, "jira_collapsed_columns": ["done"],
        }))
        d = base.make_dash(dash.TAB_JOBS)
        d._tab_state = {}
        d._init_jira()
        self.assertEqual(
            (d.jira_sort, d.jira_stale_days, d.jira_card_lines, d.jira_hide_empty),
            ("updated", 9, 3, False))
        self.assertEqual(d.jira.collapsed, {"done"})
        self.assertEqual(d._tab_state, {})


class RenderTests(Base):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["cb-agents-dash.py", *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            dash.main()
        return out.getvalue(), err.getvalue()

    def render(self, *extra):
        jobs_dir = Path(tempfile.mkdtemp(dir=TMP))
        cache = _jira.fresh_cache("https://jira.test")
        cache["synced_at"] = _jira.iso_utc(time.time())
        for raw in raw_issues():
            issue = _jira.normalize_issue(raw, base_url="https://jira.test")
            cache["issues"][issue["key"]] = issue
        _jira.save_jira_cache(cache)
        _jira.save_jira_pins(jobs_dir, {"pinned": [], "current": ["PAYM-4"], "watched": []})
        return self.run_main("--render", "--tab", "jira", "--jira-from-cache",
                             "--hyperlinks", "never", "--jobs-dir", str(jobs_dir), *extra)

    def test_color_always(self):
        out, _ = self.render("--color", "always")
        self.assertIn("\x1b[1;31m", out)
        self.assertIn("\x1b[33m", out)
        self.assertIn("◷", out)

    def test_color_never_and_auto_under_pipe(self):
        for mode in (["--color", "never"], []):
            out, _ = self.render(*mode)
            self.assertNotIn("\x1b[", out)
            self.assertNotIn("◷", out)

    def test_pins_hoist_in_section(self):
        out, _ = self.render("--color", "never")
        section = out.split("## In Progress")[1].split("\n\n")[0]
        keys = [line.split()[0] for line in section.strip().splitlines()[1:]]
        self.assertEqual(keys[0], "PAYM-4")
        self.assertEqual(sorted(keys), sorted(["PAYM-2", "PAYM-3", "PAYM-4", "PAYM-5", "SEC-1"]))

    def test_filter_token(self):
        out, _ = self.render("--color", "never", "--filter", "type:Bug")
        self.assertIn("PAYM-2", out)
        self.assertIn("PAYM-7", out)
        self.assertNotIn("PAYM-3", out)

    def test_color_flag_choices(self):
        with self.assertRaises(SystemExit):
            self.run_main("--render", "--tab", "jira", "--color", "purple")


class HelpTests(Base):
    def test_help_covers_every_footer_key(self):
        d = make_dash()
        help_keys = [k for _, rows in d._help_sections() for k, _ in rows]
        special = {
            "1/2/3": ["1 / 2 / 3"],
            "←→↑↓": ["↑ / ↓", "← / →"],
            "Enter": ["Enter"],
            "y/Y": ["y", "Y"],
            "+/-": ["+/-"],
            "t": ["t"],
            "O": ["O"],
        }
        tokens = []
        for token in dash.JIRA_FOOTER.split("  "):
            token = token.strip()
            if token:
                tokens.append(token.split("=", 1)[0])
        for key in ("c", "t", "+/-", "F", "x", "O"):
            self.assertIn(key, tokens)
        for key in tokens:
            for candidate in special.get(key, [key]):
                self.assertTrue(any(candidate in k for k in help_keys), candidate)

    def test_prioritise_section(self):
        d = make_dash()
        titles = [t for t, _ in d._help_sections()]
        self.assertIn("Prioritise", titles)
        self.assertLess(titles.index("Prioritise"), titles.index("Elsewhere"))
        rows = dict(d._help_sections())["Prioritise"]
        self.assertTrue(all(len(r) == 2 for r in rows))
        board = dict(d._help_sections())["Board"]
        self.assertTrue(any("is:mine" in text for _k, text in board))


if __name__ == "__main__":
    unittest.main()
