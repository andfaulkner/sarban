#!/usr/bin/env python3
"""Unit tests for saved Jobs-tab views in sb-agents-dash: the save / load boxes
in the view block, the Save and Load pickers, the overwrite warning, and
applying a view (docs/todos/todo-agents-saved-views.md).

Run directly:  python3 tests/sb-agents/test_dash_saved_views.py
"""

import curses
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

# Screen order: the left-hand boxes, then save / load against the right edge.
VIEW_ACTIONS = [
    "_action_pick_sort_mode", "_action_pick_group_mode", "_action_toggle_hide_done",
    "_toggle_prioritize", "_action_toggle_only_chains", "_toggle_flat_view",
    "_action_toggle_only_queues", "_action_show_legend",
    "_action_save_view", "_action_load_view",
]


class TempFiles(unittest.TestCase):
    """Each test gets its own dash prefs file and views file.

    DEFAULTS False takes the default views out, so a class can test saved
    views by themselves (and name one "Last opened"). DefaultViewsTests and
    the classes after it run with the real ones."""

    DEFAULTS = False

    def setUp(self):
        if not self.DEFAULTS:
            patch = mock.patch.object(dash._views, "DEFAULT_VIEWS", ())
            patch.start()
            self.addCleanup(patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.prefs_file = self.dir / "prefs.json"
        self.views_file = self.dir / "views.json"
        for patch in (
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs_file),
            mock.patch.dict(os.environ, {"SB_AGENTS_VIEWS": str(self.views_file)}),
            mock.patch.object(curses, "color_pair", return_value=0),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def prefs(self):
        return json.loads(self.prefs_file.read_text())

    def views(self):
        return dash._views.load_views()


def make(**live):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 120)
    d.tab = dash.TAB_JOBS
    d.zombie_mode = False
    d.panel_hosted = False
    d.hidden_columns = set()
    d.sort_idx = 0
    d.group_idx = 0
    d.hide_done = False
    d.prioritize = True
    d.flat_view = False
    d.group_clustering = True
    d.only_chains = False
    d.only_groups = False
    d.only_queues = False
    d.rows = [{"id": "a"}, {"id": "b"}]
    d.cursor = 1
    d.selected = {"a"}
    d.flash_msg = ""
    d._view_focus = None
    d._rebuild_rows = mock.Mock()
    d._select_by_id = mock.Mock()
    for k, v in live.items():
        setattr(d, k, v)
    return d


SETTINGS_A = {
    "hidden_columns": ["id", "mem"], "sort_mode": "name", "group_mode": "category",
    "hide_done": True, "prioritize": True, "flat_view": True, "group_clustering": False,
    "only_chains": False, "only_groups": False, "only_queues": False,
}


class SnapshotTests(TempFiles):
    def test_snapshot_reads_live_state_not_prefs(self):
        self.prefs_file.write_text(json.dumps({"sort_mode": "age", "hide_done": False}))
        d = make(
            hidden_columns={"mem", "id"}, sort_idx=dash.SORT_MODES.index("name"),
            group_idx=dash.GROUP_MODES.index("category"), hide_done=True,
            flat_view=True, group_clustering=False,
        )
        self.assertEqual(d._current_view_settings(), SETTINGS_A)


class ApplyTests(TempFiles):
    def test_apply_sets_live_state_and_writes_prefs_once(self):
        self.prefs_file.write_text(json.dumps({"name_display": "prompt"}))
        d = make()
        with mock.patch.object(dash, "_save_dash_prefs", wraps=dash._save_dash_prefs) as save:
            d._apply_view_settings(SETTINGS_A)
        self.assertEqual(save.call_count, 1)
        self.assertEqual(d.hidden_columns, {"id", "mem"})
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "name")
        self.assertEqual(dash.GROUP_MODES[d.group_idx], "category")
        self.assertTrue(d.hide_done)
        self.assertTrue(d.flat_view)
        self.assertFalse(d.group_clustering)
        prefs = self.prefs()
        for key, value in SETTINGS_A.items():
            self.assertEqual(prefs[key], value, key)
        self.assertEqual(prefs["name_display"], "prompt")  # other prefs kept
        self.assertEqual(d.selected, set())
        d._rebuild_rows.assert_called_once()
        d._select_by_id.assert_called_once_with("b")  # cursor stays on its row

    def test_stale_view_is_repaired(self):
        d = make()
        applied = d._apply_view_settings({
            "hidden_columns": ["bogus", "id"], "sort_mode": "gone",
            "group_mode": "nope", "hide_done": "yes", "flat_view": None,
        })
        self.assertEqual(applied, {
            "hidden_columns": ["id"], "sort_mode": dash.SORT_MODES[0],
            "group_mode": dash.GROUP_MODES[0], "hide_done": False,
            "prioritize": True, "flat_view": False, "group_clustering": True,
            "only_chains": False, "only_groups": False, "only_queues": False,
        })
        self.assertEqual(d.hidden_columns, {"id"})
        self.assertEqual(self.prefs()["sort_mode"], dash.SORT_MODES[0])

    def test_group_sort_without_group_column_falls_back(self):
        d = make()
        d._apply_view_settings({"sort_mode": "group", "group_mode": "none"})
        self.assertEqual(d.sort_idx, 0)
        # The dash's own rule too: no Group column drawn (zombie mode here).
        d = make(zombie_mode=True)
        applied = d._apply_view_settings({"sort_mode": "group", "group_mode": "state"})
        self.assertEqual(d.sort_idx, 0)
        self.assertEqual(applied["sort_mode"], dash.SORT_MODES[0])
        self.assertEqual(self.prefs()["sort_mode"], dash.SORT_MODES[0])

    def test_group_sort_kept_when_group_column_drawn(self):
        d = make()
        d._apply_view_settings({"sort_mode": "group", "group_mode": "state"})
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "group")


