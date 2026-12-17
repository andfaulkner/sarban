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


class HelpKeyLookupTests(unittest.TestCase):
    """`key:x` in the help search matches the key column only, one whole
    key at a time."""

    SECTIONS = [
        ("List", [("x", "Delete"), ("X", "Take it out"),
                  ("", "A note that names x and Enter"),
                  ("Enter / → / e", "Expand the box"),
                  ("Ctrl-R", "Rename"), ("p / Ctrl-P", "Pause"),
                  ("↑ (at top row)", "Enter the boxes")]),
        ("Panel", [("Ctrl-Shift-← / →", "Switch panes"),
                   ("← / →", "Move"),
                   ("b / click group box", "Group-by picker"),
                   ("click [+] / [-]", "Expand a name"),
                   ("Enter / l / double-click", "Follow logs"),
                   ("+/-", "Promote / demote")]),
    ]

    def found(self, query):
        return keys_of(dash.help_lines(self.SECTIONS, query))

    def tokens(self, label):
        return [(sorted(mods), base, label[a:b])
                for (mods, base), a, b in dash.help_key_tokens(label)]

    def test_a_letter_matches_its_key_not_the_text(self):
        self.assertEqual(self.found("key:x"), ["x"])
        # The plain search also takes every row with an x in its text.
        self.assertEqual(self.found("x"), [
            "x", "X", "", "Enter / → / e", "↑ (at top row)",
            "b / click group box", "click [+] / [-]",
        ])

    def test_a_letter_keeps_its_case(self):
        self.assertEqual(self.found("key:X"), ["X"])
        self.assertEqual(self.found("key:e"), ["Enter / → / e"])
        self.assertEqual(self.found("key:E"), [])

    def test_a_name_or_chord_ignores_case_and_spelling(self):
        for query in ("key:ctrl-r", "key:CTRL-R", "key:Ctrl+R", "key:^r", "key:control-r"):
            self.assertEqual(self.found(query), ["Ctrl-R"], query)
        for query in ("key:enter", "key:Enter", "key:return"):
            self.assertEqual(
                self.found(query), ["Enter / → / e", "Enter / l / double-click"], query,
            )
        self.assertEqual(self.found("key:shift-ctrl-left"), ["Ctrl-Shift-← / →"])

    def test_a_chord_is_not_its_letter(self):
        self.assertEqual(self.found("key:r"), [])
        self.assertEqual(self.found("key:p"), ["p / Ctrl-P"])
        self.assertEqual(self.found("key:ctrl-p"), ["p / Ctrl-P"])

    def test_second_arrow_takes_the_modifiers_of_the_first(self):
        self.assertEqual(self.tokens("Ctrl-Shift-← / →"), [
            (["ctrl", "shift"], "←", "Ctrl-Shift-←"), (["ctrl", "shift"], "→", "→"),
        ])
        self.assertEqual(self.found("key:→"), ["Enter / → / e", "← / →"])
        self.assertEqual(self.found("key:right"), ["Enter / → / e", "← / →"])

    def test_words_after_a_key_are_not_part_of_it(self):
        self.assertEqual(self.tokens("↑ (at top row)"), [([], "↑", "↑")])
        self.assertEqual(self.tokens("← on the open row"), [([], "←", "←")])
        self.assertEqual(self.found("key:up"), ["↑ (at top row)"])

    def test_separators(self):
        self.assertEqual([t[1] for t in self.tokens("/ or f")], ["/", "f"])
        self.assertEqual([t[1] for t in self.tokens("c, + / -")], ["c", "+", "-"])
        self.assertEqual([t[1] for t in self.tokens("+/-")], ["+", "-"])
        self.assertEqual([t[1] for t in self.tokens("/")], ["/"])
        self.assertEqual(self.tokens(""), [])

    def test_click_matches_every_click_and_runs_to_the_end(self):
        self.assertEqual(self.found("key:click"), [
            "b / click group box", "click [+] / [-]", "Enter / l / double-click",
        ])
        self.assertEqual(self.found("key:double-click"), ["Enter / l / double-click"])
        self.assertEqual(self.tokens("click [+] / [-]"), [([], "click", "click [+] / [-]")])

    def test_modifier_alone_matches_every_key_that_uses_it(self):
        self.assertEqual(self.found("key:ctrl"), ["Ctrl-R", "p / Ctrl-P", "Ctrl-Shift-← / →"])
        self.assertEqual(self.found("key:shift"), ["Ctrl-Shift-← / →"])

    def test_rows_without_a_key_are_left_out(self):
        self.assertNotIn("", self.found("key:x"))

    def test_bare_prefix_is_ignored_while_typing(self):
        self.assertEqual(
            dash.help_lines(self.SECTIONS, "key:"), dash.help_lines(self.SECTIONS, ""),
        )

    def test_key_and_text_terms_combine(self):
        self.assertEqual(self.found("key:enter logs"), ["Enter / l / double-click"])
        self.assertEqual(self.found("key:enter -logs"), ["Enter / → / e"])
        self.assertEqual(self.found("key:enter key:l"), ["Enter / l / double-click"])

    def test_spans_mark_the_key_inside_a_longer_label(self):
        lines = dash.help_lines(self.SECTIONS, "key:e")
        self.assertEqual(lines, [
            ("section", "List"), ("key", "Enter / → / e", "Expand the box", [(12, 13)]),
        ])
        # The key is the whole label: nothing to point at.
        self.assertEqual(dash.help_lines(self.SECTIONS, "key:x")[1], ("key", "x", "Delete"))

    def test_only_the_first_line_of_a_wrapped_row_has_spans(self):
        sections = [("S", [("a / b", "word " * 40)])]
        keyed = [ln for ln in dash.help_lines(sections, "key:b", width=80) if ln[0] == "key"]
        self.assertGreater(len(keyed), 1)
        self.assertEqual(keyed[0][3], [(4, 5)])
        self.assertTrue(all(len(ln) == 3 for ln in keyed[1:]))

    def test_names_of_keys_read_by_curses(self):
        for ch, name in (
            (ord("x"), "x"), (ord("K"), "K"), (ord("/"), "/"), (32, "Space"),
            (18, "Ctrl-R"), (9, "Tab"), (10, "Enter"), (curses.KEY_ENTER, "Enter"),
            (27, "Esc"), (127, "Backspace"), (curses.KEY_UP, "↑"),
            (curses.KEY_NPAGE, "PgDn"), (curses.KEY_BTAB, "Shift-Tab"),
            (curses.KEY_SF, "Shift-↓"), (dash.KEY_MOVE_UP, "Ctrl-↑"),
            (dash.KEY_NEW_DEVIN, "Ctrl-Alt-N"), (curses.KEY_F0 + 5, "F5"),
            (200, None), (-1, None),
        ):
            self.assertEqual(dash.help_key_name(ch), name, ch)

    def test_every_name_finds_itself(self):
        # What K writes into the filter must parse back to the same key.
        for ch in (ord("x"), 18, 32, 10, curses.KEY_UP, curses.KEY_BTAB, dash.KEY_NEW_DEVIN):
            name = dash.help_key_name(ch)
            self.assertTrue(dash.help_key_spans(dash.parse_help_key(name), name), name)

    def test_real_help_finds_x_only_where_x_is_a_key(self):
        lines = dash.help_lines(dash.Dashboard.HELP_JOBS_SECTIONS, "key:x")
        self.assertEqual(
            [ln[1] for ln in lines if ln[0] == "section"],
            ["Manage jobs", "On a queued row", "On a parked row", "On a group header"],
        )
        self.assertEqual(keys_of(lines), ["x"] * 4)

    def test_every_real_label_parses_to_named_keys(self):
        d = dash.Dashboard
        for _, rows in (d.HELP_TABS + d.HELP_JOBS_SECTIONS + d.HELP_PRS_SECTIONS
                        + d.HELP_JIRA_SECTIONS + d.HELP_DOCKER_SECTIONS):
            for label, _ in rows:
                if not label:
                    continue
                tokens = dash.help_key_tokens(label)
                self.assertTrue(tokens, label)
                for (_, base), a, b in tokens:
                    self.assertTrue(base, label)
                    self.assertNotIn(" ", base, label)
                    self.assertTrue(0 <= a < b <= len(label), label)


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
            ("Search & filter", ["/ or f", "*", "z", "click ⛓ chains", "click 📥 queues"]),
            ("Sort & group", ["s", "g", "b / click group box", "click ⭐ prioritized",
                              "click 🫓 grouped/flat", "Ctrl-S / Ctrl-L"]),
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

    def test_every_tab_documents_slash_and_key_lookup(self):
        for tab in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA):
            d = FakeDash(60, [], tab)
            last = dict(d._help_sections())["Dashboard"]
            self.assertIn("/", [k for k, _ in last], tab)
            self.assertIn("K", [k for k, _ in last], tab)

    def test_footer_drops_the_least_useful_hints_when_narrow(self):
        def footer(w, keys, h=12):
            d = FakeDash(h, keys)
            d.scr = FakeScr(h, w)
            d._show_help()
            return texts(d.frames[0], h - 1, h - 1)[0]

        wide = footer(120, [ord("q")])
        self.assertEqual(
            wide,
            " / search · K find a key · Tab=Buttons · ↑/↓/wheel scroll · ←/→ page · "
            "Esc/q close · Shift+drag to copy",
        )
        at80 = footer(80, [ord("q")])
        self.assertEqual(
            at80, " / search · K find a key · Tab=Buttons · ↑/↓/wheel scroll · Esc/q close",
        )
        at60 = footer(60, [ord("q")])
        self.assertEqual(at60, " / search · K find a key · Tab=Buttons · Esc/q close")
        for w, line in ((80, at80), (60, at60)):
            self.assertLess(dash.display_width(line), w)


