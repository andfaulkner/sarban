#!/usr/bin/env python3
"""Keep-awake button and menu in sb-agents-dash: where the button is drawn,
how it is reached (click, arrow keys + Enter), the duration menu, the custom
input and the first-run install prompt.

Nothing here runs the real caffeinate, sudo or a package manager. The state
file is a temp file (SB_AGENTS_AWAKE_STATE), the tool is a fake script
(SB_AGENTS_AWAKE_BIN) and the backend's start/stop are mocked.

Run directly:  python3 tests/sb-agents/test_dash_awake.py
"""

import curses
import importlib.util
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

_tmp = tempfile.TemporaryDirectory()
os.environ["SB_AGENTS_AWAKE_STATE"] = str(Path(_tmp.name) / "awake.json")
_fake_bin = Path(_tmp.name) / "fake-awake-tool"
_fake_bin.write_text("#!/bin/sh\nsleep \"$1\"\n")
_fake_bin.chmod(_fake_bin.stat().st_mode | stat.S_IXUSR)
os.environ["SB_AGENTS_AWAKE_BIN"] = str(_fake_bin)

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
awake = dash._awake


def tearDownModule():
    _tmp.cleanup()


ENTER = 10
ESC = 27
CLICK = curses.BUTTON1_CLICKED
LAST_TAB = len(dash.TABS) - 1
IDLE = {"active": False}


def active_state(left=3 * 3600 + 12 * 60 - 30):
    now = time.time()
    return {"active": True, "ends_at": now + left, "tool": "caffeinate",
            "pid": 1, "started_at": now, "seconds": left, "remaining": left}


class Grid:
    """A fake curses window that records what was drawn, cell by cell."""

    def __init__(self, h, w):
        self.h, self.w = h, w
        self.cells = [[" "] * w for _ in range(h)]
        self.attrs = {}

    def getmaxyx(self):
        return self.h, self.w

    def addnstr(self, y, x, text, n, attr=0):
        i = 0
        for ch in text:
            wd = dash.char_width(ch)
            if i + wd > n:
                break
            if 0 <= y < self.h and 0 <= x + i < self.w:
                self.cells[y][x + i] = ch
                self.attrs[(y, x + i)] = attr
                if wd == 2 and x + i + 1 < self.w:
                    self.cells[y][x + i + 1] = ""  # right half of a wide char
            i += wd

    def row(self, y):
        return "".join(self.cells[y])

    def span(self, y, x0, x1):
        return "".join(self.cells[y][x0:x1])

    def erase(self):
        pass

    def refresh(self):
        pass


def make_dash(w=120, h=40, keys=()):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = Grid(h, w)
    d.tab = dash.TAB_JOBS
    d.zombie_mode = False
    d.rows = []
    d.cursor = 0
    d.selected = set()
    d.flash_msg = ""
    d._tab_focus = None
    d._topbar_focus = None
    d._view_focus = None
    d._topbar_items = ()
    d._view_items = ()
    d._tab_spans = []
    d._awake_span = None
    d._awake_focus = False
    d._awake_cache = None
    d._awake_first = None
    d._awake_install = None
    d._read_escape_seq = lambda: ""
    d._switch_tab = mock.Mock()
    it = iter(keys)
    d._getch = lambda: next(it)
    return d


def tabs_end():
    """x just past the last tab top, as draw() computes it."""
    x = 1
    for label in ("1:Jobs", "2:PRs", "3:Jira", "4:Docker"):
        x += len(label) + 2 + 3
    return x - 1


def draw_header(d, state=IDLE):
    """Draw the clock, the cog and the awake button the way draw() does on
    row 0."""
    clock = dash.format_clock()
    clock_x = d.scr.w - 1 - len(clock)
    with mock.patch.object(awake, "status", return_value=state):
        d._awake_span = None
        d._cog_span = None
        d._awake_cache = None
        d.scr.cells[0] = [" "] * d.scr.w
        d._safe_addstr(dash.TABS_TOP_Y, clock_x, clock, curses.A_BOLD)
        d._draw_top_right(clock_x, tabs_end())
    return clock_x


