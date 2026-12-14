#!/usr/bin/env python3
"""Unit tests for `/` search in the `?` help overlay
(scripts/sb-agents-dash.py: help_lines and Dashboard._show_help).

Run directly:  python3 tests/sb-agents/test_dash_help_search.py
"""

import curses
import importlib.util
import io
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dash = _load("dash", "sb-agents-dash.py")

SECTIONS = [
    ("Tabs", [("1", "Jobs tab"), ("2", "PRs tab")]),
    ("Prioritise", [("p", "Pin the job"), ("P", "Unpin everything")]),
    ("Misc", [("x", "Close all"), ("z", "Zombie sweep for stale jobs")]),
]


def keys_of(lines):
    return [ln[1] for ln in lines if ln[0] == "key"]


def old_inline(sections):
    lines = []
    for section, keys in sections:
        lines.append(("section", section))
        for key, desc in keys:
            lines.append(("key", key, desc))
        lines.append(("blank",))
    lines.pop()
    return lines


class HelpLinesTests(unittest.TestCase):
    def test_empty_query_matches_inline_construction(self):
        self.assertEqual(dash.help_lines(SECTIONS, ""), old_inline(SECTIONS))
        self.assertEqual(
            dash.help_lines(dash.Dashboard.HELP_SECTIONS),
            old_inline(dash.Dashboard.HELP_SECTIONS),
        )

    def test_query_keeps_matching_rows_case_insensitive(self):
        lines = dash.help_lines(SECTIONS, "PIN")
        self.assertEqual(keys_of(lines), ["p", "P"])
        self.assertEqual(
            lines,
            [
                ("section", "Prioritise"),
                ("key", "p", "Pin the job"),
                ("key", "P", "Unpin everything"),
            ],
        )

    def test_separators_between_kept_sections_only(self):
        lines = dash.help_lines(SECTIONS, "job")
        self.assertEqual(
            [ln[0] for ln in lines],
            ["section", "key", "blank", "section", "key", "blank",
             "section", "key"][:len(lines)],
        )
        self.assertEqual(lines[0], ("section", "Tabs"))
        self.assertNotEqual(lines[-1][0], "blank")
        for a, b in zip(lines, lines[1:]):
            self.assertFalse(a[0] == b[0] == "blank")

    def test_section_name_keeps_all_rows(self):
        lines = dash.help_lines(SECTIONS, "Prioritise")
        self.assertEqual(keys_of(lines), ["p", "P"])

    def test_exclusion(self):
        self.assertEqual(keys_of(dash.help_lines(SECTIONS, "job -unpin")), ["1", "p", "z"])

    def test_substring_not_fuzzy(self):
        self.assertEqual(dash.help_lines(SECTIONS, "pxn"), [])

    def test_no_match_is_empty(self):
        self.assertEqual(dash.help_lines(SECTIONS, "nonexistent"), [])


class HelpWrapTests(unittest.TestCase):
    def test_wrapped_lines_fit_width_and_continuations_have_no_key(self):
        sections = [("S", [("k", "word " * 40), ("j", "short")])]
        lines = dash.help_lines(sections, width=80)
        keyed = [ln for ln in lines if ln[0] == "key"]
        self.assertGreater(len(keyed), 2)
        for ln in keyed:
            self.assertLessEqual(4 + 22 + len(ln[2]), 80)
        self.assertEqual(keyed[0][1], "k")
        self.assertEqual(keyed[1][1], "")
        self.assertEqual([ln[1] for ln in keyed if ln[1]], ["k", "j"])

    def test_real_sections_fit_80(self):
        for ln in dash.help_lines(dash.Dashboard.HELP_JOBS_SECTIONS, width=80):
            if ln[0] == "key":
                self.assertLessEqual(4 + 22 + len(ln[2]), 80)