class PickerStub:
    """Stands in for _fuzzy_pick: records entries and picks with `choose`."""

    def __init__(self, choose):
        self.choose = choose
        self.calls = []

    def __call__(self, title, items, label, haystack, **kw):
        self.calls.append((title, list(items)))
        for item in items:  # labels must render for every entry
            label(item)
            haystack(item)
        return self.choose(items)


class SaveTests(TempFiles):
    def test_new_view_writes_current_settings(self):
        d = make(sort_idx=dash.SORT_MODES.index("age"), hide_done=True)
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value="  My   view ")
        d._confirm = mock.Mock()
        d._action_save_view()
        title, items = d._fuzzy_pick.calls[0]
        self.assertEqual(title, "Save view")
        self.assertEqual(items[0]["name"], "＋ New view…")
        d._confirm.assert_not_called()
        [view] = self.views()
        self.assertEqual(view["name"], "My view")
        self.assertEqual(view["settings"], d._current_view_settings())
        self.assertEqual(d.flash_msg, 'Saved view "My view" (1 view saved)')

    def test_save_list_is_new_then_newest_first(self):
        dash._views.save_view("old", {}, now=dash.datetime.datetime(2026, 1, 1))
        dash._views.save_view("new", {}, now=dash.datetime.datetime(2026, 6, 1))
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: None)
        d._action_save_view()
        names = [e["name"] for e in d._fuzzy_pick.calls[0][1]]
        self.assertEqual(names, ["＋ New view…", "new", "old"])

    def test_bad_name_saves_nothing(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value="x" * 41)
        d._action_save_view()
        self.assertFalse(self.views_file.exists())
        self.assertIn("1 to 40 characters", d.flash_msg)

    def test_cancelled_name_prompt_saves_nothing(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value=None)
        d._action_save_view()
        self.assertFalse(self.views_file.exists())
        # Said out loud: a closed prompt must not look like a save.
        self.assertEqual(d.flash_msg, "No name given: view not saved")

    def test_ctrl_s_saves_from_the_name_prompt(self):
        # Ctrl-S opened the box; in the name prompt it must not fall back to
        # its usual meaning there (stash: empty the box without a word).
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value="x")
        d._action_save_view()
        self.assertEqual(d._input_prompt.call_args[1]["also_submit"], (19,))

    def test_a_view_missing_from_the_file_after_the_write_is_reported(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value="Ghost")
        with mock.patch.object(dash._views, "save_view",
                               return_value={"name": "Ghost", "saved_at": "", "settings": {}}):
            d._action_save_view()
        self.assertIn('Could not save view "Ghost"', d.flash_msg)
        self.assertIn(str(self.views_file), d.flash_msg)

    def existing(self):
        dash._views.save_view("Work", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1))
        return self.views_file.read_text()

    def test_picking_existing_view_asks_and_no_leaves_file(self):
        before = self.existing()
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[1])
        d._confirm = mock.Mock(return_value=False)
        d._action_save_view()
        title, lines = d._confirm.call_args[0]
        self.assertEqual(title, 'Overwrite view "Work"?')
        self.assertTrue(lines[0].startswith("Saved:"))
        self.assertIn("sort name", lines[1])  # what will be replaced
        self.assertIn("sort date", lines[2])  # what it is replaced with
        self.assertEqual(self.views_file.read_text(), before)
        self.assertIn("left as it was", d.flash_msg)

    def test_picking_existing_view_yes_replaces_it(self):
        self.existing()
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[1])
        d._confirm = mock.Mock(return_value=True)
        d._action_save_view()
        [view] = self.views()
        self.assertEqual(view["name"], "Work")
        self.assertEqual(view["settings"], d._current_view_settings())
        self.assertEqual(d.flash_msg, 'Updated view "Work" (1 view saved)')

    def test_typed_existing_name_takes_the_same_path(self):
        before = self.existing()
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value="work")
        d._confirm = mock.Mock(return_value=False)
        d._action_save_view()
        self.assertEqual(d._confirm.call_args[0][0], 'Overwrite view "Work"?')
        self.assertEqual(self.views_file.read_text(), before)
        d._confirm.return_value = True
        d._action_save_view()
        [view] = self.views()
        self.assertEqual(view["name"], "work")  # one entry, new spelling
        self.assertEqual(view["settings"], d._current_view_settings())

    def test_esc_in_picker_saves_nothing(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: None)
        d._input_prompt = mock.Mock()
        d._action_save_view()
        d._input_prompt.assert_not_called()
        self.assertFalse(self.views_file.exists())
        self.assertEqual(d.flash_msg, "Save cancelled: no view saved")


def typing(d, text, *more):
    """Drive the real picker: type `text`, then the keys in `more`."""
    keys = iter([ord(c) for c in text] + list(more))
    d._getch = lambda: next(keys)
    d._read_escape_seq = lambda: ""
    d._is_wheel_down = lambda b: False
    d.draw = lambda flush=True: None
    d._input_prompt = mock.Mock()
    d._confirm = mock.Mock(return_value=False)
    return d


ENTER = 10