class ShowHelpKeyLookupTests(unittest.TestCase):
    """K in the help: the next keypress is looked up, not acted on."""

    def setUp(self):
        self._cp = curses.color_pair
        curses.color_pair = lambda n: 0

    def tearDown(self):
        curses.color_pair = self._cp

    def sections_of(self, frame):
        return [t for (y, x, t) in frame if y >= 3 and x == 2]

    def test_k_then_a_key_filters_to_that_key(self):
        d = run([ord("K"), ord("x"), ord("q")])
        self.assertEqual(d.keys, [])
        self.assertIn(" Press the key to look up", texts(d.frames[1], 2, 2))
        self.assertTrue(any("press the key" in t for t in texts(d.frames[1], 59, 59)))
        last = d.frames[-1]
        self.assertEqual(texts(last, 2, 2), [" filter: key:x", "  4 shortcuts"])
        self.assertEqual(
            self.sections_of(last),
            ["Manage jobs", "On a queued row", "On a parked row", "On a group header"],
        )

    def test_keys_that_close_or_scroll_are_looked_up_too(self):
        for ch, name in ((ord("q"), "q"), (ord("?"), "?"), (10, "Enter"), (ord("/"), "/"),
                         (curses.KEY_DOWN, "↓"), (ord("K"), "K"), (18, "Ctrl-R")):
            d = run([ord("K"), ch, 27, ord("q")])
            self.assertEqual(d.keys, [], name)
            self.assertEqual(texts(d.frames[2], 2, 2)[0], f" filter: key:{name}", name)

    def test_esc_cancels_and_keeps_the_filter(self):
        d = run([ord("/")] + typed("pin") + [10, ord("K"), 27, ord("q")])
        self.assertEqual(d.keys, [])
        self.assertIn(" filter: pin", texts(d.frames[-1], 2, 2))
        d = run([ord("K"), 27, ord("q")])
        self.assertEqual(d.keys, [])
        self.assertEqual(texts(d.frames[-1], 2, 2), [])

    def test_esc_clears_a_looked_up_key_then_closes(self):
        d = run([ord("K"), ord("x"), 27, 27])
        self.assertEqual(d.keys, [])
        self.assertEqual(texts(d.frames[-1], 2, 2), [])
        self.assertEqual(len(d.frames), 4)

    def test_a_second_lookup_replaces_the_first(self):
        d = run([ord("K"), ord("x"), ord("K"), ord("z"), ord("q")])
        self.assertEqual(texts(d.frames[-1], 2, 2), [" filter: key:z", "  1 shortcut"])

    def test_k_is_a_typed_char_in_the_search(self):
        d = run([ord("/"), ord("K"), 10, ord("q")])
        self.assertIn(" filter: K", texts(d.frames[-1], 2, 2))

    def test_ctrl_alt_chord_is_named_not_taken_for_esc(self):
        class Chord(FakeDash):
            def _read_escape_seq(self):
                return "\x0e"  # Esc + Ctrl-N

        d = Chord(60, [ord("K"), 27, ord("q")])
        # The Ctrl-Alt-N row is only listed when the devin CLI is there.
        with mock.patch.object(dash, "_devin_available_cache", True):
            d._show_help()
        self.assertEqual(texts(d.frames[-1], 2, 2)[0], " filter: key:Ctrl-Alt-N")
        self.assertIn("Start a job", self.sections_of(d.frames[-1]))

    def test_a_key_with_no_name_keeps_waiting(self):
        class Leaky(FakeDash):
            def _read_escape_seq(self):
                return "[1;3D"

        d = Leaky(60, [ord("K"), 27, 200, ord("z"), ord("q")])
        d._show_help()
        self.assertEqual(d.keys, [])
        for frame in d.frames[2:4]:
            self.assertEqual(
                texts(frame, 2, 2),
                [" Press the key to look up", "  that key has no name here"],
            )
        self.assertEqual(texts(d.frames[-1], 2, 2)[0], " filter: key:z")

    def test_a_key_no_shortcut_uses(self):
        d = run([ord("K"), curses.KEY_F0 + 5, ord("q")])
        last = d.frames[-1]
        self.assertEqual(texts(last, 2, 2), [" filter: key:F5"])
        self.assertIn("  No shortcut on this tab has the key F5", texts(last, 3, 3))
        self.assertTrue(any("/ searches the descriptions" in t for t in texts(last, 4, 4)))

    def test_the_key_is_marked_inside_a_longer_label(self):
        d = run([ord("K"), ord("e"), ord("q")])
        last = d.frames[-1]
        rows = [y for (y, x, t) in last if x == 4 and t.startswith("Enter / → / e")]
        self.assertTrue(rows)
        self.assertIn((rows[0], 4 + len("Enter / → / "), "e"), last)
        # A label that is only the key gets no second write.
        d = run([ord("K"), ord("x"), ord("q")])
        self.assertFalse([t for (y, x, t) in d.frames[-1] if y >= 3 and 4 < x < 26])

    def test_a_click_looks_up_click_and_the_wheel_still_scrolls(self):
        bstates = [_wheel_down_bstate(), curses.BUTTON1_CLICKED, curses.BUTTON1_CLICKED]

        def fake_getmouse():
            return (0, 0, 0, 0, bstates.pop(0))

        d = FakeDash(8, [ord("K"), curses.KEY_MOUSE, curses.KEY_MOUSE, curses.KEY_MOUSE, ord("q")])
        with mock.patch("curses.getmouse", side_effect=fake_getmouse):
            d._show_help()
        self.assertEqual(d.keys, [])
        # The wheel scrolled and K kept waiting.
        self.assertNotEqual(texts(d.frames[1], 3, 3), texts(d.frames[2], 3, 3))
        self.assertIn(" Press the key to look up", texts(d.frames[2], 2, 2))
        self.assertEqual(texts(d.frames[3], 2, 2)[0], " filter: key:click")
        # A click outside a lookup changes nothing.
        self.assertEqual(texts(d.frames[4], 2, 2), texts(d.frames[3], 2, 2))

    def test_footer_says_esc_clears_while_a_filter_is_on(self):
        d = run([ord("K"), ord("x"), 27, ord("q")])
        with_filter = texts(d.frames[2], 59, 59)[0]
        self.assertIn("Esc clear filter · q close", with_filter)
        self.assertNotIn("Esc/q close", with_filter)
        self.assertIn("Esc/q close", texts(d.frames[3], 59, 59)[0])

    def test_typed_key_filter_shows_the_hint(self):
        d = run([ord("/"), 27, ord("q")])
        self.assertTrue(any("key:x finds a key" in t for t in texts(d.frames[1], 59, 59)))


