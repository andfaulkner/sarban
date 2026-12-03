#!/usr/bin/env python3
"""Unit tests for the Jira tab's description expand / edit and comments pane.

Writes only ever go to the in-process FakeJira.

Run directly:  python3 tests/sb-agents/test_dash_jira_edit.py
"""

import curses
import json
import re
import sys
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

ENTER, ESC = 13, 27
DESC2 = "h2. Context\nSome *bold* text\n{code}x=1{code}"
DESC3 = "!shot.png|thumbnail! see attached"
PROJ2_URL = "/rest/api/2/issue/PROJ-2"


def setUpModule():
    base.setUpModule()


def tearDownModule():
    for patch in reversed(base._patches):
        patch.stop()


def stamp(offset=0):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000+0000", time.gmtime(time.time() + offset))


def fresh_issues(**descriptions):
    descs = {"PROJ-2": DESC2, "PROJ-3": DESC3}
    descs.update(descriptions)
    issues = base.raw_issues()
    for raw in issues:
        raw["fields"]["updated"] = stamp()
        raw["fields"]["description"] = descs.get(raw["key"], "")
    return issues


def make(client=True, comments=None, **descriptions):
    base.TMP.joinpath("prefs.json").unlink(missing_ok=True)
    d = base.make_dash(
        client=client, issues=fresh_issues(**descriptions), comments=comments
    )
    d.jira_error = ""
    d._jira_select_key("PROJ-2")
    return d


def drive(d, keys, call):
    """Run call() with d._getch replaying keys; flash_msg is logged per read."""
    it = iter(keys)
    d.flashes = []

    def getch():
        d.flashes.append(d.flash_msg)
        return next(it)

    d._getch = getch
    d._read_escape_seq = lambda: ""
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 60
    d.scr.addnstr.reset_mock()
    with mock.patch.object(dash.curses, "curs_set"), \
            mock.patch.object(dash.curses, "nonl"), \
            mock.patch.object(dash.curses, "nl"), \
            mock.patch.object(dash.curses, "mousemask"), \
            mock.patch.object(dash, "resolve_editor_mode", return_value="normal"), \
            mock.patch.object(dash.curses, "color_pair", return_value=0):
        return call()


def spy_editor(d):
    seen = []
    real = d._edit_text

    def edit(*args, **kwargs):
        seen.append(kwargs)
        return real(*args, **kwargs)

    d._edit_text = edit
    return seen


def drawn(d):
    return [c.args[2] for c in d.scr.addnstr.call_args_list]


def y_of(d, text):
    for c in d.scr.addnstr.call_args_list:
        if text in c.args[2]:
            return c.args[0]
    return None


def methods(d, method, suffix=""):
    return [c for c in d.fake.calls if c[0] == method and c[1].endswith(suffix)]