class TypedNameTests(TempFiles):
    """A name typed into the Save picker's filter box saves a new view. It used
    to match nothing, so Enter closed the box and nothing was saved."""

    def setUp(self):
        super().setUp()
        dash._views.save_view("Last opened", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1))

    def names(self):
        return [v["name"] for v in self.views()]

    def test_typed_new_name_saves_a_second_view(self):
        d = typing(make(), "By  state", ENTER)
        d._action_save_view()
        self.assertEqual(self.names(), ["Last opened", "By state"])
        self.assertEqual(self.views()[1]["settings"], d._current_view_settings())
        self.assertEqual(d.flash_msg, 'Saved view "By state" (2 views saved)')
        d._input_prompt.assert_not_called()
        d._confirm.assert_not_called()

    def test_typed_new_name_wins_over_a_view_it_also_filters_to(self):
        # "open" also filters to "Last opened". Enter saves a new view "open";
        # the old view is one row down and still asks before it is replaced.
        d = typing(make(), "open", ENTER)
        d._action_save_view()
        d._confirm.assert_not_called()
        self.assertEqual(self.names(), ["Last opened", "open"])
        self.assertEqual(d.flash_msg, 'Saved view "open" (2 views saved)')
        d = typing(make(), "last", curses.KEY_DOWN, ENTER)
        d._action_save_view()
        self.assertEqual(d._confirm.call_args[0][0], 'Overwrite view "Last opened"?')
        self.assertEqual(self.names(), ["Last opened", "open"])

    def test_typed_new_name_wins_over_the_new_view_row(self):
        # "view" filters to the "＋ New view…" row; Enter must not open its prompt.
        d = typing(make(), "view", ENTER)
        d._action_save_view()
        d._input_prompt.assert_not_called()
        self.assertEqual(self.names(), ["Last opened", "view"])

    def test_typed_existing_name_puts_that_view_first(self):
        # A newer view whose name merely contains the typed one must not be
        # the row Enter lands on.
        dash._views.save_view(
            "Last opened by me", SETTINGS_A, now=dash.datetime.datetime(2026, 2, 1)
        )
        d = typing(make(), "last opened", ENTER)
        d._action_save_view()
        self.assertEqual(d._confirm.call_args[0][0], 'Overwrite view "Last opened"?')
        self.assertEqual(self.names(), ["Last opened", "Last opened by me"])

    def test_typed_existing_name_lists_that_view_once(self):
        d = typing(make(), "last opened", curses.KEY_DOWN, ENTER)
        d._action_save_view()
        self.assertEqual(d._confirm.call_args[0][0], 'Overwrite view "Last opened"?')

    def test_typed_existing_name_offers_no_new_entry(self):
        d = typing(make(), "last OPENED", curses.KEY_DOWN, ENTER)
        d._action_save_view()
        self.assertEqual(d._confirm.call_args[0][0], 'Overwrite view "Last opened"?')
        self.assertEqual(self.names(), ["Last opened"])

    def test_typed_name_too_long_says_so(self):
        d = typing(make(), "x" * 41, ENTER)
        d._action_save_view()
        self.assertEqual(self.names(), ["Last opened"])
        self.assertIn("1 to 40 characters", d.flash_msg)

    def test_load_picker_does_not_offer_a_typed_name(self):
        d = typing(make(), "By state", ENTER)
        before = d._current_view_settings()
        d._action_load_view()
        self.assertEqual(d._current_view_settings(), before)
        self.assertEqual(self.names(), ["Last opened"])

    def test_typed_entry_helper(self):
        views = self.views()
        self.assertIsNone(dash.view_typed_entry("", views))
        self.assertIsNone(dash.view_typed_entry("   ", views))
        self.assertIs(dash.view_typed_entry(" last  opened ", views), views[0])
        self.assertEqual(
            dash.view_typed_entry("  By   state ", views), {"name": "By state", "typed": True}
        )
        self.assertTrue(dash.view_typed_entry("x" * 41, views)["bad"])


class LoadTests(TempFiles):
    def test_no_views_flashes_hint_and_opens_nothing(self):
        d = make()
        d._fuzzy_pick = mock.Mock()
        d._action_load_view()
        d._fuzzy_pick.assert_not_called()
        self.assertEqual(d.flash_msg, "No saved views yet (use Save)")

    def test_load_applies_chosen_view(self):
        dash._views.save_view("Work", SETTINGS_A)
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._action_load_view()
        self.assertEqual(d._fuzzy_pick.calls[0][0], "Load view")
        self.assertEqual(d._current_view_settings(), SETTINGS_A)
        self.assertEqual(self.prefs()["group_mode"], "category")
        self.assertEqual(d.flash_msg, 'Loaded view "Work"')

    def test_esc_in_load_picker_changes_nothing(self):
        dash._views.save_view("Work", SETTINGS_A)
        d = make()
        before = d._current_view_settings()
        d._fuzzy_pick = PickerStub(lambda items: None)
        d._action_load_view()
        self.assertEqual(d._current_view_settings(), before)
        self.assertFalse(self.prefs_file.exists())


class PinTests(TempFiles):
    """Ctrl-P in the Load box pins a favourite; pinned views are listed first."""

    def setUp(self):
        super().setUp()
        for month, name in enumerate(("Old", "Mid", "New"), 1):
            dash._views.save_view(
                name, SETTINGS_A, now=dash.datetime.datetime(2026, month, 1)
            )

    def load(self, *keys):
        d = typing(make(), "", *keys)
        d._action_load_view()
        return d

    def test_ctrl_p_pins_and_cursor_follows_the_view(self):
        d = self.load(curses.KEY_DOWN, curses.KEY_DOWN, 16, ENTER)
        self.assertEqual(d.flash_msg, 'Loaded view "Old"')
        self.assertEqual(self.prefs()["pinned_views"], ["Old"])

    def test_pinned_views_come_first_in_pin_order(self):
        dash._save_pinned_views(["Old", "Mid"])
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: None)
        d._action_load_view()
        self.assertEqual(
            [v["name"] for v in d._fuzzy_pick.calls[0][1]], ["Old", "Mid", "New"]
        )

    def test_ctrl_p_again_unpins(self):
        dash._save_pinned_views(["old"])
        d = self.load(16, ENTER)
        self.assertEqual(self.prefs()["pinned_views"], [])
        self.assertEqual(d.flash_msg, 'Loaded view "Old"')

    def test_right_click_pins_the_clicked_view(self):
        d = typing(make(), "", curses.KEY_MOUSE, 27)

        def click():
            # Second row of the list: "Mid".
            return (0, d._modal_box[1] + 3, d._pick_list_y + 1, 0, curses.BUTTON3_PRESSED)

        d._safe_addstr = lambda *a, **k: None
        with mock.patch.object(curses, "getmouse", side_effect=click):
            d._action_load_view()
        self.assertEqual(dash._load_pinned_views(), ["Mid"])

    def test_plain_p_still_filters(self):
        self.load(ord("p"), 27)
        self.assertEqual(dash._load_pinned_views(), [])

    def test_bad_pref_is_ignored(self):
        self.assertEqual(dash._load_pinned_views({"pinned_views": "x"}), [])
        self.assertEqual(dash._load_pinned_views({"pinned_views": ["a", 1, "a"]}), ["a"])


