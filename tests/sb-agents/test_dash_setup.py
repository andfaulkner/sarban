#!/usr/bin/env python3
"""Unit tests for Sarban setup in the dashboard (plan
docs/todos/todo-sarban-project-setup.md, Part 6, step 8): the setup state read
at start and never in draw, the C_SETUP colour and setup_button_attr(), the
Setup / Rerun setup button on the Models row (place left of ⛓ Chains, label,
attribute, narrow rows, focus, Enter, click, tooltip), the entry in the ≡ and
empty-space menus (not in a job row's menu), the ? help line,
_choice_dialog, and (step 9) the block in the empty job area and the setup
flow of _action_setup: its boxes, the argv, the run and what comes after.

Run directly:  python3 tests/sb-agents/test_dash_setup.py
"""

import contextlib
import curses
import io
import os
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_jira as tj  # noqa: E402

dash = tj.dash
SETUP = dash._helper._setup_module()

NONE_STATE = {"kind": "project", "status": "none", "type": None,
              "root": "/tmp/x", "record": None, "label": "Setup"}
DONE_STATE = {"kind": "project", "status": "done", "type": "single",
              "root": "/tmp/x", "record": {"type": "single"},
              "label": "Rerun setup"}


def fake_pair(n):
    """color_pair stand-in that keeps the pair number readable in an attr."""
    return n << 8


def draw_jobs(w=120, state=NONE_STATE, pair=lambda n: 0):
    d = tj.make_dash(tab=dash.TAB_JOBS)
    d._setup_state = state
    d.scr.getmaxyx.return_value = (40, w)
    with mock.patch.object(dash.curses, "color_pair", side_effect=pair), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return d


def actions(d):
    return [a for _, _, a in d._topbar_items]


def drawn(d):
    return [(c.args[0], c.args[1], c.args[2], c.args[-1])
            for c in d.scr.addnstr.call_args_list]


