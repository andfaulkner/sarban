#!/usr/bin/env python3
"""Unit tests for wrapping Devin prompts as an explicit `## Task` block.

Run directly:  python3 tests/sb-agents/test_devin_prompt_wrap.py
"""

import importlib.util
import json
import os
import subprocess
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
helper = dash._helper


class TestWrapUnwrap(unittest.TestCase):
    def setUp(self):
        # The suite may run inside a job that has the switch set either way.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("SB_AUTO_COMMIT", None)

    def test_wrapped_form(self):
        self.assertEqual(
            helper.wrap_devin_prompt("  do x \n"),
            f"## Task\n\ndo x\n\n{helper.DEVIN_COMMIT_NOTE}\n\n"
            f"{helper.DEVIN_TASK_FOOTER}\n",
        )

    def test_commit_note_tells_the_session_to_commit_by_path(self):
        note = helper.DEVIN_COMMIT_NOTE
        self.assertIn('`git commit -m "..." -- <files>`', note)
        self.assertIn("Never `git add -A`, `git commit -a` or a bare `git commit`", note)
        self.assertIn("Do not push", note)
        self.assertIn("CLAUDE.md", note)
        self.assertNotIn("\n", note)

    def test_auto_commit_off_leaves_the_note_out(self):
        os.environ["SB_AUTO_COMMIT"] = "0"
        self.assertEqual(
            helper.wrap_devin_prompt("do x"),
            f"## Task\n\ndo x\n\n{helper.DEVIN_TASK_FOOTER}\n",
        )
        os.environ["SB_AUTO_COMMIT"] = "1"
        self.assertIn(helper.DEVIN_COMMIT_NOTE, helper.wrap_devin_prompt("do x"))

    def test_round_trip_without_the_note(self):
        # Sessions launched before the note existed, or with it turned off.
        old = f"## Task\n\ndo x\nthen y\n\n{helper.DEVIN_TASK_FOOTER}\n"
        self.assertEqual(helper.unwrap_devin_prompt(old), "do x\nthen y")
        self.assertEqual(helper.wrap_devin_prompt(old), old)

    def test_unwrap_keeps_a_task_that_only_mentions_committing(self):
        task = "Commit what you change. Then tell me."
        self.assertEqual(
            helper.unwrap_devin_prompt(helper.wrap_devin_prompt(task)), task
        )

    def test_title_that_swallowed_the_note_is_stripped(self):
        swallowed = " ".join(helper.wrap_devin_prompt("fix it").split())
        self.assertEqual(helper.strip_task_prefix(swallowed), "Fix it")
        cut_short = swallowed[:swallowed.index("`git add")]
        self.assertEqual(helper.strip_task_prefix(cut_short), "Fix it")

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

    def test_sb_bg_devin_dry_run_shows_task_block(self):
        env = {**os.environ, "SB_AGENTS_DEVIN_BIN": "sb-agents-test-no-devin"}
        out = subprocess.run(
            ["bash", str(SCRIPTS_DIR / "sb-bg"), "--devin", "--dry-run",
             "WCAG", "name", "do x"],
            capture_output=True, text=True, env=env, timeout=30,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("## Task", out.stdout)


if __name__ == "__main__":
    unittest.main()
