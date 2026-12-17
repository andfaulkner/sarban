#!/usr/bin/env python3
"""Unit tests for the per-launch model override (Ctrl-O) in the
sb-agents-dash prompt editor.

Claude jobs get the model + effort picker; Devin sessions get a Devin
model picker whose effort step bakes the level into the model slug.

Run directly:  python3 tests/sb-agents/test_dash_job_model_override.py
"""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _dash(keys=()):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d._paste_buf = None
    d._ac_expand = True
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 40
    d._read_escape_seq = lambda: ""
    d._pop_kitty_keys = mock.Mock()
    d._push_kitty_keys = mock.Mock()
    d._disable_mouse = mock.Mock()
    it = iter(keys)
    d._getch = lambda: next(it)
    return d


def _run_editor(d):
    with mock.patch.object(dash.curses, "curs_set"), \
            mock.patch.object(dash.curses, "nonl"), \
            mock.patch.object(dash.curses, "nl"), \
            mock.patch.object(dash.curses, "mousemask"), \
            mock.patch.object(dash.curses, "color_pair", return_value=0):
        return d._edit_text("Prompt", multiline=True, editor_mode="normal")


class TestCtrlO(unittest.TestCase):
    def _setup(self, backend=None):
        d = _dash([15, 13])
        keys = iter([15, 13])
        d.seen_flash = []

        def getch():
            d.seen_flash.append(d.flash_msg)
            return next(keys)

        d._getch = getch
        if backend is not None:
            d._job_backend = backend
        d._action_pick_job_devin_model = mock.Mock(
            return_value="claude-opus-5-5-high")
        d._action_pick_job_model_effort = mock.Mock(
            return_value=("claude-sonnet-5-5", "high"))
        return d

    def test_ctrl_o_devin_backend_uses_devin_picker(self):
        d = self._setup("devin")
        d._job_effort_override = "low"
        _run_editor(d)
        d._action_pick_job_devin_model.assert_called_once()
        d._action_pick_job_model_effort.assert_not_called()
        self.assertEqual(d._job_model_override, "claude-opus-5-5-high")
        self.assertEqual(d._job_effort_override, "")
        self.assertTrue(
            d.seen_flash[1].startswith("Session override: Opus 5.5 High"))

    def test_ctrl_o_claude_backend_uses_claude_picker(self):
        for backend in ("claude", None):
            with self.subTest(backend=backend):
                d = self._setup(backend)
                _run_editor(d)
                d._action_pick_job_devin_model.assert_not_called()
                d._action_pick_job_model_effort.assert_called_once()
                self.assertEqual(d._job_model_override, "claude-sonnet-5-5")
                self.assertEqual(d._job_effort_override, "high")

    def test_ctrl_o_picker_runs_in_newline_mode(self):
        # The editor runs under nonl(), so Enter is 13; the pickers only
        # accept 10, so nl() must be on while one is open and nonl() after.
        d = self._setup("claude")
        order = []
        d._action_pick_job_model_effort.side_effect = (
            lambda: order.append("picker") or ("claude-sonnet-5-5", "high"))
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl",
                                  side_effect=lambda: order.append("nonl")), \
                mock.patch.object(dash.curses, "nl",
                                  side_effect=lambda: order.append("nl")), \
                mock.patch.object(dash.curses, "mousemask"), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._edit_text("Prompt", multiline=True, editor_mode="normal")
        i = order.index("picker")
        self.assertEqual(order[i - 1], "nl")
        self.assertEqual(order[i + 1], "nonl")

    def test_ctrl_o_in_a_claude_job_prompt_picks_the_mode_too(self):
        d = self._setup("claude")
        d._job_editor_modes = True
        d.job_mode = "plan"
        d._action_pick_job_model_effort.return_value = (
            "claude-sonnet-5-5", "high", "acceptEdits")
        _run_editor(d)
        d._action_pick_job_model_effort.assert_called_once_with(mode="plan")
        self.assertEqual(d._job_model_override, "claude-sonnet-5-5")
        self.assertEqual(d._job_mode_override, "acceptEdits")
        self.assertEqual(d.job_mode, "plan")  # M is left as it is
        self.assertEqual(
            d.seen_flash[1], "Job override: Sonnet 5.5 high, acceptEdits mode")

    def test_ctrl_o_picker_starts_on_the_mode_picked_before(self):
        d = self._setup("claude")
        d._job_editor_modes = True
        d.job_mode = "plan"
        d._job_mode_override = ""
        d._action_pick_job_model_effort.return_value = ("sonnet", "low", "")
        _run_editor(d)
        d._action_pick_job_model_effort.assert_called_once_with(mode="")

    def test_ctrl_o_bypass_is_asked_about_first(self):
        for ok, want in ((True, "bypassPermissions"), (False, None)):
            with self.subTest(ok=ok):
                d = self._setup("claude")
                d._job_editor_modes = True
                d.job_mode = ""
                d._confirm = mock.Mock(return_value=ok)
                d._action_pick_job_model_effort.return_value = (
                    "sonnet", "low", "bypassPermissions")
                _run_editor(d)
                d._confirm.assert_called_once()
                self.assertEqual(getattr(d, "_job_mode_override", None), want)
                self.assertEqual(d._job_model_override, "sonnet")
                self.assertEqual(d.seen_flash[1].endswith("(bypass declined)"),
                                 not ok)

    def test_ctrl_o_redraws_the_title_with_the_picks(self):
        d = self._setup("claude")
        d._job_editor_modes = True
        d._job_editor_base = "New job — prompt"
        d.job_mode = "plan"
        d._action_pick_job_model_effort.return_value = (
            "claude-sonnet-5-5", "high", "auto")
        labels = []
        d._draw_editor = lambda label, *a, **k: labels.append(label)
        _run_editor(d)
        self.assertEqual(labels[0], "Prompt")
        self.assertEqual(labels[-1],
                         "New job — prompt [Sonnet 5.5 high] [auto mode]")

    def test_ctrl_o_outside_a_job_prompt_has_no_mode(self):
        d = self._setup("claude")
        d._job_editor_modes = False
        _run_editor(d)
        d._action_pick_job_model_effort.assert_called_once_with()

    def test_ctrl_o_devin_cancel_keeps_overrides(self):
        d = self._setup("devin")
        d._action_pick_job_devin_model.return_value = None
        d._job_model_override = "swe-2"
        d._job_effort_override = ""
        _run_editor(d)
        self.assertEqual(d._job_model_override, "swe-2")
        self.assertEqual(d._job_effort_override, "")
        self.assertEqual(d.seen_flash[1], "")


