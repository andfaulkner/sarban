#!/usr/bin/env python3
"""Unit tests for `/` search in the `?` help overlay
(scripts/cb-agents-dash.py: help_lines and Dashboard._show_help).

Run directly:  python3 tests/cb-agents/test_dash_help_search.py
"""

import curses
import importlib.util
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dash = _load("dash", "cb-agents-dash.py")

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


class FakeScr:
    def __init__(self, h, w):
        self.hw = (h, w)

    def getmaxyx(self):
        return self.hw

    def erase(self):
        pass

    def refresh(self):
        pass


class FakeDash(dash.Dashboard):
    def __init__(self, h, keys, tab=None):
        self.scr = FakeScr(h, 120)
        self.keys = list(keys)
        self.frames = []
        if tab is not None:
            self.tab = tab

    def _disable_mouse(self):
        pass

    def _enable_mouse(self):
        pass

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

    def test_every_tab_documents_slash(self):
        for tab in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA):
            d = FakeDash(60, [], tab)
            elsewhere = dict(d._help_sections())["Elsewhere"]
            self.assertIn("/", [k for k, _ in elsewhere], tab)


if __name__ == "__main__":
    unittest.main()
