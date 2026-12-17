#!/usr/bin/env python3
"""Unit tests for the Settings menu in sb-agents-dash.

The rows are sorted into categories (SettingsSectionsTests has the list).
Leaving a settings sub-screen (tag colours / tag icons / columns) with
Esc or q must land back on the Settings menu, not the dashboard.

Run directly:  python3 tests/sb-agents/test_dash_settings.py
"""

import os

# These suites assert full-screen menu layouts; test_dash_modal_menus.py covers the modal box.
os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import contextlib
import curses
import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _run_settings(keys, size=(40, 100), esc="", tab=None):
    """Run _action_settings with `keys` replayed; returns (sub-screen calls, keys consumed)."""
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = size
    d.tab = tab if tab is not None else dash.TAB_JOBS
    _run_settings.last = d
    d._read_escape_seq = lambda: esc
    d.consumed = []
    d.pinned_group_modes = []
    d.pinned_sort_modes = []

    it = iter(keys)

    def getch():
        ch = next(it)
        d.consumed.append(ch)
        return ch

    d._getch = getch

    calls = []
    d._settings_username = lambda: calls.append("username")
    d._settings_tag_colours = lambda: calls.append("colours")
    d._settings_tag_icons = lambda: calls.append("icons")
    d._settings_columns = lambda: calls.append("columns")
    d._settings_claude_model = lambda: calls.append("claude_model")
    d._settings_claude_model_value = lambda: "x"
    d._settings_claude_effort = lambda: calls.append("claude_effort")
    d._settings_claude_effort_value = lambda: "x"
    d._settings_jira_notify = lambda: calls.append("jira_notify")
    d._settings_group_clustering = lambda: calls.append("clustering")
    d._settings_flat_view = lambda: calls.append("flat_view")
    d._settings_flat_view_value = lambda: "off"
    d._settings_only_chains = lambda: calls.append("only_chains")
    d._settings_only_chains_value = lambda: "off"
    d._settings_only_queues = lambda: calls.append("only_queues")
    d._settings_only_queues_value = lambda: "off"
    d._settings_only_groups = lambda: calls.append("only_groups")
    d._settings_only_groups_value = lambda: "off"
    d._settings_devin_model = lambda: calls.append("devin_model")
    d._settings_devin_model_value = lambda: "x"
    d._settings_sort_cycle = lambda: calls.append("sort_cycle")
    d._settings_group_cycle = lambda: calls.append("group_cycle")
    d._settings_review_channels = lambda: calls.append("review_channels")
    d._settings_review_channels_value = lambda: "none"
    d._settings_jira_credentials = lambda: calls.append("jira_credentials")
    d._settings_jira_credentials_value = lambda: "unset"
    d._settings_job_scope = lambda: calls.append("job_scope")
    d._settings_job_scope_value = lambda: "this project"
    d._settings_prompt_templates = lambda: calls.append("templates")
    d._settings_prompt_templates_value = lambda: "none"

    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        d._action_settings()
    return calls, d.consumed


def _typed(text):
    return [ord(c) for c in text]


def _downs_to(label, tab=None, hosted=False):
    """The Down presses that take the cursor from the first row to the row
    whose label starts with `label`, so a test names its row, not a count."""
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.panel_hosted = hosted
    sections = d._settings_sections(tab if tab is not None else dash.TAB_JOBS)
    labels = [row[0] for _, rows in sections for row in rows]
    hits = [i for i, text in enumerate(labels) if text.startswith(label)]
    assert len(hits) == 1, (label, hits)
    return [curses.KEY_DOWN] * hits[0]


def _drawn_text(d):
    return [c.args[2] for c in d.scr.addnstr.call_args_list if len(c.args) > 2]


def _frames(d):
    frames = []
    for t in _drawn_text(d):
        if t == " Settings":
            frames.append([])
        frames[-1].append(t)
    return frames


class FilterSettingsItemsTests(unittest.TestCase):
    SECTIONS = [
        ("General", [
            ("Username", lambda: None),
            ("Grouping modes in g cycle", lambda: None),
        ]),
        ("Model", [
            ("Claude Code model", lambda: None),
            ("Devin effort", lambda: None),
        ]),
        ("Jira", [
            ("Columns", lambda: None),
            ("Ghost TTL", lambda: None),
        ]),
    ]

    def _labels(self, query):
        return [(s, i[0]) for s, i in dash.filter_settings_items(self.SECTIONS, query)]

    def test_empty_query_returns_all_in_menu_order(self):
        for q in ("", "  "):
            self.assertEqual(self._labels(q), [
                ("General", "Username"),
                ("General", "Grouping modes in g cycle"),
                ("Model", "Claude Code model"),
                ("Model", "Devin effort"),
                ("Jira", "Columns"),
                ("Jira", "Ghost TTL"),
            ])

    def test_best_match_ranks_first(self):
        got = self._labels("model")
        self.assertEqual(got[0], ("Model", "Claude Code model"))
        self.assertIn(("General", "Grouping modes in g cycle"), got)
        self.assertGreater(got.index(("General", "Grouping modes in g cycle")), 0)

    def test_section_name_matches(self):
        self.assertEqual({s for s, _ in self._labels("jira")}, {"Jira"})
        self.assertEqual(len(self._labels("jira")), 2)

    def test_no_match(self):
        self.assertEqual(self._labels("zzzz"), [])