class HelperTests(unittest.TestCase):
    def test_summary(self):
        self.assertEqual(
            dash.view_settings_summary(SETTINGS_A),
            "sort name · group category · active only · flat · no clustering"
            " · hidden: id, mem",
        )
        no_prio = dict(SETTINGS_A, prioritize=False)
        self.assertIn("not prioritized", dash.view_settings_summary(no_prio))

    def test_saved_when(self):
        self.assertEqual(dash.view_saved_when(""), "unknown")
        self.assertEqual(dash.view_saved_when("junk"), "junk")
        self.assertRegex(dash.view_saved_when("2026-11-29T10:00:00Z"),
                         r"^2026-11-(29|30) \d\d:\d\d$")


class ViewBlockTests(TempFiles):
    def draw(self, w, focus=None, sort="category", group="category"):
        d = make(_view_focus=focus)
        cells = []
        d._safe_addstr = lambda y, x, text, attr=0: cells.append((y, x, text, attr))
        d._draw_view_block(w, sort, group)
        # One character per cell: "\0" fills the second cell of an emoji,
        # and the emoji written past curses (⏏️) are laid over their blanks.
        rows = {}
        overlays = [(y, x, text, 0) for y, x, text, _ in d._overlays or ()]
        for y, x, text, _ in cells + overlays:
            row = rows.setdefault(y, [" "] * (w + 10))
            for c in text:
                row[x] = c
                x += 1
                if dash.char_width(c) == 2:
                    row[x] = "\0"
                    x += 1
        return d, {y: "".join(r) for y, r in rows.items()}

    @staticmethod
    def tail(row, text):
        """The last cells of a drawn row, as wide as `text`."""
        row = row.rstrip()
        return row[len(row) - dash.glyph_cells(text):].replace("\0", "")

    def test_save_and_load_sit_at_the_right_end_of_the_row(self):
        # Full labels from 153 columns with these names; icons only below.
        for w, want in ((160, "│ 💾 save ^S │ │ ⏏️ load ^L │"),
                        (180, "│ 💾 save ^S │ │ ⏏️ load ^L │"),
                        (140, "│ 💾 │ │ ⏏️ │"),
                        (100, "│ 💾 │ │ ⏏️ │")):
            d, rows = self.draw(w)
            self.assertEqual([a for _, _, a in d._view_items][-2:], VIEW_ACTIONS[-2:])
            if w >= 140:
                self.assertEqual([a for _, _, a in d._view_items], VIEW_ACTIONS)
            # The rule is w - 1 columns; load ends on its last one.
            self.assertEqual(self.tail(rows[dash.VIEW_Y], want), want)
            self.assertEqual(len(rows[dash.VIEW_Y].rstrip()), w - 1)
            self.assertEqual(d._view_items[-1][1], w - 1)
            self.assertEqual(d._view_items[-2][1], d._view_items[-1][0] - 1)
            # Clear of the left-hand boxes.
            self.assertGreater(d._view_items[-2][0], d._view_items[-3][1])
            for x0, x1, _action in d._view_items[-2:]:
                self.assertEqual(rows[dash.VIEW_TOP_Y][x0], "╭")
                self.assertEqual(rows[dash.VIEW_TOP_Y][x1 - 1], "╮")
                self.assertEqual(rows[dash.TABLE_TOP_Y][x0], "┴")
                self.assertEqual(rows[dash.TABLE_TOP_Y][x1 - 1], "┴")

    def test_save_alone_still_sits_at_the_right_end(self):
        # 50 columns with short names: save fits, as its icon, but load
        # does not.
        d, rows = self.draw(50, sort="date", group="none")
        actions = [a for _, _, a in d._view_items]
        self.assertEqual(actions[-1], "_action_save_view")
        self.assertNotIn("_action_load_view", actions)
        self.assertEqual(d._view_items[-1][1], 49)
        self.assertEqual(self.tail(rows[dash.VIEW_Y], "│ 💾 │"), "│ 💾 │")
        self.assertGreater(d._view_items[-1][0], d._view_items[-2][1])

    def test_all_boxes_fit_at_135_columns_with_short_names(self):
        d, rows = self.draw(135, sort="date", group="none")
        self.assertEqual([a for _, _, a in d._view_items], VIEW_ACTIONS)
        self.assertLessEqual(d._view_items[-1][1], 135)
        for y in (dash.VIEW_TOP_Y, dash.VIEW_Y, dash.TABLE_TOP_Y):
            self.assertEqual(rows[y][135:].strip(), "", y)

    def test_save_and_load_left_out_of_the_tabs_row(self):
        self.assertFalse(hasattr(dash.Dashboard, "TAB_VIEW_BUTTONS"))

    def test_box_that_does_not_fit_is_skipped(self):
        d, rows = self.draw(50, focus=5)
        self.assertEqual([a for _, _, a in d._view_items], VIEW_ACTIONS[:2])
        self.assertLessEqual(d._view_items[-1][1], 50)
        for y in (dash.VIEW_TOP_Y, dash.VIEW_Y, dash.TABLE_TOP_Y):
            self.assertEqual(rows[y][50:].strip(), "", y)
        self.assertEqual(d._view_focus, 1)  # focus moved onto a drawn box

    def test_hotkey_hint_drawn_like_the_sort_hint(self):
        d = make(_view_focus=None)
        cells = []
        d._safe_addstr = lambda y, x, text, attr=0: cells.append((y, text, attr))
        d._draw_view_block(160, "date", "none")
        hint_attr = curses.A_BOLD | curses.A_DIM
        self.assertIn((dash.VIEW_Y, " s", hint_attr), cells)
        self.assertIn((dash.VIEW_Y, " ^S", hint_attr), cells)
        self.assertIn((dash.VIEW_Y, " ^L", hint_attr), cells)
        self.assertIn((dash.VIEW_Y, "save", 0), cells)
        self.assertIn((dash.VIEW_Y, "load", 0), cells)

    def test_focused_save_box_uses_focus_color(self):
        d = make(_view_focus=8)
        cells = []
        d._safe_addstr = lambda y, x, text, attr=0: cells.append((y, text, attr))
        d._draw_view_block(160, "date", "none")
        # color_pair is mocked to 0, so the focus attr is just A_BOLD; the
        # real terminal gets C_CYAN added.
        self.assertIn(
            (dash.VIEW_Y, " 💾 save ^S ", curses.A_BOLD), cells
        )

    def test_click_inside_each_box_calls_its_action(self):
        d, _ = self.draw(160)
        for x0, x1, action in d._view_items[3:]:
            for mx in (x0, x1 - 1):
                for my in (dash.VIEW_TOP_Y, dash.VIEW_Y):
                    called = mock.Mock()
                    setattr(d, action, called)
                    d._on_mouse(mx, my, curses.BUTTON1_CLICKED)
                    called.assert_called_once_with()

    def test_arrow_focus_reaches_save_and_load(self):
        d, _ = self.draw(160)
        d._topbar_focus = None
        d._topbar_items = ()
        d._view_focus = 7  # the legend, last box on the left
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._view_focus, 8)
        d._action_save_view = mock.Mock()
        d._handle_key(10)
        d._action_save_view.assert_called_once_with()
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._view_focus, 9)
        d._action_load_view = mock.Mock()
        d._handle_key(10)
        d._action_load_view.assert_called_once_with()


