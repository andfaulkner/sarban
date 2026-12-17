#!/usr/bin/env python3
"""The emoji view chips above the Jobs table and their folded form
(docs/todos/todo-agents-compact-top-rows.md, Design 2): ⭐ prioritized,
⛓️ chains, 🫓 flat / grouped, 📥 queues, and the 💾 save / ⏏️ load boxes at
the right edge; boxes sized in cells; the chain and load emoji drawn as
overlays past ncurses.

Run directly:  python3 tests/sb-agents/test_dash_view_chips.py
"""

import curses
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_dash_jira as tj  # noqa: E402

dash = tj.dash

# Short sort / group names: every box fits with full labels from 145
# columns (grouped) and the chips and the save / load boxes fold below that.
FULL_W = 145
FOLDED_W = 144
CHAIN = "⛓️"
LOAD = "\u23cf\ufe0f"   # ⏏️
CHIPS = ("_toggle_prioritize", "_action_toggle_only_chains",
         "_toggle_flat_view", "_action_toggle_only_queues")
ALL_ACTIONS = [
    "_action_pick_sort_mode", "_action_pick_group_mode",
    "_action_toggle_hide_done", *CHIPS, "_action_show_legend",
    "_action_save_view", "_action_load_view",
]
LIT = curses.A_REVERSE | curses.A_BOLD


def make(**attrs):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.hide_done = False
    d.prioritize = False
    d.flat_view = False
    d.only_chains = False
    d.only_groups = False
    d.only_queues = False
    d._view_focus = None
    d._overlays = []
    for k, v in attrs.items():
        setattr(d, k, v)
    return d


def draw(w, **attrs):
    """Draw the view block at width w. Returns (dash, writes, rows):
    writes are (y, x, text, attr); rows map y to the drawn cells, one
    character per cell, "\\0" in the second cell of an emoji."""
    d = make(**attrs)
    writes = []
    d._safe_addstr = lambda y, x, text, attr=0: writes.append((y, x, text, attr))
    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        d._draw_view_block(w, "date", "none")
    rows = {}
    for y, x, text, _ in writes:
        row = rows.setdefault(y, [" "] * (w + 10))
        for c in text:
            if c == "\ufe0f":
                continue
            row[x] = c
            x += 1
            if dash.char_width(c) == 2:
                row[x] = "\0"
                x += 1
    return d, writes, {y: "".join(r) for y, r in rows.items()}


def box_text(d, rows, action):
    x0, x1, _ = next(i for i in d._view_items if i[2] == action)
    return rows[dash.VIEW_Y][x0:x1].replace("\0", "")


class GlyphCellsTests(unittest.TestCase):
    def test_counts_cells(self):
        self.assertEqual(dash.glyph_cells("⭐ prioritized"), 14)
        self.assertEqual(dash.glyph_cells("🫓"), 2)
        self.assertEqual(dash.glyph_cells("📥 queues"), 9)
        # N/A-class base + VS16 is drawn two cells wide.
        self.assertEqual(dash.glyph_cells("⛓️"), 2)
        self.assertEqual(dash.glyph_cells("⛓️ chains"), 9)
        self.assertEqual(dash.glyph_cells("⛓"), 1)
        self.assertEqual(dash.glyph_cells("save ^S"), 7)