class JobsHelpCategoryTests(unittest.TestCase):
    """The Jobs tab help: from the list, to one job, to what holds jobs
    (queues, groups, PRs), to the dashboard. A key that only works on one
    kind of row is in that row's own section."""

    SECTIONS = dash.Dashboard.HELP_JOBS_SECTIONS

    def rows(self, title):
        return dict(self.SECTIONS)[title]

    def keys(self, title):
        return [k for k, _ in self.rows(title) if k]

    def test_section_order(self):
        self.assertEqual(
            [t for t, _ in self.SECTIONS],
            ["Move around", "Search & filter", "Sort & group", "Expand & collapse",
             "Open a job", "Side panel", "Start a job", "Prompt editor",
             "Manage jobs", "Prioritise",
             "Queues", "On a queued row", "On a parked row",
             "Job groups", "On a group header",
             "PR links", "On a linked PR row",
             "State column", "Dashboard"],
        )

    def test_keys_fit_the_key_column(self):
        # The help draws a key in a 22-cell field and the text at column 26:
        # a key of 22 cells touches the text, a longer one is cut off.
        for title, rows in dash.Dashboard.HELP_SECTIONS:
            for k, _ in rows:
                self.assertLessEqual(dash.display_width(k), 21, (title, k))

    def test_no_key_says_which_row_it_is_for(self):
        for title, rows in self.SECTIONS:
            for k, _ in rows:
                self.assertNotRegex(k, r"\((on|in|same) ", (title, k))

    def test_a_section_lists_a_key_once(self):
        for title, rows in self.SECTIONS:
            keys = [k for k, _ in rows if k]
            self.assertEqual(len(keys), len(set(keys)), title)

    def test_each_section_has_its_keys(self):
        for title, keys in (
            ("Move around", ["↑ / ↓", "Home / End", "↑ (at top row)"]),
            ("Search & filter", ["/ or f", "*", "z", "click ⛓ chains", "click queues"]),
            ("Sort & group", ["s", "g", "b / click group box", "click prioritized",
                              "click ≣ grouped/flat", "Ctrl-S / Ctrl-L"]),
            ("Expand & collapse", ["Enter / → / e", "←", "E"]),
            ("Start a job", ["n / Ctrl-N", "N / Ctrl-Alt-N", "d", "H"]),
            ("Prompt editor", ["Ctrl-O", "Ctrl-V", "Ctrl-Y", "↑ (when empty)",
                               "Esc (vim mode)"]),
            ("Manage jobs", [".", "Space", "Ctrl-R", "K", "Ctrl-P", "a", "x", "y", "u"]),
            ("Prioritise", ["!", "c", "t or p", "D", "+ / -", "< / >"]),
            ("Queues", ["A", "Ctrl-Alt-A", "C", "Q"]),
            ("On a queued row", ["Enter", "x", "X", "p / Ctrl-P", "< / >", "Ctrl-R", "i", "v",
                                 "B", "Space"]),
            ("On a group header", ["Ctrl-R", "G", "Ctrl-G", "x", "t or p", "c, + / -"]),
            ("PR links", ["L", "P", "e / click PRs cell", "R", "F", "U", "J"]),
            ("On a linked PR row", ["Enter / click", "d / v", "←", "L"]),
            ("Dashboard", ["r", "S", "m", "?", "/", "q / Esc / Ctrl-C"]),
        ):
            have = self.keys(title)
            for k in keys:
                self.assertIn(k, have, title)

    def test_the_last_row_is_quit(self):
        self.assertEqual(self.SECTIONS[-1][1][-1][0], "q / Esc / Ctrl-C")

    def test_a_search_for_a_row_kind_finds_its_section(self):
        for query, title in (("queued row", "On a queued row"),
                             ("parked row", "On a parked row"),
                             ("group header", "On a group header"),
                             ("linked pr row", "On a linked PR row"),
                             ("prompt editor", "Prompt editor")):
            found = [ln[1] for ln in dash.help_lines(self.SECTIONS, query)
                     if ln[0] == "section"]
            self.assertIn(title, found, query)


