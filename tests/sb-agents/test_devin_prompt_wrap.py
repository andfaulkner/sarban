#!/usr/bin/env python3
"""Unit tests for wrapping Devin prompts as an explicit `## Task` block.

Run directly:  python3 tests/cb-agents/test_devin_prompt_wrap.py
"""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
helper = dash._helper


class TestWrapUnwrap(unittest.TestCase):
    def test_wrapped_form(self):
        self.assertEqual(
            helper.wrap_devin_prompt("  do x \n"),
            f"## Task\n\ndo x\n\n{helper.DEVIN_TASK_FOOTER}\n",
        )

    def test_round_trip(self):
        self.assertEqual(
            helper.unwrap_devin_prompt(helper.wrap_devin_prompt("do x\nthen y")),
            "do x\nthen y",
        )

    def test_wrap_is_idempotent(self):
        once = helper.wrap_devin_prompt("do x")
        self.assertEqual(helper.wrap_devin_prompt(once), once)

    def test_blank_passes_through(self):
        for blank in ("", "  \n ", None):
            self.assertEqual(helper.wrap_devin_prompt(blank), blank)

    def test_unwrap_of_plain_text_is_unchanged(self):
        self.assertEqual(helper.unwrap_devin_prompt("do x"), "do x")
        self.assertEqual(
            helper.unwrap_devin_prompt("## Task\n\nno footer"),
            "## Task\n\nno footer",
        )


class TestCallers(unittest.TestCase):
    def test_launch_argv_wraps_prompt(self):
        argv = dash.devin_launch_argv("do x")
        self.assertEqual(argv[-1], helper.wrap_devin_prompt("do x"))
        self.assertEqual(argv[-2], "--")

    def test_launch_argv_model_goes_before_separator(self):
        argv = dash.devin_launch_argv("do x", model="claude-opus-5-5-high")
        i = argv.index("--model")
        self.assertEqual(argv[i + 1], "claude-opus-5-5-high")
        self.assertLess(i, argv.index("--"))

    def test_launch_argv_without_model_has_no_model_flag(self):
        self.assertNotIn("--model", dash.devin_launch_argv("do x"))

    def test_transcript_shows_unwrapped_prompt(self):
        data = {"steps": [
            {"source": "user", "message": helper.wrap_devin_prompt("do x")},
            {"source": "agent", "message": "on it"},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.json")
            with open(path, "w") as f:
                json.dump(data, f)
            segs = helper.parse_devin_transcript(path)
        self.assertEqual(segs, [("user", "do x"), ("assistant", "on it")])

    def test_cb_bg_devin_dry_run_shows_task_block(self):
        env = {**os.environ, "CB_AGENTS_DEVIN_BIN": "cb-agents-test-no-devin"}
        out = subprocess.run(
            ["bash", str(SCRIPTS_DIR / "cb-bg"), "--devin", "--dry-run",
             "WCAG", "name", "do x"],
            capture_output=True, text=True, env=env, timeout=30,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("## Task", out.stdout)


if __name__ == "__main__":
    unittest.main()