def picker_text(d, action, text="", *keys):
    """Run `action` with the real picker, typing `text` then `keys` (Esc
    closes it), and return everything the last frame drew, as one string."""
    frames = [[]]
    d = typing(d, text, *keys, 27)
    d._safe_addstr = lambda y, x, t, attr=0: frames[-1].append(t)
    d.scr.refresh = lambda: frames.append([])
    getattr(d, action)()
    return "\n".join(frames[-2])


class CountTests(TempFiles):
    """The line beside the filter counts saved views. It used to count rows:
    the Save box said "2 match(es)" with one view saved (it counted
    `＋ New view…`) while the Load box said "1 match(es)" for the same file."""

    def save(self, *names):
        for i, name in enumerate(names):
            dash._views.save_view(name, SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1 + i))

    def test_count_text(self):
        text = dash.saved_views_count_text
        self.assertEqual(text(0, 0), "no saved views yet")
        self.assertEqual(text(1, 1), "1 saved view")
        self.assertEqual(text(2, 2), "2 saved views")
        self.assertEqual(text(1, 3, filtering=True), "1 of 3 saved views match")
        self.assertEqual(text(0, 1, filtering=True), "0 of 1 saved view match")

    def test_only_rows_with_settings_are_saved_views(self):
        self.assertFalse(dash.is_saved_view(dash.VIEW_NEW_ENTRY))
        self.assertFalse(dash.is_saved_view({"name": "x", "typed": True}))
        self.assertTrue(dash.is_saved_view({"name": "x", "saved_at": "", "settings": {}}))

    def test_one_saved_view_reads_the_same_in_save_and_load(self):
        self.save("Last opened")
        for action in ("_action_save_view", "_action_load_view"):
            shown = picker_text(make(), action)
            self.assertIn("1 saved view", shown, action)
            self.assertNotIn("match(es)", shown, action)
            self.assertNotIn("2 saved", shown, action)

    def test_two_saved_views_read_as_two_in_both(self):
        self.save("Last opened", "By state")
        for action in ("_action_save_view", "_action_load_view"):
            shown = picker_text(make(), action)
            self.assertIn("2 saved views", shown, action)
            self.assertIn("Last opened", shown, action)
            self.assertIn("By state", shown, action)

    def test_no_saved_views_in_the_save_box(self):
        shown = picker_text(make(), "_action_save_view")
        self.assertIn("no saved views yet", shown)
        self.assertIn("＋ New view…", shown)

    def test_typed_name_is_not_counted_as_a_saved_view(self):
        self.save("Last opened", "By state")
        shown = picker_text(make(), "_action_save_view", "state")
        self.assertIn('＋ Save as new view "state"', shown)
        self.assertIn("1 of 2 saved views match", shown)

    def test_other_pickers_keep_the_match_count(self):
        d = typing(make(), "", 27)
        drawn = []
        d._safe_addstr = lambda y, x, t, attr=0: drawn.append(t)
        d._fuzzy_pick("Pick", ["a", "b"], str, str, modal=True)
        self.assertIn("  2 match(es)", "\n".join(drawn))


