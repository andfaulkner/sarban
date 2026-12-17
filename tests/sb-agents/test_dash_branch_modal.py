#!/usr/bin/env python3
"""Unit tests for the branch name on the Jobs title line and its modal.

Covers the focus stop (drawn after `🌿`, the arrow keys between it, the
folder name and the stuck chip / RAM above, Enter, a click, Esc, the
tooltip, and a title line with no branch on it) and the modal of
dash_branch.py. Branches tab: the cursor on the current branch, every
row reachable, `s` sort and its pref, `r` remotes and its pref, `/`
filter, `c` copy, Enter to switch (with the question when files are
changed or jobs are working), `m` merge (the refusals, the target picker
and its default, the confirm, every outcome), the mouse, the Tab switch
and the footer. Tags tab: the latest-tag header, `◆`, the cursor, `s`
and its pref, `/`, `c`, "No tags".

The modal tests patch the _branches data layer; RealRepo and RealMerge
switch, merge and read tags in temp git repos under $TMPDIR. Nothing
touches the workspace repo.

Run directly:  python3 tests/sb-agents/test_dash_branch_modal.py
"""

import curses
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

B = dash._branches
TAB, ENTER, ESC = 9, 10, 27
NOW = 1_800_000_000
LAST_TAB = len(dash.TABS) - 1


# ── The focus stop ──────────────────────────────────────────────────────────

def make():
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg, d.rows, d.cursor = "", [], 0
    d.zombie_mode, d.tab, d.searching = False, dash.TAB_JOBS, False
    d._action_branch_modal = mock.Mock()
    d._show_project_path = mock.Mock()
    d._action_stuck_list = mock.Mock()
    d._show_top_memory = mock.Mock()
    d._read_escape_seq = lambda: ""
    d._switch_tab = mock.Mock()
    return d


def on_screen(stuck=None, ram=(62, 86), awake=(137, 150), branch=(85, 100),
              ram_y=None):
    """As draw() leaves the Jobs tab: four tabs, the chip, RAM and Stay
    Awake on the tabs row; the folder and branch names on the line under
    it; a Models row with three buttons."""
    d = make()
    d._tab_spans = [(1 + i * 11, 10 + i * 11, t) for i, t in enumerate(dash.TABS)]
    d._stuck_span, d._ram_span, d._awake_span = stuck, ram, awake
    d._scope_span, d._branch_span = (64, 80), branch
    d._ram_y = dash.TABS_Y if ram_y is None else ram_y
    d._topbar_items = ((1, 20, "_action_pick_claude_model"),
                       (58, 70, "_action_pick_job_mode"),
                       (166, 169, "_global_menu"))
    d._view_items = ()
    return d


def focus(d):
    return (d._tab_focus, d._scope_focus, d._branch_focus, d._stuck_focus,
            d._ram_focus, d._awake_focus)


#            tab   folder branch stuck  ram    awake
FOLDER = (None, True, False, False, False, False)
BRANCH = (None, False, True, False, False, False)
STUCK = (None, False, False, True, False, False)
RAM = (None, False, False, False, True, False)
AWAKE = (None, False, False, False, False, True)


class FocusArrows(unittest.TestCase):
    def press(self, d, *keys):
        for k in keys:
            self.assertTrue(d._handle_key(k))

    def test_right_from_the_folder_is_the_branch(self):
        d = on_screen()
        d._scope_focus = True
        self.press(d, curses.KEY_RIGHT)
        self.assertEqual(focus(d), BRANCH)

    def test_right_from_the_branch_skips_the_line_above(self):
        d = on_screen(stuck=(60, 72), ram=(74, 98))
        d._branch_focus = True
        self.press(d, curses.KEY_RIGHT)
        self.assertEqual(focus(d), AWAKE)
        d = on_screen(awake=None)
        d._branch_focus = True
        self.press(d, curses.KEY_RIGHT)      # nothing else: round to the first tab
        self.assertEqual(focus(d), (0, False, False, False, False, False))

    def test_left_from_the_branch_is_the_folder_then_the_last_tab(self):
        d = on_screen()
        d._branch_focus = True
        self.press(d, curses.KEY_LEFT)
        self.assertEqual(focus(d), FOLDER)
        self.press(d, curses.KEY_LEFT)
        self.assertEqual(focus(d), (LAST_TAB, False, False, False, False, False))

    def test_up_goes_to_what_overlaps_each_most(self):
        d = on_screen(stuck=(60, 76), ram=(78, 102))
        d._branch_focus = True
        self.press(d, curses.KEY_UP)
        self.assertEqual(focus(d), RAM)
        d = on_screen(stuck=(60, 76), ram=(78, 102))
        d._scope_focus = True
        self.press(d, curses.KEY_UP)
        self.assertEqual(focus(d), STUCK)

    def test_up_with_nothing_above_is_the_current_tab(self):
        d = on_screen(ram=(140, 165), ram_y=dash.TABS_BASE_Y)
        d._branch_focus = True
        self.press(d, curses.KEY_UP)
        self.assertEqual(focus(d), (0, False, False, False, False, False))

    def test_down_comes_back_to_the_stop_overlapped_most(self):
        d = on_screen(ram=(84, 100))         # over the branch only
        d._ram_focus = True
        self.press(d, curses.KEY_DOWN)
        self.assertEqual(focus(d), BRANCH)
        d = on_screen(ram=(70, 90))          # folder 10 cells, branch 5
        d._ram_focus = True
        self.press(d, curses.KEY_DOWN)
        self.assertEqual(focus(d), FOLDER)
        d = on_screen(ram=(76, 99))          # folder 4 cells, branch 14
        d._ram_focus = True
        self.press(d, ord("j"))
        self.assertEqual(focus(d), BRANCH)

    def test_down_over_neither_is_the_models_row(self):
        d = on_screen(ram=(120, 136))
        d._ram_focus = True
        self.press(d, curses.KEY_DOWN)
        self.assertEqual(focus(d), (None, False, False, False, False, False))
        self.assertEqual(d._topbar_focus, 2)

    def test_down_from_the_branch_is_the_models_row(self):
        d = on_screen()
        d._branch_focus = True
        self.press(d, curses.KEY_DOWN)
        self.assertFalse(d._branch_focus)
        self.assertIsNotNone(d._topbar_focus)


class FocusUse(unittest.TestCase):
    def test_enter_and_space_open_the_modal_and_keep_the_focus(self):
        for key in (ENTER, curses.KEY_ENTER, ord(" ")):
            d = on_screen()
            d._branch_focus = True
            self.assertTrue(d._handle_key(key))
            d._action_branch_modal.assert_called_once_with()
            d._show_project_path.assert_not_called()
            self.assertTrue(d._branch_focus)

    def test_a_click_on_the_branch_opens_the_modal(self):
        d = on_screen()
        d._cog_span = d._restart_span = None
        d._on_mouse(90, dash.TABS_BASE_Y, curses.BUTTON1_CLICKED)
        d._action_branch_modal.assert_called_once_with()
        d._on_mouse(70, dash.TABS_BASE_Y, curses.BUTTON1_CLICKED)
        d._show_project_path.assert_called_once_with()
        d._on_mouse(100, dash.TABS_BASE_Y, curses.BUTTON1_CLICKED)  # just past it
        d._action_branch_modal.assert_called_once_with()

    def test_esc_and_q_leave_the_branch(self):
        for key in (ESC, ord("q")):
            d = on_screen()
            d._confirm_quit = mock.Mock()
            d._branch_focus = True
            self.assertTrue(d._handle_key(key))
            self.assertEqual(focus(d), (None,) + (False,) * 5)
            d._confirm_quit.assert_not_called()

    def test_a_click_elsewhere_drops_the_focus(self):
        d = on_screen()
        d._branch_focus = True
        d._clear_button_focus()
        self.assertFalse(d._branch_focus)

    def test_the_tooltip(self):
        d = on_screen()
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 180)
        d._branch_focus = True
        self.assertEqual(d._tooltip_text(),
                         "Git branch — Enter to switch branch, merge or see tags")
        self.assertEqual(d._tooltip_anchor(), (dash.TABS_BASE_Y, 85, 100))