class FoldTests(unittest.TestCase):
    def test_full_labels_where_everything_fits(self):
        d, _, rows = draw(FULL_W)
        self.assertEqual([a for _, _, a in d._view_items], ALL_ACTIONS)
        # The chain emoji is held as two blanks in curses.
        self.assertEqual(box_text(d, rows, "_toggle_prioritize"),
                         "│ ⭐ prioritized │")
        self.assertEqual(box_text(d, rows, "_action_toggle_only_chains"),
                         "│    chains │")
        self.assertEqual(box_text(d, rows, "_toggle_flat_view"),
                         "│ 🫓 grouped │")
        self.assertEqual(box_text(d, rows, "_action_toggle_only_queues"),
                         "│ 📥 queues │")
        # The load emoji is held as two blanks too.
        self.assertEqual(box_text(d, rows, "_action_save_view"), "│ 💾 save ^S │")
        self.assertEqual(box_text(d, rows, "_action_load_view"), "│    load ^L │")
        placed, folded = dash.view_block_boxes(FULL_W - 1, "date", "none", "grouped")
        self.assertFalse(folded)
        self.assertEqual(len(placed), len(ALL_ACTIONS))

    def test_flat_label_when_on(self):
        d, _, rows = draw(FULL_W, flat_view=True)
        self.assertEqual(box_text(d, rows, "_toggle_flat_view"), "│ 🫓 flat │")

    def test_emoji_only_where_it_does_not_fit(self):
        d, _, rows = draw(FOLDED_W)
        self.assertEqual([a for _, _, a in d._view_items], ALL_ACTIONS)
        self.assertEqual(box_text(d, rows, "_toggle_prioritize"), "│ ⭐ │")
        self.assertEqual(box_text(d, rows, "_action_toggle_only_chains"), "│    │")
        self.assertEqual(box_text(d, rows, "_toggle_flat_view"), "│ 🫓 │")
        self.assertEqual(box_text(d, rows, "_action_toggle_only_queues"), "│ 📥 │")
        self.assertEqual(box_text(d, rows, "_action_save_view"), "│ 💾 │")
        self.assertEqual(box_text(d, rows, "_action_load_view"), "│    │")
        for word in ("prioritized", "chains", "grouped", "queues",
                     "save", "load", "^S", "^L"):
            self.assertNotIn(word, rows[dash.VIEW_Y])
        # The other boxes keep their labels.
        self.assertIn("│ sort: date s │ │ group: none g │ │ active │",
                      rows[dash.VIEW_Y])
        self.assertTrue(dash.view_block_boxes(
            FOLDED_W - 1, "date", "none", "grouped")[1])

    def test_folded_flat_chip_is_the_emoji_either_way(self):
        # "flat" is shorter than "grouped": full labels fit from 142.
        d, _, rows = draw(141, flat_view=True)
        self.assertEqual(box_text(d, rows, "_toggle_flat_view"), "│ 🫓 │")
        d, _, rows = draw(142, flat_view=True)
        self.assertEqual(box_text(d, rows, "_toggle_flat_view"), "│ 🫓 flat │")

    def test_todays_drop_rules_after_folding(self):
        # 92 columns: still folded, the right boxes in, the legend dropped.
        d, _, rows = draw(92)
        actions = [a for _, _, a in d._view_items]
        self.assertEqual(actions, ALL_ACTIONS[:7] + ALL_ACTIONS[8:])
        self.assertEqual(box_text(d, rows, "_toggle_prioritize"), "│ ⭐ │")
        # 60 columns: left boxes dropped from the end, both right boxes in.
        d, _, _ = draw(60)
        self.assertEqual([a for _, _, a in d._view_items],
                         ALL_ACTIONS[:2] + ALL_ACTIONS[8:])
        # 50 columns: load is gone too.
        d, _, rows = draw(50)
        self.assertEqual([a for _, _, a in d._view_items],
                         ALL_ACTIONS[:2] + ["_action_save_view"])
        self.assertEqual(box_text(d, rows, "_action_save_view"), "│ 💾 │")

    def test_sort_and_group_win_over_the_right_boxes(self):
        # Long names: sort + group need 43 cells, more than the 41 held
        # back for them, and the folded right boxes are small enough to fit
        # beside them otherwise.
        placed, _ = dash.view_block_boxes(49, "category", "category", "grouped")
        self.assertEqual([b[3] for _, b in placed], ALL_ACTIONS[:2])

    def test_folds_where_only_the_right_side_would_shrink(self):
        # Right boxes shrinking counts as "does not fit": the chips fold.
        placed, folded = dash.view_block_boxes(64, "date", "none", "grouped")
        self.assertTrue(folded)


class CellSizingTests(unittest.TestCase):
    def check_gaps(self, w):
        d, writes, rows = draw(w)
        items = d._view_items
        for (x0, x1, action), (nx0, _, _) in zip(items, items[1:]):
            if action == "_action_show_legend":
                continue  # the gap before the right-hand boxes is free space
            self.assertEqual(nx0, x1 + 1, action)
        for x0, x1, action in items:
            self.assertEqual(rows[dash.VIEW_TOP_Y][x0], "╭", action)
            self.assertEqual(rows[dash.VIEW_TOP_Y][x1 - 1], "╮", action)
            self.assertEqual(rows[dash.VIEW_Y][x0], "│", action)
            self.assertEqual(rows[dash.VIEW_Y][x1 - 1], "│", action)
            self.assertEqual(rows[dash.TABLE_TOP_Y][x0], "┴", action)
            self.assertEqual(rows[dash.TABLE_TOP_Y][x1 - 1], "┴", action)
        # The box after an emoji chip starts one cell after it ends, as
        # between any two boxes: the label is measured in cells.
        x0, x1, _ = next(i for i in items if i[2] == "_toggle_prioritize")
        label = "⭐" if x1 - x0 == 6 else "⭐ prioritized"
        self.assertEqual(x1 - x0, dash.glyph_cells(label) + 4)
        # load ends on the rule's last column, where ≡ ends on the Models row.
        self.assertEqual(items[-1][1], w - 1)

    def test_full(self):
        self.check_gaps(FULL_W)
        self.check_gaps(200)

    def test_folded(self):
        self.check_gaps(FOLDED_W)
        self.check_gaps(110)