class SavedMessageTests(unittest.TestCase):
    def test_messages(self):
        msg = dash.view_saved_message
        self.assertEqual(msg("A", 1), 'Saved view "A" (1 view saved)')
        self.assertEqual(msg("B", 2), 'Saved view "B" (2 views saved)')
        self.assertEqual(msg("B", 2, replaced=True), 'Updated view "B" (2 views saved)')


DEFAULT_NAMES = [
    "Last opened", "Last opened - prioritized", "Job state", "Memory",
    "Chains only", "Queues only",
]


class DefaultViewsTests(TempFiles):
    """The default views: in the Load box before anything is saved, listed
    ahead of the saved views, and never saved over."""

    DEFAULTS = True

    def save(self, *names):
        for i, name in enumerate(names):
            dash._views.save_view(name, SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1 + i))

    def load_names(self, choose=lambda items: None):
        d = make()
        d._fuzzy_pick = PickerStub(choose)
        d._action_load_view()
        return d, [v["name"] for v in d._fuzzy_pick.calls[0][1]]

    def test_the_real_defaults_are_loaded(self):
        self.assertEqual([n for n, _ in dash._views.DEFAULT_VIEWS], DEFAULT_NAMES)

    def test_every_default_is_valid_for_this_dashboard(self):
        # A renamed sort mode, group mode or column must fail here, not be
        # repaired without a word when the view is loaded.
        for view in dash._views.default_views():
            cleaned = dash._views.sanitize_settings(
                view["settings"], [c for c, _ in dash.HIDEABLE_COLUMNS],
                dash.SORT_MODES, dash.GROUP_MODES, dash.GROUP_COLUMN_MODES,
            )
            self.assertEqual(cleaned, view["settings"], view["name"])

    def test_first_load_lists_the_defaults_with_no_views_file(self):
        self.assertFalse(self.views_file.exists())
        d, names = self.load_names()
        self.assertEqual(names, DEFAULT_NAMES)
        self.assertEqual(d.flash_msg, "")
        self.assertFalse(self.views_file.exists())  # opening the box writes nothing

    def test_defaults_come_before_saved_views(self):
        self.save("Older", "Newer")
        _, names = self.load_names()
        self.assertEqual(names, DEFAULT_NAMES + ["Newer", "Older"])

    def test_loading_a_default_applies_it(self):
        d, _ = self.load_names(lambda items: items[3])
        self.assertEqual(d.flash_msg, 'Loaded view "Memory"')
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "mem")
        self.assertEqual(dash.GROUP_MODES[d.group_idx], "state")
        self.assertFalse(d.hide_done)
        self.assertFalse(d.prioritize)
        self.assertTrue(d.flat_view)
        self.assertEqual(d.hidden_columns, {"age", "category", "datetime", "group", "id", "prs", "run"})
        self.assertEqual(self.prefs()["sort_mode"], "mem")

    def test_each_default_loads_as_written(self):
        for i, view in enumerate(dash._views.default_views()):
            d, _ = self.load_names(lambda items, i=i: items[i])
            self.assertEqual(d._current_view_settings(), view["settings"], view["name"])

    def test_pinned_views_still_come_first(self):
        self.save("Mine")
        dash._save_pinned_views(["Queues only", "mine", "Job state"])
        _, names = self.load_names()
        self.assertEqual(names, [
            "Queues only", "Mine", "Job state", "Last opened",
            "Last opened - prioritized", "Memory", "Chains only",
        ])

    def test_a_default_can_be_pinned(self):
        d = typing(make(), "", curses.KEY_DOWN, curses.KEY_DOWN, 16, ENTER)
        d._action_load_view()
        self.assertEqual(self.prefs()["pinned_views"], ["Job state"])
        self.assertEqual(d.flash_msg, 'Loaded view "Job state"')

    def test_the_save_box_does_not_offer_defaults_to_overwrite(self):
        self.save("Mine")
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: None)
        d._action_save_view()
        self.assertEqual(
            [e["name"] for e in d._fuzzy_pick.calls[0][1]], ["＋ New view…", "Mine"])

    def test_typed_default_name_is_refused(self):
        for text in ("Job state", "job  STATE"):
            d = typing(make(), text, ENTER)
            d._action_save_view()
            self.assertEqual(
                d.flash_msg,
                'Not saved: "Job state" is a default view. Save under another name',
            )
            d._confirm.assert_not_called()
            d._input_prompt.assert_not_called()
            self.assertFalse(self.views_file.exists())

    def test_typed_default_name_says_so_in_the_box(self):
        shown = picker_text(make(), "_action_save_view", "memory")
        self.assertIn('"Memory" is a default view: save under another name', shown)
        self.assertNotIn('Save as new view "memory"', shown)

    def test_default_name_in_the_name_prompt_is_refused(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[0])
        d._input_prompt = mock.Mock(return_value=" chains  only ")
        d._confirm = mock.Mock()
        d._action_save_view()
        self.assertEqual(
            d.flash_msg,
            'Not saved: "Chains only" is a default view. Save under another name',
        )
        d._confirm.assert_not_called()
        self.assertFalse(self.views_file.exists())

    def test_a_name_that_only_contains_a_default_name_saves(self):
        d = typing(make(), "Memory by group", ENTER)
        d._action_save_view()
        self.assertEqual(d.flash_msg, 'Saved view "Memory by group" (1 view saved)')
        self.assertEqual([v["name"] for v in self.views()], ["Memory by group"])

    def test_a_file_view_with_a_default_name_does_not_replace_the_default(self):
        self.views_file.write_text(json.dumps({"version": 1, "views": [
            {"name": "Memory", "saved_at": "2026-12-02T06:42:42Z", "settings": SETTINGS_A},
        ]}))
        d, names = self.load_names(lambda items: items[3])
        self.assertEqual(names, DEFAULT_NAMES)
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "mem")  # not SETTINGS_A's "name"

    def test_typed_entry_helper(self):
        self.assertEqual(
            dash.view_typed_entry(" queues ONLY ", []),
            {"name": "Queues only", "typed": True, "locked": True},
        )
        self.assertEqual(
            dash.view_typed_entry("Queues", []), {"name": "Queues", "typed": True})

    def test_row_kinds(self):
        default = dash._views.default_views()[0]
        saved = {"name": "x", "saved_at": "", "settings": {}}
        self.assertTrue(dash.is_view_row(default))
        self.assertTrue(dash.is_view_row(saved))
        self.assertFalse(dash.is_view_row(dash.VIEW_NEW_ENTRY))
        self.assertFalse(dash.is_saved_view(default))
        self.assertTrue(dash.is_saved_view(saved))