class HelpTabViewTests(unittest.TestCase):
    """Tab switches between Hotkeys and Buttons views in the ? help."""

    def setUp(self):
        self._cp = curses.color_pair
        curses.color_pair = lambda n: 0

    def tearDown(self):
        curses.color_pair = self._cp

    def test_tab_switches_to_buttons_and_back(self):
        d = run([9, 9, ord("q")])
        self.assertEqual(d.keys, [])
        self.assertIn(" Keyboard shortcuts", texts(d.frames[0], 0, 0))
        self.assertIn(" Buttons & clicks", texts(d.frames[1], 0, 0))
        self.assertIn(" Keyboard shortcuts", texts(d.frames[2], 0, 0))

    def test_buttons_view_has_click_entries(self):
        d = run([9, ord("q")])
        last = d.frames[-1]
        section_names = [t for (y, x, t) in last if y >= 3 and x == 2]
        self.assertTrue(any("Search & filter" in s for s in section_names))

    def test_hotkeys_view_lacks_click_only_entries(self):
        d = run([ord("q")])
        frame = d.frames[0]
        all_text = " ".join(t for (_, _, t) in frame)
        self.assertNotIn("click ⛓ chains", all_text)
        self.assertNotIn("click 📥 queues", all_text)

    def test_state_column_is_on_buttons_view(self):
        d = run([9, ord("q")])
        last = d.frames[-1]
        section_names = [t for (y, x, t) in last if y >= 3 and x == 2]
        self.assertIn("State column", section_names)

    def test_state_column_not_on_hotkeys_view(self):
        d = run([ord("q")])
        frame = d.frames[0]
        section_names = [t for (y, x, t) in frame if y >= 3 and x == 2]
        self.assertNotIn("State column", section_names)

    def test_footer_says_tab_buttons_on_hotkeys_view(self):
        d = run([ord("q")])
        footer = texts(d.frames[0], 59, 59)
        self.assertTrue(any("Tab=Buttons" in t for t in footer))

    def test_footer_says_tab_hotkeys_on_buttons_view(self):
        d = run([9, ord("q")])
        last = d.frames[-1]
        footer = texts(last, 59, 59)
        self.assertTrue(any("Tab=Hotkeys" in t for t in footer))