class TestDevinPickers(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(dash.curses, "color_pair", return_value=0)
        patch.start()
        self.addCleanup(patch.stop)

    def test_fusion_routes_to_fusion_picker(self):
        d = _dash()
        d._model_picker = mock.Mock(
            side_effect=lambda title, cur, apply, models: apply("fusion"))
        d._fusion_picker = mock.Mock(return_value="fusion-x-sidekick-y")
        with mock.patch.object(dash, "_get_devin_model", return_value=""):
            self.assertEqual(d._action_pick_job_devin_model(),
                             "fusion-x-sidekick-y")
        title, _cur, _apply, models = d._model_picker.call_args[0]
        self.assertEqual(title, "Devin model (one-time override)")
        self.assertIs(models, dash.DEVIN_MODELS)

    def test_cancel_returns_none(self):
        d = _dash()
        d._model_picker = mock.Mock()
        with mock.patch.object(dash, "_get_devin_model", return_value=""):
            self.assertIsNone(d._action_pick_job_devin_model())

    def test_effort_picker_skips_unknown_family(self):
        d = _dash()
        d._fuzzy_pick = mock.Mock()
        self.assertEqual(d._devin_effort_picker("swe-2"), "swe-2")
        d._fuzzy_pick.assert_not_called()

    def test_effort_picker_offers_default_and_ladder(self):
        d = _dash()
        d._fuzzy_pick = mock.Mock(
            side_effect=lambda title, items, *a, **k: items[3])
        self.assertEqual(d._devin_effort_picker("claude-opus-5.5"),
                         "claude-opus-5-5-high")
        items = d._fuzzy_pick.call_args[0][1]
        self.assertEqual(items[0], ("claude-opus-5.5", "Default"))
        self.assertEqual(len(items), 1 + len(dash.FUSION_EFFORTS))
        self.assertFalse(any(mid.endswith("-fast") for mid, _ in items))

    def test_effort_picker_cancel(self):
        d = _dash()
        d._fuzzy_pick = mock.Mock(return_value=None)
        self.assertIsNone(d._devin_effort_picker("claude-opus-5.5"))

    def test_effort_picker_label_renders(self):
        d = _dash()
        d._fuzzy_pick = mock.Mock(return_value=None)
        d._devin_effort_picker("claude-opus-5.5")
        items, label = d._fuzzy_pick.call_args[0][1:3]
        segs = label(items[3])
        self.assertEqual(segs[0][0].strip(), "High")
        self.assertIn("claude-opus-5-5-high", segs[1][0])


class TestDisplayName(unittest.TestCase):
    def test_model_display_name_effort_uid(self):
        f = dash.model_display_name
        self.assertEqual(f("claude-opus-5-5-high"), "Opus 5.5 High")
        self.assertEqual(f("claude-opus-5-5"), "Opus 5.5")
        self.assertEqual(f("claude-opus-4-6"), "Opus 4.6")
        self.assertEqual(
            f("fusion-claude-opus-5-5-high-sidekick-swe-2-medium"),
            "Fusion (Opus 5.5 High + SWE-2)")


class TestEditAndLaunchBackend(unittest.TestCase):
    def test_edit_and_launch_records_backend(self):
        d = _dash()
        d._edit_text = mock.Mock(return_value=None)
        d._group_id_at_cursor = mock.Mock(return_value=None)
        d._pr_group_url = mock.Mock(return_value=None)
        with mock.patch.object(dash, "load_prompt_history", return_value=[]):
            d._edit_and_launch("x", backend="devin")
            self.assertEqual(d._job_backend, "devin")
            d._edit_and_launch("x")
            self.assertEqual(d._job_backend, "claude")


class TestQueuedCtrlO(unittest.TestCase):
    """Ctrl-O on a queued row opens the picker without the prompt editor."""

    def _dash(self, pick, backend="claude", mode=""):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d.jobs_dir = "jobs"
        d.cursor = 0
        d.rows = [{"kind": dash.ROW_QUEUED, "qid": "q1", "id": "queued:q1"}]
        d._queued_entry = lambda qid: {"id": qid, "backend": backend,
                                       "model": "", "effort": "", "mode": mode}
        d._queued_reload_to = mock.Mock()
        d._edit_text = mock.Mock()
        d._confirm = mock.Mock(return_value=True)
        d._action_pick_job_model_effort = mock.Mock(return_value=pick)
        d._action_pick_job_devin_model = mock.Mock(return_value=pick[0])
        return d

    def test_enter_saves_pick_without_editing_prompt(self):
        d = self._dash(("claude-sonnet-5-5", "high", ""))
        with mock.patch.object(dash._helper, "update_queue_entry") as upd:
            d._action_queued_model_effort()
        upd.assert_called_once_with(
            "jobs", "q1", model="claude-sonnet-5-5", effort="high", mode="")
        d._edit_text.assert_not_called()
        d._queued_reload_to.assert_called_once_with("queued:q1")

    def test_a_claude_entry_picks_its_mode_too(self):
        d = self._dash(("sonnet", "low", "acceptEdits"), mode="plan")
        with mock.patch.object(dash._helper, "update_queue_entry") as upd:
            d._action_queued_model_effort()
        d._action_pick_job_model_effort.assert_called_once_with(mode="plan")
        upd.assert_called_once_with(
            "jobs", "q1", model="sonnet", effort="low", mode="acceptEdits")
        self.assertIn("acceptEdits mode", d.flash_msg)
        self.assertIsNone(d._job_mode_override)

    def test_a_declined_bypass_keeps_the_entry_mode(self):
        d = self._dash(("sonnet", "low", "bypassPermissions"), mode="plan")
        d._confirm.return_value = False
        with mock.patch.object(dash._helper, "update_queue_entry") as upd:
            d._action_queued_model_effort()
        d._confirm.assert_called_once()
        upd.assert_called_once_with(
            "jobs", "q1", model="sonnet", effort="low", mode="plan")

    def test_cancel_changes_nothing(self):
        d = self._dash((None, None, None))
        with mock.patch.object(dash._helper, "update_queue_entry") as upd:
            d._action_queued_model_effort()
        upd.assert_not_called()

    def test_devin_uses_devin_picker(self):
        d = self._dash(("devin-model",), backend="devin")
        with mock.patch.object(dash._helper, "update_queue_entry") as upd:
            d._action_queued_model_effort()
        upd.assert_called_once_with("jobs", "q1", model="devin-model", effort="")
        d._action_pick_job_model_effort.assert_not_called()


if __name__ == "__main__":
    unittest.main()