class ExpandTests(unittest.TestCase):
    def test_e_toggles_and_draws_rendered_description(self):
        d = make()
        base.draw_texts(d)
        before = {k: y_of(d, k) for k in ("PROJ-2", "PROJ-3", "PROJ-6")}
        d._handle_jira_key(ord("e"))
        self.assertEqual(d.jira_expanded, {"PROJ-2"})
        texts = base.draw_texts(d)
        self.assertIn("Context", texts)
        self.assertIn("bold", texts)
        self.assertEqual(y_of(d, "PROJ-2"), before["PROJ-2"])
        self.assertGreater(y_of(d, "PROJ-3"), before["PROJ-3"])
        self.assertGreater(y_of(d, "PROJ-6"), before["PROJ-6"])
        d._handle_jira_key(ord("e"))
        self.assertEqual(d.jira_expanded, set())

    def test_e_with_selection_flashes_and_acts_on_cursor(self):
        d = make()
        d.selected = {"PROJ-1", "PROJ-3"}
        d._handle_jira_key(ord("e"))
        self.assertEqual(d.jira_expanded, {"PROJ-2"})
        self.assertEqual(d.flash_msg, "Acting on PROJ-2 (cursor); 2 selected ignored")

    def test_e_on_empty_board_asks_for_a_ticket(self):
        d = make()
        d.search = "zzz-no-match"
        d._rebuild_rows()
        d._handle_jira_key(ord("e"))
        self.assertEqual(d.flash_msg, "Select a ticket first")

    def test_E_expands_every_visible_card_then_clears(self):
        d = make()
        d._handle_jira_key(ord("E"))
        visible = {c["key"] for col in d.jira_board["columns"] for c in col["cards"]}
        self.assertEqual(d.jira_expanded, visible)
        d._handle_jira_key(ord("E"))
        self.assertEqual(d.jira_expanded, set())

    def test_left_collapses_expanded_card_before_moving(self):
        d = make()
        d._handle_jira_key(ord("e"))
        d._handle_jira_key(curses.KEY_LEFT)
        self.assertEqual((d.jira_expanded, d._jira_cursor_key()), (set(), "PROJ-2"))
        d._handle_jira_key(curses.KEY_LEFT)
        row = d._jira_cursor_row()
        self.assertEqual((row.kind, row.group.id, row.group.folded), ("header", "progress", True))

    def test_expand_is_capped_at_twelve_lines_plus_hint(self):
        d = make(**{"PROJ-2": "\n".join("line %d" % i for i in range(30))})
        d.scr.getmaxyx.return_value = (40, 160)
        d.search = "beta"
        d._rebuild_rows()
        d._handle_jira_key(ord("e"))
        card = d._jira_cursor_card()
        self.assertEqual(d._jira_row_height(d._jira_cursor_row()), 1 + 12 + 1)
        texts = base.draw_texts(d)
        self.assertEqual(len([t for t in texts if re.match(r"line \d+$", t)]), 12)
        self.assertTrue(any("… (Enter for the full ticket)" in t for t in texts))

    def test_empty_description_shows_placeholder(self):
        d = make()
        d._jira_select_key("PROJ-4")
        d._handle_jira_key(ord("e"))
        self.assertIn("(no description)", base.draw_texts(d))

    def test_vscroll_keeps_cursor_card_visible_below_tall_card(self):
        d = make(**{"PROJ-2": "\n".join("line %d" % i for i in range(30))})
        d._handle_jira_key(ord("e"))
        d._jira_select_key("PROJ-5")
        texts = base.draw_texts(d, 14, 120)
        self.assertGreater(d.jira_scroll, 0)
        self.assertTrue(any("PROJ-5" in t for t in texts))

    def test_click_on_description_toggles_without_opening(self):
        d = make()
        d._handle_jira_key(ord("e"))
        base.draw_texts(d)
        hit = next(h for h in d.jira_hits if h[4] == "desc")
        opened = []
        with mock.patch.object(dash, "open_urls", lambda urls: opened.extend(urls) or 1):
            d._jira_mouse(hit[2], hit[0], curses.BUTTON1_CLICKED)
        self.assertEqual((d.jira_expanded, opened), (set(), []))


