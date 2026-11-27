#!/usr/bin/env python3
"""Unit tests for prompt history (↑ recall) in the sb-agents-dash prompt editor.

↑ on an empty box recalls prior launched prompts, shell-history style, and
_edit_and_launch records every launched prompt.

Run directly:  python3 tests/sb-agents/test_dash_editor_history.py
"""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

UP, DOWN = dash.curses.KEY_UP, dash.curses.KEY_DOWN


def _editor(keys):
    """A Dashboard shell whose _getch replays `keys` (no real curses)."""
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    d._paste_buf = None
    d._ac_expand = True
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d._editor_width = lambda: 40
    d._read_escape_seq = lambda: ""  # a bare Esc
    d.flashes = []  # flash_msg as seen before each key read

    it = iter(keys)

    def getch():
        d.flashes.append(d.flash_msg)
        return next(it)

    d._getch = getch
    return d


class TestEditorHistory(unittest.TestCase):
    def _run(self, keys, **kw):
        d = _editor(keys)
        with mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), \
                mock.patch.object(dash.curses, "mousemask"):
            result = d._edit_text("Prompt", **{"editor_mode": "normal", **kw})
        return d, result

    def test_up_on_empty_recalls_newest_then_older(self):
        d, result = self._run(
            [UP, UP, UP, UP, 13], multiline=True, history=["one", "two", "three"]
        )
        self.assertEqual(result, "one")
        for n in (3, 2, 1):
            self.assertTrue(
                any(f.startswith(f"Prompt {n}/3 from history") for f in d.flashes)
            )
        self.assertEqual(d.flashes[-1], "Oldest prompt")

    def test_down_returns_toward_newest_and_clears_past_end(self):
        d, result = self._run(
            [UP, UP, DOWN, DOWN, ord("x"), 13],
            multiline=True, history=["one", "two", "three"],
        )
        self.assertEqual(result, "x")

    def test_up_with_typed_text_does_not_recall(self):
        d, result = self._run([ord("a"), UP, 13], multiline=True, history=["one"])
        self.assertEqual(result, "a")
        self.assertFalse(any("from history" in f for f in d.flashes))

    def test_edited_recall_stops_history_navigation(self):
        d, result = self._run(
            [UP, ord("!"), UP, 13], multiline=True, history=["one", "two"]
        )
        self.assertEqual(result, "two!")
        self.assertFalse(any(f.startswith("Prompt 1/2") for f in d.flashes))

    def test_multiline_recall_moves_cursor_up_before_going_older(self):
        hist = ["old", "line1\nline2"]
        d, result = self._run([UP, UP, ord("X"), 13], multiline=True, history=hist)
        self.assertEqual(result, "line1X\nline2")
        d, result = self._run([UP, UP, UP, 13], multiline=True, history=hist)
        self.assertEqual(result, "old")

    def test_down_on_last_row_goes_newer_only_when_browsing(self):
        d, result = self._run(
            [UP, UP, DOWN, 13], multiline=True, history=["a\nb", "newest"]
        )
        self.assertEqual(result, "newest")

    def test_no_history_flashes(self):
        d, result = self._run([UP, 27], multiline=True, history=[])
        self.assertIsNone(result)
        self.assertEqual(d.flashes[-1], "No prior prompts")

    def test_history_none_leaves_up_inert(self):
        d, result = self._run([UP, ord("z"), 13], multiline=True)
        self.assertEqual(result, "z")
        self.assertFalse(any("history" in f for f in d.flashes))

    def test_single_line_editor_also_recalls(self):
        d, result = self._run([UP, 10], multiline=False, history=["x"])
        self.assertEqual(result, "x")

    def test_recalled_prompt_submits_unchanged(self):
        prompt = "[CAT] do it\n[image: /tmp/x.png]"
        d, result = self._run([UP, 13], multiline=True, history=[prompt])
        self.assertEqual(result, prompt)


class TestPromptHistoryStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "sub" / "history.json"
        patcher = mock.patch.dict(
            os.environ, {"CB_AGENTS_PROMPT_HISTORY": str(self.path)}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_load_missing_file(self):
        self.assertEqual(dash.load_prompt_history(), [])

    def test_load_corrupt_json(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json")
        self.assertEqual(dash.load_prompt_history(), [])

    def test_load_non_list(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"a": 1}')
        self.assertEqual(dash.load_prompt_history(), [])

    def test_load_drops_non_str_items(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('["a", 1, null, "b", ["c"]]')
        self.assertEqual(dash.load_prompt_history(), ["a", "b"])

    def test_record_dedupes_moving_to_newest(self):
        for p in ("a", "b", "a"):
            dash.record_prompt_history(p)
        self.assertEqual(dash.load_prompt_history(), ["b", "a"])

    def test_record_caps_at_max(self):
        with mock.patch.object(dash, "PROMPT_HISTORY_MAX", 3):
            for p in "12345":
                dash.record_prompt_history(p)
        self.assertEqual(dash.load_prompt_history(), ["3", "4", "5"])

    def test_record_ignores_whitespace_only(self):
        dash.record_prompt_history("  \n ")
        self.assertFalse(self.path.exists())

    def test_env_override_is_honoured(self):
        self.assertEqual(dash.prompt_history_path(), self.path)
        dash.record_prompt_history("hello")
        self.assertEqual(json.loads(self.path.read_text()), ["hello"])


class TestEditAndLaunchHistory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "history.json"
        patcher = mock.patch.dict(
            os.environ, {"CB_AGENTS_PROMPT_HISTORY": str(self.path)}
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        dash.record_prompt_history("earlier")

        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d._group_id_at_cursor = lambda: None
        d._launch_job = mock.Mock()
        d._launch_devin = mock.Mock()
        self.d = d

    def test_claude_launch_passes_history_and_records(self):
        self.d._edit_text = mock.Mock(return_value="[FOO] new prompt")
        self.d._edit_and_launch("New job — prompt")
        self.assertEqual(self.d._edit_text.call_args.kwargs["history"], ["earlier"])
        self.assertEqual(
            json.loads(self.path.read_text()), ["earlier", "[FOO] new prompt"]
        )
        args = self.d._launch_job.call_args.args
        self.assertEqual((args[0], args[2]), ("FOO", "new prompt"))

    def test_devin_launch_records(self):
        self.d._edit_text = mock.Mock(return_value="[FOO] devin prompt")
        self.d._edit_and_launch("New Devin session — prompt", backend="devin")
        self.d._launch_devin.assert_called_once()
        self.d._launch_job.assert_not_called()
        self.assertEqual(
            dash.load_prompt_history(), ["earlier", "[FOO] devin prompt"]
        )

    def test_cancelled_editor_records_nothing(self):
        self.d._edit_text = mock.Mock(return_value=None)
        self.d._edit_and_launch("New job — prompt")
        self.assertEqual(dash.load_prompt_history(), ["earlier"])
        self.d._launch_job.assert_not_called()
        self.d._launch_devin.assert_not_called()


if __name__ == "__main__":
    unittest.main()