class DefaultViewsCountTests(TempFiles):
    """What the two boxes say beside the filter line once defaults exist:
    "saved" always means views the user saved, in both boxes."""

    DEFAULTS = True

    def test_count_text(self):
        text = dash.saved_views_count_text
        self.assertEqual(text(6, 0, defaults=6), "6 default views, none saved yet")
        self.assertEqual(text(1, 0, defaults=1), "1 default view, none saved yet")
        self.assertEqual(text(7, 1, defaults=6), "6 default, 1 saved view")
        self.assertEqual(text(8, 2, defaults=6), "6 default, 2 saved views")
        self.assertEqual(text(3, 2, filtering=True, defaults=6), "3 of 8 views match")

    def test_first_load_box(self):
        shown = picker_text(make(), "_action_load_view")
        self.assertIn("6 default views, none saved yet", shown)
        for name in DEFAULT_NAMES:
            self.assertIn(name, shown)
        self.assertIn("  default  sort opened · group none · active only", shown)
        self.assertNotIn("unknown", shown)  # a default has no saved date to show

    def test_first_save_box(self):
        shown = picker_text(make(), "_action_save_view")
        self.assertIn("no saved views yet", shown)
        self.assertIn("＋ New view…", shown)
        self.assertNotIn("Job state", shown)

    def test_saved_views_read_the_same_in_both_boxes(self):
        dash._views.save_view("Mine", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1))
        dash._views.save_view("Other", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 2))
        self.assertIn("2 saved views", picker_text(make(), "_action_save_view"))
        shown = picker_text(make(), "_action_load_view")
        self.assertIn("6 default, 2 saved views", shown)
        self.assertIn("Mine", shown)

    def test_filtering_the_load_box_counts_every_view(self):
        dash._views.save_view("My chains", SETTINGS_A)
        shown = picker_text(make(), "_action_load_view", "chains")
        self.assertIn("2 of 7 views match", shown)


class SecondViewTests(TempFiles):
    """The report this file exists for: save a second view, then both boxes
    list two. Every way of naming the second view, with the real picker."""

    def setUp(self):
        super().setUp()
        dash._views.save_view("Last opened", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1))

    def both_boxes_list(self, *names):
        for action in ("_action_save_view", "_action_load_view"):
            shown = picker_text(make(), action)
            self.assertIn(f"{len(names)} saved views", shown, action)
            for name in names:
                self.assertIn(name, shown, action)

    def test_new_view_row_then_a_name(self):
        d = typing(make(), "", ENTER)
        d._input_prompt = mock.Mock(return_value="By state")
        d._action_save_view()
        self.assertEqual(d.flash_msg, 'Saved view "By state" (2 views saved)')
        self.both_boxes_list("Last opened", "By state")

    def test_name_typed_into_the_box(self):
        d = typing(make(), "By state", ENTER)
        d._action_save_view()
        self.assertEqual(d.flash_msg, 'Saved view "By state" (2 views saved)')
        self.both_boxes_list("Last opened", "By state")

    def test_a_third_view_and_an_overwrite_keep_the_count_right(self):
        typing(make(), "By state", ENTER)._action_save_view()
        typing(make(), "Third", ENTER)._action_save_view()
        d = typing(make(), "third", ENTER)
        d._confirm = mock.Mock(return_value=True)
        d._action_save_view()
        self.assertEqual(d.flash_msg, 'Updated view "Third" (3 views saved)')
        self.both_boxes_list("Last opened", "By state", "Third")


class NamePromptKeyTests(unittest.TestCase):
    """The real one-line editor: Ctrl-S (19) stashes the text everywhere
    else, and submits it in a prompt that names it in also_submit."""

    def run_prompt(self, keys, **kw):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d._paste_buf = None
        d._ac_expand = True
        d._draw_editor = lambda *a, **k: None
        d._keylog = lambda *a, **k: None
        d._read_escape_seq = lambda: ""
        it = iter(keys)
        d._getch = lambda: next(it)
        with mock.patch.object(curses, "curs_set"), mock.patch.object(curses, "mousemask"), \
                mock.patch.object(curses, "flushinp"):
            return d, d._input_prompt("New view name", **kw)

    def test_ctrl_s_submits_the_view_name(self):
        _, name = self.run_prompt([ord(c) for c in "By state"] + [19], also_submit=(19,))
        self.assertEqual(name, "By state")

    def test_ctrl_s_still_stashes_in_other_prompts(self):
        d, name = self.run_prompt([ord(c) for c in "abc"] + [19, 10])
        self.assertIsNone(name)  # the box was emptied, then a blank Enter
        self.assertEqual(d._prompt_stash, ("abc", 3))


class LabelStub(PickerStub):
    """A PickerStub that keeps the label of every row, by view name."""

    def __call__(self, title, items, label, haystack, **kw):
        self.labels = {item["name"]: label(item) for item in items}
        return super().__call__(title, items, label, haystack, **kw)