class NoBranchDrawn(unittest.TestCase):
    def test_the_folder_keys_are_as_before(self):
        d = on_screen(branch=None)
        d._scope_focus = True
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(focus(d), AWAKE)
        d = on_screen(branch=None)
        d._scope_focus = True
        d._handle_key(curses.KEY_UP)
        self.assertEqual(focus(d), RAM)
        d._handle_key(curses.KEY_DOWN)
        self.assertEqual(focus(d), FOLDER)

    def test_the_tabs_row_has_no_branch_stop(self):
        d = on_screen(branch=None)
        flags = [b[0] for b in d._tabs_row_buttons()]
        self.assertNotIn("_branch_focus", flags)
        d._tab_focus = LAST_TAB
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(focus(d), FOLDER)


W, H = 160, 30


class DrawDash(dash.Dashboard):
    def __init__(self, branch="feat/login", w=W, scope_all=False):
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (H, w)
        self.expanded_names = set()
        self.hidden_columns = set()
        self.show_full_name = False
        self.rows = []
        self.cursor = self.scroll = 0
        self.selected = set()
        self.flash_msg = ""
        self.sort_idx = self.group_idx = 0
        self.searching = False
        self.search = ""
        self.tab = dash.TAB_JOBS
        self.zombie_mode = False
        self.total_jobs = 0
        self.project_dir = "/home/me/projects/app"
        self.job_scope = dash.JOB_SCOPE_ALL if scope_all else dash.JOB_SCOPE_PROJECT
        self._branch_cache = (1e18, branch)


def draw(d):
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_system_ram", return_value=""), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return [(c.args[0], c.args[1], c.args[2], c.args[4] if len(c.args) > 4 else 0)
            for c in d.scr.addnstr.call_args_list]


class Drawing(unittest.TestCase):
    def test_the_branch_name_is_drawn_underlined_and_its_span_set(self):
        d = DrawDash()
        calls = draw(d)
        self.assertIsNotNone(d._branch_span)
        x0, x1 = d._branch_span
        self.assertEqual(x1 - x0, len("feat/login"))
        hits = [c for c in calls if c[0] == dash.TABS_BASE_Y and c[2] == "feat/login"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][1], x0)
        self.assertTrue(hits[0][3] & curses.A_UNDERLINE)
        self.assertFalse(hits[0][3] & curses.A_BOLD)
        self.assertLess(d._scope_span[1], x0)

    def test_focused_it_is_bold(self):
        d = DrawDash()
        d._branch_focus = True
        calls = draw(d)
        hits = [c for c in calls if c[0] == dash.TABS_BASE_Y and c[2] == "feat/login"]
        self.assertTrue(hits[0][3] & curses.A_BOLD)
        self.assertTrue(d._branch_focus)

    def test_the_line_text_is_unchanged(self):
        d = DrawDash()
        calls = draw(d)
        line = [c for c in calls if c[0] == dash.TABS_BASE_Y and "jobs" in c[2]]
        self.assertIn("📂 projects/app ─ 🌿 feat/login", line[0][2])
        self.assertTrue(line[0][2].rstrip().endswith("─ 🌿 feat/login"))

    def test_no_branch_no_span_and_the_focus_is_dropped(self):
        for d in (DrawDash(branch=""), DrawDash(scope_all=True), DrawDash(w=60)):
            d._branch_focus = True
            draw(d)
            self.assertIsNone(d._branch_span)
            self.assertFalse(d._branch_focus)


# ── The modal ───────────────────────────────────────────────────────────────

def br(name, current=False, remote=False, commit=0, opened=0, created=0,
       author="Ann", subject="work", merged=None):
    return {"name": name, "short": name.split("/", 1)[1] if remote else name,
            "remote": remote, "current": current, "sha": "abc",
            "commit_at": NOW - commit, "opened_at": NOW - opened if opened else 0,
            "created_at": NOW - created if created else 0, "author": author,
            "subject": subject, "upstream": "", "merged": merged}


LOCAL = [
    br("main", current=True, commit=5000, opened=10, created=900000),
    br("feat/a", commit=100, opened=50, created=1000, merged=False),
    br("old-thing", commit=800000, created=700000, merged=True),
    br("zeta", commit=2000, created=5, merged=False),
]
REMOTE = LOCAL + [br("origin/main", remote=True, commit=5000, merged=True),
                  br("origin/wip", remote=True, commit=30, merged=False)]
MAIN_BASE = {"name": "main", "ref": "refs/heads/main"}

TAGS = [
    {"name": "v1.0", "at": NOW - 86400 * 30, "sha": "a", "subject": "first", "annotated": True},
    {"name": "v1.1", "at": NOW - 86400 * 2, "sha": "b", "subject": "second",
     "annotated": True},
    {"name": "alpha", "at": NOW - 3600, "sha": "c", "subject": "", "annotated": False},
]
LATEST = {"name": "v1.1", "distance": 3}


class Screen:
    """What _menu_frame's put wrote this frame: {y: [(x, text, attr)]}."""

    def __init__(self):
        self.frames = []

    def frame(self, rows=None, cols=None):
        self.frames.append({})
        cur = self.frames[-1]

        def put(y, x, text, attr=0):
            cur.setdefault(y, []).append((x, text, attr))
        return 26, 100, put

    def line(self, y, frame=-1):
        """Row `y` as text, each piece at its own x (gaps as spaces)."""
        out = ""
        for x, t, _a in sorted(self.frames[frame].get(y, []), key=lambda p: p[0]):
            out = out[:x].ljust(x) + t + out[x + dash.display_width(t):]
        return out

    def text(self, frame=-1):
        return "\n".join(self.line(y, frame) for y in sorted(self.frames[frame]))

    def cursor_name(self, frame=-1):
        for y, items in self.frames[frame].items():
            if y >= dash.BRANCH_LIST_TOP and any(
                    a & curses.A_REVERSE and k == 1 for k, (_x, _t, a) in enumerate(items)):
                return items[1][1].strip()
        return None


class ModalBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.prefs_file = Path(self.tmp.name) / "dash-prefs.json"
        self.branches = list(LOCAL)
        self.lists = []
        self.switched = []
        self.switch_result = None
        self.dirty = []
        patches = [
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs_file),
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(B, "is_repo", return_value=True),
            mock.patch.object(B, "list_branches", side_effect=self.list_branches),
            mock.patch.object(B, "merge_base", side_effect=lambda cwd: self.base),
            mock.patch.object(B, "pull_source", side_effect=lambda cwd, name: self.source),
            mock.patch.object(B, "dirty_files", side_effect=lambda cwd: list(self.dirty)),
            mock.patch.object(B, "switch_branch", side_effect=self.switch_branch),
            mock.patch.object(B, "current_branch",
                              side_effect=lambda cwd: next(
                                  (b["name"] for b in self.branches if b["current"]), "")),
            mock.patch.object(B, "default_branch", side_effect=self.default_branch),
            mock.patch.object(B, "list_tags", side_effect=lambda cwd: list(self.tags)),
            mock.patch.object(B, "latest_tag", side_effect=lambda cwd: self.latest),
        ]
        self.tags, self.latest = list(TAGS), dict(LATEST)
        self.base = dict(MAIN_BASE)
        self.source = None
        self.pull_branch = mock.Mock(side_effect=lambda cwd, name: dict(
            self.pull_result, branch=name))
        self.pull_result = {"ok": True, "message": "", "updated": True, "commits": 2}
        self.merge_into = mock.Mock(side_effect=lambda cwd, target: dict(
            self.merge_result, target=target))
        self.merge_result = {"ok": True, "stage": "done", "source": "feat/a",
                             "message": "", "fast_forward": True, "already": False}
        self.abort_merge = mock.Mock(return_value={"ok": True, "message": ""})
        patches += [mock.patch.object(B, "merge_into", self.merge_into),
                    mock.patch.object(B, "pull_branch", self.pull_branch),
                    mock.patch.object(B, "abort_merge", self.abort_merge)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def default_branch(self, cwd, branches=None):
        return "main"

    def list_branches(self, cwd, remotes=False):
        self.lists.append(remotes)
        return list(REMOTE if remotes else self.branches)

    def switch_branch(self, cwd, branch):
        self.switched.append(branch["name"] if isinstance(branch, dict) else branch)
        if self.switch_result is not None:
            return self.switch_result
        return {"ok": True, "branch": branch["short"], "message": ""}

    def dash(self, keys, mouse=()):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (30, 104)
        d.flash_msg = ""
        d.project_dir = "/repo"
        d.jobs, d.activity_map = [], {}
        d.job_scope = dash.JOB_SCOPE_PROJECT
        d._branch_cache = (99.0, "main")
        self.screen = Screen()
        d._menu_frame = self.screen.frame
        mouse_it = iter(mouse)
        d._menu_mouse = lambda: next(mouse_it)
        d._choice_dialog = mock.Mock(return_value="switch")
        d._show_text_modal = mock.Mock()
        it = iter(list(keys))
        self.left = it

        def getch():
            return next(it)
        d._getch = getch
        d._read_escape_seq = lambda: ""
        return d

    def run_modal(self, keys, mouse=(), **kw):
        d = self.dash(keys, mouse)
        for k, v in kw.items():
            setattr(d, k, v)
        d._action_branch_modal()
        return d

    def prefs(self):
        return json.loads(self.prefs_file.read_text()) if self.prefs_file.exists() else {}


class ModalOpen(ModalBase):
    def test_not_a_repo(self):
        with mock.patch.object(B, "is_repo", return_value=False):
            d = self.run_modal([])
        self.assertEqual(d.flash_msg, "Not a git repository")

    def test_it_opens_on_the_current_branch_with_the_title_and_footer(self):
        self.run_modal([-1, ESC])
        self.assertEqual(self.screen.cursor_name(), "main")
        title = self.screen.line(0)
        self.assertIn(" Git", title)
        self.assertIn("[Branches]", title)
        self.assertIn(" Tags ", title)
        self.assertIn("sort: last opened", title)
        self.assertIn("remotes: off", title)
        self.assertIn("4 branches", self.screen.line(2))
        foot = self.screen.line(25)
        self.assertTrue(foot.startswith(" Enter=switch"))
        self.assertIn("Esc=close", foot)
        self.assertEqual(self.lists, [False])

    def test_the_rows_mark_the_current_branch(self):
        self.run_modal([ESC])
        rows = [self.screen.line(y) for y in range(3, 7)]
        self.assertTrue(rows[0].startswith(" ● main"))
        self.assertTrue(rows[1].startswith("   feat/a"))
        for r in rows:
            self.assertEqual(dash.display_width(r), 100)

    def test_the_merged_column_and_its_base(self):
        self.run_modal([ESC])
        self.assertIn("4 branches  ·  merged into: main", self.screen.line(2))
        rows = {self.screen.line(y)[3:15].strip(): self.screen.line(y) for y in range(3, 7)}
        self.assertIn("  base  ", rows["main"])
        self.assertIn("  not merged  ", rows["feat/a"])
        self.assertRegex(rows["old-thing"], r"  merged {6}")
        # feat/a, under no cursor: "not merged" is dim like the age.
        attr = next(a for _x, t, a in self.screen.frames[-1][4] if t.strip() == "not merged")
        self.assertTrue(attr & curses.A_DIM)

    def test_no_base_no_merged_column(self):
        self.base = None
        self.run_modal([ESC])
        self.assertIn("no main or master: merged not shown", self.screen.line(2))
        text = "\n".join(self.screen.line(y) for y in range(3, 7))
        self.assertNotIn("merged", text)
        self.assertNotIn("base", text)

    def test_p_pulls_main_and_reads_the_list_again(self):
        d = self.run_modal([ord("p"), ESC])
        self.pull_branch.assert_called_once_with("/repo", "main")
        self.assertIn("Pulled main: 2 new commits", self.screen.line(2))
        self.assertIn("Pulling main…", self.screen.text(-2))
        self.assertEqual(self.lists, [False, False])
        d._choice_dialog.assert_not_called()      # no jobs working
        self.assertIn("p=pull main", self.screen.line(25))

    def test_p_says_up_to_date(self):
        self.pull_result = {"ok": True, "message": "", "updated": False, "commits": 0}
        self.run_modal([ord("p"), ESC])
        self.assertIn("main is already up to date", self.screen.line(2))

    def test_p_with_no_base(self):
        self.base = None
        self.run_modal([ord("p"), ESC])
        self.pull_branch.assert_not_called()
        self.assertIn("No main or master to pull", self.screen.line(2))
        self.assertNotIn("p=pull", self.screen.line(25))

    def test_p_asks_when_main_is_checked_out_and_jobs_work(self):
        d = self.dash([ord("p"), ESC])
        d._branch_working_jobs = lambda: 1
        d._choice_dialog = mock.Mock(return_value="cancel")
        d._action_branch_modal()
        title, lines, choices = d._choice_dialog.call_args.args
        self.assertEqual(title, "Pull main?")
        self.assertIn("1 job in this folder is working", lines[0])
        self.assertEqual(d._choice_dialog.call_args.kwargs["default"], 1)
        self.pull_branch.assert_not_called()

    def test_a_failed_pull_shows_git(self):
        self.pull_result = {"ok": False, "message": "! [rejected] (non-fast-forward)"}
        d = self.run_modal([ord("p"), ESC])
        title, rows = d._show_text_modal.call_args.args
        self.assertEqual(title, "Could not pull main")
        self.assertIn("non-fast-forward", rows[0][1])

    def test_p_does_nothing_on_tags(self):
        self.run_modal([9, ord("p"), ESC])
        self.pull_branch.assert_not_called()

    def test_q_closes(self):
        self.run_modal([ord("q"), ord("x")])
        self.assertEqual(next(self.left), ord("x"))



class ModalSwitch(ModalBase):
    def test_enter_on_another_branch_switches_and_closes(self):
        d = self.run_modal([curses.KEY_DOWN, ENTER, ord("x")])
        self.assertEqual(self.switched, ["feat/a"])
        self.assertEqual(d.flash_msg, "Switched to feat/a")
        self.assertEqual(d._branch_cache, (0.0, ""))
        self.assertEqual(next(self.left), ord("x"))
        d._choice_dialog.assert_not_called()

    def test_enter_on_the_current_branch_says_so(self):
        self.run_modal([ENTER, ESC])
        self.assertEqual(self.switched, [])
        self.assertIn("Already on main", self.screen.line(2))

    def test_changed_files_ask_first(self):
        self.dirty = ["a.py", "b.py"]
        d = self.run_modal([ord("j"), ENTER])
        args = d._choice_dialog.call_args
        self.assertEqual(args.args[0], "Switch to feat/a?")
        self.assertIn("2 tracked files with uncommitted changes.", args.args[1])
        self.assertEqual(args.kwargs["default"], 0)
        self.assertEqual(self.switched, ["feat/a"])

    def test_working_jobs_ask_with_cancel_first_and_cancel_stays(self):
        d = self.dash([ord("j"), ENTER, ESC])
        d._branch_working_jobs = lambda: 3
        d._choice_dialog.return_value = "cancel"
        d._action_branch_modal()
        args = d._choice_dialog.call_args
        self.assertIn("3 jobs in this folder are working.", args.args[1])
        self.assertEqual(args.kwargs["default"], 1)
        self.assertEqual(self.switched, [])
        d2 = self.dash([ord("j"), ENTER, ESC])
        d2._branch_working_jobs = lambda: 1
        d2._choice_dialog.return_value = None      # Esc in the dialog
        d2._action_branch_modal()
        self.assertEqual(self.switched, [])

    def test_a_failed_switch_shows_git_and_stays(self):
        self.switch_result = {"ok": False, "branch": "feat/a",
                              "message": "error: Your local changes would be overwritten"}
        d = self.run_modal([ord("j"), ENTER, ESC])
        d._show_text_modal.assert_called_once()
        title, sections = d._show_text_modal.call_args.args
        self.assertEqual(title, "Could not switch to feat/a")
        self.assertIn("would be overwritten", sections[0][1])
        self.assertEqual(d.flash_msg, "")
        self.assertIn("Switching to feat/a…", self.screen.text(-2))

    def test_working_jobs_are_counted_by_their_shown_state(self):
        d = self.dash([])
        d.jobs = [{"_id": "a", "state": "done", "cwd": "/repo"},
                  {"_id": "b", "state": "idle", "cwd": "/repo"},
                  {"_id": "c", "state": "working", "cwd": "/elsewhere"}]
        d.activity_map = {"b": {"level": dash._helper.ACTIVITY_ACTIVE}}
        with mock.patch.object(d, "_scoped_jobs", return_value=d.jobs[:2]):
            self.assertEqual(d._branch_working_jobs(), 1)


class ModalSortRemotes(ModalBase):
    def test_s_cycles_the_sorts_and_saves_the_pref(self):
        self.run_modal([ord("s"), ESC])
        self.assertIn("sort: date created", self.screen.line(0))
        self.assertEqual(self.prefs()["branch_sort"], "created")
        self.assertEqual(self.screen.line(3).split()[0], "zeta")   # created 5s ago
        self.run_modal([ord("s"), ESC])
        self.assertEqual(self.prefs()["branch_sort"], "name")
        self.assertIn("sort: alphabetical", self.screen.line(0))
        self.run_modal([ord("s"), ESC])
        self.assertEqual(self.prefs()["branch_sort"], "opened")

    def test_the_sort_opens_from_the_pref_and_the_cursor_stays(self):
        self.prefs_file.write_text(json.dumps({"branch_sort": "name"}))
        self.run_modal([ESC])
        names = [self.screen.line(y).split()[0] for y in range(3, 7)]
        self.assertEqual(names, ["feat/a", "●", "old-thing", "zeta"])
        self.assertEqual(self.screen.cursor_name(), "main")
        self.run_modal([ord("j"), ord("s"), ENTER])   # on old-thing, re-sort
        self.assertEqual(self.switched, ["old-thing"])

    def test_a_bad_pref_falls_back(self):
        self.assertEqual(dash.branch_prefs({"branch_sort": "x"}), ("opened", False))
        self.assertEqual(dash.branch_prefs(None), ("opened", False))

    def test_r_shows_remote_branches_and_saves_the_pref(self):
        self.run_modal([ord("j"), ord("r"), ENTER])
        self.assertEqual(self.lists, [False, True])
        self.assertTrue(self.prefs()["branch_show_remotes"])
        self.assertEqual(self.switched, ["feat/a"])    # cursor stayed on it
        self.assertIn("remotes: on", self.screen.text(-2))
        self.assertIn("6 branches", self.screen.text(-2))

    def test_remotes_open_from_the_pref(self):
        self.prefs_file.write_text(json.dumps({"branch_show_remotes": True}))
        self.run_modal([ESC])
        self.assertEqual(self.lists, [True])
        self.assertIn("origin/wip", self.screen.text())


class ModalFilterCopy(ModalBase):
    def test_filter_narrows_and_enter_ends_typing(self):
        keys = [ord("/"), ord("o"), ord("l"), ord("d"), ENTER, ENTER]
        self.run_modal(keys)
        self.assertEqual(self.switched, ["old-thing"])

    def test_filter_shows_the_count_and_typing_keys_are_text(self):
        self.run_modal([ord("/"), ord("z"), ord("q"), ESC, ESC])
        self.assertTrue(any("/zq" in f.get(2, [(0, "", 0)])[0][1]
                            for f in self.screen.frames))
        self.assertIn("No branch matches", self.screen.text(-2))
        self.assertEqual(self.switched, [])

    def test_backspace_and_esc_clears_then_closes(self):
        keys = [ord("/"), ord("z"), ord("x"), 127, ENTER, ESC, ord("x")]
        self.run_modal(keys + [ESC])
        self.assertTrue(any("1 of 4" in self.screen.line(2, i)
                            for i in range(len(self.screen.frames))))
        self.assertIn("4 branches", self.screen.line(2))   # cleared by the first Esc

    def test_c_copies_the_name(self):
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            self.run_modal([ord("j"), ord("c"), ESC])
        cp.assert_called_once_with("feat/a")
        self.assertIn("Copied feat/a", self.screen.line(2))


class ModalMovement(ModalBase):
    def setUp(self):
        super().setUp()
        self.branches = [br("main", current=True, commit=1)] + [
            br(f"b{i:03d}", commit=10 + i) for i in range(150)]

    def test_end_reaches_the_last_branch(self):
        self.run_modal([curses.KEY_END, ENTER])
        self.assertEqual(self.switched, ["b149"])

    def test_pages_and_home(self):
        self.run_modal([curses.KEY_NPAGE, curses.KEY_NPAGE, curses.KEY_UP, ENTER])
        list_h = 26 - dash.BRANCH_LIST_TOP - 2
        self.assertEqual(self.switched, [f"b{2 * list_h - 2:03d}"])
        self.run_modal([curses.KEY_END, curses.KEY_PPAGE, curses.KEY_HOME, ord("j"), ENTER])
        self.assertEqual(self.switched[-1], "b000")

    def test_every_row_by_down(self):
        self.run_modal([curses.KEY_DOWN] * 160 + [ENTER])
        self.assertEqual(self.switched, ["b149"])
        self.assertEqual(self.screen.cursor_name(-2), "b149")


class ModalMouse(ModalBase):
    def test_a_click_moves_and_a_double_click_switches(self):
        mouse = [(0, 5, dash.BRANCH_LIST_TOP + 2, 0, curses.BUTTON1_CLICKED),
                 (0, 5, dash.BRANCH_LIST_TOP + 1, 0, curses.BUTTON1_DOUBLE_CLICKED)]
        self.run_modal([curses.KEY_MOUSE, ESC], mouse=mouse[:1])
        self.assertEqual(self.switched, [])
        self.assertEqual(self.screen.cursor_name(), "zeta")
        self.run_modal([curses.KEY_MOUSE, curses.KEY_MOUSE], mouse=mouse)
        self.assertEqual(self.switched, ["feat/a"])

    def test_wheel(self):
        mouse = [(0, 5, 5, 0, curses.REPORT_MOUSE_POSITION),
                 (0, 5, 5, 0, curses.BUTTON4_PRESSED)]
        with mock.patch.object(dash.Dashboard, "_is_wheel_down",
                               side_effect=lambda b: b == curses.REPORT_MOUSE_POSITION):
            self.run_modal([curses.KEY_MOUSE, curses.KEY_MOUSE, ord("j"), ENTER],
                           mouse=mouse)
        self.assertEqual(self.switched, ["feat/a"])   # down 3, up 3, then j

    def test_clicks_on_the_title_switch_sort_and_remotes(self):
        self.run_modal([ESC])
        title = self.screen.line(0)
        x_tags = title.index(" Tags ") + 1
        x_sort = title.index("sort:")
        x_rem = title.index("remotes:")
        mouse = [(0, x_rem, 0, 0, curses.BUTTON1_CLICKED),   # before sort moves it
                 (0, x_sort, 0, 0, curses.BUTTON1_CLICKED),
                 (0, x_tags, 0, 0, curses.BUTTON1_CLICKED)]
        self.run_modal([curses.KEY_MOUSE] * 3 + [ESC], mouse=mouse)
        self.assertEqual(self.prefs(), {"branch_sort": "created",
                                        "branch_show_remotes": True})
        self.assertIn("[Tags]", self.screen.line(0))


class ModalTabs(ModalBase):
    def test_tab_flips_to_tags_and_back(self):
        self.run_modal([TAB, ENTER, ord("r"), ord("m"), curses.KEY_BTAB, ord("j"), ENTER])
        texts = [Screen.text(self.screen, i) for i in range(len(self.screen.frames))]
        tags_frame = texts[1]
        self.assertIn("[Tags]", tags_frame)
        self.assertIn("sort: newest", tags_frame.splitlines()[0])
        self.assertNotIn("remotes:", tags_frame.splitlines()[0])
        self.assertIn("Tab=branches", tags_frame)
        self.assertEqual(self.prefs(), {})                # r did nothing there
        self.assertEqual(self.lists, [False])
        self.merge_into.assert_not_called()               # nor m
        self.assertIn("[Branches]", texts[-1])
        self.assertEqual(self.switched, ["feat/a"])       # j and Enter after Shift-Tab

    def test_shift_tab_as_an_escape_sequence(self):
        d = self.dash([TAB, ESC, ESC])
        seqs = iter(["[Z", ""])
        d._read_escape_seq = lambda: next(seqs)
        d._action_branch_modal()
        self.assertIn("[Branches]", self.screen.line(0, -1))


def on_feat_a():
    """LOCAL with feat/a as the current branch."""
    return [dict(b, current=b["name"] == "feat/a") for b in LOCAL]


def pick_start():
    """A _fuzzy_pick stand-in that picks the entry its cursor opens on."""
    return mock.Mock(side_effect=lambda *a, **k: k.get("start"))


class ModalMerge(ModalBase):
    def setUp(self):
        super().setUp()
        self.branches = on_feat_a()

    def merge(self, keys=(ord("m"), ord("x")), picks=("merge",), pick=None, **kw):
        d = self.dash(list(keys))
        d._fuzzy_pick = pick or pick_start()
        d._choice_dialog = mock.Mock(side_effect=list(picks))
        for k, v in kw.items():
            setattr(d, k, v)
        d._action_branch_modal()
        return d

    def test_the_picker_lists_other_local_branches_and_starts_on_main(self):
        self.prefs_file.write_text(json.dumps({"branch_show_remotes": True}))
        d = self.merge()
        args, kw = d._fuzzy_pick.call_args
        self.assertEqual(args[0], "Merge feat/a into…")
        names = [b["name"] for b in args[1]]
        self.assertEqual(names, ["main", "zeta", "old-thing"])   # list order, local only
        self.assertEqual(kw["start"]["name"], "main")
        self.assertIs(kw["start"], args[1][0])
        self.assertEqual(args[3](args[1][1]), "zeta")             # haystack is the name
        label = args[2](args[1][0])
        self.assertEqual(label[0][0], "main")
        self.assertIn("default", label[1][0])

    def test_the_picker_footer_names_the_merge_keys_not_the_default_link_hint(self):
        # Found by the end-to-end run: the picker's default footer says
        # "Enter=toggle link", which is wrong for a target picker.
        d = self.merge()
        footer = d._fuzzy_pick.call_args.kwargs.get("footer") or ""
        self.assertIn("Enter=merge into", footer)
        self.assertIn("Esc=cancel", footer)
        self.assertNotIn("link", footer)

    def test_on_main_the_picker_starts_on_the_branch_under_the_cursor(self):
        self.branches = list(LOCAL)
        d = self.merge(keys=[ord("j"), ord("j"), ord("m"), ord("x")])
        self.assertEqual(d._fuzzy_pick.call_args.kwargs["start"]["name"], "zeta")
        self.merge_into.assert_called_once_with("/repo", "zeta")

    def test_confirm_then_done_closes_and_flashes(self):
        d = self.merge()
        title, lines, choices = d._choice_dialog.call_args.args
        self.assertEqual(title, "Merge feat/a into main?")
        self.assertEqual(lines, ["Then main is checked out. Nothing is pushed."])
        self.assertEqual([c[0] for c in choices], ["merge", "cancel"])
        self.assertEqual(d._choice_dialog.call_args.kwargs["default"], 0)
        self.merge_into.assert_called_once_with("/repo", "main")
        self.assertEqual(d.flash_msg, "Merged feat/a into main (fast-forward); now on main")
        self.assertEqual(d._branch_cache, (0.0, ""))
        self.assertEqual(next(self.left), ord("x"))               # the modal closed
        self.assertIn("Merging feat/a into main…", self.screen.text())

    def test_with_a_remote_it_asks_whether_to_pull_first(self):
        self.source = ("origin", "main")
        d = self.merge(picks=["pull"])
        title, lines, choices = d._choice_dialog.call_args.args
        self.assertEqual(title, "Merge feat/a into main?")
        self.assertEqual(lines[0], "Pull main from origin/main first?")
        self.assertEqual([c[0] for c in choices], ["pull", "merge", "cancel"])
        self.assertEqual(d._choice_dialog.call_args.kwargs["default"], 0)
        self.pull_branch.assert_called_once_with("/repo", "main")
        self.merge_into.assert_called_once_with("/repo", "main")
        self.assertEqual(d.flash_msg, "Merged feat/a into main (fast-forward); now on main"
                                      " (Pulled main: 2 new commits)")
        self.assertIn("Pulling main…", self.screen.text(-2))

    def test_merge_without_pulling(self):
        self.source = ("origin", "main")
        self.merge(picks=["merge"])
        self.pull_branch.assert_not_called()
        self.merge_into.assert_called_once_with("/repo", "main")

    def test_a_failed_pull_merges_nothing(self):
        self.source = ("origin", "main")
        self.pull_result = {"ok": False, "message": "fatal: no network"}
        d = self.merge(keys=[ord("m"), ESC], picks=["pull"])
        self.merge_into.assert_not_called()
        title, rows = d._show_text_modal.call_args.args
        self.assertEqual(title, "Could not pull main")
        self.assertIn("fatal: no network", rows[0][1])
        self.assertIn("Nothing was merged", rows[1][1])

    def test_working_jobs_make_cancel_the_default_with_three_choices(self):
        self.source = ("origin", "main")
        d = self.merge(keys=[ord("m"), ESC], picks=["cancel"],
                       _branch_working_jobs=lambda: 1)
        self.assertEqual(d._choice_dialog.call_args.kwargs["default"], 2)
        self.pull_branch.assert_not_called()
        self.merge_into.assert_not_called()

    def test_working_jobs_are_named_and_cancel_is_the_default(self):
        d = self.merge(keys=[ord("m"), ESC], picks=["cancel"],
                       _branch_working_jobs=lambda: 2)
        lines = d._choice_dialog.call_args.args[1]
        self.assertIn("2 jobs in this folder are working", lines[1])
        self.assertEqual(d._choice_dialog.call_args.kwargs["default"], 1)
        self.merge_into.assert_not_called()

    def test_esc_in_the_picker_or_the_confirm_does_nothing(self):
        d = self.merge(keys=[ord("m"), ESC], pick=mock.Mock(return_value=None))
        d._choice_dialog.assert_not_called()
        self.merge(keys=[ord("m"), ESC], picks=[None])
        self.merge_into.assert_not_called()

    def test_detached_head_is_refused(self):
        self.branches = [dict(b, current=False) for b in LOCAL]
        d = self.merge(keys=[ord("m"), ESC], picks=["ok"])
        title, lines = d._choice_dialog.call_args.args[:2]
        self.assertEqual(title, "Cannot merge")
        self.assertIn("Not on a branch (detached HEAD).", lines)
        d._fuzzy_pick.assert_not_called()
        self.merge_into.assert_not_called()

    def test_changed_files_are_refused(self):
        self.dirty = ["a.py", "b.py"]
        d = self.merge(keys=[ord("m"), ESC], picks=["ok"])
        lines = d._choice_dialog.call_args.args[1]
        self.assertEqual(lines[0], "2 tracked files have uncommitted changes.")
        d._fuzzy_pick.assert_not_called()

    def test_no_other_local_branch(self):
        self.branches = [br("main", current=True)]
        d = self.merge(keys=[ord("m"), ESC])
        d._fuzzy_pick.assert_not_called()
        self.assertIn("No other local branch to merge into", self.screen.line(2))

    def test_already_up_to_date(self):
        self.merge_result.update(fast_forward=False, already=True)
        d = self.merge()
        self.assertEqual(d.flash_msg,
                         "Merged feat/a into main (already up to date); now on main")

    def test_conflict_abort_is_the_default(self):
        self.merge_result = {"ok": False, "stage": "conflict", "source": "feat/a",
                             "message": "CONFLICT", "conflicts": [f"f{i}" for i in range(7)]}
        d = self.merge(picks=["merge", "abort"])
        title, lines, choices = d._choice_dialog.call_args.args
        self.assertEqual(title, "Merge conflict")
        self.assertIn("in 7 files:", lines[0])
        self.assertIn("  f0", lines)
        self.assertNotIn("  f5", lines)
        self.assertEqual(lines[-1], "  … and 2 more")
        self.assertEqual(choices[0][2], "Abort the merge and go back to feat/a")
        self.assertIn("now on main, merge in progress", choices[1][2])
        self.assertEqual(d._choice_dialog.call_args.kwargs["default"], 0)
        self.abort_merge.assert_called_once_with("/repo", "feat/a")
        self.assertEqual(d.flash_msg, "Merge aborted; back on feat/a")
        self.assertEqual(d._branch_cache, (0.0, ""))
        self.assertEqual(next(self.left), ord("x"))

    def test_conflict_esc_aborts_and_leave_does_not(self):
        self.merge_result = {"ok": False, "stage": "conflict", "source": "feat/a",
                             "message": "CONFLICT", "conflicts": ["a.py"]}
        self.merge(picks=["merge", None])
        self.abort_merge.assert_called_once()
        self.abort_merge.reset_mock()
        d = self.merge(picks=["merge", "leave"])
        self.abort_merge.assert_not_called()
        self.assertEqual(d.flash_msg,
                         "Merge in progress on main: resolve the conflicts, then commit")

    def test_a_failed_abort_shows_git(self):
        self.merge_result = {"ok": False, "stage": "conflict", "source": "feat/a",
                             "message": "CONFLICT", "conflicts": []}
        self.abort_merge.return_value = {"ok": False, "message": "fatal: nope"}
        d = self.merge(picks=["merge", "abort"])
        d._show_text_modal.assert_called_once()
        self.assertIn("fatal: nope", d._show_text_modal.call_args.args[1][0][1])
        self.assertIn("Could not abort", d.flash_msg)

    def test_refused_switch_and_merge_show_the_message_and_stay(self):
        for stage in ("refused", "switch", "merge"):
            self.lists = []
            self.merge_result = {"ok": False, "stage": stage, "source": "feat/a",
                                 "message": f"{stage} said no"}
            d = self.merge(keys=[ord("m"), ESC, ord("x")])
            title, sections = d._show_text_modal.call_args.args
            self.assertEqual(title, "Could not merge feat/a into main")
            self.assertEqual(sections[0][1], f"{stage} said no")
            self.assertEqual(sections[1][1], "The repo is on feat/a.")
            self.assertEqual(d.flash_msg, "")
            self.assertEqual(self.lists, [False, False])           # re-read after it
            self.assertEqual(next(self.left), ord("x"))            # Esc closed, not m


class ModalTags(ModalBase):
    def test_the_tags_tab_header_rows_and_cursor(self):
        self.run_modal([TAB, ESC])
        self.assertEqual(self.screen.line(2), " Latest tag in history: v1.1"
                                              " (3 commits before HEAD)")
        self.assertIn("3 tags", self.screen.line(3))
        rows = [self.screen.line(y) for y in range(4, 7)]
        self.assertTrue(rows[0].startswith("   alpha"))          # newest first
        self.assertTrue(rows[1].startswith(" ◆ v1.1"))
        self.assertTrue(rows[2].startswith("   v1.0"))
        self.assertEqual(self.screen.cursor_name(), "v1.1")
        for r in rows:
            self.assertEqual(dash.display_width(r), 100)
        self.assertIn("s=sort  Tab=branches  /=filter  c=copy  Esc=close",
                      self.screen.line(25))

    def test_tags_are_read_only_when_the_tab_opens(self):
        with mock.patch.object(B, "list_tags", return_value=[]) as lt:
            self.run_modal([ESC])
            lt.assert_not_called()
            self.run_modal([TAB, TAB, TAB, ESC])
            lt.assert_called_once()

    def test_s_cycles_the_tag_sort_and_saves_it(self):
        self.run_modal([TAB, ord("s"), ESC])
        self.assertEqual(self.prefs(), {"branch_tag_sort": "name"})
        self.assertIn("sort: alphabetical", self.screen.line(0))
        names = [self.screen.line(y).split()[0] for y in range(4, 7)]
        self.assertEqual(names, ["alpha", "v1.0", "◆"])
        self.assertEqual(self.screen.cursor_name(), "v1.1")        # stayed on it
        self.run_modal([TAB, ESC])                                 # opens from the pref
        self.assertIn("sort: alphabetical", self.screen.line(0))
        self.run_modal([TAB, ord("s"), ESC])
        self.assertEqual(self.prefs(), {"branch_tag_sort": "newest"})
        self.assertEqual(dash.branch_tag_pref({"branch_tag_sort": "x"}), "newest")

    def test_filter_and_copy(self):
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            self.run_modal([TAB, ord("/"), ord("1"), ord("0"), ENTER, ord("c"), ESC, ESC])
        cp.assert_called_once_with("v1.0")
        self.assertTrue(any("1 of 3" in self.screen.line(3, i)
                            for i in range(len(self.screen.frames))))
        self.assertIn("3 tags", self.screen.line(3))               # cleared by Esc
        self.assertIn("Copied v1.0", self.screen.text(-2))

    def test_movement_and_enter_does_nothing(self):
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            self.run_modal([TAB, curses.KEY_HOME, ENTER, ord("c"), ESC])
        cp.assert_called_once_with("alpha")
        self.assertEqual(self.switched, [])

    def test_no_tags_and_no_tag_in_history(self):
        self.tags, self.latest = [], None
        self.run_modal([TAB, ESC])
        self.assertEqual(self.screen.line(2), " No tag in the history of HEAD")
        self.assertIn("0 tags", self.screen.line(3))
        self.assertEqual(self.screen.line(4), " No tags")

    def test_a_click_on_a_tag_row(self):
        mouse = [(0, 5, dash.BRANCH_TAG_LIST_TOP + 2, 0, curses.BUTTON1_CLICKED)]
        self.run_modal([TAB, curses.KEY_MOUSE, ESC], mouse=mouse)
        self.assertEqual(self.screen.cursor_name(), "v1.0")

    def test_header_text(self):
        self.assertEqual(dash.tag_header({"name": "v2", "distance": 0}),
                         "Latest tag in history: v2 (at HEAD)")
        self.assertEqual(dash.tag_header({"name": "v2", "distance": 1}),
                         "Latest tag in history: v2 (1 commit before HEAD)")
        self.assertEqual(dash.tag_header(None), "No tag in the history of HEAD")
        self.assertEqual(dash.branch_count_text(1, 1, "tag"), "1 tag")


class PureHelpers(unittest.TestCase):
    def test_footer_drops_hints_to_fit(self):
        full = dash.branch_footer("branches", 200)
        self.assertEqual(full, " Enter=switch  m=merge into…  s=sort  r=remotes  Tab=tags"
                               "  /=filter  c=copy  Esc=close")
        for w in (20, 40, 60):
            line = dash.branch_footer("branches", w)
            self.assertLessEqual(dash.display_width(line), w)
            self.assertIn("Enter=switch", line)
        self.assertIn("Esc=close", dash.branch_footer("branches", 40))
        # The plan's order: merge is dropped after sort, remotes, Tab, filter and copy.
        narrow = dash.branch_footer("branches", 60)
        self.assertIn("m=merge into…", narrow)
        self.assertNotIn("c=copy", narrow)
        self.assertIn("m=merge into…", dash.branch_footer("branches", 78))
        self.assertEqual(dash.branch_footer("tags", 80),
                         " s=sort  Tab=branches  /=filter  c=copy  Esc=close")
        self.assertEqual(dash.branch_footer("tags", 32), " s=sort  Tab=branches  Esc=close")

    def test_footer_names_the_pull(self):
        self.assertIn("p=pull main", dash.branch_footer("branches", 120, base_name="main"))
        self.assertIn("p=pull master", dash.branch_footer("branches", 120, base_name="master"))
        narrow = dash.branch_footer("branches", 78, base_name="main")
        self.assertIn("m=merge into…", narrow)
        self.assertNotIn("p=pull", dash.branch_footer("tags", 120, base_name="main"))

    def test_pull_done_text(self):
        self.assertEqual(dash.branch_pull_done_text(
            {"branch": "main", "updated": True, "commits": 1}), "Pulled main: 1 new commit")
        self.assertEqual(dash.branch_pull_done_text(
            {"branch": "main", "updated": False}), "main is already up to date")

    def test_count_text(self):
        self.assertEqual(dash.branch_count_text(1, 1), "1 branch")
        self.assertEqual(dash.branch_count_text(12, 12), "12 branches")
        self.assertEqual(dash.branch_count_text(3, 12), "3 of 12")

    def test_row_cells_fill_the_width_exactly(self):
        b = br("feat/日本語-branch", commit=7200, author="A very long author name",
               subject="x" * 200)
        for width in (30, 60, 100):
            cells = dash.branch_row_cells(b, "name", 14, 16, width, now=NOW)
            self.assertEqual(sum(dash.display_width(t) for t, _ in cells), width)
        cells = dict((k, t) for t, k in dash.branch_row_cells(b, "name", 20, 8, 100, now=NOW))
        self.assertEqual(cells["age"].strip(), "2h")

    def test_merged_cells(self):
        self.assertEqual(dash.branch_merged_text(br("a", merged=True)), "merged")
        self.assertEqual(dash.branch_merged_text(br("a", merged=False)), "not merged")
        self.assertEqual(dash.branch_merged_text(br("main")), "base")
        self.assertEqual(dash.branch_base_text(MAIN_BASE), "merged into: main")
        self.assertEqual(dash.branch_base_text({"name": "master"}), "merged into: master")
        self.assertEqual(dash.branch_base_text(None), "no main or master: merged not shown")
        b = br("feat/x", merged=False, subject="x" * 200)
        for width in (30, 60, 100):
            cells = dash.branch_row_cells(b, "name", 14, 16, width, now=NOW,
                                          merged_w=dash.BRANCH_MERGED_CELLS)
            self.assertEqual(sum(dash.display_width(t) for t, _ in cells), width)
        cells = dict((k, t) for t, k in dash.branch_row_cells(
            b, "name", 20, 8, 100, now=NOW, merged_w=dash.BRANCH_MERGED_CELLS))
        self.assertEqual(cells["merged"], "  not merged")
        kinds = [k for _t, k in dash.branch_row_cells(b, "name", 20, 8, 100, now=NOW)]
        self.assertNotIn("merged", kinds)

    def test_the_age_follows_the_sort(self):
        b = br("x", commit=86400 * 3, opened=60, created=86400 * 20)
        self.assertEqual(dash.branch_when(b, "opened"), NOW - 60)
        self.assertEqual(dash.branch_when(b, "created"), NOW - 86400 * 20)
        self.assertEqual(dash.branch_when(b, "name"), NOW - 86400 * 3)
        b = br("y", commit=100)
        self.assertEqual(dash.branch_when(b, "created"), NOW - 100)

    def test_filter_and_tab_segments(self):
        names = [b["name"] for b in dash.branch_filter(LOCAL, "fa")]
        self.assertEqual(names, ["feat/a"])
        self.assertEqual(len(dash.branch_filter(LOCAL, "")), 4)
        segs = dash.branch_tab_segments("tags")
        self.assertEqual([s[0] for s in segs], [" Branches ", "[Tags]"])


# ── A real switch in a temp repo ────────────────────────────────────────────

class RealRepo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.realpath(os.path.join(self.tmp.name, "repo"))
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@example.com")
        os.makedirs(self.repo)
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "a"],
                     ["branch", "feature"]):
            subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True)

    def head(self):
        return subprocess.run(["git", "symbolic-ref", "--short", "HEAD"], cwd=self.repo,
                              env=self.env, capture_output=True, text=True).stdout.strip()

    def test_enter_switches_the_temp_repo(self):
        self.assertTrue(self.repo.startswith(os.path.realpath(tempfile.gettempdir())))
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (30, 100)
        d.flash_msg, d.project_dir = "", self.repo
        d.jobs, d.activity_map, d.job_scope = [], {}, dash.JOB_SCOPE_PROJECT
        screen = Screen()
        d._menu_frame = screen.frame
        keys = iter([ord("/"), ord("f"), ord("e"), ENTER, ENTER])
        d._getch = lambda: next(keys)
        prefs = Path(self.tmp.name) / "prefs.json"
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(dash, "DASH_PREFS_FILE", prefs), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_branch_modal()
        self.assertEqual(d.flash_msg, "Switched to feature")
        self.assertEqual(self.head(), "feature")



