#!/usr/bin/env python3
"""Unit tests for the Devin row of the sb-agents-dash Jobs tab: when the
Models row cannot hold `Devin <model>` whole, or would lose a right-edge
button to it, Devin goes on a row of its own right under the Models row and
everything below moves down one row (docs/todos/todo-agents-compact-top-rows.md,
Design 3). Covers the pure wrap rule, the drawn rows, clicks, arrow keys,
the tooltip anchor, and the views that must not move.

Run directly:  python3 tests/sb-agents/test_dash_devin_row.py
"""

import curses
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_panel as tp  # noqa: E402

dash = tp.dash

DEVIN = "_action_pick_devin_model"
CLICK = curses.BUTTON1_CLICKED
# With the getters below the Claude part of the Models row ends at x = 46
# and Devin needs 3 + "Devin " + "swe-1" = 14 cells: at 78 columns it still
# fits beside ⛓ Chains and ≡, at 77 it would push ⛓ Chains off.
STAYS_W = 78
WRAPS_W = 77
WIDE_W = 200
NARROW_W = 70
H = 24


class Case(unittest.TestCase):
    def setUp(self):
        for patch in (
            mock.patch.object(dash, "_devin_available_cache", True),
            mock.patch.object(dash, "_devin_off", False),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def dash_at(self, w, tab=dash.TAB_JOBS, zombie=False):
        d = tp.frame_dash(h=H, w=w, hosted=False)
        d.job_mode = ""
        d.tab = tab
        d.zombie_mode = zombie
        d.scr.instr.side_effect = (
            lambda y, x, n: d.screen.line(y)[x:x + n].encode("utf-8"))
        return d

    def draw(self, d, w=None):
        if w is not None:
            d.scr.getmaxyx.return_value = (H, w)
            d.screen = tp.Screen(H, w)
            d.scr.addnstr.side_effect = d.screen.put
        else:
            h, w = d.scr.getmaxyx.return_value
            d.screen = tp.Screen(h, w)
            d.scr.addnstr.side_effect = d.screen.put
        with mock.patch.object(curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_model", return_value="claude-fable-5-2"), \
                mock.patch.object(dash, "_get_effort",
                                  return_value=[("high", dash.C_CYAN)]), \
                mock.patch.object(dash, "_get_rate_limits",
                                  return_value=[("5h 12%", dash.C_DIM)]), \
                mock.patch.object(dash, "_get_devin_model", return_value="swe-1"):
            d.draw()
        return d.screen

    def actions(self, d):
        return [a for *_x, a in d._topbar_items]

    def devin_index(self, d):
        return self.actions(d).index(DEVIN)


class WrapRuleTests(unittest.TestCase):
    BUTTONS = (3, 10, 7)   # ≡, ⛓ Chains, Setup

    def test_buttons_fit_from_the_right_edge(self):
        # ≡ at 96, ⛓ Chains at 85, Setup at 77; each must start past rx + 2.
        fit = dash.models_row_buttons
        self.assertEqual(fit(100, 74, self.BUTTONS), 3)
        self.assertEqual(fit(100, 75, self.BUTTONS), 2)
        self.assertEqual(fit(100, 82, self.BUTTONS), 2)
        self.assertEqual(fit(100, 83, self.BUTTONS), 1)
        self.assertEqual(fit(100, 93, self.BUTTONS), 1)
        self.assertEqual(fit(100, 94, self.BUTTONS), 0)

    def test_no_setup_button_stops_the_list(self):
        self.assertEqual(dash.models_row_buttons(100, 10, (3, 10, None)), 2)

    def test_devin_stays_while_it_costs_no_button(self):
        wraps = dash.devin_wraps
        self.assertFalse(wraps(100, 40, 34, self.BUTTONS))   # ends at 74
        self.assertTrue(wraps(100, 40, 35, self.BUTTONS))    # Setup lost

    def test_devin_wraps_when_it_does_not_fit_whole(self):
        # No button fits either way: only the right margin counts.
        wraps = dash.devin_wraps
        self.assertFalse(wraps(100, 95, 4, self.BUTTONS))    # ends at 99
        self.assertTrue(wraps(100, 95, 5, self.BUTTONS))

    def test_a_button_already_gone_is_not_a_reason(self):
        # Setup does not fit with or without Devin: Devin stays.
        self.assertFalse(dash.devin_wraps(100, 76, 6, self.BUTTONS))


class WideTests(Case):
    def test_devin_on_the_models_row_and_nothing_moves(self):
        for w in (WIDE_W, STAYS_W):
            d = self.dash_at(w)
            scr = self.draw(d)
            self.assertEqual(d._models_extra, 0, w)
            self.assertIs(d._layout(), dash.JOBS_LAYOUT)
            self.assertIn("Devin swe-1", scr.line(dash.MODELS_Y))
            self.assertEqual(scr.line(dash.MSG_Y).strip(), "")
            self.assertIn("╭", scr.line(dash.VIEW_TOP_Y))
            self.assertIn("│", scr.line(dash.VIEW_Y))
            self.assertIn("┴", scr.line(dash.TABLE_TOP_Y))
            self.assertIn("Name", scr.line(dash.HEADER_Y))
            self.assertIn("job number", scr.line(dash.ROWS_Y))
            self.assertEqual(set(d._topbar_rows), {dash.MODELS_Y})
            self.assertEqual(len(d._topbar_rows), len(d._topbar_items))
            self.assertIn("⛓ Chains", scr.line(dash.MODELS_Y))
            self.assertTrue(scr.line(dash.MODELS_Y).rstrip().endswith("≡"))


class NarrowTests(Case):
    def test_devin_gets_its_own_row_and_the_rest_moves_down(self):
        for w in (WRAPS_W, NARROW_W):
            d = self.dash_at(w)
            scr = self.draw(d)
            self.assertEqual(d._models_extra, 1, w)
            models = scr.line(dash.MODELS_Y)
            self.assertNotIn("Devin", models)
            self.assertIn("⛓ Chains", models)
            self.assertTrue(models.rstrip().endswith("≡"))
            self.assertEqual(scr.line(dash.MODELS_Y + 1).rstrip(), " Devin swe-1")
            self.assertIn("╭", scr.line(dash.VIEW_TOP_Y + 1))
            self.assertNotIn("╭", scr.line(dash.VIEW_TOP_Y))
            self.assertIn("│", scr.line(dash.VIEW_Y + 1))
            self.assertIn("┴", scr.line(dash.TABLE_TOP_Y + 1))
            self.assertIn("Name", scr.line(dash.HEADER_Y + 1))
            self.assertIn("job number", scr.line(dash.ROWS_Y + 1))
            lay = d._layout()
            self.assertEqual(
                lay, dash.TableLayout(dash.HEADER_Y + 1, dash.SEP_Y + 1, dash.ROWS_Y + 1))

    def test_devin_item_is_recorded_on_its_row(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        i = self.devin_index(d)
        self.assertEqual(d._topbar_items[i], (7, 12, DEVIN))
        self.assertEqual(d._topbar_rows[i], dash.MODELS_Y + 1)
        self.assertEqual(d._devin_model_span, (7, 12))
        others = [r for j, r in enumerate(d._topbar_rows) if j != i]
        self.assertEqual(set(others), {dash.MODELS_Y})

    def test_search_bar_moves_under_the_devin_row(self):
        d = self.dash_at(NARROW_W)
        d.flash_msg = "hello there"
        scr = self.draw(d)
        self.assertIn("hello there", scr.line(dash.MSG_Y + 1))
        self.assertNotIn("hello", scr.line(dash.MSG_Y))

    def test_view_chip_overlay_moves_with_the_row(self):
        d = self.dash_at(WIDE_W)
        self.draw(d)
        self.assertTrue(d._overlays)
        self.assertEqual({y for y, *_ in d._overlays}, {dash.VIEW_Y})
        d = self.dash_at(130)   # folded chips, chains chip still drawn
        d.scr.getmaxyx.return_value = (H, 130)
        with mock.patch.object(dash, "_get_rate_limits",
                               return_value=[("5h 12%  7d 40%  " + "x" * 60, 0)]):
            pass
        self.draw(d)
        self.assertEqual(d._models_extra, 0)
        # Force a wrap with a long Devin name: the overlay row follows.
        with mock.patch.object(curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_model", return_value="claude-fable-5-2"), \
                mock.patch.object(dash, "_get_effort", return_value=[("high", dash.C_CYAN)]), \
                mock.patch.object(dash, "_get_rate_limits",
                                  return_value=[("r" * 60, dash.C_DIM)]), \
                mock.patch.object(dash, "_get_devin_model", return_value="swe-1"):
            d.draw()
        self.assertEqual(d._models_extra, 1)
        self.assertTrue(d._overlays)
        self.assertEqual({y for y, *_ in d._overlays}, {dash.VIEW_Y + 1})

    def test_resize_moves_devin_back(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        self.assertEqual(d._models_extra, 1)
        scr = self.draw(d, WIDE_W)
        self.assertEqual(d._models_extra, 0)
        self.assertIs(d._layout(), dash.JOBS_LAYOUT)
        self.assertIn("Devin swe-1", scr.line(dash.MODELS_Y))
        self.assertEqual(set(d._topbar_rows), {dash.MODELS_Y})


class DevinOffTests(Case):
    def test_no_shift_at_any_width(self):
        for off in ("cli", "pref"):
            for w in range(40, WIDE_W + 1, 3):
                with mock.patch.object(dash, "_devin_available_cache", off != "cli"), \
                        mock.patch.object(dash, "_devin_off", off == "pref"):
                    d = self.dash_at(w)
                    scr = self.draw(d)
                self.assertEqual(d._models_extra, 0, (off, w))
                self.assertIs(d._layout(), dash.JOBS_LAYOUT)
                self.assertNotIn("Devin", scr.line(dash.MODELS_Y + 1))
                self.assertIn("╭", scr.line(dash.VIEW_TOP_Y))
                self.assertIn("job number", scr.line(dash.ROWS_Y))


class ClickTests(Case):
    def click(self, d, x, y):
        d._on_mouse(x, y, CLICK)

    def test_click_on_devin_on_its_own_row_opens_the_picker(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        x0, x1, _a = d._topbar_items[self.devin_index(d)]
        with mock.patch.object(d, DEVIN, create=True) as pick:
            self.click(d, x0, dash.MODELS_Y + 1)
            self.click(d, x1 - 1, dash.MODELS_Y + 1)
        self.assertEqual(pick.call_count, 2)
        self.assertEqual(d._topbar_focus, self.devin_index(d))

    def test_same_x_on_the_models_row_does_not_open_devin(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        x0, _x1, _a = d._topbar_items[self.devin_index(d)]
        with mock.patch.object(d, DEVIN, create=True) as pick, \
                mock.patch.object(d, "_action_pick_claude_model", create=True) as claude:
            self.click(d, x0, dash.MODELS_Y)
        pick.assert_not_called()
        claude.assert_called_once()   # "Fable 5.2" starts at x = 8

    def test_click_on_the_devin_row_outside_devin_does_nothing(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        d.cursor = 2
        acts = {a for *_x, a in d._topbar_items}
        patches = [mock.patch.object(d, a, create=True) for a in acts]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        with mock.patch.object(d, "_enter_job", create=True) as enter:
            self.click(d, 40, dash.MODELS_Y + 1)
            self.click(d, 2, dash.MODELS_Y + 1)
        for m in mocks:
            m.assert_not_called()
        enter.assert_not_called()
        self.assertEqual(d.cursor, 2)

    def test_click_on_a_shifted_view_chip(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        x0, _x1, action = d._view_items[0]
        self.assertEqual(action, "_action_pick_sort_mode")
        with mock.patch.object(d, action) as sort:
            self.click(d, x0 + 1, dash.VIEW_Y + 1)
            self.click(d, x0 + 1, dash.TABLE_TOP_Y + 1)
        self.assertEqual(sort.call_count, 2)
        self.assertEqual(d._view_focus, 0)

    def test_click_on_a_shifted_header_sorts(self):
        d = self.dash_at(NARROW_W)
        scr = self.draw(d)
        header_y = dash.HEADER_Y + 1
        x = scr.line(header_y).index("Age")
        with mock.patch.object(d, "_set_sort_mode") as sm:
            self.click(d, x, header_y)
        sm.assert_called_once_with("age")

    def test_click_on_a_shifted_job_row_opens_it(self):
        d = self.dash_at(NARROW_W)
        scr = self.draw(d)
        y = dash.ROWS_Y + 1 + 2
        self.assertIn(d.rows[2]["name"], scr.line(y))
        with mock.patch.object(d, "_enter_job", create=True) as enter:
            self.click(d, 10, y)
        self.assertEqual(d.cursor, 2)
        enter.assert_called_once()

    def test_right_click_above_the_shifted_rows_is_ignored(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        with mock.patch.object(d, "_action_menu", create=True) as menu:
            d._right_click(10, dash.ROWS_Y)   # the separator once shifted
        menu.assert_not_called()


class FocusTests(Case):
    def test_left_right_reach_devin(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        i = self.devin_index(d)
        d._topbar_focus = self.actions(d).index("_action_pick_job_mode")
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._topbar_focus, i)
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(self.actions(d)[d._topbar_focus], "_action_chain_launcher")
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._topbar_focus, i)

    def test_focus_highlight_is_on_the_devin_row(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        d._topbar_focus = self.devin_index(d)
        scr = self.draw(d)
        want = curses.A_UNDERLINE | curses.A_BOLD
        self.assertEqual(scr.line(dash.MODELS_Y + 1)[7:12], "swe-1")
        for x in range(7, 12):
            self.assertEqual(scr.attr[dash.MODELS_Y + 1][x] & want, want, x)
        # Nothing on the Models row above it is lit.
        for x in range(7, 12):
            self.assertFalse(scr.attr[dash.MODELS_Y][x] & curses.A_UNDERLINE, x)

    def test_tooltip_anchor_and_text_use_the_devin_row(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        d._topbar_focus = self.devin_index(d)
        self.assertEqual(d._tooltip_anchor(), (dash.MODELS_Y + 1, 7, 12))
        self.assertTrue(d._tooltip_text().startswith("swe-1"))

    def test_tooltip_anchor_of_a_shifted_view_chip(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        d._view_focus = 0
        x0, x1, _a = d._view_items[0]
        self.assertEqual(d._tooltip_anchor(), (dash.VIEW_Y + 1, x0, x1))


class UnmovedViewsTests(Case):
    def test_other_tabs_never_shift(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        self.assertEqual(d._models_extra, 1)
        # Between a tab switch and the next draw, keys read the last value:
        # only the Jobs tab may use it.
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            d.tab = tab
            self.assertIs(d._layout(), dash.PLAIN_LAYOUT, tab)
            self.assertEqual(d._row_y(dash.MSG_Y), dash.MSG_Y, tab)

    def test_prs_tab_draws_no_devin_and_resets_the_shift(self):
        d = self.dash_at(NARROW_W)
        self.draw(d)
        pr = tp.tj.make_dash(tab=dash.TAB_PRS)
        pr.scr.getmaxyx.return_value = (H, NARROW_W)
        pr._models_extra = 1
        screen = tp.Screen(H, NARROW_W)
        pr.scr.addnstr.side_effect = screen.put
        with mock.patch.object(curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""):
            pr.draw()
        self.assertEqual(pr._models_extra, 0)
        self.assertIs(pr._layout(), dash.PLAIN_LAYOUT)
        self.assertEqual(pr._topbar_rows, ())
        self.assertNotIn("Devin", "".join(screen.line(y) for y in range(H)))

    def test_zombie_view_moves_its_plain_table_under_the_devin_row(self):
        # The zombie view draws the Models row too, so its table moves with
        # Devin, and it has no view block.
        d = self.dash_at(NARROW_W, zombie=True)
        scr = self.draw(d)
        self.assertEqual(d._models_extra, 1)
        self.assertEqual(scr.line(dash.MODELS_Y + 1).rstrip(), " Devin swe-1")
        p = dash.PLAIN_LAYOUT
        self.assertEqual(d._layout(), dash.TableLayout(p.header_y + 1, p.sep_y + 1,
                                                        p.rows_y + 1))
        self.assertFalse(d._view_items)
        self.assertIn("Name", scr.line(p.header_y + 1))
        d = self.dash_at(WIDE_W, zombie=True)
        self.draw(d)
        self.assertIs(d._layout(), dash.PLAIN_LAYOUT)

    def test_has_view_block(self):
        d = self.dash_at(NARROW_W)
        self.assertTrue(d._has_view_block())
        d.zombie_mode = True
        self.assertFalse(d._has_view_block())
        d.zombie_mode = False
        d.tab = dash.TAB_PRS
        self.assertFalse(d._has_view_block())


if __name__ == "__main__":
    unittest.main()
