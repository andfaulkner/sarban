#!/usr/bin/env python3
"""Unit tests for the Claude effort segment in scripts/sb-agents-dash.py.

resolve_effort() picks the effort level Claude Code would use from the
settings files (local > project > user, per-model before global) and
format_effort() turns it into the [(text, color_pair)] segment drawn in
the "Claude" group on the title row.

Run directly:  python3 tests/sb-agents/test_dash_effort.py
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def texts(segs):
    return "".join(t for t, _ in segs)


class ResolveEffort(unittest.TestCase):
    def test_global_effort_level(self):
        self.assertEqual(dash.resolve_effort([{"effortLevel": "medium"}]), "medium")

    def test_per_model_beats_global(self):
        user = {
            "model": "claude-fable-5-1[1m]",
            "effortLevel": "low",
            "modelSettings": {"claude-fable-5-1": {"effortLevel": "xhigh"}},
        }
        self.assertEqual(dash.resolve_effort([user]), "xhigh")

    def test_higher_precedence_file_wins(self):
        local = {"effortLevel": "max"}
        user = {"effortLevel": "high"}
        self.assertEqual(dash.resolve_effort([local, user]), "max")

    def test_model_from_higher_file_applies_to_lower_per_model(self):
        local = {"model": "claude-sonnet-5"}
        user = {
            "model": "claude-fable-5-1[1m]",
            "effortLevel": "high",
            "modelSettings": {
                "claude-fable-5-1": {"effortLevel": "xhigh"},
                "claude-sonnet-5": {"effortLevel": "low"},
            },
        }
        self.assertEqual(dash.resolve_effort([local, user]), "low")

    def test_empty_when_unset(self):
        self.assertEqual(dash.resolve_effort([]), "")
        self.assertEqual(dash.resolve_effort([{}, None, {"model": "x"}]), "")
        self.assertEqual(dash.resolve_effort([{"effortLevel": 3}]), "")

    def test_model_key_strips_context_suffix(self):
        self.assertEqual(dash._model_key("claude-fable-5-1[1m]"), "claude-fable-5-1")
        self.assertEqual(dash._model_key("opus"), "opus")
        self.assertEqual(dash._model_key(None), "")


class FormatEffort(unittest.TestCase):
    def test_known_levels_get_statusline_colours(self):
        expected = {
            "low": dash.C_GREEN,
            "medium": dash.C_YELLOW,
            "high": dash.C_CYAN,
            "xhigh": dash.C_MAGENTA,
            "max": dash.C_RED,
        }
        for level, colour in expected.items():
            segs = dash.format_effort(level)
            self.assertEqual(segs, [(f"effort: {level}", colour)], level)

    def test_unknown_level_is_dim_but_shown(self):
        self.assertEqual(dash.format_effort("turbo"), [("effort: turbo", dash.C_DIM)])

    def test_empty_when_no_level(self):
        self.assertEqual(dash.format_effort(""), [])
        self.assertEqual(dash.format_effort(None), [])


class GetEffort(unittest.TestCase):
    def setUp(self):
        self._orig = dash.effort_settings_files
        dash._effort_cache.update(segs=[], ts=float("-inf"))

    def tearDown(self):
        dash.effort_settings_files = self._orig
        dash._effort_cache.update(segs=[], ts=float("-inf"))

    def test_reads_settings_files_in_order(self):
        with tempfile.TemporaryDirectory() as d:
            local = Path(d) / "settings.local.json"
            user = Path(d) / "settings.json"
            local.write_text(json.dumps({"model": "claude-fable-5-1[1m]"}))
            user.write_text(json.dumps({
                "effortLevel": "high",
                "modelSettings": {"claude-fable-5-1": {"effortLevel": "medium"}},
            }))
            dash.effort_settings_files = lambda project_dir=None: [
                local, Path(d) / "missing.json", user,
            ]
            self.assertEqual(texts(dash._get_effort()), "effort: medium")

    def test_no_files_is_empty(self):
        dash.effort_settings_files = lambda project_dir=None: [
            Path("/nonexistent/settings.json"),
        ]
        self.assertEqual(dash._get_effort(), [])


if __name__ == "__main__":
    unittest.main()