class SettingsFilterUiTests(unittest.TestCase):
    def test_filter_then_enter_runs_item_and_esc_clears_then_leaves(self):
        keys = _typed("model") + [10, 27, 27]
        calls, consumed = _run_settings(keys)
        self.assertEqual(calls, ["claude_model"])
        self.assertEqual(len(consumed), 8)

    def test_breadcrumb_drawn_only_when_filtering(self):
        _run_settings(_typed("model") + [27, 27])
        texts = _drawn_text(_run_settings.last)
        self.assertIn(" Model › ", texts)
        # the header appears only from the final empty-query repaint on
        _run_settings([27])
        texts = _drawn_text(_run_settings.last)
        self.assertIn("── Filters ──", texts)
        self.assertNotIn(" Model › ", texts)

    def test_filtered_frame_has_no_section_headers(self):
        _run_settings(_typed("model") + [27, 27])
        frames = _frames(_run_settings.last)
        self.assertEqual(len(frames), 7)
        self.assertIn("── Filters ──", frames[0])
        self.assertNotIn("── Filters ──", frames[5])
        self.assertIn(" > model", frames[5])
        self.assertIn("── Filters ──", frames[6])

    def test_q_after_typing_is_appended(self):
        calls, consumed = _run_settings(_typed("j") + [ord("q"), 27, 27])
        self.assertEqual(len(consumed), 4)
        self.assertIn(" > jq", _drawn_text(_run_settings.last))

    def test_enter_keeps_filter(self):
        calls, consumed = _run_settings(_typed("notify") + [10, 10, 27, 27],
                                        tab=dash.TAB_JIRA)
        self.assertEqual(calls, ["jira_notify", "jira_notify"])
        self.assertEqual(len(consumed), 10)

    def test_backspace_and_ctrl_u(self):
        _run_settings(_typed("jirx") + [127, 21, 27])
        frames = _frames(_run_settings.last)
        self.assertEqual(len(frames), 7)
        self.assertIn(" > jirx", frames[4])
        self.assertIn(" > jir", frames[5])
        self.assertIn(" > ", frames[6])
        self.assertIn(" Type to filter  ↑/↓=navigate  Enter=select  Esc/q=back", frames[6])
        self.assertIn(
            " ↑/↓=navigate  Enter=select  Backspace=edit  Ctrl-U=clear  Esc=clear filter",
            frames[4],
        )

    def test_no_match_message_and_enter_noop(self):
        calls, consumed = _run_settings(_typed("zzzz") + [10, 27, 27])
        self.assertEqual(calls, [])
        self.assertEqual(len(consumed), 7)
        self.assertIn(" No settings match", _drawn_text(_run_settings.last))


