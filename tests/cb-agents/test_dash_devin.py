#!/usr/bin/env python3
"""Unit tests for Devin CLI session support in scripts/cb-agents-dash.py.

Covers session discovery mapping (devin_session_to_job), ATIF transcript
parsing, launch/resume command building, enrich_job defaults, and the
"devin:latest[:CAT]" select token.

Run directly:  python3 tests/cb-agents/test_dash_devin.py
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
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _session(sid="abc123", **kw):
    sess = {
        "id": sid,
        "short_id": sid[:6],
        "working_directory": "/tmp/work",
        "last_activity_at": 1700000000,
        "title": "My session",
    }
    sess.update(kw)
    return sess


class TestSessionToJob(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.locks = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_lock_is_open(self):
        (self.locks / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "open")
        self.assertEqual(job["_pid"], os.getpid())

    def test_stale_pid_is_stopped(self):
        (self.locks / "abc123.lock").write_text(str(2**22 - 1))
        with mock.patch.object(dash.os, "kill", side_effect=ProcessLookupError):
            job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "stopped")
        self.assertIsNone(job["_pid"])

    def test_missing_lock_is_stopped(self):
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "stopped")

    def test_fields(self):
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["createdAt"], "2023-11-14T22:13:20Z")
        self.assertEqual(job["updatedAt"], job["createdAt"])
        self.assertEqual(job["backend"], "devin")
        self.assertEqual(job["template"], "devin")
        self.assertEqual(job["_id"], "abc123")
        self.assertEqual(job["cwd"], "/tmp/work")

    def test_name_falls_back_to_id(self):
        job = dash.devin_session_to_job(_session(title=""), self.locks)
        self.assertEqual(job["name"], "abc123")


class TestTranscript(unittest.TestCase):
    def test_parse(self):
        data = {"steps": [
            {"step_id": 1, "source": "system", "message": "sys"},
            {"step_id": 2, "source": "user", "message": "hello"},
            {"step_id": 3, "source": "agent", "message": "on it", "tool_calls": [
                {"tool_call_id": "t", "function_name": "exec",
                 "arguments": {"command": "ls -1 repos/\nsecond line"}},
            ]},
            {"step_id": 4, "source": "agent", "message": "done"},
        ]}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.json"
            path.write_text(json.dumps(data))
            segs = dash.parse_devin_transcript(str(path))
            self.assertEqual(dash.find_devin_transcript("s", d), str(path))
        self.assertEqual(segs, [
            ("user", "hello"),
            ("assistant", "on it"),
            ("tool", "exec: ls -1 repos/"),
            ("assistant", "done"),
        ])

    def test_missing_file(self):
        self.assertEqual(dash.parse_devin_transcript("/nonexistent/x.json"), [])
        self.assertEqual(dash.find_devin_transcript("nope", "/nonexistent"), "")

    def test_invalid_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.json"
            path.write_text("{not json")
            self.assertEqual(dash.parse_devin_transcript(str(path)), [])


class TestCommands(unittest.TestCase):
    """Devin sessions open under the cb-agents-attach supervisor
    (`--devin --cwd DIR -- <devin argv>`) so ← returns to the dashboard."""

    @staticmethod
    def _split(cmd):
        import shlex
        argv = shlex.split(cmd)
        cut = argv.index("--")
        return argv[:cut], argv[cut + 1:]

    def test_launch_quotes_prompt(self):
        prompt = "fix 'it' now $HOME \"x\""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CB_AGENTS_DEVIN_ARGS", None)
            cmd = dash.devin_launch_cmd(prompt, "/tmp/my dir")
        sup, devin = self._split(cmd)
        self.assertTrue(sup[1].endswith("cb-agents-attach.py"), sup)
        self.assertEqual(sup[2:], ["--devin", "--cwd", "/tmp/my dir"])
        self.assertEqual(devin, [dash.DEVIN_BIN, "--", prompt])

    def test_launch_extra_args_before_separator(self):
        with mock.patch.dict(
            os.environ, {"CB_AGENTS_DEVIN_ARGS": "--permission-mode smart"}
        ):
            cmd = dash.devin_launch_cmd("hi", "/tmp")
        _sup, devin = self._split(cmd)
        self.assertEqual(
            devin,
            [dash.DEVIN_BIN, "--permission-mode", "smart", "--", "hi"],
        )

    def test_resume(self):
        cmd = dash.devin_resume_cmd("sid 1", "/tmp/x")
        sup, devin = self._split(cmd)
        self.assertTrue(sup[1].endswith("cb-agents-attach.py"), sup)
        self.assertEqual(sup[2:], ["--devin", "--cwd", "/tmp/x"])
        self.assertEqual(devin, [dash.DEVIN_BIN, "--resume", "sid 1"])

    def test_supervisor_accepts_the_generated_command(self):
        # The supervisor's own parser must agree with what the dash emits.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "attach", SCRIPTS_DIR / "cb-agents-attach.py"
        )
        attach = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(attach)
        import shlex
        argv = shlex.split(dash.devin_resume_cmd("abc", "/tmp"))[2:]
        with mock.patch.object(attach, "supervise") as sup:
            attach.main(argv)
        (child,), kwargs = sup.call_args
        self.assertEqual(child, [dash.DEVIN_BIN, "--resume", "abc"])
        self.assertEqual(kwargs["cwd"], "/tmp")
        self.assertIsInstance(kwargs["gate"], attach.DevinGate)


class TestEnrich(unittest.TestCase):
    def test_devin_default_category(self):
        job = dash.devin_session_to_job(_session(title="zzz qqq"), "/nonexistent")
        row = dash.enrich_job(job, {}, set())
        self.assertEqual(row["category"], "DEVIN")
        self.assertEqual(row["backend"], "devin")

    def test_sidecar_category_wins(self):
        job = dash.devin_session_to_job(_session(), "/nonexistent")
        row = dash.enrich_job(job, {"abc123": {"category": "FOO"}}, set())
        self.assertEqual(row["category"], "FOO")


class FakeDash:
    _select_by_id = dash.Dashboard._select_by_id
    _resolve_latest_devin = dash.Dashboard._resolve_latest_devin

    def __init__(self, rows):
        self.rows = rows
        self.cursor = 0
        self.sidecar = {}
        self.sidecar_path = Path("/nonexistent/sidecar.json")
        self.rebuilt = 0

    def _clamp_scroll(self):
        pass

    def _rebuild_rows(self):
        self.rebuilt += 1


class TestSelectLatest(unittest.TestCase):
    def test_picks_newest_and_records_category(self):
        rows = [
            {"id": "claude1", "backend": "claude", "updated": "2030-01-01T00:00:00Z"},
            {"id": "old", "backend": "devin", "updated": "2024-01-01T00:00:00Z"},
            {"id": "new", "backend": "devin", "updated": "2025-01-01T00:00:00Z"},
        ]
        d = FakeDash(rows)
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            d._select_by_id("devin:latest:FOO")
        self.assertEqual(d.cursor, 2)
        self.assertEqual(d.sidecar["new"]["category"], "FOO")
        save.assert_called_once()

    def test_no_category_suffix(self):
        d = FakeDash([{"id": "a", "backend": "devin", "updated": "1"}])
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            d._select_by_id("devin:latest")
        save.assert_not_called()
        self.assertEqual(d.sidecar, {})


if __name__ == "__main__":
    unittest.main()