class Base(unittest.TestCase):
    def setUp(self):
        for p in (
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(awake, "start", return_value=active_state()),
            mock.patch.object(awake, "stop", return_value=True),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.start = awake.start
        self.stop = awake.stop


class ButtonDrawTests(Base):
    def test_button_sits_left_of_the_cog_and_the_cog_left_of_the_clock(self):
        d = make_dash(120)
        clock_x = draw_header(d)
        x0, x1 = d._awake_span
        c0, c1 = d._cog_span
        self.assertEqual(d.scr.span(dash.TABS_TOP_Y, x0, x1), " ☕ Stay Awake ")
        self.assertEqual(d.scr.span(dash.TABS_TOP_Y, c0, c1), " ⚙ Settings ")
        self.assertEqual(x1 + 2, c0)
        self.assertEqual(c1 + 2, clock_x)
        self.assertEqual(d.scr.span(dash.TABS_TOP_Y, x1, c0), "  ")
        self.assertEqual(d.scr.span(dash.TABS_TOP_Y, c1, clock_x), "  ")

    def test_idle_label_is_dim_and_active_is_bold_green(self):
        d = make_dash(120)
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8):
            draw_header(d)
            x0, _ = d._awake_span
            self.assertTrue(d.scr.attrs[(0, x0)] & curses.A_DIM)
            d._awake_cache = None
            draw_header(d, active_state())
            x0, _ = d._awake_span
            self.assertTrue(d.scr.attrs[(0, x0)] & curses.A_BOLD)
            self.assertTrue(d.scr.attrs[(0, x0)] & curses.A_REVERSE)
            self.assertEqual(d.scr.attrs[(0, x0)] & ~(curses.A_BOLD | curses.A_REVERSE), dash.C_GREEN << 8)

    def test_active_label_shows_remaining_time(self):
        d = make_dash(120)
        draw_header(d, active_state(3 * 3600 + 12 * 60 - 30))
        x0, x1 = d._awake_span
        self.assertEqual(d.scr.span(0, x0, x1), " ☕ Stay Awake 3h12m ")

    def test_focused_button_is_reversed(self):
        d = make_dash(120)
        d._awake_focus = True
        draw_header(d)
        x0, _ = d._awake_span
        self.assertTrue(d.scr.attrs[(0, x0)] & curses.A_REVERSE)

    def test_focused_button_is_filled_in_the_focus_colour(self):
        """Idle and on, the focused chip is cyan, bold and never dim."""
        fill = curses.A_BOLD | curses.A_REVERSE
        for state in (IDLE, active_state()):
            d = make_dash(120)
            d._awake_focus = True
            with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8):
                draw_header(d, state)
            x0, x1 = d._awake_span
            for x in (x0, x1 - 1):
                attr = d.scr.attrs[(0, x)]
                self.assertEqual(attr & fill, fill)
                self.assertFalse(attr & curses.A_DIM)
                self.assertEqual(attr & ~fill, dash.C_CYAN << 8)

    def test_focused_button_has_a_pointer_on_each_side(self):
        d = make_dash(120)
        d._awake_focus = True
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n << 8):
            clock_x = draw_header(d)
        x0, x1 = d._awake_span
        self.assertEqual(d.scr.span(0, x0 - 1, x1 + 1), "▸ ☕ Stay Awake ◂")
        for x in (x0 - 1, x1):
            attr = d.scr.attrs[(0, x)]
            self.assertEqual(attr, (dash.C_CYAN << 8) | curses.A_BOLD)
        # One blank cell still separates the right pointer from the cog.
        self.assertEqual(d.scr.span(0, x1 + 1, d._cog_span[0]), " ")

    def test_focus_does_not_move_or_resize_the_button(self):
        d = make_dash(120)
        draw_header(d)
        plain = d._awake_span
        d._awake_focus = True
        draw_header(d)
        self.assertEqual(d._awake_span, plain)
        self.assertEqual(d.scr.span(0, *plain), " ☕ Stay Awake ")

    def test_unfocused_button_has_no_pointers(self):
        for state in (IDLE, active_state()):
            d = make_dash(120)
            draw_header(d, state)
            x0, x1 = d._awake_span
            self.assertEqual(d.scr.cells[0][x0 - 1], " ")
            self.assertEqual(d.scr.cells[0][x1], " ")
            self.assertNotIn("▸", d.scr.row(0))
            self.assertNotIn("◂", d.scr.row(0))

    def test_hidden_on_narrow_terminal_but_clock_stays(self):
        d = make_dash(60)
        clock_x = draw_header(d)
        self.assertIsNone(d._awake_span)
        self.assertEqual(d.scr.row(0)[clock_x:clock_x + 8], dash.format_clock()[:8])
        self.assertNotIn("Stay Awake", d.scr.row(0))

    def test_header_row_at_80_and_120_columns(self):
        for w, tail in ((80, r" ☕ \d+h\d{2}m    ⚙   "),
                        (120, r" ☕ Stay Awake \d+h\d{2}m    ⚙ Settings   ")):
            d = make_dash(w)
            draw_header(d, active_state())
            row = d.scr.row(0)
            self.assertEqual(dash.display_width(row), w)
            self.assertRegex(row.rstrip(), tail + r"\d{2}:\d{2}:\d{2}$")
            self.assertEqual(row[:tabs_end()].strip().strip("╭─╮ "), "")