class FakeScr:
    def __init__(self, h, w):
        self.hw = (h, w)

    def getmaxyx(self):
        return self.hw

    def erase(self):
        pass

    def refresh(self):
        pass


def _wheel_down_bstate():
    b5 = getattr(curses, "BUTTON5_PRESSED", 0)
    if b5:
        return b5
    return curses.REPORT_MOUSE_POSITION


class FakeDash(dash.Dashboard):
    def __init__(self, h, keys, tab=None):
        self.scr = FakeScr(h, 120)
        self.keys = list(keys)
        self.frames = []
        self.calls = []
        self._mouse_queue = []
        if tab is not None:
            self.tab = tab

    def _disable_mouse(self):
        self.calls.append("disable_mouse")

    def _enable_mouse(self):
        self.calls.append("enable_mouse")

    def _wheel_keys(self, on):
        self.calls.append(("wheel_keys", on))

    def _read_escape_seq(self):
        return ""

    def _safe_addstr(self, y, x, text, attr=0):
        if y == 0 and x == 0:
            self.frames.append([])
        self.frames[-1].append((y, x, text))

    def _getch(self):
        return self.keys.pop(0)


def run(keys, h=60, tab=None):
    d = FakeDash(h, keys, tab)
    d._show_help()
    return d


def texts(frame, lo=0, hi=999):
    return [t for (y, x, t) in frame if lo <= y <= hi]


def typed(s):
    return [ord(c) for c in s]