class RealMerge(unittest.TestCase):
    """m against a real repo: main and feature, each with a commit to f.txt."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.realpath(os.path.join(self.tmp.name, "repo"))
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@example.com")
        os.makedirs(self.repo)
        self.assertTrue(self.repo.startswith(os.path.realpath(tempfile.gettempdir())))
        self.git("init", "-q", "-b", "main")
        self.commit("f.txt", "base\n", "base")
        self.git("tag", "v1")
        self.git("switch", "-q", "-c", "feature")
        self.commit("g.txt", "feature\n", "feature work")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, name, text, msg):
        Path(self.repo, name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", msg)

    def head(self):
        return self.git("symbolic-ref", "--short", "HEAD")

    def merging(self):
        return os.path.exists(os.path.join(self.repo, ".git", "MERGE_HEAD"))

    def run_modal(self, keys, picks=("merge",)):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (30, 100)
        d.flash_msg, d.project_dir = "", self.repo
        d.jobs, d.activity_map, d.job_scope = [], {}, dash.JOB_SCOPE_PROJECT
        self.screen = Screen()
        d._menu_frame = self.screen.frame
        d._fuzzy_pick = pick_start()
        d._choice_dialog = mock.Mock(side_effect=list(picks))
        d._show_text_modal = mock.Mock()
        d._read_escape_seq = lambda: ""
        it = iter(keys)
        d._getch = lambda: next(it)
        prefs = Path(self.tmp.name) / "prefs.json"
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(dash, "DASH_PREFS_FILE", prefs), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_branch_modal()
        return d

    def test_fast_forward_into_main(self):
        d = self.run_modal([ord("m")])
        self.assertEqual(d._fuzzy_pick.call_args.kwargs["start"]["name"], "main")
        self.assertEqual(self.head(), "main")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "feature work")
        self.assertEqual(d.flash_msg,
                         "Merged feature into main (fast-forward); now on main")

    def test_a_true_merge(self):
        self.git("switch", "-q", "main")
        self.commit("h.txt", "main\n", "main work")
        self.git("switch", "-q", "feature")
        d = self.run_modal([ord("m")])
        self.assertEqual(self.head(), "main")
        self.assertEqual(len(self.git("log", "-1", "--format=%p").split()), 2)
        self.assertEqual(d.flash_msg, "Merged feature into main; now on main")

    def make_conflict(self):
        self.commit("f.txt", "feature side\n", "feature f")
        self.git("switch", "-q", "main")
        self.commit("f.txt", "main side\n", "main f")
        self.git("switch", "-q", "feature")

    def test_a_conflict_aborted(self):
        self.make_conflict()
        d = self.run_modal([ord("m")], picks=["merge", "abort"])
        self.assertIn("  f.txt", d._choice_dialog.call_args.args[1])
        self.assertEqual(self.head(), "feature")
        self.assertFalse(self.merging())
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(d.flash_msg, "Merge aborted; back on feature")

    def test_a_conflict_left(self):
        self.make_conflict()
        d = self.run_modal([ord("m")], picks=["merge", "leave"])
        self.assertEqual(self.head(), "main")
        self.assertTrue(self.merging())
        self.assertIn("Merge in progress on main", d.flash_msg)

    def test_changed_files_refuse_before_anything(self):
        Path(self.repo, "g.txt").write_text("changed\n")
        d = self.run_modal([ord("m"), ESC], picks=["ok"])
        self.assertEqual(d._choice_dialog.call_args.args[0], "Cannot merge")
        d._fuzzy_pick.assert_not_called()
        self.assertEqual(self.head(), "feature")

    def test_a_switch_git_refuses_stays_on_the_source(self):
        # An untracked file main would overwrite: git switch main refuses.
        self.git("switch", "-q", "main")
        self.commit("u.txt", "main\n", "add u")
        self.git("switch", "-q", "feature")
        Path(self.repo, "u.txt").write_text("untracked\n")
        d = self.run_modal([ord("m"), ESC])
        title, sections = d._show_text_modal.call_args.args
        self.assertEqual(title, "Could not merge feature into main")
        self.assertIn("u.txt", sections[0][1])
        self.assertEqual(sections[1][1], "The repo is on feature.")
        self.assertEqual(self.head(), "feature")

    def test_the_tags_tab(self):
        self.git("tag", "-a", "v2", "-m", "second")
        self.commit("k.txt", "k\n", "after v2")
        self.run_modal([TAB, ESC])
        self.assertEqual(self.screen.line(2),
                         " Latest tag in history: v2 (1 commit before HEAD)")
        self.assertEqual(self.screen.cursor_name(), "v2")
        self.assertIn(" ◆ v2", self.screen.text())
        self.assertIn("2 tags", self.screen.line(3))

if __name__ == "__main__":
    unittest.main()
