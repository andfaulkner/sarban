#!/usr/bin/env python3
"""Unit tests for scripts/cb-agents-devin-statusline.py.

Run directly:  python3 tests/cb-agents/test_devin_statusline.py
"""

import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parent.parent.parent
    / "scripts" / "cb-agents-devin-statusline.py"
)
_spec = importlib.util.spec_from_file_location("devin_statusline", SCRIPT)
sl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sl)

FUSION = "fusion-claude-fable-5-1-high-sidekick-claude-sonnet-5-5-medium"


class ParseModelTests(unittest.TestCase):
    def test_label_with_fusion(self):
        self.assertEqual(
            sl.parse_model(FUSION, "Claude Fable 5.1 High"),
            ("Fusion: Claude Fable 5.1", "high"),
        )

    def test_fallback_plain(self):
        self.assertEqual(
            sl.parse_model("claude-fable-5-1-medium"),
            ("Claude Fable 5.1", "medium"),
        )

    def test_fallback_fusion(self):
        self.assertEqual(
            sl.parse_model(FUSION), ("Fusion: Claude Fable 5.1", "high")
        )


class HelperTests(unittest.TestCase):
    def test_context_bar(self):
        for pct, fill, color in ((0, 0, "green"), (45, 4, "green"),
                                 (72, 7, "yellow"), (95, 9, "red")):
            bar, c = sl.context_bar(pct)
            self.assertEqual(len(bar), 10)
            self.assertEqual(bar.count("█"), fill)
            self.assertEqual(c, color)

    def test_format_duration(self):
        self.assertEqual(sl.format_duration(723), "12m 3s")

    def test_short_dir(self):
        self.assertEqual(sl.short_dir("/a/b/c/d"), "c/d")

    def test_active_seconds_ignores_idle_gap(self):
        stamps = [1000, 1030, 1060, 1060 + 7200, 1060 + 7230]
        self.assertEqual(sl.active_seconds(stamps, now=1060 + 7230 + 5000), 90)

    def test_active_seconds_includes_tail(self):
        self.assertEqual(sl.active_seconds([1000, 1030], now=1040), 40)

    def test_line_delta(self):
        self.assertEqual(sl.line_delta("a\nb\nc", "a\nB\nc\nd"), (2, 1))


class RenderTests(unittest.TestCase):
    SEG = {
        "model": "Fusion: Claude Fable 5.1", "effort": "high",
        "short_dir": "projects/cloudbeds", "acu": 2.206,
        "active_seconds": 723, "pct": 50, "added": 3, "removed": 1,
        "branch": "feat/x", "repo": "cloudbeds",
    }

    def test_line1(self):
        out = sl.render_line1(self.SEG)
        self.assertIn("[Fusion: Claude Fable 5.1]", out)
        self.assertIn("⚡ high", out)
        self.assertIn("2.21 ACU", out)
        self.assertNotIn("\x1b", out)

    def test_line2_with_branch(self):
        out = sl.render_line2(self.SEG)
        self.assertIn("🌿 feat/x", out)
        self.assertIn("🔗 cloudbeds", out)
        self.assertIn("50%", out)
        self.assertIn("+3", out)

    def test_line2_without_branch(self):
        out = sl.render_line2(dict(self.SEG, branch="", repo=""))
        self.assertNotIn("🌿", out)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        conn = sqlite3.connect(data / "sessions.db")
        conn.executescript(
            """
            create table sessions(id text, working_directory text, model text,
              agent_mode text, created_at int, last_activity_at int, title text);
            create table message_nodes(session_id text, node_id int,
              chat_message text, metadata text, created_at int);
            create table tool_call_state(session_id text, tool_call_id text,
              tool_call_json text, tool_call_update_json text);
            """
        )
        conn.execute(
            "insert into sessions values(?,?,?,?,?,?,?)",
            ("s1", self.tmp.name, FUSION, "x", 0, 0, "t"),
        )
        chat = {
            "role": "assistant",
            "tool_calls": [{
                "id": "tc1", "name": "edit",
                "arguments": {"old_string": "a\nb", "new_string": "a\nb\nc"},
            }],
            "metadata": {
                "committed_acu_cost": 1.5,
                "num_tokens": 0,
                "response_dimensions": [{
                    "uid": "model",
                    "kind": {"Metric": {"value": "Claude Fable 5.1 High"}},
                }],
            },
        }
        conn.execute(
            "insert into message_nodes values(?,?,?,?,?)",
            ("s1", 1, json.dumps(chat),
             json.dumps({"num_tokens_preceding": 100000}), 1000),
        )
        conn.execute(
            "insert into tool_call_state values(?,?,?,?)",
            ("s1", "tc1", "{}", json.dumps({"status": "completed"})),
        )
        conn.commit()
        conn.close()
        self.env = dict(
            os.environ, CB_AGENTS_DEVIN_DATA_DIR=self.tmp.name,
            TMPDIR=self.tmp.name,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def run_line(self, line, sid="devin-s1"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--line", str(line), sid],
            env=self.env, capture_output=True, text=True,
        )

    def test_lines(self):
        one = self.run_line(1)
        self.assertEqual(one.returncode, 0)
        self.assertIn("1.50 ACU", one.stdout)
        self.assertIn("Fusion: Claude Fable 5.1", one.stdout)
        two = self.run_line(2)
        self.assertIn("50%", two.stdout)
        self.assertIn("+1", two.stdout)

    def test_unknown_session(self):
        one = self.run_line(1, "devin-nope")
        self.assertEqual(one.returncode, 0)
        self.assertEqual(one.stdout.strip(), sl.FALLBACK_LINE1)
        self.assertEqual(self.run_line(2, "devin-nope").stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