LIVE_A = dict(  # the live state that SETTINGS_A describes
    hidden_columns={"mem", "id"}, sort_idx=dash.SORT_MODES.index("name"),
    group_idx=dash.GROUP_MODES.index("category"), hide_done=True,
    flat_view=True, group_clustering=False,
)
TAG = dash.VIEW_CURRENT_TAG


class CurrentViewTests(TempFiles):
    """The Save and Load boxes mark the view whose settings are the live
    view: a green, bold name with VIEW_CURRENT_TAG after it."""

    def setUp(self):
        super().setUp()
        dash._views.save_view("Mine", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 1))
        dash._views.save_view(
            "Other", dict(SETTINGS_A, sort_mode="age"), now=dash.datetime.datetime(2026, 1, 2)
        )

    def labels(self, d, action="_action_load_view"):
        d._fuzzy_pick = LabelStub(lambda items: None)
        getattr(d, action)()
        return d._fuzzy_pick.labels

    def marked(self, d, action="_action_load_view"):
        return [
            name for name, label in self.labels(d, action).items()
            if any(TAG in text for text, _ in label)
        ]

    def test_both_boxes_draw_the_tag_after_the_name_of_the_live_view(self):
        for action in ("_action_save_view", "_action_load_view"):
            shown = picker_text(make(**LIVE_A), action)
            self.assertIn(f"Mine\n  {TAG}\n", shown, action)
            self.assertEqual(shown.count(TAG), 1, action)

    def test_only_the_matching_view_is_marked(self):
        for action in ("_action_save_view", "_action_load_view"):
            self.assertEqual(self.marked(make(**LIVE_A), action), ["Mine"], action)

    def test_no_view_is_marked_when_none_is_the_live_view(self):
        for action in ("_action_save_view", "_action_load_view"):
            shown = picker_text(make(), action)
            self.assertNotIn(TAG, shown, action)
            self.assertIn("Mine", shown, action)

    def test_a_loaded_view_is_marked_until_the_view_changes_and_again_after(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[1])
        d._action_load_view()
        self.assertEqual(d.flash_msg, 'Loaded view "Mine"')
        self.assertEqual(self.marked(d), ["Mine"])
        d.hide_done = False  # the `active` box clicked off
        self.assertEqual(self.marked(d), [])
        d.hide_done = True
        self.assertEqual(self.marked(d), ["Mine"])

    def test_a_view_just_saved_is_marked(self):
        d = typing(make(), "Fresh", ENTER)
        d._action_save_view()
        self.assertEqual(self.marked(d, "_action_save_view"), ["Fresh"])

    def test_a_stale_view_is_marked_when_it_loads_as_the_live_view(self):
        dash._views.save_view("Stale", {"sort_mode": "gone", "hidden_columns": ["nope"]})
        self.assertEqual(self.marked(make()), ["Stale"])

    def test_views_with_the_same_settings_are_both_marked(self):
        dash._views.save_view("Twin", SETTINGS_A, now=dash.datetime.datetime(2026, 1, 3))
        self.assertEqual(self.marked(make(**LIVE_A)), ["Twin", "Mine"])

    def test_the_name_is_green_and_bold_and_the_other_rows_are_as_before(self):
        with mock.patch.object(curses, "color_pair", side_effect=lambda n: n << 8):
            labels = self.labels(make(**LIVE_A))
        green = dash.C_GREEN << 8
        dim = (dash.C_DIM << 8) | curses.A_DIM
        name, tag, tail = labels["Mine"]
        self.assertEqual(name, ("  Mine", green | curses.A_BOLD))
        self.assertEqual(tag, (f"  {TAG}", green))
        self.assertEqual(tail[1], dim)
        self.assertTrue(tail[0].endswith(dash.view_settings_summary(SETTINGS_A)))
        name, tail = labels["Other"]  # no tag
        self.assertEqual(name, ("  Other", 0))
        self.assertEqual(tail[1], dim)

    def test_the_pin_star_stays_ahead_of_the_name(self):
        dash._save_pinned_views(["Mine"])
        shown = picker_text(make(**LIVE_A), "_action_load_view")
        self.assertIn(f"★ Mine\n  {TAG}\n", shown)

    def test_rows_that_are_not_views_are_never_marked(self):
        is_current = make()._view_is_current()
        self.assertFalse(is_current(dash.VIEW_NEW_ENTRY))
        self.assertFalse(is_current({"name": "x", "typed": True}))
        self.assertFalse(is_current({"name": "x", "typed": True, "locked": True}))


class CurrentDefaultViewTests(TempFiles):
    DEFAULTS = True

    def test_a_loaded_default_is_marked_in_the_load_box_only(self):
        d = make()
        d._fuzzy_pick = PickerStub(lambda items: items[2])
        d._action_load_view()
        self.assertEqual(d.flash_msg, 'Loaded view "Job state"')
        del d._fuzzy_pick  # back to the real picker
        shown = picker_text(d, "_action_load_view")
        self.assertIn(f"Job state\n  {TAG}\n", shown)
        self.assertEqual(shown.count(TAG), 1)
        # The Save box does not list the defaults, so it has nothing to mark.
        self.assertNotIn(TAG, picker_text(d, "_action_save_view"))


class HotkeyTests(TempFiles):
    def test_ctrl_s_and_ctrl_l_on_jobs_tab(self):
        d = make()
        d.tab = dash.TAB_JOBS
        d._action_save_view = mock.Mock()
        d._action_load_view = mock.Mock()
        d._handle_key(19)
        d._action_save_view.assert_called_once_with()
        d._handle_key(12)
        d._action_load_view.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