# The six levels of row 0, widest first. tabs_end() is 45 and the clock
# takes 8 cells plus the right margin, so room = w - 54.
COUNTDOWN = "3h12m"
LEVELS_ON = (  # (width, cog label, awake label)
    (100, " ⚙ Settings ", " ☕ Stay Awake 3h12m "),
    (90, " ⚙ ", " ☕ Stay Awake 3h12m "),
    (76, " ⚙ ", " ☕ 3h12m "),
    (70, " ⚙ ", " ☕ "),
    (64, " ⚙ ", None),
    (60, None, None),
)
LEVELS_OFF = (  # off there is no countdown, so levels 3 and 4 are the same
    (100, " ⚙ Settings ", " ☕ Stay Awake "),
    (80, " ⚙ ", " ☕ Stay Awake "),
    (72, " ⚙ ", " ☕ "),
    (70, " ⚙ ", " ☕ "),
    (64, " ⚙ ", None),
    (60, None, None),
)


class TopRightLevelTests(Base):
    """Row 0 drops words in the order of Assumption 1 of
    docs/todos/todo-agents-compact-top-rows.md."""

    def test_pure_function_at_each_level(self):
        for on, levels in ((True, LEVELS_ON), (False, LEVELS_OFF)):
            for w, cog, aw in levels:
                with self.subTest(on=on, w=w):
                    room = (w - 1 - 8) - tabs_end()
                    got = dash.top_right_labels(room, on, COUNTDOWN if on else "")
                    self.assertEqual(got, (cog, aw))

    def test_pure_function_edges(self):
        """Each level is used down to the last room where it fits."""
        f = dash.top_right_labels
        # need = 2 + cog [+ 2 + awake]; it fits when room - need > 2.
        self.assertEqual(f(34, False), (" ⚙ Settings ", " ☕ Stay Awake "))
        self.assertEqual(f(33, False), (" ⚙ ", " ☕ Stay Awake "))
        self.assertEqual(f(25, False), (" ⚙ ", " ☕ Stay Awake "))
        self.assertEqual(f(24, False), (" ⚙ ", " ☕ "))
        self.assertEqual(f(14, False), (" ⚙ ", " ☕ "))
        self.assertEqual(f(13, False), (" ⚙ ", None))
        self.assertEqual(f(8, False), (" ⚙ ", None))
        self.assertEqual(f(7, False), (None, None))
        self.assertEqual(f(40, True, "3h12m"), (" ⚙ Settings ", " ☕ Stay Awake 3h12m "))
        self.assertEqual(f(39, True, "3h12m"), (" ⚙ ", " ☕ Stay Awake 3h12m "))
        self.assertEqual(f(31, True, "3h12m"), (" ⚙ ", " ☕ Stay Awake 3h12m "))
        self.assertEqual(f(30, True, "3h12m"), (" ⚙ ", " ☕ 3h12m "))
        self.assertEqual(f(20, True, "3h12m"), (" ⚙ ", " ☕ 3h12m "))
        self.assertEqual(f(19, True, "3h12m"), (" ⚙ ", " ☕ "))
        self.assertEqual(f(14, True, "3h12m"), (" ⚙ ", " ☕ "))
        self.assertEqual(f(13, True, "3h12m"), (" ⚙ ", None))
        self.assertEqual(f(7, True, "3h12m"), (None, None))

    def test_pure_function_uses_cells_not_len(self):
        # ☕ is two cells: with len() " ☕ " would fit one room sooner.
        self.assertEqual(dash.top_right_labels(13, False), (" ⚙ ", None))

    def test_drawn_labels_and_spans_at_each_level(self):
        for on, levels in ((True, LEVELS_ON), (False, LEVELS_OFF)):
            state = active_state() if on else IDLE
            for w, cog, aw in levels:
                with self.subTest(on=on, w=w):
                    d = make_dash(w)
                    clock_x = draw_header(d, state)
                    row = d.scr.row(0)
                    if cog is None:
                        self.assertIsNone(d._cog_span)
                        self.assertNotIn("⚙", row)
                    else:
                        c0, c1 = d._cog_span
                        self.assertEqual(d.scr.span(0, c0, c1), cog)
                        self.assertEqual(c1 - c0, dash.display_width(cog))
                        self.assertEqual(c1 + 2, clock_x)
                    if aw is None:
                        self.assertIsNone(d._awake_span)
                        self.assertNotIn("☕", row)
                    else:
                        a0, a1 = d._awake_span
                        # Grid stores "" for the right half of a wide char.
                        self.assertEqual(d.scr.span(0, a0, a1), aw)
                        self.assertEqual(a1 - a0, dash.display_width(aw))
                        self.assertEqual(a1 + 2, d._cog_span[0])
                        self.assertGreater(a0, tabs_end() + 2)
                    if "Settings" not in (cog or ""):
                        self.assertNotIn("Settings", row)
                    self.assertEqual(dash.display_width(row), w)

    def test_click_on_short_cog_opens_settings(self):
        d = make_dash(80)
        draw_header(d)
        c0, c1 = d._cog_span
        self.assertEqual(d.scr.span(0, c0, c1), " ⚙ ")
        d._action_settings = mock.Mock()
        d._awake_menu = mock.Mock()
        d._on_mouse(c0, dash.TABS_TOP_Y, CLICK)
        d._on_mouse(c1 - 1, dash.TABS_TOP_Y, CLICK)
        self.assertEqual(d._action_settings.call_count, 2)
        d._on_mouse(c1, dash.TABS_TOP_Y, CLICK)
        self.assertEqual(d._action_settings.call_count, 2)
        d._awake_menu.assert_not_called()

    def test_click_on_long_cog_opens_settings(self):
        d = make_dash(120)
        draw_header(d)
        c0, c1 = d._cog_span
        d._action_settings = mock.Mock()
        d._on_mouse(c1 - 2, dash.TABS_TOP_Y, CLICK)  # on the "s" of Settings
        d._action_settings.assert_called_once()

    def test_click_on_short_awake_opens_menu(self):
        d = make_dash(70)
        draw_header(d)
        a0, a1 = d._awake_span
        self.assertEqual(d.scr.span(0, a0, a1), " ☕ ")
        d._awake_menu = mock.Mock()
        d._on_mouse(a0 + 1, dash.TABS_TOP_Y, CLICK)
        d._awake_menu.assert_called_once()

    def test_focus_marks_beside_the_short_forms(self):
        d = make_dash(70)
        d._cog_focus = True
        draw_header(d)
        c0, c1 = d._cog_span
        self.assertEqual(d.scr.span(0, c0 - 1, c1 + 1), "▸ ⚙ ◂")
        d = make_dash(70)
        d._awake_focus = True
        draw_header(d)
        a0, a1 = d._awake_span
        self.assertEqual(d.scr.span(0, a0 - 1, a1 + 1), "▸ ☕ ◂")
        d = make_dash(76)
        d._awake_focus = True
        draw_header(d, active_state())
        a0, a1 = d._awake_span
        self.assertEqual(d.scr.span(0, a0 - 1, a1 + 1), "▸ ☕ 3h12m ◂")

    def test_focus_marks_beside_the_long_cog(self):
        d = make_dash(120)
        d._cog_focus = True
        clock_x = draw_header(d)
        c0, c1 = d._cog_span
        self.assertEqual(d.scr.span(0, c0 - 1, c1 + 1), "▸ ⚙ Settings ◂")
        self.assertEqual(d.scr.span(0, c1 + 1, clock_x), " ")