class EditDescriptionTests(unittest.TestCase):
    def edit(self, d, keys):
        return drive(d, keys, d._action_jira_edit_description)

    def test_save_puts_exact_body_then_refetches(self):
        d = make()
        self.edit(d, [ord("!"), ENTER])
        calls = [c for c in d.fake.calls if c[1] == PROJ2_URL]
        self.assertEqual([c[0] for c in calls], ["PUT", "GET"])
        self.assertEqual(calls[0], ("PUT", PROJ2_URL, {}, {"fields": {"description": DESC2 + "!"}}))
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["description"], DESC2 + "!")
        self.assertEqual(d.flash_msg, "Saved description for PROJ-2")
        disk = _jira.load_jira_cache()
        self.assertEqual(disk["issues"]["PROJ-2"]["description"], DESC2 + "!")

    def test_save_keeps_card_expanded_and_selected(self):
        d = make()
        d._handle_jira_key(ord("e"))
        self.edit(d, [ord("!"), ENTER])
        self.assertEqual(d.jira_expanded, {"PROJ-2"})
        self.assertEqual(d._jira_cursor_key(), "PROJ-2")

    def test_unchanged_text_sends_nothing(self):
        d = make()
        self.edit(d, [ENTER])
        self.assertEqual(methods(d, "PUT"), [])
        self.assertEqual(d.flash_msg, "No changes")

    def test_esc_discards_without_request(self):
        d = make()
        confirms = []
        d._confirm = lambda *a, **k: confirms.append(a) or True
        self.edit(d, [ESC])
        self.assertEqual(confirms, [])
        self.edit(d, [ord("x"), ESC])
        self.assertEqual(d.fake.calls, [])
        self.assertEqual(confirms[0][0], "Discard the description edit?")
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["description"], DESC2)

    def test_error_reopens_editor_and_keeps_local_copy(self):
        d = make()
        d._confirm = lambda *a, **k: True
        d.fake.fail_next(400, {"errorMessages": ["Field 'description' cannot be set"], "errors": {}})
        self.edit(d, [ord("!"), ENTER, ESC])
        self.assertIn("jira: Field 'description' cannot be set", d.flashes)
        self.assertEqual(len(methods(d, "PUT")), 1)
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["description"], DESC2)

    def test_stale_copy_is_refetched_and_reloaded(self):
        d = make()
        d._confirm = lambda *a, **k: True
        d.jira.cache["issues"]["PROJ-2"]["updated"] = stamp(-20 * 60)
        d._rebuild_rows()
        d._jira_select_key("PROJ-2")
        d.fake.issues[1]["fields"]["description"] = "server copy"
        seen = spy_editor(d)
        self.edit(d, [ESC])
        self.assertEqual(d.fake.calls[0][:2], ("GET", PROJ2_URL))
        self.assertIn("Description changed on Jira - reloaded", d.flashes)
        self.assertEqual(seen[0]["initial"], "server copy")
        self.assertEqual(d.jira.cache["issues"]["PROJ-2"]["description"], "server copy")

    def test_fresh_copy_skips_the_prefetch(self):
        d = make()
        self.edit(d, [ENTER])
        self.assertEqual(methods(d, "GET"), [])

    def test_ghost_is_read_only(self):
        d = make()
        d.jira.cache["ghosts"]["PROJ-2"] = {"to": "Bob", "reason": "reassigned"}
        d.jira_ghosts_session.add("PROJ-2")
        d._rebuild_rows()
        d._jira_select_key("PROJ-2")
        self.edit(d, [])
        self.assertIn("read-only", d.flash_msg)
        self.assertEqual(d.fake.calls, [])

    def test_missing_credentials_flash_hint(self):
        d = make(client=False)
        self.edit(d, [])
        self.assertEqual(d.flash_msg, "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env")

    def test_auth_error_blocks_writes(self):
        d = make()
        d.jira.cache["error"] = {"kind": "auth", "msg": "denied"}
        d.jira_error = "jira: auth failed"
        self.edit(d, [])
        self.assertEqual(d.flash_msg, "jira: auth failed")
        self.assertEqual(d.fake.calls, [])

    def test_multi_selection_is_noted(self):
        d = make()
        d.selected = {"PROJ-1", "PROJ-3"}
        self.edit(d, [ENTER])
        self.assertEqual(d.fake.calls, [])
        d.selected = {"PROJ-1"}
        flashes = []
        drive(d, [ENTER], lambda: (d._jira_multi_note("PROJ-2"), flashes.append(d.flash_msg)))
        self.assertEqual(flashes, ["Acting on PROJ-2 (cursor); 1 selected ignored"])


class RichWarningTests(unittest.TestCase):
    def setUp(self):
        self.d = make()
        self.d._jira_select_key("PROJ-3")
        self.confirms = []

    def stub(self, answer):
        self.d._confirm = lambda *a, **k: self.confirms.append(a) or answer

    def test_declining_never_opens_the_editor(self):
        self.stub(False)
        seen = spy_editor(self.d)
        drive(self.d, [], self.d._action_jira_edit_description)
        self.assertEqual((len(self.confirms), seen, self.d.fake.calls), (1, [], []))

    def test_warns_once_per_ticket(self):
        self.stub(True)
        for _ in range(2):
            drive(self.d, [ENTER], self.d._action_jira_edit_description)
        self.assertEqual(len(self.confirms), 1)
        self.assertIn("PROJ-3", self.d._jira_rich_warned)

    def test_pref_disables_the_warning(self):
        base.TMP.joinpath("prefs.json").write_text(json.dumps({"jira_warn_rich_desc": False}))
        self.stub(True)
        drive(self.d, [ENTER], self.d._action_jira_edit_description)
        self.assertEqual(self.confirms, [])