class ItemsAndClickTests(unittest.TestCase):
    def test_click_lands_on_each_chip_in_both_forms(self):
        for w in (FULL_W, FOLDED_W):
            d, _, _ = draw(w)
            d._topbar_items = ()
            for x0, x1, action in d._view_items:
                for mx in (x0, x1 - 1):
                    called = mock.Mock()
                    setattr(d, action, called)
                    d._on_mouse(mx, dash.VIEW_Y, curses.BUTTON1_CLICKED)
                    called.assert_called_once_with()


class AttributeTests(unittest.TestCase):
    def chip_writes(self, w, action, **attrs):
        d, writes, _ = draw(w, **attrs)
        x0, x1, _ = next(i for i in d._view_items if i[2] == action)
        return d, [(x, t, a) for y, x, t, a in writes
                   if y == dash.VIEW_Y and x0 < x < x1 - 1]

    def test_unlit_prefix_dim_value_plain(self):
        _, ws = self.chip_writes(FULL_W, "_toggle_prioritize")
        self.assertIn((" ⭐ ", curses.A_DIM), [(t, a) for _, t, a in ws])
        self.assertIn(("prioritized", 0), [(t, a) for _, t, a in ws])

    def test_lit_chip_is_reverse_and_bold(self):
        for w, text in ((FULL_W, " ⭐ prioritized "), (FOLDED_W, " ⭐ ")):
            _, ws = self.chip_writes(w, "_toggle_prioritize", prioritize=True)
            self.assertEqual([(t, a) for _, t, a in ws], [(text, LIT)])

    def test_focused_chip_is_bold_and_reverse_when_lit(self):
        i = ALL_ACTIONS.index("_toggle_flat_view")
        _, ws = self.chip_writes(FULL_W, "_toggle_flat_view", _view_focus=i)
        self.assertEqual([(t, a) for _, t, a in ws],
                         [(" 🫓 grouped ", curses.A_BOLD)])
        _, ws = self.chip_writes(130, "_toggle_flat_view",
                                 _view_focus=i, flat_view=True)
        self.assertEqual([(t, a) for _, t, a in ws], [(" 🫓 ", LIT)])

    def test_focused_chip_has_pointer_marks(self):
        L, R = dash.BUTTON_FOCUS_MARKS
        focus_bold = curses.A_BOLD
        for w in (FULL_W, FOLDED_W):
            i = ALL_ACTIONS.index("_toggle_prioritize")
            d, writes, _ = draw(w, _view_focus=i)
            x0, x1, _ = d._view_items[i]
            marks = [(x, t, a) for y, x, t, a in writes
                     if y == dash.VIEW_Y and t in (L, R)]
            self.assertEqual(len(marks), 2, f"w={w}")
            self.assertEqual(marks[0], (x0 - 1, L, focus_bold))
            self.assertEqual(marks[1], (x1, R, focus_bold))