class SettingsMenuTests(unittest.TestCase):
    def test_short_terminal_scrolls_selected_item_into_view(self):
        # 20 rows: the menu is taller than the screen. Every highlighted row
        # must land above the footer, and the last item must be reachable.
        # On the Jira tab the Jira section leads, so the list is long.
        downs = [curses.KEY_DOWN] * 34
        _run_settings(downs + [27], size=(20, 100), tab=dash.TAB_JIRA)
        d = _run_settings.last
        highlighted = [
            (c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list
            if len(c.args) > 4 and c.args[4] == curses.A_REVERSE
        ]
        self.assertTrue(highlighted)
        self.assertTrue(all(y < 19 for y, _ in highlighted), highlighted)
        self.assertIn("Username", highlighted[-1][1])
        # scrolling back up brings the first item back on screen
        _run_settings(downs + [curses.KEY_UP] * 34 + [27], size=(20, 100), tab=dash.TAB_JIRA)
        d = _run_settings.last
        last_hl = [
            c.args[2] for c in d.scr.addnstr.call_args_list
            if len(c.args) > 4 and c.args[4] == curses.A_REVERSE
        ][-1]
        self.assertIn("Credentials", last_hl)

    def test_scrolling_up_to_a_first_row_shows_its_category(self):
        # 20 rows: End scrolls the top categories away. Home, and an Up that
        # lands on the first row of a category, bring that header back with it.
        def last_frame(keys):
            _run_settings(keys + [27], size=(20, 100))
            return _frames(_run_settings.last)[-1]

        self.assertNotIn("── Filters ──", last_frame([curses.KEY_END]))
        frame = last_frame([curses.KEY_END, curses.KEY_HOME])
        self.assertEqual(frame[3], "── Filters ──")
        ups = len(_downs_to("Username")) - len(_downs_to("Hide/show columns"))
        frame = last_frame([curses.KEY_END] + [curses.KEY_UP] * ups)
        self.assertEqual(frame[3], "── Columns & tags ──")
        self.assertEqual(frame[4], " Hide/show columns ")
        # one row further down the header is not held back: plain scrolling
        frame = last_frame([curses.KEY_END] + [curses.KEY_UP] * (ups - 1))
        self.assertEqual(frame[3], " Name column: given name / original prompt ")

    def test_escape_from_sub_screen_returns_to_settings_menu(self):
        calls, consumed = _run_settings(_downs_to("Customize tag colours") + [10, 27])
        self.assertEqual(calls, ["colours"])
        self.assertEqual(consumed[-2:], [10, 27])

    def test_can_open_several_items_before_leaving(self):
        keys = (_downs_to("Hide/show columns") + [10, curses.KEY_DOWN, curses.KEY_DOWN, 10,
                                                  curses.KEY_DOWN, 10, ord("q")])
        calls, consumed = _run_settings(keys)
        self.assertEqual(calls, ["columns", "colours", "icons"])
        self.assertEqual(len(consumed), len(keys))

    def test_end_and_home_jump_to_last_and_first(self):
        keys = [curses.KEY_END, 10, curses.KEY_HOME, 10, 27]
        calls, _ = _run_settings(keys)
        self.assertEqual(calls, ["username", "job_scope"])
        calls, _ = _run_settings(keys, tab=dash.TAB_JIRA)
        self.assertEqual(calls, ["username", "jira_credentials"])

    def test_shift_arrows_move_by_five_and_clamp(self):
        keys = [curses.KEY_SF, 10, curses.KEY_SR, 10, curses.KEY_SR, 10, 27]
        calls, _ = _run_settings(keys)
        self.assertEqual(calls, ["group_cycle", "job_scope", "job_scope"])
        calls, _ = _run_settings([curses.KEY_SF] * 10 + [10, 27], tab=dash.TAB_JIRA)
        self.assertEqual(calls, ["username"])

    def test_shift_arrow_escape_sequence_is_decoded(self):
        calls, _ = _run_settings([27, 10, ord("q")], esc="[1;2B")
        self.assertEqual(calls, ["group_cycle"])

    def test_page_down_and_up_move_one_screen(self):
        keys = [curses.KEY_NPAGE, 10, curses.KEY_PPAGE, 10, 27]
        calls, _ = _run_settings(keys, size=(20, 100))
        self.assertEqual(calls, ["icons", "job_scope"])
        calls, _ = _run_settings([curses.KEY_NPAGE] * 5 + [10, 27], size=(20, 100),
                                 tab=dash.TAB_JIRA)
        self.assertEqual(calls, ["username"])

    def test_paging_keys_with_filter_active(self):
        keys = _typed("jira") + [curses.KEY_END, 10, curses.KEY_HOME, 10, 27, 27]
        calls, _ = _run_settings(keys, tab=dash.TAB_JIRA)
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])

    def test_enter_on_first_item_toggles_the_job_scope(self):
        calls, _ = _run_settings([10, 27])
        self.assertEqual(calls, ["job_scope"])

    def test_username_is_the_last_row_on_the_jobs_tab(self):
        calls, _ = _run_settings([curses.KEY_END, 10, 27])
        self.assertEqual(calls, ["username"])

    def test_bare_escape_on_menu_leaves_settings(self):
        calls, consumed = _run_settings([27])
        self.assertEqual(calls, [])
        self.assertEqual(len(consumed), 1)

    def test_q_on_menu_leaves_settings(self):
        calls, _ = _run_settings([ord("q")])
        self.assertEqual(calls, [])

    def test_editor_mode_row_shows_current_value(self):
        """The editor-mode row shows vim/normal and updates after toggling."""
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d.tab = dash.TAB_JOBS
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d.pinned_group_modes = []
        d.pinned_sort_modes = []
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        state = {"mode": "normal"}
        d._settings_editor_mode_value = lambda: state["mode"]
        toggled = []

        def toggle():
            toggled.append(1)
            state["mode"] = "vim"

        d._settings_editor_mode = toggle
        keys = _downs_to("Editor mode") + [10, ord("q")]
        it = iter(keys)
        d._getch = lambda: next(it)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        self.assertEqual(toggled, [1])
        row = next(y for y, t in drawn if t.startswith(" Editor mode"))
        values = [t for y, t in drawn if y == row and t in ("normal", "vim")]
        # drawn once per repaint: every keypress repaints, the toggle repaints too
        self.assertEqual(values[0], "normal")
        self.assertEqual(values[-1], "vim")

    def test_open_new_jobs_row_toggles_and_persists(self):
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d.tab = dash.TAB_JOBS
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d.pinned_group_modes = []
        d.pinned_sort_modes = []
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        d._settings_editor_mode_value = lambda: "normal"
        keys = _downs_to("Open new jobs") + [10, ord("q")]
        it = iter(keys)
        d._getch = lambda: next(it)
        with tempfile.TemporaryDirectory() as tmp:
            prefs = Path(tmp) / "prefs.json"
            with mock.patch.object(dash, "DASH_PREFS_FILE", prefs), \
                    mock.patch.object(dash.curses, "color_pair", return_value=0):
                d._action_settings()
            self.assertTrue(json.loads(prefs.read_text())["open_new_jobs"])
        row = next(y for y, t in drawn if t.startswith(" Open new jobs"))
        values = [t for y, t in drawn if y == row and t in ("on", "off")]
        self.assertEqual(values[0], "off")
        self.assertEqual(values[-1], "on")
        self.assertTrue(d.open_new_jobs)

    def test_sections_are_drawn_as_headers_jobs_tab(self):
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (41, 100)
        d.tab = dash.TAB_JOBS
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        d._settings_editor_mode_value = lambda: "normal"
        d._getch = iter([ord("q")]).__next__
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        texts = [t for _, t in drawn]
        self.assertEqual([t for t in texts if t.startswith("── ")], [
            "── Filters ──", "── Sort & group ──", "── Columns & tags ──",
            "── Opening jobs ──", "── Prompt editor ──", "── Model ──",
            "── Stuck jobs ──", "── Account ──",
        ])
        # 41 rows: the whole Jobs-tab menu fits without scrolling
        self.assertIn(" Username (GitHub / Slack handle) ", texts)

    def test_sections_prs_tab_includes_prs(self):
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d.tab = dash.TAB_PRS
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        d._settings_editor_mode_value = lambda: "normal"
        d._settings_review_channels_value = lambda: "none"
        d._settings_slack_signin_value = lambda: "not signed in"
        d._getch = iter([ord("q")]).__next__
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        texts = [t for _, t in drawn]
        self.assertIn("── PRs ──", texts)
        self.assertNotIn("── Jira ──", texts)

    def test_sections_jira_tab_includes_jira(self):
        drawn = []
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d.tab = dash.TAB_JIRA
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((y, text))
        d._settings_editor_mode_value = lambda: "normal"
        d._getch = iter([ord("q")]).__next__
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_settings()
        texts = [t for _, t in drawn]
        self.assertIn("── Jira ──", texts)
        self.assertNotIn("── PRs ──", texts)