class ShowHelpSearchTests(unittest.TestCase):
    def setUp(self):
        self._cp = curses.color_pair
        curses.color_pair = lambda n: 0

    def tearDown(self):
        curses.color_pair = self._cp

    def test_typing_filters_and_q_is_a_typed_char(self):
        d = run([ord("/")] + typed("pin") + [ord("q"), 10, ord("q")])
        self.assertEqual(d.keys, [])
        after_pin = d.frames[4]
        self.assertIn(" > pin", texts(after_pin, 2, 2))
        self.assertTrue(any("match" in t for t in texts(after_pin, 2, 2)))
        self.assertFalse(any(t == "Tabs" for t in texts(after_pin, 3)))
        self.assertTrue(any("Pin" in t for t in texts(after_pin, 3)))
        self.assertIn(" > pinq", texts(d.frames[5], 2, 2))

    def test_enter_commits_filter(self):
        d = run([ord("/")] + typed("pin") + [10, ord("q")])
        self.assertEqual(d.keys, [])
        last = d.frames[-1]
        self.assertIn(" filter: pin", texts(last, 2, 2))
        self.assertFalse(any(t == "Tabs" for t in texts(last, 3)))

    def test_esc_while_typing_clears(self):
        d = run([ord("/"), ord("p"), 27, ord("q")])
        self.assertEqual(d.keys, [])
        last = d.frames[-1]
        self.assertEqual(texts(last, 2, 2), [])
        self.assertTrue(any(t == "Tabs" for t in texts(last, 3)))

    def test_esc_with_committed_filter_clears_without_closing(self):
        d = run([ord("/"), ord("p"), 10, 27, ord("q")])
        self.assertEqual(d.keys, [])
        self.assertEqual(len(d.frames), 5)
        last = d.frames[-1]
        self.assertEqual(texts(last, 2, 2), [])
        self.assertTrue(any(t == "Tabs" for t in texts(last, 3)))

    def test_right_pages_down_and_q_closes(self):
        d = run([curses.KEY_RIGHT, ord("q")], h=8)
        self.assertEqual(d.keys, [])
        self.assertEqual(len(d.frames), 2)
        self.assertNotEqual(texts(d.frames[0], 3, 3), texts(d.frames[1], 3, 3))

    def test_left_pages_up_and_other_keys_do_not_close(self):
        d = run([curses.KEY_RIGHT, curses.KEY_LEFT, ord("x"), ord("?")], h=8)
        self.assertEqual(d.keys, [])
        self.assertEqual(len(d.frames), 4)
        self.assertEqual(texts(d.frames[0], 3, 3), texts(d.frames[2], 3, 3))

    def test_esc_without_query_closes(self):
        d = run([27])
        self.assertEqual(len(d.frames), 1)

    def test_leaked_escape_sequence_is_not_esc(self):
        class Leaky(FakeDash):
            def _read_escape_seq(self):
                return "[1;3D"

        d = Leaky(60, [ord("/"), ord("p"), 27, ord("q"), 10, ord("q")])
        d._show_help()
        self.assertIn(" > pq", texts(d.frames[4], 2, 2))

    def test_shift_down_scrolls_while_typing(self):
        d = run([ord("/"), curses.KEY_SF, ord("q"), 10, ord("q")], h=8)
        self.assertEqual(d.keys, [])
        self.assertNotEqual(texts(d.frames[1], 3, 3), texts(d.frames[2], 3, 3))

    def test_down_scrolls_and_unknown_key_ignored_while_typing(self):
        d = run([ord("/"), curses.KEY_DOWN, 1, ord("q"), 10, ord("q")], h=8)
        self.assertEqual(d.keys, [])
        self.assertIn(" > q", texts(d.frames[-2], 2, 2))
        self.assertTrue(any("/" in t for (y, x, t) in d.frames[1] if y == 0 and x > 0))

    def test_backspace_and_ctrl_u(self):
        d = run([ord("/")] + typed("ab") + [127, 21, 10, ord("q")])
        self.assertEqual(d.keys, [])
        self.assertEqual(texts(d.frames[-1], 2, 2), [])

    def test_no_match_message(self):
        d = run([ord("/")] + typed("zzzz") + [10, ord("q")])
        self.assertIn("  No shortcuts match", texts(d.frames[-1], 3, 3))

    def test_footers(self):
        d = run([ord("/"), 27, ord("q")])
        self.assertTrue(any("/ search" in t for t in texts(d.frames[0], 59, 59)))
        self.assertTrue(any("type to filter" in t for t in texts(d.frames[1], 59, 59)))
        d = run([ord("q")], h=12)
        self.assertTrue(any("/ search" in t for t in texts(d.frames[0], 11, 11)))

    def test_footer_names_the_wheel_when_it_scrolls(self):
        d = run([ord("/"), 27, ord("q")], h=12)
        self.assertTrue(any("wheel scroll" in t for t in texts(d.frames[0], 11, 11)))
        self.assertTrue(any("wheel scroll" in t for t in texts(d.frames[1], 11, 11)))
        d = run([ord("q")], h=400)  # everything fits: nothing to scroll
        self.assertFalse(any("wheel" in t for t in texts(d.frames[0], 399, 399)))

    def test_every_tab_documents_slash(self):
        for tab in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA):
            d = FakeDash(60, [], tab)
            last = dict(d._help_sections())["Dashboard"]
            self.assertIn("/", [k for k, _ in last], tab)