class SplitHelpClickTests(unittest.TestCase):
    """_split_help_click separates click-only entries from keyboard ones."""

    SECTIONS = [
        ("Move", [("↑ / ↓", "Move"), ("Enter / click", "Open")]),
        ("Filter", [("/ or f", "Search"), ("click ⛓ chains", "Toggle chains")]),
        ("Panel", [("Tab", "Switch"), ("drag the divider", "Resize"),
                   ("double-click divider", "Reset width")]),
        ("State column", [("", "working = output landing now")]),
    ]

    def test_click_only_goes_to_buttons(self):
        hk, btn = dash.Dashboard._split_help_click(self.SECTIONS)
        btn_keys = {k for _, entries in btn for k, _ in entries}
        self.assertIn("click ⛓ chains", btn_keys)
        self.assertIn("drag the divider", btn_keys)
        self.assertIn("double-click divider", btn_keys)

    def test_compound_keys_stay_in_hotkeys(self):
        hk, _ = dash.Dashboard._split_help_click(self.SECTIONS)
        hk_keys = {k for _, entries in hk for k, _ in entries}
        self.assertIn("Enter / click", hk_keys)
        self.assertIn("↑ / ↓", hk_keys)

    def test_move_sections_go_entirely_to_buttons(self):
        hk, btn = dash.Dashboard._split_help_click(
            self.SECTIONS, move_sections={"State column"},
        )
        hk_titles = {t for t, _ in hk}
        btn_titles = {t for t, _ in btn}
        self.assertNotIn("State column", hk_titles)
        self.assertIn("State column", btn_titles)

    def test_empty_sections_are_dropped(self):
        sections = [("All clicks", [("click a", "A"), ("click b", "B")])]
        hk, btn = dash.Dashboard._split_help_click(sections)
        self.assertEqual(hk, [])
        self.assertEqual(len(btn), 1)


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