class CommentsTests(unittest.TestCase):
    def comments(self, n=30):
        return {"PROJ-2": [fake_jira.raw_comment(i, "comment %d" % i) for i in range(1, n + 1)]}

    def view(self, d, keys):
        return drive(d, keys, d._action_jira_comments)

    def test_loads_newest_25_newest_last_and_draws_them(self):
        d = make(comments=self.comments())
        self.view(d, [ord("q")])
        get = methods(d, "GET", "/comment")
        self.assertEqual(len(get), 1)
        self.assertEqual(get[0][2], {"orderBy": "-created", "maxResults": "25"})
        items = d.jira.cache["comments"]["PROJ-2"]["items"]
        self.assertEqual((len(items), items[-1]["id"], items[0]["id"]), (25, "30", "6"))
        texts = drawn(d)
        self.assertIn("comment 30", texts)
        self.assertTrue(any("comments (25)" in t for t in texts))

    def test_no_comments_placeholder(self):
        d = make()
        self.view(d, [ord("q")])
        self.assertIn("(no comments)", drawn(d))

    def test_cache_ttl_and_refresh_key(self):
        d = make(comments=self.comments())
        self.view(d, [ord("q")])
        self.view(d, [ord("q")])
        self.assertEqual(len(methods(d, "GET", "/comment")), 1)
        d.jira.cache["comments"]["PROJ-2"]["fetched_at"] = _jira.iso_utc(time.time() - 360)
        self.view(d, [ord("q")])
        self.assertEqual(len(methods(d, "GET", "/comment")), 2)
        self.view(d, [ord("r"), ord("q")])
        self.assertEqual(len(methods(d, "GET", "/comment")), 3)

    def test_post_appends_without_refetch(self):
        d = make(comments=self.comments())
        self.view(d, [ord("a"), ord("h"), ord("i"), ENTER, ord("q")])
        post = methods(d, "POST")
        self.assertEqual(post, [("POST", PROJ2_URL + "/comment", {}, {"body": "hi"})])
        self.assertEqual(len(methods(d, "GET", "/comment")), 1)
        items = d.jira.cache["comments"]["PROJ-2"]["items"]
        self.assertEqual((len(items), items[-1]["body"]), (26, "hi"))
        self.assertEqual(d.flash_msg, "Comment added to PROJ-2")
        disk = _jira.load_jira_cache()
        self.assertEqual(disk["comments"]["PROJ-2"]["items"][-1]["body"], "hi")

    def test_post_error_reopens_editor_and_keeps_items(self):
        d = make()
        d._confirm = lambda *a, **k: True
        d.jira.cache["comments"]["PROJ-2"] = {
            "fetched_at": _jira.iso_utc(time.time()), "items": [],
        }
        d.fake.fail_next(400, {"errorMessages": ["nope"]})
        self.view(d, [ord("a"), ord("h"), ord("i"), ENTER, ESC, ord("q")])
        self.assertIn("jira: nope", d.flashes)
        self.assertEqual(len(methods(d, "POST")), 1)
        self.assertEqual(d.jira.cache["comments"]["PROJ-2"]["items"], [])

    def test_ghost_can_be_read_but_not_commented(self):
        d = make(comments=self.comments(2))
        d.jira.cache["ghosts"]["PROJ-2"] = {"to": "Bob", "reason": "reassigned"}
        d.jira_ghosts_session.add("PROJ-2")
        d._rebuild_rows()
        d._jira_select_key("PROJ-2")
        self.view(d, [ord("a"), ord("q")])
        self.assertEqual(methods(d, "POST"), [])
        self.assertIn("read-only", d.flash_msg)
        self.assertEqual(len(methods(d, "GET", "/comment")), 1)

    def test_load_error_flashes_and_shows_empty(self):
        d = make()
        d.fake.fail_next(500, {"errorMessages": ["boom"]})
        self.view(d, [ord("q")])
        self.assertIn("jira: HTTP 500", d.flashes + [d.flash_msg])
        self.assertIn("(no comments)", drawn(d))


class SettingsAndHelpTests(unittest.TestCase):
    def test_toggle_persists_and_flashes(self):
        d = make()
        d._settings_jira_rich_warning()
        self.assertEqual(d.flash_msg, "Rich-description warning off")
        prefs = json.loads(base.TMP.joinpath("prefs.json").read_text())
        self.assertIs(prefs["jira_warn_rich_desc"], False)
        d._settings_jira_rich_warning()
        self.assertEqual(d.flash_msg, "Rich-description warning on")

    def test_settings_menu_reaches_rich_warning_item(self):
        d = make()
        called = []
        d._settings_jira_rich_warning = lambda: called.append(1)
        d._read_escape_seq = lambda: ""
        # Jira tab: General(16) + Model(3) + Jira(Credentials, Columns, Warn=21)
        keys = iter([curses.KEY_DOWN] * 21 + [10, ord("q")])
        d._getch = lambda: next(keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(called, [1])

    def test_help_lists_new_keys(self):
        d = make()
        keys = [k for _, rows in d._help_sections() for k, _ in rows]
        for expected in ("e / E", "D", "v"):
            self.assertIn(expected, keys)


if __name__ == "__main__":
    unittest.main()