class HelpWheelTests(unittest.TestCase):
    """The ? help keeps mouse on so wheel events scroll the view directly."""

    def setUp(self):
        self._cp = curses.color_pair
        curses.color_pair = lambda n: 0

    def tearDown(self):
        curses.color_pair = self._cp

    def test_no_mouse_disable_or_wheel_keys(self):
        d = run([ord("q")])
        self.assertEqual(d.calls, [])

    def test_mouse_wheel_down_scrolls(self):
        bstates = [_wheel_down_bstate()]
        call_idx = [0]

        def fake_getmouse():
            bs = bstates[call_idx[0]]
            call_idx[0] += 1
            return (0, 0, 0, 0, bs)

        d = FakeDash(8, [curses.KEY_MOUSE, ord("q")])
        with mock.patch("curses.getmouse", side_effect=fake_getmouse):
            d._show_help()
        frame0 = texts(d.frames[0], 3, 3)
        frame1 = texts(d.frames[1], 3, 3)
        self.assertNotEqual(frame0, frame1)

    def test_mouse_wheel_up_scrolls_back(self):
        bstates = [_wheel_down_bstate(), _wheel_down_bstate(),
                    curses.BUTTON4_PRESSED]
        call_idx = [0]

        def fake_getmouse():
            bs = bstates[call_idx[0]]
            call_idx[0] += 1
            return (0, 0, 0, 0, bs)

        d = FakeDash(8, [
            curses.KEY_MOUSE, curses.KEY_MOUSE,
            curses.KEY_MOUSE, ord("q"),
        ])
        with mock.patch("curses.getmouse", side_effect=fake_getmouse):
            d._show_help()
        frame_after_down2 = texts(d.frames[2], 3, 3)
        frame_after_up = texts(d.frames[3], 3, 3)
        self.assertNotEqual(frame_after_down2, frame_after_up)

    def test_a_notch_of_three_arrows_scrolls_three_lines(self):
        up, down = curses.KEY_UP, curses.KEY_DOWN
        d = run([down, down, down, up, up, up, ord("q")], h=8)
        first = [texts(f, 3, 3) for f in d.frames]
        self.assertEqual(len({str(t) for t in first[:4]}), 4)  # each ↓ moved a line
        self.assertEqual(first[6], first[0])
        self.assertTrue(any(t.startswith("4-") for (y, x, t) in d.frames[3] if y == 0 and x > 0))

    def test_same_arrows_scroll_while_typing_a_filter(self):
        d = run([ord("/"), curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_DOWN, 27, ord("q")], h=8)
        self.assertTrue(any(t.startswith("4-") for (y, x, t) in d.frames[4] if y == 0 and x > 0))


class WheelKeysTests(unittest.TestCase):
    """Dashboard._wheel_keys outside the panel host: alternate scroll mode
    (DECSET 1007), only where the terminal has it off until asked."""

    ITERM = {"LC_TERMINAL": "iTerm2"}

    def write(self, env, tty=True, hosted=False):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.panel_hosted = hosted
        out = io.StringIO()
        out.isatty = lambda: tty
        with mock.patch("sys.stdout", new=out), \
                mock.patch.dict("os.environ", env, clear=True), \
                mock.patch.object(dash._panel, "set_wheel_keys") as tmux_opt:
            d._wheel_keys(True)
            d._wheel_keys(False)
        return out.getvalue(), tmux_opt.call_args_list

    def test_iterm_and_xterm_get_1007_on_then_off(self):
        for env in (self.ITERM, {"TERM_PROGRAM": "iTerm.app"},
                    {"ITERM_SESSION_ID": "w0t0p0"}, {"XTERM_VERSION": "XTerm(390)"}):
            written, tmux_calls = self.write(env)
            self.assertEqual(written, "\x1b[?1007h\x1b[?1007l", env)
            self.assertEqual(tmux_calls, [])

    def test_other_terminals_are_left_alone(self):
        for env in ({}, {"TERM_PROGRAM": "Apple_Terminal"}, {"TERM_PROGRAM": "ghostty"},
                    {"TERM": "alacritty"}):
            self.assertEqual(self.write(env)[0], "", env)

    def test_nothing_inside_tmux_or_without_a_terminal(self):
        self.assertEqual(self.write(dict(self.ITERM, TMUX="/tmp/tmux-501/default,1,0"))[0], "")
        self.assertEqual(self.write(self.ITERM, tty=False)[0], "")

    def test_panel_host_sets_the_pane_option_instead(self):
        written, tmux_calls = self.write(self.ITERM, hosted=True)
        self.assertEqual(written, "")
        self.assertEqual(tmux_calls, [mock.call(True), mock.call(False)])


if __name__ == "__main__":
    unittest.main()