class OpenMenuTests(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(dash.Dashboard, "_awake_menu", autospec=True)
        self.menu = p.start()
        self.addCleanup(p.stop)

    def test_click_on_button_opens_menu(self):
        d = make_dash(120)
        draw_header(d)
        x0, _ = d._awake_span
        d._on_mouse(x0 + 2, dash.TABS_TOP_Y, CLICK)
        self.menu.assert_called_once()

    def test_click_next_to_button_does_not(self):
        d = make_dash(120)
        draw_header(d)
        x0, x1 = d._awake_span
        d._on_mouse(x0 - 1, dash.TABS_TOP_Y, CLICK)
        d._on_mouse(x1, dash.TABS_TOP_Y, CLICK)
        self.menu.assert_not_called()

    def test_right_from_last_tab_then_enter_opens_menu(self):
        d = make_dash(120)
        draw_header(d)
        d._tab_focus = LAST_TAB
        d._handle_key(curses.KEY_RIGHT)
        self.assertTrue(d._awake_focus)
        self.assertIsNone(d._tab_focus)
        d._handle_key(ENTER)
        self.menu.assert_called_once()

    def test_space_opens_too(self):
        d = make_dash(120)
        draw_header(d)
        d._awake_focus = True
        d._handle_key(ord(" "))
        self.menu.assert_called_once()

    def test_right_without_a_button_wraps_to_first_tab(self):
        d = make_dash(60)
        draw_header(d)
        d._tab_focus = LAST_TAB
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(d._tab_focus, 0)
        self.assertFalse(d._awake_focus)
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(d._tab_focus, LAST_TAB)
        self.assertFalse(d._awake_focus)

    def test_right_on_button_goes_to_cog_then_first_tab(self):
        # It used to drop the header focus and open the job under the cursor.
        d = make_dash(120)
        draw_header(d)
        d._enter_job = mock.Mock()
        d._awake_focus = True
        self.assertTrue(d._handle_key(curses.KEY_RIGHT))  # to the cog, the last stop
        self.assertEqual((d._awake_focus, d._cog_focus), (False, True))
        self.assertTrue(d._handle_key(curses.KEY_RIGHT))
        self.assertEqual((d._cog_focus, d._tab_focus), (False, 0))
        d._enter_job.assert_not_called()
        self.menu.assert_not_called()

    def test_left_on_first_tab_wraps_to_cog_then_button(self):
        d = make_dash(120)
        draw_header(d)
        d._tab_focus = 0
        d._handle_key(curses.KEY_LEFT)  # to the cog, then the button
        self.assertEqual((d._cog_focus, d._tab_focus), (True, None))
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual((d._awake_focus, d._cog_focus), (True, False))

    def test_left_goes_back_and_esc_clears(self):
        d = make_dash(120)
        d._awake_span = (10, 17)
        d._awake_focus = True
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual((d._awake_focus, d._tab_focus), (False, LAST_TAB))
        d._awake_focus = True
        d._tab_focus = None
        d._handle_key(ESC)
        self.assertFalse(d._awake_focus)
        self.menu.assert_not_called()


class MenuTests(Base):
    def run_menu(self, keys, state=IDLE, tool=True, edits=()):
        d = make_dash(120, keys=keys)
        d.puts = []
        d._menu_frame = lambda rows=None, cols=None: (
            15, 56, lambda y, x, text, attr=0: d.puts.append(text))
        d._edit_text = mock.Mock(side_effect=list(edits))
        found = awake.Tool("fake", "/fake", "generic") if tool else None
        with mock.patch.object(awake, "status", return_value=state), \
                mock.patch.object(awake, "find_tool", return_value=found), \
                mock.patch.object(awake, "install_hint", return_value="no tool here"):
            d._awake_menu()
        return d

    def test_lists_seven_durations_and_custom(self):
        d = self.run_menu([ESC])
        entries = [t.split("  ")[1].strip() for t in d.puts if t.startswith(" ") and "hour" in t]
        self.assertEqual(
            entries,
            ["1 hour", "2 hours", "4 hours", "8 hours", "12 hours", "24 hours", "48 hours"],
        )
        self.assertTrue(any("Custom…" in t for t in d.puts))
        self.assertFalse(any("Turn off" in t for t in d.puts))
        self.assertEqual([s for _, s in awake.MENU_DURATIONS],
                         [h * 3600 for h in (1, 2, 4, 8, 12, 24, 48)])

    def test_turn_off_only_while_active(self):
        d = self.run_menu([ESC], state=active_state())
        self.assertTrue(any("Turn off" in t for t in d.puts))
        self.assertTrue(any("left (caffeinate)" in t for t in d.puts))

    def test_enter_on_first_entry_starts_one_hour(self):
        d = self.run_menu([ENTER])
        self.start.assert_called_once_with(3600)
        self.assertIn("Keeping awake for 1h00m", d.flash_msg)

    def test_arrows_then_enter(self):
        self.run_menu([curses.KEY_DOWN, curses.KEY_DOWN, ENTER])
        self.start.assert_called_once_with(4 * 3600)

    def test_number_keys_pick_each_duration(self):
        for n, hours in enumerate((1, 2, 4, 8, 12, 24, 48), start=1):
            self.start.reset_mock()
            self.run_menu([ord(str(n))])
            self.start.assert_called_once_with(hours * 3600)

    def test_click_picks_a_row(self):
        d = make_dash(120)
        d.puts, rows = [], {}

        def put(y, x, text, attr=0):
            d.puts.append(text)
            if text.split() == ["2", "2", "hours"]:
                rows["y"] = y

        d._menu_frame = lambda rows=None, cols=None: (15, 56, put)
        d._getch = iter([curses.KEY_MOUSE]).__next__
        # Click lands on the row the "2 hours" line was drawn on.
        d._menu_mouse = lambda: (0, 3, rows["y"], 0, CLICK)
        with mock.patch.object(awake, "status", return_value=IDLE):
            d._awake_menu()
        self.start.assert_called_once_with(2 * 3600)

    def test_turn_off_stops(self):
        n = len(awake.MENU_DURATIONS) + 1  # Custom is one before Turn off
        self.run_menu([curses.KEY_DOWN] * n + [ENTER], state=active_state())
        self.stop.assert_called_once()
        self.start.assert_not_called()

    def test_esc_and_q_close_without_starting(self):
        self.run_menu([ESC])
        self.run_menu([ord("q")])
        self.start.assert_not_called()
        self.stop.assert_not_called()

    def test_missing_tool_shows_the_hint(self):
        d = self.run_menu([ESC], tool=False)
        self.assertTrue(any("No keep-awake tool found" in t for t in d.puts))


class CustomTests(Base):
    def custom(self, edits):
        d = make_dash(120)
        d._edit_text = mock.Mock(side_effect=edits)
        return d, d._awake_custom()

    def test_accepts_minutes(self):
        d, ok = self.custom(["90m"])
        self.assertTrue(ok)
        self.start.assert_called_once_with(90 * 60)

    def test_accepts_hours_and_minutes(self):
        d, ok = self.custom(["2h30m"])
        self.assertTrue(ok)
        self.start.assert_called_once_with(150 * 60)

    def test_junk_reprompts_with_the_error(self):
        d, ok = self.custom(["abc", "", "-2h", "3h"])
        self.assertTrue(ok)
        self.start.assert_called_once_with(3 * 3600)
        hints = [c.kwargs["hint"] for c in d._edit_text.call_args_list]
        self.assertEqual(hints[0], "")
        self.assertIn("Not a duration", hints[1])
        self.assertTrue(all(hints[1:]))

    def test_esc_cancels(self):
        d, ok = self.custom(["abc", None])
        self.assertFalse(ok)
        self.start.assert_not_called()

    def test_too_long_is_rejected(self):
        d, ok = self.custom(["30d", None])
        self.assertFalse(ok)
        self.assertIn("Too long", d._edit_text.call_args_list[1].kwargs["hint"])
        self.start.assert_not_called()

    def test_custom_entry_in_menu_starts_with_parsed_seconds(self):
        d = make_dash(120, keys=[curses.KEY_DOWN] * 7 + [ENTER])
        d._menu_frame = lambda rows=None, cols=None: (15, 56, lambda *a, **k: None)
        d._edit_text = mock.Mock(return_value="45m")
        with mock.patch.object(awake, "status", return_value=IDLE):
            d._awake_menu()
        self.start.assert_called_once_with(45 * 60)

    def test_backend_errors_go_to_the_flash_line(self):
        d = make_dash(120)
        self.start.side_effect = awake.AwakeError("no tool")
        d._awake_start(3600)
        self.assertEqual(d.flash_msg, "awake: no tool")


class FirstRunTests(Base):
    def plan(self, installable):
        return awake.InstallPlan(installable, ["sudo", "apt-get"] if installable else None,
                                 "sudo apt-get install -y systemd")

    def setUp(self):
        super().setUp()
        self.state_file = Path(os.environ["SB_AGENTS_AWAKE_STATE"])
        self.state_file.unlink(missing_ok=True)
        self.addCleanup(lambda: self.state_file.unlink(missing_ok=True))

    def test_nothing_shown_when_tool_present(self):
        result = awake.first_run_check(platform="darwin",
                                       which=lambda n: "/usr/bin/caffeinate")
        self.assertFalse(result["needed"])
        d = make_dash()
        d._confirm = mock.Mock()
        d._awake_first = result
        d._poll_awake()
        d._confirm.assert_not_called()
        self.assertEqual(d.flash_msg, "")
        self.assertTrue(awake.load_state().get("install_checked"))

    def test_prompt_only_when_missing_and_only_once(self):
        d = make_dash()
        d._confirm = mock.Mock(return_value=False)
        d._awake_first = {"needed": True, "plan": self.plan(True)}
        d._poll_awake()
        d._poll_awake()
        d._confirm.assert_called_once()
        self.assertTrue(awake.load_state().get("install_checked"))
        again = awake.first_run_check(platform="linux", which=lambda n: None)
        self.assertFalse(again["needed"])

    def test_yes_installs_in_a_thread_and_reports(self):
        d = make_dash()
        d._confirm = mock.Mock(return_value=True)
        d._awake_first = {"needed": True, "plan": self.plan(True)}
        with mock.patch.object(awake, "install_tool",
                               return_value={"ok": True, "message": "Installed x"}) as inst:
            d._poll_awake()
            for _ in range(100):
                if d._awake_install is not None:
                    break
                time.sleep(0.02)
            inst.assert_called_once()
        d._poll_awake()
        self.assertEqual(d.flash_msg, "Installed x")

    def test_not_installable_just_shows_the_hint(self):
        d = make_dash()
        d._confirm = mock.Mock()
        d._awake_first = {"needed": True, "plan": self.plan(False)}
        d._poll_awake()
        d._confirm.assert_not_called()
        self.assertIn("sudo apt-get install -y systemd", d.flash_msg)
        self.assertTrue(awake.load_state().get("install_checked"))


if __name__ == "__main__":
    unittest.main()