class SettingsSectionsTests(unittest.TestCase):
    """Which category each Settings row is in. A new row belongs in the
    category that says what it changes, and in this table."""

    JOBS = [
        ("Filters", [
            "Jobs shown: this project only / all projects (*)",
            "Filter: show only chain jobs",
            "Filter: show only queues",
            "Filter: show only grouped jobs",
        ]),
        ("Sort & group", [
            "Sort modes in s cycle",
            "Grouping modes in g cycle",
            "Cluster jobs by their group",
            "Flat view: show all jobs in a plain list",
        ]),
        ("Columns & tags", [
            "Hide/show columns",
            "Name column: given name / original prompt",
            "Customize tag colours",
            "Customize tag icons",
        ]),
        ("Opening jobs", [
            "Open new jobs as they launch (n / N / Ctrl-N / Ctrl-Alt-N / d)",
        ]),
        ("Prompt editor", [
            "Editor mode: vim keybindings in multiline prompts",
            "Manage prompt templates (Ctrl-T in the prompt editor)",
        ]),
        ("Model", [
            "Claude Code model",
            "Claude Code effort level",
            "Mode new Claude jobs start in",
            "Devin (off hides it and blocks new Devin sessions)",
            "Devin model",
        ]),
        ("Stuck jobs", [
            "Stop a hung background command by itself",
        ]),
        ("Account", [
            "Username (GitHub / Slack handle)",
        ]),
    ]

    @staticmethod
    def _sections(tab, hosted=False):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.panel_hosted = hosted
        return d._settings_sections(tab)

    def _labels(self, tab, hosted=False):
        return [(name, [row[0] for row in rows])
                for name, rows in self._sections(tab, hosted)]

    def test_jobs_tab_categories_and_their_rows(self):
        self.assertEqual(self._labels(dash.TAB_JOBS), self.JOBS)

    def test_side_panel_rows_are_under_opening_jobs_in_the_host(self):
        got = dict(self._labels(dash.TAB_JOBS, hosted=True))
        rows = got.pop("Opening jobs")
        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[0].startswith("Open jobs in: side panel / full screen"))
        self.assertTrue(rows[1].startswith("Open new jobs as they launch"))
        self.assertTrue(rows[2].startswith("Shift-Tab switches panels"))
        want = dict(self.JOBS)
        del want["Opening jobs"]
        self.assertEqual(got, want)

    def test_no_catch_all_category_and_no_row_listed_twice(self):
        for tab in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA):
            sections = self._sections(tab, hosted=True)
            names = [name for name, _ in sections]
            self.assertNotIn("General", names)
            self.assertEqual(len(names), len(set(names)))
            self.assertTrue(all(rows for _, rows in sections))
            handlers = [row[1] for _, rows in sections for row in rows]
            self.assertEqual(len(handlers), len(set(handlers)))
            for _, rows in sections:
                for row in rows:
                    self.assertIn(len(row), (2, 3), row)
                    self.assertTrue(all(callable(f) for f in row[1:]), row)

    def test_prs_and_jira_lead_on_their_own_tab_only(self):
        shared = [name for name, _ in self.JOBS]
        names = lambda tab: [name for name, _ in self._sections(tab)]
        self.assertEqual(names(dash.TAB_JOBS), shared)
        self.assertEqual(names(dash.TAB_PRS), ["PRs"] + shared)
        self.assertEqual(names(dash.TAB_JIRA), ["Jira"] + shared)
        self.assertEqual(names(dash.TAB_DOCKER), shared)

    def test_the_open_tabs_rows_are_on_screen_when_the_menu_opens(self):
        # 30 rows: before the tab's own category led, Jira began below the fold.
        _run_settings([27], size=(30, 100), tab=dash.TAB_JIRA)
        frame = _frames(_run_settings.last)[0]
        self.assertEqual(frame[3], "── Jira ──")
        jira = dict(self._labels(dash.TAB_JIRA))["Jira"]
        self.assertEqual(len(jira), 12)
        for label in jira:
            self.assertIn(f" {label} ", frame)

    def test_a_category_name_filters_to_its_rows(self):
        sections = self._sections(dash.TAB_JOBS)
        for query, name in (("filters", "Filters"), ("columns &", "Columns & tags"),
                            ("prompt editor", "Prompt editor"), ("account", "Account")):
            got = [(s, item[0]) for s, item in dash.filter_settings_items(sections, query)]
            want = [(name, label) for label in dict(self.JOBS)[name]]
            self.assertEqual(got[:len(want)], want, query)


