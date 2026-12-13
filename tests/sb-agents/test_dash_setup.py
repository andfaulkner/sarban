#!/usr/bin/env python3
"""Unit tests for Sarban setup in the dashboard (plan
docs/todos/todo-sarban-project-setup.md, Part 6, step 8): the setup state read
at start and never in draw, the C_SETUP colour and setup_button_attr(), the
Setup / Rerun setup button on the Models row (place left of ⛓ Chains, label,
attribute, narrow rows, focus, Enter, click, tooltip), the entry in the ≡ and
empty-space menus (not in a job row's menu), the ? help line,
_choice_dialog, and the _action_setup stub.

Run directly:  python3 tests/sb-agents/test_dash_setup.py
"""

import curses
import os
import sys
import tempfile
import unittest
from pathlib import Path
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
        self.assertTrue(attr & curses.A_REVERSE)
        self.assertNotEqual(attr & ~0xFF & fake_pair(0xFF), fake_pair(dash.C_SETUP))

    def test_pair_number_is_new(self):
        used = {dash.C_DEFAULT, dash.C_GREEN, dash.C_RED, dash.C_YELLOW,
                dash.C_CYAN, dash.C_BLUE, dash.C_DIM, dash.C_MAGENTA,
                dash.C_BLACK_ON_WHITE, dash.C_DARK, dash.C_QUEUE}
        self.assertNotIn(dash.C_SETUP, used)


class ButtonTests(unittest.TestCase):
    def test_label_per_state(self):
        d = draw_jobs(state=NONE_STATE)
        self.assertIn((dash.MODELS_Y, d._setup_span[0], " Setup "),
                      [x[:3] for x in drawn(d)])
        d = draw_jobs(state=DONE_STATE)
        self.assertIn((dash.MODELS_Y, d._setup_span[0], " Rerun setup "),
                      [x[:3] for x in drawn(d)])

    def test_no_state_no_button(self):
        d = draw_jobs(state=None)
        self.assertIsNone(d._setup_span)
        self.assertNotIn("_action_setup", actions(d))

    def test_checkout_labels(self):
        for status, label in (("none", " Setup "), ("done", " Rerun setup ")):
            state = dict(NONE_STATE, kind="checkout", status=status)
            d = draw_jobs(state=state)
            self.assertIn(label, [x[2] for x in drawn(d)])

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


class StubTests(unittest.TestCase):
    def test_action_setup_flashes(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._setup_state = NONE_STATE
        d._action_setup()
        self.assertEqual(d.flash_msg, "Setup: coming in the next step")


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
        self.assertEqual(dialog([ord("j"), ord("k"), 10], default=2)[1], "c")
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