class OverlayTests(unittest.TestCase):
    def chains_box(self, d):
        return next(i for i in d._view_items
                    if i[2] == "_action_toggle_only_chains")

    def test_overlay_holds_the_chain_emoji_at_its_cell(self):
        for w in (FULL_W, FOLDED_W):
            d, writes, _ = draw(w)
            x0, _, _ = self.chains_box(d)
            self.assertEqual([o for o in d._overlays if o[2] == CHAIN],
                             [(dash.VIEW_Y, x0 + 2, CHAIN, curses.A_DIM)])
            # Nothing curses draws holds the emoji.
            self.assertFalse([w for w in writes if "⛓" in w[2]])

    def test_overlay_holds_the_load_emoji_at_its_cell(self):
        for w in (FULL_W, FOLDED_W, 60):
            d, writes, _ = draw(w)
            x0, x1, _ = next(i for i in d._view_items
                             if i[2] == "_action_load_view")
            self.assertEqual(x1, w - 1)
            self.assertEqual([o for o in d._overlays if o[2] == LOAD],
                             [(dash.VIEW_Y, x0 + 2, LOAD, curses.A_DIM)])
            self.assertFalse([w for w in writes if "\u23cf" in w[2]])
        # Focused, it takes the focus attribute.
        d, _, _ = draw(FOLDED_W, _view_focus=len(ALL_ACTIONS) - 1)
        self.assertEqual(d._overlays[-1][2:], (LOAD, curses.A_BOLD))

    def test_overlay_attribute_follows_lit_and_focus(self):
        d, _, _ = draw(FULL_W, only_chains=True)
        self.assertEqual(d._overlays[0][3], LIT)
        i = ALL_ACTIONS.index("_action_toggle_only_chains")
        d, _, _ = draw(FOLDED_W, _view_focus=i)
        self.assertEqual(d._overlays[0][3], curses.A_BOLD)

    def test_no_overlay_when_the_chip_is_not_drawn(self):
        d, _, _ = draw(60)
        self.assertNotIn("_action_toggle_only_chains",
                         [a for _, _, a in d._view_items])
        self.assertEqual([o[2] for o in d._overlays], [LOAD])
        # 50 columns: no chains chip and no load box.
        d, _, _ = draw(50)
        self.assertEqual(d._overlays, [])

    def test_overlay_sgr(self):
        self.assertEqual(dash.overlay_sgr(0), "")
        self.assertEqual(dash.overlay_sgr(LIT), "1;7")
        self.assertEqual(dash.overlay_sgr(curses.A_DIM), "2")

    def test_nothing_written_to_fd1_on_a_fake_screen(self):
        d = make()
        d.scr.getmaxyx.return_value = (40, FULL_W)
        d._overlays = [(dash.VIEW_Y, 50, "⛓️", 0)]
        with mock.patch.object(dash.os, "write") as write:
            d._write_overlays()
        write.assert_not_called()

    def test_writes_past_curses_on_a_terminal(self):
        d = make()
        d._overlay_tty = True
        d._overlays = [(dash.VIEW_Y, 50, "⛓️", LIT)]
        with mock.patch.object(dash.os, "write") as write:
            d._write_overlays()
        fd, data = write.call_args.args
        self.assertEqual(fd, 1)
        self.assertEqual(
            data.decode(),
            f"\x1b7\x1b[{dash.VIEW_Y + 1};51H\x1b[0;1;7m⛓️\x1b[0m\x1b8")

    def test_same_overlays_are_not_written_again_at_once(self):
        # draw() runs every 100 ms: the same glyphs at the same cells go out
        # once, then again only after OVERLAY_REFRESH_SECS, a change, a
        # modal or a resize, so the terminal is not kept busy.
        d = make()
        d._overlay_tty = True
        d._overlays = [(dash.VIEW_Y, 50, "⛓️", LIT)]
        with mock.patch.object(dash.os, "write") as write, \
                mock.patch.object(dash.time, "monotonic", return_value=100.0) as now:
            d._write_overlays()
            d._write_overlays()
            self.assertEqual(write.call_count, 1)
            d._overlays = [(dash.VIEW_Y, 50, "⛓️", 0)]  # the chip went unlit
            d._write_overlays()
            self.assertEqual(write.call_count, 2)
            now.return_value = 100.0 + d.OVERLAY_REFRESH_SECS
            d._write_overlays()
            self.assertEqual(write.call_count, 3)
            d._overlays_sent = None  # what a modal or a resize does
            d._write_overlays()
            self.assertEqual(write.call_count, 4)

    def test_backdrop_draw_forgets_what_was_sent(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.scr.getmaxyx.return_value = (40, FULL_W)
        d._overlays_sent = ((), 0.0)
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw(flush=False)
        self.assertIsNone(d._overlays_sent)

    def full_draw(self, flush, w=FULL_W, tab=None):
        d = tj.make_dash(tab=dash.TAB_JOBS if tab is None else tab)
        d.scr.getmaxyx.return_value = (40, w)
        calls = []
        d.scr.refresh = lambda: calls.append("refresh")
        d._write_overlays = lambda: calls.append(("overlays", list(d._overlays)))
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw(flush=flush)
        return d, calls

    def test_draw_writes_overlays_after_the_refresh(self):
        d, calls = self.full_draw(True)
        self.assertEqual(calls[0], "refresh")
        self.assertEqual(calls[1][0], "overlays")
        self.assertEqual([o[2] for o in calls[1][1]], [CHAIN, LOAD])

    def test_backdrop_draw_writes_no_overlay(self):
        # A modal paints the dashboard with flush=False: no emoji over it.
        _, calls = self.full_draw(False)
        self.assertEqual(calls, [])

    def test_other_tabs_have_no_overlay(self):
        d, calls = self.full_draw(True, tab=dash.TAB_PRS)
        self.assertEqual(d._overlays, [])

    def test_too_small_screen_has_no_overlay(self):
        d, calls = self.full_draw(True, w=30)
        self.assertEqual(d._overlays, [])

if __name__ == "__main__":
    unittest.main()