class ReviewChannelsScreenTests(unittest.TestCase):
    CHANNELS = [
        {"name": "alpha", "id": "C1", "is_private": False},
        {"name": "beta", "id": "C2", "is_private": True},
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        self.env = Path(self.tmp.name) / ".env"
        self.cache_file = Path(self.tmp.name) / "channels.json"
        env_patch = mock.patch.dict(os.environ, {
            "SB_AGENTS_ENV_FILE": str(self.env),
            "SB_AGENTS_SLACK_CHANNELS_CACHE": str(self.cache_file),
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop("SB_AGENTS_REVIEW_CHANNELS", None)
        self.list_channels = mock.Mock(return_value=([dict(c) for c in self.CHANNELS], ""))
        self.token = mock.Mock(return_value=("tok", ""))
        for p in (
            mock.patch.object(dash, "enrich_channel_activity", mock.Mock(return_value=[])),
            mock.patch.object(dash, "_ensure_identity", return_value=""),
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs),
            mock.patch.object(dash, "slack_token", self.token),
            mock.patch.object(dash, "list_slack_channels", self.list_channels),
            mock.patch.object(dash, "load_review_store", return_value={"identity": {}}),
            mock.patch.object(dash.curses, "color_pair", return_value=0),
        ):
            p.start()
            self.addCleanup(p.stop)

    def _run(self, keys, prompt=None):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        self.drawn = []
        d._safe_addstr = lambda y, x, text, attr=0: self.drawn.append((y, text))
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d._getch = iter(keys).__next__
        d._fetch_prs = mock.Mock()
        d._input_prompt = mock.Mock(return_value=prompt)
        d._settings_slack_signin = mock.Mock(return_value=False)
        d._settings_review_channels()
        self._join_enrichment(d)
        return d

    def _join_enrichment(self, d):
        thread = getattr(d, "_channel_enrich_thread", None)
        if thread is not None:
            thread.join(5)

    def _saved(self):
        return json.loads(self.prefs.read_text())["review_channels"]

    def _drawn_has(self, text):
        return any(text in t for _, t in self.drawn)

    def test_toggle_saves_and_refetches(self):
        d = self._run([curses.KEY_DOWN, ord(" "), 27])
        self.assertEqual(self._saved(), ["beta"])
        d._fetch_prs.assert_called_once_with(announce=True)
        self.assertTrue(self._drawn_has("[✓] beta"))

    def test_filter_then_toggle_and_esc_clears_filter_first(self):
        d = self._run([ord("b"), ord("e"), 10, 27, 27])
        self.assertEqual(self._saved(), ["beta"])
        self.assertTrue(self._drawn_has("filter: be"))
        d._fetch_prs.assert_called_once_with(announce=True)

    def test_add_by_hand(self):
        d = self._run([ord("+"), 27], prompt="#C0999ABCDE")
        self.assertEqual(self._saved(), ["C0999ABCDE"])
        self.assertTrue(self._drawn_has("[✓] C0999ABCDE"))
        self.assertTrue(self._drawn_has("not in your Slack channel list"))
        d._fetch_prs.assert_called_once_with(announce=True)

    def test_env_seed_without_changes_writes_nothing(self):
        self.env.write_text("SB_AGENTS_REVIEW_CHANNELS=alpha\n")
        d = self._run([27])
        self.assertTrue(self._drawn_has("[✓] alpha"))
        self.assertFalse(self.prefs.exists())
        d._fetch_prs.assert_not_called()

    def test_untoggle(self):
        self.prefs.write_text(json.dumps({"review_channels": ["alpha", "beta"]}))
        self._run([ord(" "), 27])
        self.assertEqual(self._saved(), ["beta"])

    def test_no_token_shows_error(self):
        self.token.return_value = ("", dash.SLACK_NO_TOKEN)
        self._run([27])
        self.assertTrue(self._drawn_has("slack:"))
        self.assertTrue(self._drawn_has(dash.SLACK_NO_TOKEN))
        self.assertTrue(self._drawn_has("Enter=sign in"))
        self.assertTrue(self._drawn_has("Ctrl-L=sign in"))
        self.list_channels.assert_not_called()

    def test_no_token_enter_opens_signin(self):
        self.token.return_value = ("", dash.SLACK_NO_TOKEN)
        d = self._run([10, 27])
        d._settings_slack_signin.assert_called_once()
        self.list_channels.assert_not_called()

    def test_ctrl_l_opens_signin_even_with_rows(self):
        self.prefs.write_text(json.dumps({"review_channels": ["alpha"]}))
        self.token.return_value = ("", dash.SLACK_TOKEN_EXPIRED)
        d = self._run([12, 27])
        d._settings_slack_signin.assert_called_once()
        self.assertEqual(self._saved(), ["alpha"])

    def test_signin_success_refetches_directory(self):
        self.token.return_value = ("", dash.SLACK_NO_TOKEN)
        holder = {}

        def signin():
            holder["d"]._slack_channel_dir = None
            self.token.return_value = ("tok", "")
            return True

        d = dash.Dashboard.__new__(dash.Dashboard)
        holder["d"] = d
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        self.drawn = []
        d._safe_addstr = lambda y, x, text, attr=0: self.drawn.append((y, text))
        d._read_escape_seq = lambda: ""
        d.flash_msg = ""
        d._getch = iter([10, 27]).__next__
        d._fetch_prs = mock.Mock()
        d._input_prompt = mock.Mock(return_value=None)
        d._settings_slack_signin = mock.Mock(side_effect=signin)
        d._settings_review_channels()
        self._join_enrichment(d)
        self.list_channels.assert_called_once()
        self.assertTrue(self._drawn_has("[ ] alpha"))

    def _write_cache(self, channels):
        cache = dash.empty_channel_dir()
        cache.update(fetched_at=time.time() - 3600, user_id="U1", channels=channels)
        self.cache_file.write_text(json.dumps(cache))

    def _chan(self, name, cid, **extra):
        return {"name": name, "id": cid, "is_private": False, "created": None,
                "updated": None, "last_read": None, "own_last_ts": None, **extra}

    def _row_order(self):
        return [t.split("] ")[1].strip() for _, t in self.drawn if t.startswith(" [")]

    def test_cached_directory_is_not_refetched(self):
        self._write_cache([self._chan("alpha", "C1")])
        self._run([27])
        self.list_channels.assert_not_called()
        self.token.assert_not_called()
        self.assertTrue(self._drawn_has("[ ] alpha"))
        self.assertTrue(self._drawn_has("fetched 1h ago"))

    def test_first_fetch_saves_cache(self):
        self._run([27])
        saved = json.loads(self.cache_file.read_text())
        self.assertEqual([c["name"] for c in saved["channels"]], ["alpha", "beta"])
        self.assertIsNotNone(saved["fetched_at"])

    def test_ctrl_r_refetches_and_saves_cache(self):
        self._write_cache([self._chan("old", "C9")])
        self.list_channels.return_value = ([self._chan("fresh", "C7")], "")
        self._run([18, 27])
        self.list_channels.assert_called_once()
        saved = json.loads(self.cache_file.read_text())
        self.assertEqual([c["name"] for c in saved["channels"]], ["fresh"])
        self.assertTrue(self._drawn_has("[ ] fresh"))

    def test_fuzzy_filter(self):
        self._write_cache([self._chan("alpha", "C1"), self._chan("pro_devs", "C2")])
        self._run([ord("p"), ord("d"), ord("v"), 27, 27])
        start = self.drawn.index((1, " filter: pdv"))
        end = self.drawn.index((1, " filter: (type to filter)"), start)
        filtered = self.drawn[start:end]
        self.assertTrue(any("pro_devs" in t for _, t in filtered))
        self.assertFalse(any("alpha" in t for _, t in filtered))

    def test_tab_cycles_sort_and_persists(self):
        self._write_cache([
            self._chan("alpha", "C1", updated=100.0), self._chan("beta", "C2", updated=200.0),
        ])
        self._run([9, 27])
        self.assertEqual(self._row_order()[:2], ["beta", "alpha"])
        self.assertTrue(self._drawn_has("sort: activity (Tab)"))
        self.assertTrue(self._drawn_has("sort: name (Tab)"))
        self.assertEqual(self._row_order()[-2:], ["alpha", "beta"])
        self.assertEqual(json.loads(self.prefs.read_text())["review_channel_sort"], "name")

    def test_activity_note_drawn(self):
        self._write_cache([self._chan("alpha", "C1", own_last_ts=time.time() - 3 * 86400)])
        self._run([27])
        self.assertTrue(self._drawn_has("C1 · you 3d"))

    def test_enrichment_result_is_saved(self):
        def enrich(snapshot, token, user_id, progress=None):
            snapshot["channels"][0]["own_last_ts"] = 1234.0
            return []
        with mock.patch.object(dash, "load_review_store",
                               return_value={"identity": {"user_id": "U1"}}), \
                mock.patch.object(dash, "enrich_channel_activity", side_effect=enrich):
            self._run([27])
        saved = json.loads(self.cache_file.read_text())
        self.assertEqual(saved["channels"][0]["own_last_ts"], 1234.0)

    def test_stale_enrichment_does_not_resave_after_signin(self):
        def enrich(snapshot, token, user_id, progress=None):
            dash.clear_channel_dir()
            return []
        with mock.patch.object(dash, "load_review_store",
                               return_value={"identity": {"user_id": "U1"}}), \
                mock.patch.object(dash, "enrich_channel_activity", side_effect=enrich):
            self._run([27])
        self.assertFalse(self.cache_file.exists())

    def test_signin_success_clears_disk_cache(self):
        self._write_cache([self._chan("alpha", "C1")])
        with mock.patch.object(dash, "load_review_store", return_value={"identity": {}}), \
                mock.patch.object(dash, "save_review_store"):
            d = dash.Dashboard.__new__(dash.Dashboard)
            d._fuzzy_pick = mock.Mock(return_value=dash.SLACK_SIGNIN_CHOICES[0])
            d._slack_signin_claude = mock.Mock(return_value=True)
            d._fetch_prs = mock.Mock()
            self.assertTrue(d._settings_slack_signin())
        self.assertFalse(self.cache_file.exists())
        self.assertIsNone(d._slack_channel_dir)

    def test_value_text(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        self.prefs.write_text(json.dumps({"review_channels": ["alpha", "beta"]}))
        self.assertEqual(d._settings_review_channels_value(), "alpha, beta")
        self.prefs.write_text(json.dumps({"review_channels": []}))
        self.assertEqual(d._settings_review_channels_value(), "none")
        self.prefs.unlink()
        self.env.write_text("SB_AGENTS_REVIEW_CHANNELS=x\n")
        self.assertEqual(d._settings_review_channels_value(), "x (from .env)")


class SlackSigninTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        self.env = Path(self.tmp.name) / ".env"
        self.env.write_text("")
        self.saved_stores = []
        env_patch = mock.patch.dict(os.environ, {
            "SB_AGENTS_ENV_FILE": str(self.env),
            "SB_AGENTS_SLACK_CHANNELS_CACHE": str(Path(self.tmp.name) / "channels.json"),
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop("SLACK_USER_TOKEN", None)
        os.environ.pop("SB_AGENTS_REVIEW_CHANNELS", None)
        for p in (
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs),
            mock.patch.object(dash, "load_review_store",
                              return_value={"identity": {"user": "U1"}}),
            mock.patch.object(dash, "save_review_store",
                              side_effect=lambda s, *a, **k: self.saved_stores.append(s)),
            mock.patch.object(dash.curses, "color_pair", return_value=0),
        ):
            p.start()
            self.addCleanup(p.stop)
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d._fetch_prs = mock.Mock()
        d._slack_channel_dir = "stale"
        self.d = d

    def _claude_flow(self, run_effect=None, token=("tok", ""), channels=None,
                     returncode=0):
        d = self.d
        if channels is not None:
            self.prefs.write_text(json.dumps({"review_channels": channels}))
        d._fuzzy_pick = mock.Mock(return_value=dash.SLACK_SIGNIN_CHOICES[0])
        self.run = mock.Mock(side_effect=run_effect,
                             return_value=mock.Mock(returncode=returncode))
        self.input = mock.Mock(return_value="")
        self.token_mock = mock.Mock(return_value=token)
        with mock.patch.object(dash.shutil, "which", return_value="/usr/local/bin/claude"), \
                mock.patch.object(dash, "claude_slack_server_name",
                                  return_value="plugin:slack:slack"), \
                mock.patch.object(dash.subprocess, "run", self.run), \
                mock.patch.object(dash, "claude_code_slack_token", self.token_mock), \
                mock.patch.object(dash, "slack_whoami",
                                  return_value=("@sam (Example)", "")), \
                mock.patch.object(d, "_terminal_released", contextlib.nullcontext), \
                mock.patch("builtins.input", self.input), \
                mock.patch("builtins.print"):
            return d._settings_slack_signin()

    def test_claude_path_runs_login_and_verifies(self):
        ok = self._claude_flow(channels=["alpha"])
        self.assertTrue(ok)
        self.run.assert_called_once_with(
            ["claude", "mcp", "login", "plugin:slack:slack"],
            cwd=dash._helper.WORKSPACE_STR)
        self.assertIsNone(self.d._slack_channel_dir)
        self.assertIn("Signed in to Slack as @sam", self.d.flash_msg)
        self.d._fetch_prs.assert_called_once_with(announce=True)
        self.assertEqual(self.saved_stores[-1]["identity"], {})

    def test_claude_path_cancelled(self):
        ok = self._claude_flow(run_effect=KeyboardInterrupt, channels=["alpha"])
        self.assertFalse(ok)
        self.assertEqual(self.d.flash_msg, "Slack sign-in cancelled")
        self.token_mock.assert_not_called()
        self.d._fetch_prs.assert_not_called()

    def test_claude_path_nonzero_exit_waits_and_reports(self):
        ok = self._claude_flow(returncode=1, channels=["alpha"])
        self.assertFalse(ok)
        self.input.assert_called_once()
        self.assertEqual(
            self.d.flash_msg, "Slack sign-in failed (claude mcp login exited 1)")
        self.token_mock.assert_not_called()
        self.d._fetch_prs.assert_not_called()

    def test_claude_path_no_token_after_login(self):
        ok = self._claude_flow(token=("", dash.SLACK_NO_TOKEN))
        self.assertFalse(ok)
        self.assertIn("did not complete", self.d.flash_msg)

    def test_claude_missing_on_path(self):
        d = self.d
        d._fuzzy_pick = mock.Mock(return_value=dash.SLACK_SIGNIN_CHOICES[0])
        with mock.patch.object(dash.shutil, "which", return_value=None), \
                mock.patch.object(dash, "claude_slack_server_name",
                                  return_value="plugin:slack:slack"), \
                mock.patch.object(dash.subprocess, "run") as run:
            ok = d._settings_slack_signin()
        self.assertFalse(ok)
        run.assert_not_called()
        self.assertIn("claude not found", d.flash_msg)

    def test_token_path_saves_only_when_slack_accepts(self):
        d = self.d
        d._fuzzy_pick = mock.Mock(return_value=dash.SLACK_SIGNIN_CHOICES[1])
        d._input_prompt = mock.Mock(return_value="xoxp-abc")
        with mock.patch.object(dash, "open_in_logged_in_chrome", return_value="browser"):
            with mock.patch.object(dash, "slack_whoami", return_value=("", "invalid_auth")):
                self.assertFalse(d._settings_slack_signin())
            self.assertNotIn("SLACK_USER_TOKEN", self.env.read_text())
            self.assertIn("rejected", d.flash_msg)
            with mock.patch.object(dash, "slack_whoami",
                                   return_value=("@sam (Example)", "")):
                self.assertTrue(d._settings_slack_signin())
        self.assertIn("SLACK_USER_TOKEN=xoxp-abc", self.env.read_text())
        self.assertEqual(d._input_prompt.call_args.kwargs.get("mask"), True)

    def test_token_path_esc_cancels(self):
        d = self.d
        d._fuzzy_pick = mock.Mock(return_value=dash.SLACK_SIGNIN_CHOICES[1])
        d._input_prompt = mock.Mock(return_value=None)
        with mock.patch.object(dash, "open_in_logged_in_chrome", return_value="browser"):
            self.assertFalse(d._settings_slack_signin())
        self.assertNotIn("SLACK_USER_TOKEN", self.env.read_text())

    def test_value_is_cached_until_reset(self):
        d = self.d
        with mock.patch.object(dash, "slack_token_source", return_value="claude"):
            self.assertEqual(d._settings_slack_signin_value(), "Claude Code login")
        with mock.patch.object(dash, "slack_token_source", return_value=""):
            self.assertEqual(d._settings_slack_signin_value(), "Claude Code login")
            d._slack_signin_status = None
            self.assertEqual(d._settings_slack_signin_value(), "not signed in")


class GroupClusteringToggleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        p = mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs)
        p.start()
        self.addCleanup(p.stop)
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.sort_idx = 0
        d.group_idx = 0
        d.selected = {"j1"}
        d.zombie_mode = False
        d.flash_msg = ""
        d._rebuild_rows = mock.Mock()
        d._persist_view_mode = mock.Mock()
        d.group_clustering = True
        self.d = d

    def test_toggle_flips_persists_and_rebuilds(self):
        d = self.d
        self.assertEqual(d._settings_group_clustering_value(), "on")
        d._settings_group_clustering()
        self.assertFalse(d.group_clustering)
        self.assertEqual(d._settings_group_clustering_value(), "off")
        self.assertIs(json.loads(self.prefs.read_text())["group_clustering"], False)
        d._rebuild_rows.assert_called_once()
        self.assertEqual(d.selected, set())
        d._persist_view_mode.assert_not_called()

    def test_turning_clustering_on_resets_group_sort(self):
        d = self.d
        d.sort_idx = dash.SORT_MODES.index("group")
        d.group_idx = dash.GROUP_MODES.index("none")
        d.group_clustering = False
        d._settings_group_clustering()
        self.assertTrue(d.group_clustering)
        self.assertEqual(d.sort_idx, 0)
        d._persist_view_mode.assert_called_once()

    def test_turning_clustering_off_keeps_sort(self):
        d = self.d
        d.sort_idx = dash.SORT_MODES.index("group")
        d.group_idx = dash.GROUP_MODES.index("state")
        d._settings_group_clustering()
        self.assertFalse(d.group_clustering)
        self.assertEqual(d.sort_idx, dash.SORT_MODES.index("group"))
        d._persist_view_mode.assert_not_called()


class SortCycleSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        for p in (
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs),
        ):
            p.start()
            self.addCleanup(p.stop)

    def run_screen(self, keys, pinned=()):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 100)
        d._read_escape_seq = lambda: ""
        it = iter(keys)
        d._getch = lambda: next(it)
        d.pinned_sort_modes = list(pinned)
        d._settings_sort_cycle()
        return d

    def test_space_pins_mode_and_persists(self):
        d = self.run_screen([curses.KEY_DOWN, 10, 27])
        self.assertEqual(d.pinned_sort_modes, ["name"])
        self.assertEqual(json.loads(self.prefs.read_text())["pinned_sort_modes"], ["name"])

    def test_toggle_again_clears(self):
        d = self.run_screen([curses.KEY_DOWN, 10, 10, 27])
        self.assertEqual(d.pinned_sort_modes, [])
        self.assertEqual(json.loads(self.prefs.read_text())["pinned_sort_modes"], [])

    def test_value_summary(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.pinned_sort_modes = []
        self.assertEqual(d._settings_sort_cycle_value(), "all")
        d.pinned_sort_modes = ["age", "date"]
        self.assertEqual(d._settings_sort_cycle_value(), "age, date")


if __name__ == "__main__":
    unittest.main()