class StateTests(unittest.TestCase):
    """_setup_refresh reads sb-agents-setup.state() for the folder; draw never does."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=tj.TMP)).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.folder = self.tmp / "work"
        self.folder.mkdir()
        self.cwd = os.getcwd()
        os.chdir(self.folder)
        self.addCleanup(os.chdir, self.cwd)

    def refresh(self, d):
        with mock.patch.object(dash.Path, "home", return_value=self.home):
            return d._setup_refresh()

    def test_not_set_up_then_set_up(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        state = self.refresh(d)
        self.assertEqual(state["status"], "none")
        self.assertEqual(d._setup_label(), dash.Dashboard.SETUP_LABEL)
        SETUP.write_record(self.folder, "single")
        state = self.refresh(d)
        self.assertEqual(state["status"], "done")
        self.assertEqual(state["type"], "single")
        self.assertEqual(d._setup_label(), dash.Dashboard.RERUN_LABEL)

    def test_error_gives_no_state(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        broken = mock.Mock()
        broken.state.side_effect = OSError("gone")
        with mock.patch.object(dash._helper, "_setup_module", return_value=broken):
            self.assertIsNone(d._setup_refresh())
        self.assertIsNone(d._setup_label())

    def test_draw_never_reads_the_state(self):
        boom = mock.Mock(side_effect=AssertionError("state read in draw"))
        with mock.patch.object(dash._helper, "_setup_module", boom):
            d = draw_jobs()
        boom.assert_not_called()
        self.assertIsNotNone(d._setup_span)

    def test_init_reads_the_state(self):
        src = (Path(dash.__file__).parent / "sb-agents-dash" / "dash_init.py").read_text()
        init = src[src.index("def __init__"):]
        self.assertIn("self._setup_refresh()", init[:init.index("self.reload(")])

    def test_setup_module_is_in_code_files(self):
        names = [Path(p).name for p in dash.CODE_FILES]
        self.assertIn("sb-agents-setup.py", names)
        self.assertIn("dash_setup.py", names)

    def test_mixin_is_a_base(self):
        self.assertIn(dash.DashSetupMixin, dash.Dashboard.__mro__)


class ColourTests(unittest.TestCase):
    def init(self, no_color, has_colors=True):
        env = {"NO_COLOR": "1"} if no_color else {}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(dash.curses, "start_color"), \
                mock.patch.object(dash.curses, "use_default_colors"), \
                mock.patch.object(dash.curses, "has_colors", return_value=has_colors), \
                mock.patch.object(dash.curses, "init_pair") as init_pair:
            if not no_color:
                os.environ.pop("NO_COLOR", None)
            dash._init_colors()
        return init_pair

    def tearDown(self):
        dash._setup_pair_ok = False

    def test_white_on_blue(self):
        init_pair = self.init(no_color=False)
        init_pair.assert_any_call(dash.C_SETUP, curses.COLOR_WHITE, curses.COLOR_BLUE)
        with mock.patch.object(dash.curses, "color_pair", side_effect=fake_pair):
            attr = dash.setup_button_attr()
        self.assertEqual(attr, fake_pair(dash.C_SETUP) | curses.A_BOLD)

    def test_no_color_is_a_filled_button(self):
        init_pair = self.init(no_color=True)
        pairs = [c.args[0] for c in init_pair.call_args_list]
        self.assertNotIn(dash.C_SETUP, pairs)
        with mock.patch.object(dash.curses, "color_pair", side_effect=fake_pair):
            attr = dash.setup_button_attr()
        self.assertEqual(
            attr, fake_pair(dash.C_DIM) | curses.A_REVERSE | curses.A_BOLD)

    def test_no_colour_terminal_falls_back(self):
        self.init(no_color=False, has_colors=False)
        with mock.patch.object(dash.curses, "color_pair", side_effect=fake_pair):
            attr = dash.setup_button_attr()
        self.assertEqual(
            attr, fake_pair(dash.C_DIM) | curses.A_REVERSE | curses.A_BOLD)

    def test_pair_number_is_new(self):
        used = {dash.C_DEFAULT, dash.C_GREEN, dash.C_RED, dash.C_YELLOW,
                dash.C_CYAN, dash.C_BLUE, dash.C_DIM, dash.C_MAGENTA,
                dash.C_BLACK_ON_WHITE, dash.C_DARK, dash.C_QUEUE}
        self.assertNotIn(dash.C_SETUP, used)


class ButtonTests(unittest.TestCase):
    def test_label_when_not_set_up(self):
        d = draw_jobs(state=NONE_STATE)
        self.assertIn((dash.MODELS_Y, d._setup_span[0], " Setup "),
                      [x[:3] for x in drawn(d)])

    def test_no_button_when_set_up(self):
        d = draw_jobs(state=DONE_STATE)
        self.assertIsNone(d._setup_span)
        self.assertNotIn("_action_setup", actions(d))

    def test_no_state_no_button(self):
        d = draw_jobs(state=None)
        self.assertIsNone(d._setup_span)
        self.assertNotIn("_action_setup", actions(d))

    def test_checkout_not_set_up_shows_button(self):
        state = dict(NONE_STATE, kind="checkout", status="none")
        d = draw_jobs(state=state)
        self.assertIn(" Setup ", [x[2] for x in drawn(d)])

    def test_checkout_done_no_button(self):
        state = dict(NONE_STATE, kind="checkout", status="done")
        d = draw_jobs(state=state)
        self.assertIsNone(d._setup_span)

    def test_place_left_of_chains(self):
        d = draw_jobs()
        self.assertEqual(d._setup_span[1] + 1, d._chains_span[0])
        self.assertEqual(actions(d)[-3:],
                         ["_action_setup", "_action_chain_launcher", "_global_menu"])
        x0, x1, _ = next(i for i in d._topbar_items if i[2] == "_action_setup")
        self.assertEqual((x0, x1), d._setup_span)
        self.assertEqual(x1 - x0, dash.display_width(" Setup "))

    def test_setup_is_blue_rerun_is_like_chains(self):
        dash._setup_pair_ok = True
        self.addCleanup(setattr, dash, "_setup_pair_ok", False)
        d = draw_jobs(state=NONE_STATE, pair=fake_pair)
        self.assertIn((dash.MODELS_Y, d._setup_span[0], " Setup ",
                       fake_pair(dash.C_SETUP) | curses.A_BOLD), drawn(d))
        d = draw_jobs(state=DONE_STATE, pair=fake_pair)
        chains = fake_pair(dash.C_DIM) | curses.A_REVERSE
        self.assertIn((dash.MODELS_Y, d._setup_span[0], " Rerun setup ", chains),
                      drawn(d))
        self.assertIn((dash.MODELS_Y, d._chains_span[0],
                       dash.Dashboard.CHAINS_LABEL, chains), drawn(d))

    def test_no_color_button_is_filled(self):
        dash._setup_pair_ok = False
        d = draw_jobs(state=NONE_STATE, pair=fake_pair)
        attr = next(a for y, x, t, a in drawn(d) if t == " Setup ")
        self.assertTrue(attr & curses.A_REVERSE)
        self.assertTrue(attr & curses.A_BOLD)

    def test_narrow_rows_never_move_chains_or_menu(self):
        dropped_at = []
        for w in range(24, 161):
            with self.subTest(w=w):
                without = draw_jobs(w=w, state=None)
                for state in (NONE_STATE, DONE_STATE):
                    d = draw_jobs(w=w, state=state)
                    self.assertEqual(d._chains_span, without._chains_span)
                    self.assertEqual(d._menu_span, without._menu_span)
                    if d._setup_span is not None:
                        self.assertIsNotNone(d._chains_span)
                        self.assertEqual(d._setup_span[1] + 1, d._chains_span[0])
                    elif d._chains_span is not None:
                        dropped_at.append(w)
        # Some width shows Chains without the button: the button went first.
        self.assertTrue(dropped_at)

    def test_shown_only_on_the_jobs_tab(self):
        d = tj.make_dash(tab=dash.TAB_PRS)
        d._setup_state = NONE_STATE
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d.draw()
        self.assertIsNone(d._setup_span)

    def test_click_runs_the_action(self):
        d = draw_jobs()
        d._action_setup = mock.Mock()
        d._on_mouse(d._setup_span[0] + 1, dash.MODELS_Y, curses.BUTTON1_CLICKED)
        d._action_setup.assert_called_once_with()

    def test_enter_on_focus_runs_the_action(self):
        d = draw_jobs()
        d._action_setup = mock.Mock()
        d._topbar_focus = actions(d).index("_action_setup")
        d._handle_key(10)
        d._action_setup.assert_called_once_with()

    def test_left_right_move_between_setup_and_chains(self):
        d = draw_jobs()
        d._topbar_focus = actions(d).index("_action_chain_launcher")
        d._handle_key(curses.KEY_LEFT)
        self.assertEqual(actions(d)[d._topbar_focus], "_action_setup")
        d._handle_key(curses.KEY_RIGHT)
        self.assertEqual(actions(d)[d._topbar_focus], "_action_chain_launcher")

    def test_is_a_right_edge_action(self):
        self.assertEqual(dash.Dashboard.TOPBAR_RIGHT_ACTIONS[0], "_action_setup")
        d = draw_jobs()
        stops = d._row_stops("topbar")
        rights = [a for (_, _, r), a in zip(stops, actions(d)) if r]
        self.assertEqual(rights,
                         ["_action_setup", "_action_chain_launcher", "_global_menu"])

    def test_focused_button_redraws_its_label_filled(self):
        for state, label in ((NONE_STATE, " Setup "), (DONE_STATE, " Rerun setup ")):
            with self.subTest(label=label):
                d = draw_jobs(state=state)
                d._topbar_focus = actions(d).index("_action_setup")
                d.scr.addnstr.reset_mock()
                d.scr.instr.reset_mock()
                with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                        mock.patch.object(dash, "_get_effort", return_value=[]), \
                        mock.patch.object(dash, "_get_rate_limits", return_value=[]):
                    d.draw()
                self.assertIn((dash.MODELS_Y, d._setup_span[0], label,
                               curses.A_REVERSE | curses.A_BOLD), drawn(d))
                d.scr.instr.assert_not_called()

    def test_tooltip_has_its_own_text(self):
        d = draw_jobs(state=NONE_STATE)
        d._topbar_focus = actions(d).index("_action_setup")
        self.assertIn("Set up Sarban in this folder", d._tooltip_text())
        d = draw_jobs(state=DONE_STATE)
        d._topbar_focus = actions(d).index("_action_setup")
        self.assertIn("Run setup again in this folder", d._tooltip_text())


def menu_entries(d, trigger):
    d._fuzzy_pick = mock.Mock(return_value=None)
    d._all_projects = lambda: False
    trigger(d)
    d._fuzzy_pick.assert_called_once()
    return d._fuzzy_pick.call_args.args[1]


class MenuTests(unittest.TestCase):
    def test_burger_menu_first_when_not_set_up(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = NONE_STATE
        entries = menu_entries(d, lambda d: d._global_menu())
        self.assertEqual(entries[0], ("Set up Sarban in this folder…", "",
                                      "_action_setup", ()))
        self.assertEqual([e[2] for e in entries].count("_action_setup"), 1)

    def test_rerun_just_above_settings_when_done(self):
        for tab in (dash.TAB_JOBS, dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            with self.subTest(tab=tab):
                d = tj.make_dash(tab=tab)
                d._setup_state = DONE_STATE
                entries = menu_entries(d, lambda d: d._global_menu())
                methods = [e[2] for e in entries]
                i = methods.index("_action_setup")
                self.assertEqual(entries[i][0], "Rerun setup…")
                self.assertEqual(methods[i + 1], "_action_settings")

    def test_no_entry_without_a_state(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = None
        entries = menu_entries(d, lambda d: d._global_menu())
        self.assertNotIn("_action_setup", [e[2] for e in entries])

    def test_empty_space_right_click_has_it(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = NONE_STATE
        d.rows = []
        entries = menu_entries(d, lambda d: d._right_click(5, d._layout().rows_y + 1))
        self.assertIn("_action_setup", [e[2] for e in entries])

    def test_job_row_menu_does_not(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "running"}
        self.assertNotIn("_action_setup",
                         [e[2] for e in dash.job_action_entries(row, 0)])
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = NONE_STATE
        d.rows = [row]
        d._row_height = lambda ri, w: 1
        d._action_menu = mock.Mock()
        d._global_menu = mock.Mock()
        d._right_click(5, d._layout().rows_y)
        d._action_menu.assert_called_once_with(modal=True)
        d._global_menu.assert_not_called()

    def test_chosen_entry_runs_the_action(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = NONE_STATE
        d._all_projects = lambda: False
        d._action_setup = mock.Mock()
        d._fuzzy_pick = mock.Mock(
            side_effect=lambda title, entries, *a, **k: entries[0])
        d._global_menu()
        d._action_setup.assert_called_once_with()

    def test_help_line(self):
        rows = [(k, t) for _, items in dash.Dashboard.HELP_JOBS_SECTIONS
                for k, t in items]
        lines = [t for k, t in rows if "Setup" in k]
        self.assertEqual(len(lines), 1)
        self.assertIn("Rerun setup", lines[0])
        self.assertIn("≡", lines[0])


def draw_empty(h=40, w=120, state=NONE_STATE, **attrs):
    """The Jobs tab with no rows, drawn with `attrs` set on the dashboard."""
    d = tj.make_dash(tab=dash.TAB_JOBS)
    d._setup_state = state
    for k, v in attrs.items():
        setattr(d, k, v)
    d.scr.getmaxyx.return_value = (h, w)
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return d


def texts_at(d, y):
    return [t for (yy, _x, t, _a) in drawn(d) if yy == y]


class CtaTests(unittest.TestCase):
    """The block in the empty job area of a folder that is not set up."""

    def test_drawn_when_not_set_up_and_empty(self):
        d = draw_empty()
        top = d._layout().rows_y
        self.assertTrue(d._setup_cta_visible())
        self.assertIn("Sarban is not set up in this folder.", texts_at(d, top + 1))
        self.assertEqual(d._setup_cta_span, (top + 3, 3, 3 + len(" Setup ")))
        self.assertIn(" Setup ", texts_at(d, top + 3))
        self.assertIn("Enter or click", texts_at(d, top + 3))
        body = texts_at(d, top + 5) + texts_at(d, top + 6)
        self.assertTrue(any("for one repo, or for a" in t for t in body))
        self.assertTrue(any("n starts a job without it" in t for t in body))

    def test_lines_fit_80_columns(self):
        for text in (dash.SETUP_CTA_HEAD, *dash.SETUP_CTA_TEXT):
            self.assertLessEqual(2 + dash.display_width(text), 78, text)

    def test_button_attr_and_focus_marks(self):
        d = draw_empty()
        y, x0, x1 = d._setup_cta_span
        cells = [(x, t) for (yy, x, t, _a) in drawn(d) if yy == y]
        self.assertIn((x0 - 1, dash.BUTTON_FOCUS_MARKS[0]), cells)
        self.assertIn((x1, dash.BUTTON_FOCUS_MARKS[1]), cells)
        attr = next(a for (yy, x, t, a) in drawn(d) if yy == y and t == " Setup ")
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.assertEqual(attr, dash.setup_button_attr())

    def test_no_focus_marks_when_another_button_has_focus(self):
        setup_at = actions(draw_empty()).index("_action_setup")
        for attr, value in (("_topbar_focus", setup_at), ("_view_focus", 0),
                            ("_tab_focus", 0)):
            with self.subTest(focus=attr):
                d = draw_empty(**{attr: value})
                y, _x0, _x1 = d._setup_cta_span
                self.assertNotIn(dash.BUTTON_FOCUS_MARKS[0], texts_at(d, y))

    def test_short_screen_draws_only_the_button(self):
        top = dash.JOBS_LAYOUT.rows_y
        d = draw_empty(h=top + 3)  # two free rows above the footer
        self.assertEqual(d._setup_cta_span[0], top)
        self.assertNotIn("Sarban is not set up in this folder.",
                         [t for (_y, _x, t, _a) in drawn(d)])

    def test_not_shown(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "idle"}
        cases = {
            "set up": dict(state=DONE_STATE),
            "no state": dict(state=None),
            "a search": dict(search="abc"),
            "search open": dict(searching=True),
            "zombie view": dict(zombie_mode=True),
            "only chains": dict(only_chains=True),
            "only queues": dict(only_queues=True),
            "only groups": dict(only_groups=True),
        }
        for label, attrs in cases.items():
            with self.subTest(label):
                d = tj.make_dash(tab=dash.TAB_JOBS)
                d._setup_state = attrs.pop("state", NONE_STATE)
                for k, v in attrs.items():
                    setattr(d, k, v)
                self.assertFalse(d._setup_cta_visible())
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = NONE_STATE
        d.rows = [row]
        self.assertFalse(d._setup_cta_visible())
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            d = tj.make_dash(tab=tab)
            d._setup_state = NONE_STATE
            self.assertFalse(d._setup_cta_visible(), tab)

    def test_not_drawn_when_set_up(self):
        d = draw_empty(state=DONE_STATE)
        self.assertIsNone(d._setup_cta_span)
        self.assertNotIn("Sarban is not set up in this folder.",
                         [t for (_y, _x, t, _a) in drawn(d)])

    def test_enter_runs_setup(self):
        d = draw_empty()
        d._action_setup = mock.Mock()
        d._enter_job = mock.Mock()
        d._handle_key(10)
        d._action_setup.assert_called_once_with()
        d._enter_job.assert_not_called()

    def test_enter_does_nothing_new_otherwise(self):
        cases = {
            "set up": dict(state=DONE_STATE),
            "a search": dict(search="abc"),
        }
        for label, attrs in cases.items():
            with self.subTest(label):
                d = draw_empty(**attrs)
                d._action_setup = mock.Mock()
                d._enter_job = mock.Mock()
                d._handle_key(10)
                d._action_setup.assert_not_called()
                d._enter_job.assert_called_once_with()

    def test_enter_with_another_button_focused_runs_that_button(self):
        d = draw_empty()
        d._action_setup = mock.Mock()
        d._action_chain_launcher = mock.Mock()
        d._topbar_focus = actions(d).index("_action_chain_launcher")
        d._handle_key(10)
        d._action_chain_launcher.assert_called_once_with()
        d._action_setup.assert_not_called()

    def test_click_runs_setup(self):
        d = draw_empty()
        y, x0, x1 = d._setup_cta_span
        d._action_setup = mock.Mock()
        d._on_mouse(x0, y, curses.BUTTON1_CLICKED)
        d._action_setup.assert_called_once_with()
        d._action_setup.reset_mock()
        d._on_mouse(x1 - 1, y, curses.BUTTON1_PRESSED)
        d._action_setup.assert_called_once_with()

    def test_click_beside_it_does_not(self):
        d = draw_empty()
        y, x0, x1 = d._setup_cta_span
        d._action_setup = mock.Mock()
        d._on_mouse(x1 + 4, y, curses.BUTTON1_CLICKED)
        d._on_mouse(x0, y + 1, curses.BUTTON1_CLICKED)
        d._action_setup.assert_not_called()

    def test_up_moves_to_the_buttons_above(self):
        d = draw_empty()
        d._handle_key(curses.KEY_UP)
        self.assertTrue(d._view_focus is not None or d._topbar_focus is not None)
        self.assertFalse(d._setup_cta_focused())


ROOT = "/work/repo"


def flow(state, picks, signs=(), rc=0, after=None, cwd=ROOT, home="/home/me"):
    """Run _action_setup with the dialogs answered by `picks` (one per box).
    Returns the dashboard; d._setup_run is the mock that would run setup."""
    d = tj.make_dash(tab=dash.TAB_JOBS)
    states = iter([state, after if after is not None else state])
    d._setup_refresh = mock.Mock(side_effect=lambda: next(states))
    d._choice_dialog = mock.Mock(side_effect=list(picks))
    d._setup_run = mock.Mock(return_value=rc)
    d.reload = mock.Mock()
    with mock.patch.object(SETUP, "codebase_signs", return_value=list(signs)), \
            mock.patch.object(SETUP, "new_root", side_effect=lambda c, t: Path(cwd)), \
            mock.patch.object(dash.os, "getcwd", return_value=cwd), \
            mock.patch.object(dash.Path, "home", return_value=Path(home)), \
            mock.patch.object(dash._helper, "drop_settings_cache") as drop:
        d._action_setup()
    d._drop = drop
    return d


def dialog_ids(call):
    return [c[0] for c in call.args[2]]


def argv_of(d):
    d._setup_run.assert_called_once()
    return d._setup_run.call_args.args[0]


SCRIPT = str(dash._helper.WORKSPACE / "scripts" / "setup" / "setup-project.sh")
NEW = dict(NONE_STATE, root=ROOT)
DONE_AFTER = dict(DONE_STATE, root=ROOT)


class FlowTests(unittest.TestCase):
    """_action_setup: the boxes, the argv, and what happens after a run."""

    def test_picker_opens_on_single_repo(self):
        d = flow(NEW, [None])
        call = d._choice_dialog.call_args_list[0]
        self.assertEqual(call.args[0], "Set up Sarban in repo")
        self.assertEqual(dialog_ids(call), ["single", "polyrepo"])
        self.assertEqual(call.kwargs.get("default"), 0)
        self.assertIn("Setup is optional. The dashboard works without it.", call.args[1])

    def test_picker_esc_runs_nothing(self):
        d = flow(NEW, [None])
        d._setup_run.assert_not_called()
        self.assertEqual(d.flash_msg, "Setup not run")

    def test_single_runs_the_dispatcher(self):
        d = flow(NEW, ["single"], after=DONE_AFTER)
        self.assertEqual(argv_of(d), ["bash", SCRIPT, "--type", "single", "--root", ROOT])
        self.assertEqual(d._setup_run.call_args.args[1], ROOT)
        self.assertEqual(d.flash_msg, "Setup finished: single")

    def test_polyrepo_in_a_plain_folder_needs_no_warning(self):
        d = flow(NEW, ["polyrepo"], signs=(),
                 after=dict(DONE_AFTER, type="polyrepo"))
        self.assertEqual(d._choice_dialog.call_count, 1)
        self.assertEqual(argv_of(d), ["bash", SCRIPT, "--type", "polyrepo", "--root", ROOT])
        self.assertEqual(d.flash_msg, "Setup finished: polyrepo")

    def test_polyrepo_in_a_codebase_asks_first(self):
        d = flow(NEW, ["polyrepo", "go"], signs=["it is a git repository", "it has package.json"])
        box = d._choice_dialog.call_args_list[1]
        self.assertEqual(box.args[0], "This folder looks like one codebase")
        self.assertIn("  it is a git repository", box.args[1])
        self.assertIn("  it has package.json", box.args[1])
        self.assertEqual(dialog_ids(box), ["back", "go"])
        self.assertEqual(box.kwargs.get("default"), 0)
        self.assertEqual(argv_of(d)[-1], "--confirmed-codebase")
        self.assertIn("polyrepo", argv_of(d))

    def test_polyrepo_root_is_the_current_folder(self):
        d = flow(dict(NEW, root="/work"), ["polyrepo"], cwd="/work/sub")
        argv = argv_of(d)
        self.assertEqual(argv[argv.index("--root") + 1], "/work/sub")
        self.assertEqual(d._setup_run.call_args.args[1], "/work/sub")

    def test_back_returns_to_the_picker(self):
        d = flow(NEW, ["polyrepo", "back", "single"], signs=["it is a git repository"])
        titles = [c.args[0] for c in d._choice_dialog.call_args_list]
        self.assertEqual(titles, ["Set up Sarban in repo", "This folder looks like one codebase",
                                  "Set up Sarban in repo"])
        # Back to the picker with the cursor on the type picked last.
        self.assertEqual(d._choice_dialog.call_args_list[2].kwargs.get("default"), 1)
        self.assertEqual(argv_of(d)[2:4], ["--type", "single"])

    def test_codebase_esc_then_picker_esc_runs_nothing(self):
        d = flow(NEW, ["polyrepo", None, None], signs=["it is a git repository"])
        d._setup_run.assert_not_called()
        self.assertEqual(d.flash_msg, "Setup not run")

    def test_rerun_box(self):
        state = dict(DONE_AFTER, record={"type": "single", "runs": 2,
                                         "created_at": "2026-12-01T00:00:00Z"})
        d = flow(state, ["cancel"])
        call = d._choice_dialog.call_args_list[0]
        self.assertEqual(call.args[0], "Rerun the single-repo setup?")
        self.assertEqual(call.args[1], SETUP.rerun_lines(state, Path("/home/me")))
        self.assertEqual(dialog_ids(call), ["cancel", "run"])
        self.assertEqual(call.kwargs.get("default"), 0)
        self.assertEqual(d._choice_dialog.call_count, 1)  # no type picker
        d._setup_run.assert_not_called()
        self.assertEqual(d.flash_msg, "Setup not run")

    def test_rerun_esc_runs_nothing(self):
        d = flow(DONE_AFTER, [None])
        d._setup_run.assert_not_called()

    def test_rerun_keeps_the_type(self):
        state = dict(DONE_AFTER, type="polyrepo", record={"type": "polyrepo"})
        d = flow(state, ["run"], after=state)
        self.assertEqual(d._choice_dialog.call_args_list[0].args[0],
                         "Rerun the polyrepo workspace setup?")
        self.assertEqual(argv_of(d), ["bash", SCRIPT, "--type", "polyrepo",
                                      "--root", ROOT, "--rerun"])
        self.assertEqual(d.flash_msg, "Setup finished: polyrepo")

    def test_checkout(self):
        state = dict(NONE_STATE, kind="checkout", root="/src/sarban")
        d = flow(state, ["run"], after=dict(state, status="done"))
        call = d._choice_dialog.call_args_list[0]
        self.assertEqual(call.args[0], "Run ./sb setup in this Sarban checkout?")
        self.assertEqual(dialog_ids(call), ["cancel", "run"])
        self.assertEqual(call.kwargs.get("default"), 0)
        self.assertEqual(argv_of(d), ["bash", "/src/sarban/sb", "setup"])

    def test_checkout_cancel(self):
        state = dict(NONE_STATE, kind="checkout", root="/src/sarban")
        d = flow(state, ["cancel"])
        d._setup_run.assert_not_called()

    def test_home_is_refused(self):
        d = flow(dict(NEW, root="/home/me"), ["single"], cwd="/home/me")
        d._setup_run.assert_not_called()
        self.assertIn("your home folder", d.flash_msg)

    def test_setup_bin_override(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_SETUP_BIN": "/stub/setup"}):
            d = flow(NEW, ["single"])
        self.assertEqual(argv_of(d)[:2], ["bash", "/stub/setup"])

    def test_state_read_again_after_a_run(self):
        d = flow(NEW, ["single"], after=DONE_AFTER)
        self.assertEqual(d._setup_refresh.call_count, 2)
        d._drop.assert_called_once_with()
        d.reload.assert_called_once_with()

    def test_failed_run(self):
        d = flow(NEW, ["single"], rc=3)
        self.assertEqual(d.flash_msg, "Setup did not finish (exit 3)")

    def test_no_state(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_refresh = mock.Mock(return_value=None)
        d._choice_dialog = mock.Mock()
        d._action_setup()
        d._choice_dialog.assert_not_called()
        self.assertIn("could not read", d.flash_msg)

    def test_cancel_leaves_the_folder_untouched(self):
        tmp = Path(tempfile.mkdtemp(dir=tj.TMP)).resolve()
        (tmp / "home").mkdir()
        repo = tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        before = sorted(p.name for p in repo.rglob("*"))
        cwd = os.getcwd()
        os.chdir(repo)
        self.addCleanup(os.chdir, cwd)
        for picks in ([None], ["polyrepo", "back", None], ["polyrepo", None, None]):
            with self.subTest(picks=picks):
                d = tj.make_dash(tab=dash.TAB_JOBS)
                d._choice_dialog = mock.Mock(side_effect=list(picks))
                d._setup_run = mock.Mock()
                with mock.patch.object(dash.Path, "home", return_value=tmp / "home"):
                    d._action_setup()
                d._setup_run.assert_not_called()
                self.assertEqual(sorted(p.name for p in repo.rglob("*")), before)


class FakeReleased:
    def __init__(self):
        self.entered = self.exited = 0

    def __call__(self):
        return self

    def __enter__(self):
        self.entered += 1

    def __exit__(self, *exc):
        self.exited += 1
        return False


def run_dash(hosted=False, panel_job=None, st=None, zoom_ok=True):
    d = tj.make_dash(tab=dash.TAB_JOBS)
    d._terminal_released = FakeReleased()
    d.panel_hosted = hosted
    d.panel_job = panel_job
    panel = mock.Mock()
    panel.state.return_value = st
    panel.zoom_active.return_value = zoom_ok
    return d, panel


class RunTests(unittest.TestCase):
    """_setup_run: the terminal hand-off, Ctrl-C, the wait for Enter, the pane zoom."""

    def run_setup(self, d, panel, argv, cwd, answers=("",)):
        out = io.StringIO()
        it = iter(answers)

        def fake_input(*_a):
            ans = next(it)
            if isinstance(ans, BaseException):
                raise ans
            return ans
        with mock.patch.object(dash, "_panel", panel), \
                mock.patch("builtins.input", side_effect=fake_input) as inp, \
                contextlib.redirect_stdout(out), \
                mock.patch.object(dash.curses, "flushinp"):
            rc = d._setup_run(argv, cwd)
        return rc, out.getvalue(), inp

    def test_runs_in_the_root_and_waits_for_enter(self):
        tmp = Path(tempfile.mkdtemp(dir=tj.TMP)).resolve()
        d, panel = run_dash()
        rc, out, inp = self.run_setup(d, panel, ["sh", "-c", "pwd > where; exit 3"], str(tmp))
        self.assertEqual(rc, 3)
        self.assertEqual((tmp / "where").read_text().strip(), str(tmp))
        self.assertIn("Sarban setup in " + str(tmp), out)
        self.assertIn("Press Enter to return to the dashboard", out)
        inp.assert_called_once()
        self.assertEqual((d._terminal_released.entered, d._terminal_released.exited), (1, 1))

    def test_stderr_to_the_terminal_when_redirected(self):
        tty = {1: True, 2: False}
        with mock.patch.object(dash, "_isatty", side_effect=lambda fd: tty[fd]), \
                mock.patch.object(dash.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            self.assertEqual(dash._run_setup_program(["true"], "/"), 0)
        self.assertEqual(popen.call_args.kwargs["stderr"], 1)
        with mock.patch.object(dash, "_isatty", return_value=True), \
                mock.patch.object(dash.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            dash._run_setup_program(["true"], "/")
        self.assertIsNone(popen.call_args.kwargs["stderr"])

    def test_program_missing(self):
        d, panel = run_dash()
        rc, out, _ = self.run_setup(d, panel, ["/no/such/setup-program"], "/")
        self.assertEqual(rc, 127)
        self.assertIn("Could not start", out)
        self.assertIn("Press Enter", out)

    def test_ctrl_c_goes_to_the_program_and_the_dashboard_waits(self):
        tmp = Path(tempfile.mkdtemp(dir=tj.TMP)).resolve()
        d, panel = run_dash()
        # The program sends SIGINT to the dashboard (as the terminal would to
        # the whole group), then keeps going and exits 130 on its own.
        script = "kill -INT $PPID; sleep 0.3; echo done > end; exit 130"
        rc, _out, _ = self.run_setup(d, panel, ["sh", "-c", script], str(tmp))
        self.assertEqual(rc, 130)
        self.assertTrue((tmp / "end").exists())
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)

    def test_ctrl_c_or_eof_at_the_enter_prompt(self):
        for ans in (KeyboardInterrupt(), EOFError()):
            with self.subTest(ans=type(ans).__name__):
                d, panel = run_dash()
                rc, _out, _ = self.run_setup(d, panel, ["true"], "/", answers=(ans,))
                self.assertEqual(rc, 0)
                self.assertEqual(d._terminal_released.exited, 1)

    def test_no_zoom_outside_the_host(self):
        d, panel = run_dash(hosted=False)
        self.run_setup(d, panel, ["true"], "/")
        panel.state.assert_not_called()
        panel.zoom_active.assert_not_called()

    def test_no_zoom_without_an_open_job(self):
        d, panel = run_dash(hosted=True, panel_job=None)
        self.run_setup(d, panel, ["true"], "/")
        panel.zoom_active.assert_not_called()

    def zoom_order(self, *states):
        """Run with panel.state() giving `states` in turn; the calls made."""
        d, panel = run_dash(hosted=True, panel_job="j1")
        panel.state.side_effect = list(states)
        order = []
        panel.focus.side_effect = lambda which: order.append(("focus", which))
        panel.zoom_active.side_effect = lambda: order.append("zoom_active") or True
        panel.zoom.side_effect = lambda mode: order.append(("zoom", mode))
        with mock.patch.object(FakeReleased, "__enter__",
                               lambda self_: order.append("run")):
            self.run_setup(d, panel, ["true"], "/")
        return d, order

    @staticmethod
    def st(zoomed, dash_active=True, panel_pane="%2"):
        return SimpleNamespace(panel_pane=panel_pane, zoomed=zoomed, dash_active=dash_active)

    def test_zooms_the_dashboard_pane_and_puts_it_back(self):
        d, order = self.zoom_order(self.st(False), self.st(True))
        self.assertEqual(order, [("focus", "dash"), "zoom_active", "run", ("zoom", "off")])
        self.assertTrue(d._panel_dirty)

    def test_already_zoomed_on_the_dashboard_is_left_alone(self):
        # A window too narrow to split shows the active pane alone.
        _d, order = self.zoom_order(self.st(True), self.st(True))
        self.assertEqual(order, ["run"])

    def test_zoomed_on_the_job_shows_the_dashboard_then_the_job_again(self):
        _d, order = self.zoom_order(self.st(True, dash_active=False), self.st(True))
        self.assertEqual(order, [("focus", "dash"), "zoom_active", "run",
                                 ("zoom", "off"), ("zoom", "on")])

    def test_unzoomed_by_hand_during_the_run_zooms_nothing(self):
        _d, order = self.zoom_order(self.st(False), self.st(False))
        self.assertEqual(order, [("focus", "dash"), "zoom_active", "run"])

    def test_job_zoomed_by_hand_during_the_run_is_kept(self):
        _d, order = self.zoom_order(self.st(False), self.st(True, dash_active=False))
        self.assertEqual(order, [("focus", "dash"), "zoom_active", "run"])

    def test_panel_closed_during_the_run_zooms_nothing(self):
        _d, order = self.zoom_order(self.st(False), self.st(False, panel_pane=None))
        self.assertEqual(order, [("focus", "dash"), "zoom_active", "run"])

    def test_nothing_put_back_when_the_zoom_failed(self):
        d, panel = run_dash(hosted=True, panel_job="j1", st=self.st(False), zoom_ok=False)
        self.run_setup(d, panel, ["true"], "/")
        panel.zoom.assert_not_called()

    def test_zoom_put_back_when_the_run_fails(self):
        d, panel = run_dash(hosted=True, panel_job="j1")
        panel.state.side_effect = [self.st(False), self.st(True)]
        with mock.patch.object(dash, "_run_setup_program", side_effect=RuntimeError("boom")), \
                self.assertRaises(RuntimeError):
            self.run_setup(d, panel, ["true"], "/")
        panel.zoom.assert_called_once_with("off")


CHOICES = [("a", "Single repo", "one codebase"),
           ("b", "Polyrepo workspace", "several repos"),
           ("c", "Third", "")]


def dialog(keys, default=0, lines=("Line one", "Line two"), mouse=None,
           escapes=()):
    d = tj.make_dash(tab=dash.TAB_JOBS)
    puts = []

    def frame(rows=None, cols=None):
        d._frame_args = (rows, cols)
        return 20, 74, lambda y, x, text, attr=0: puts.append((y, x, text, attr))
    d._menu_frame = frame
    it = iter(keys)
    d._getch = lambda: next(it)
    esc = iter(escapes)
    d._read_escape_seq = lambda: next(esc)
    if mouse is not None:
        d._menu_mouse = lambda: mouse
    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        result = d._choice_dialog("Title", list(lines), CHOICES, default=default)
    d._puts = puts
    return d, result


class ChoiceDialogTests(unittest.TestCase):
    def test_enter_picks_the_default(self):
        self.assertEqual(dialog([10])[1], "a")
        self.assertEqual(dialog([10], default=1)[1], "b")

    def test_cursor_starts_on_default(self):
        d, _ = dialog([10], default=1)
        rev = [t for y, x, t, a in d._puts if a & curses.A_REVERSE]
        self.assertEqual(len(rev), 1)
        self.assertIn("Polyrepo workspace", rev[0])

    def test_arrows_and_vi_keys(self):
        self.assertEqual(dialog([curses.KEY_DOWN, 10])[1], "b")
        self.assertEqual(dialog([curses.KEY_DOWN, curses.KEY_DOWN,
                                 curses.KEY_DOWN, 10])[1], "c")
        self.assertEqual(dialog([ord("j"), ord("j"), ord("k"), 10])[1], "b")
        self.assertEqual(dialog([curses.KEY_UP, 10], default=1)[1], "a")
        self.assertEqual(dialog([-1, curses.KEY_DOWN, 10])[1], "b")

    def test_digits(self):
        self.assertEqual(dialog([ord("2")])[1], "b")
        self.assertEqual(dialog([ord("3")])[1], "c")
        # A digit past the last choice does nothing.
        self.assertEqual(dialog([ord("7"), 10])[1], "a")

    def test_esc_and_q_cancel(self):
        self.assertIsNone(dialog([27], escapes=[""])[1])
        self.assertIsNone(dialog([ord("q")])[1])

    def test_arrow_sent_as_escape_sequence(self):
        self.assertEqual(dialog([27, 10], escapes=["[B"])[1], "b")

    def test_click_on_a_choice(self):
        # Title, rule, two lines, a blank line: choices start at row 5.
        d, result = dialog([curses.KEY_MOUSE],
                           mouse=(0, 3, 6, 0, curses.BUTTON1_CLICKED))
        self.assertEqual(result, "b")
        row = [(y, t) for y, x, t, a in d._puts if "Polyrepo workspace" in t]
        self.assertEqual(row[0][0], 6)

    def test_long_choice_text_wraps_and_its_rows_pick_it(self):
        # The picker's real texts: on a 120-column screen neither is cut.
        long_choices = [
            ("single", "Single repo",
             "this folder is one codebase; adds the tools on top of it"),
            ("polyrepo", "Polyrepo workspace",
             "this folder will hold several repos under repos/, with a map of "
             "how they connect"),
            ("x", "Third", ""),
        ]
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 120)
        puts, sizes = [], []

        def frame(rows=None, cols=None):
            sizes.append(rows)
            return rows - 2, cols - 2, lambda y, x, text, attr=0: puts.append((y, x, text))
        d._menu_frame = frame
        d._menu_mouse = lambda: (0, 3, 5, 0, curses.BUTTON1_CLICKED)
        keys = iter([curses.KEY_MOUSE])
        d._getch = lambda: next(keys)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            # No lines: choices start at row 2; the first takes rows 2-3,
            # so row 5 is the second line of the polyrepo text.
            result = d._choice_dialog("Title", [], long_choices)
        self.assertEqual(result, "polyrepo")
        text_x = max(len(c[1]) for c in long_choices) + 8
        parts = [t for y, x, t in puts if x == text_x]
        inner = min(120 - 4, dash.CHOICE_DIALOG_TEXT_CELLS + 6) - 2
        self.assertTrue(all(text_x + len(p) <= inner for p in parts), parts)
        joined = " ".join(parts)
        for _id, _label, text in long_choices:
            self.assertIn(text, joined)
        # Rows: 2 (title, rule) + 2 + 2 + 1 choice rows + 4.
        self.assertEqual(sizes[0], 2 + 5 + 4)

    def test_click_elsewhere_does_nothing(self):
        self.assertEqual(dialog([curses.KEY_MOUSE, 10],
                                mouse=(0, 3, 2, 0, curses.BUTTON1_CLICKED))[1], "a")

    def test_draws_title_lines_and_choices(self):
        d, _ = dialog([10])
        texts = [t for _, _, t, _ in d._puts]
        self.assertIn("Title", texts)
        self.assertIn("Line one", texts)
        self.assertIn("one codebase", texts)
        title = next(a for _, _, t, a in d._puts if t == "Title")
        self.assertTrue(title & curses.A_BOLD)

    def test_lines_cut_at_70_cells(self):
        d, _ = dialog([10], lines=["x" * 90])
        line = next(t for _, _, t, _ in d._puts if t.startswith("xxx"))
        self.assertLessEqual(dash.display_width(line), 70)

    def test_no_choices(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        self.assertIsNone(d._choice_dialog("T", [], []))

    def test_frame_fits_the_text(self):
        d, _ = dialog([10])
        rows, cols = d._frame_args
        self.assertGreaterEqual(cols, 72)
        self.assertGreaterEqual(rows, 2 + 2 + 1 + len(CHOICES) + 1)


if __name__ == "__main__":
    unittest.main()
