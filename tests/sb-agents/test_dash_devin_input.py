#!/usr/bin/env python3
"""Unit tests for Devin "needs input" detection in the sb agents dashboard.

Devin's CLI keeps its conversation in ~/.local/share/devin/cli/sessions.db.
When Devin asks the user something, the session's newest message node is an
assistant message carrying an `ask_user_question` tool call; the answer lands
as a later `tool` node. The dashboard reads that signal and shows a live
session in the `blocked` state (same as a Claude job waiting on a question).

Run directly:  python3 tests/sb-agents/test_dash_devin_input.py
"""

import importlib.util
import json
import os
import sqlite3
import tempfile
import subprocess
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


def _node(role, content="", tool_calls=None):
    return json.dumps({
        "message_id": "x",
        "role": role,
        "content": content,
        "tool_calls": tool_calls or [],
    })


def _ask():
    return [{"id": "toolu_1", "name": "ask_user_question",
             "arguments": {"questions": [{"question": "Which one?"}]}}]


def _exec():
    return [{"id": "toolu_2", "name": "exec", "arguments": {"command": "ls"}}]


def _make_db(path, rows):
    """rows: iterable of (session_id, node_id, chat_message_json)."""
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE message_nodes (row_id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " session_id TEXT NOT NULL, node_id INTEGER NOT NULL,"
        " parent_node_id INTEGER, chat_message TEXT NOT NULL,"
        " created_at INTEGER NOT NULL, metadata TEXT,"
        " UNIQUE(session_id, node_id))"
    )
    con.executemany(
        "INSERT INTO message_nodes (session_id, node_id, parent_node_id,"
        " chat_message, created_at) VALUES (?, ?, NULL, ?, 0)",
        rows,
    )
    con.commit()
    con.close()


def _make_sessions_db(path, rows, with_hidden=True):
    """rows: (id, title, working_directory, last_activity_at, hidden)."""
    con = sqlite3.connect(path)
    cols = "id TEXT, title TEXT, working_directory TEXT, last_activity_at INTEGER"
    if with_hidden:
        con.execute(f"CREATE TABLE sessions ({cols}, hidden INTEGER)")
        con.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", rows)
    else:
        con.execute(f"CREATE TABLE sessions ({cols})")
        con.executemany(
            "INSERT INTO sessions VALUES (?, ?, ?, ?)", [r[:4] for r in rows]
        )
    con.commit()
    con.close()


class TestListDevinSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "sessions.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_visible_rows_for_cwd_newest_first(self):
        _make_sessions_db(self.db, [
            ("old", "Old one", "/w", 100, 0),
            ("new", None, "/w", 200, 0),
            ("hid", "Hidden", "/w", 300, 1),
            ("oth", "Other", "/elsewhere", 400, 0),
        ])
        with mock.patch.object(helper.subprocess, "run") as run:
            got = helper.list_devin_sessions("/w", db_path=self.db)
        run.assert_not_called()
        self.assertEqual(got, [
            {"id": "new", "short_id": "new", "title": "",
             "working_directory": "/w", "last_activity_at": "200",
             "intent": ""},
            {"id": "old", "short_id": "old", "title": "Old one",
             "working_directory": "/w", "last_activity_at": "100",
             "intent": ""},
        ])

    def test_missing_db_falls_back_to_cli(self):
        out = json.dumps([_session("cli1")])
        proc = subprocess.CompletedProcess([], 0, out, "")
        with mock.patch.object(helper.subprocess, "run", return_value=proc) as run:
            got = helper.list_devin_sessions(
                "/w", db_path=os.path.join(self.tmp.name, "nope.db")
            )
        run.assert_called_once()
        self.assertEqual([s["id"] for s in got], ["cli1"])

    def test_schema_drift_falls_back_to_cli(self):
        _make_sessions_db(self.db, [("a", "A", "/w", 1, 0)], with_hidden=False)
        out = json.dumps([_session("cli2")])
        proc = subprocess.CompletedProcess([], 0, out, "")
        with mock.patch.object(helper.subprocess, "run", return_value=proc) as run:
            got = helper.list_devin_sessions("/w", db_path=self.db)
        run.assert_called_once()
        self.assertEqual([s["id"] for s in got], ["cli2"])

    LEAKED = 'functions.execute:0{"command": "find . -maxdepth 2"}'

    @staticmethod
    def _node(sid, node_id, role, content, user_input=None):
        msg = {"message_id": "x", "role": role, "content": content,
               "metadata": {"is_user_input": user_input}}
        return (sid, node_id, json.dumps(msg))

    def _list(self):
        with mock.patch.object(helper.subprocess, "run") as run:
            got = helper.list_devin_sessions("/w", db_path=self.db)
        return got, run

    def test_leaked_tool_call_title_replaced_by_first_prompt(self):
        _make_sessions_db(self.db, [("s", self.LEAKED, "/w", 1, 0)])
        wrapped = ("## Task\n\nFix the kill hotkey in sb agents\n\n"
                   "Begin this task now. Do not ask what to work on"
                   " \u2014 the task is above.\n")
        _make_db(self.db, [
            self._node("s", 0, "system", "sys"),
            self._node("s", 1, "user", wrapped, True),
        ])
        got, _ = self._list()
        self.assertEqual(got[0]["title"], "Fix the kill hotkey in sb agents")

    def test_task_header_title_replaced_by_first_prompt(self):
        _make_sessions_db(
            self.db, [("s", "## Task In `./sb agents`, fix the kill hotkey", "/w", 1, 0)]
        )
        wrapped = helper.wrap_devin_prompt("In `./sb agents`, fix the kill hotkey")
        _make_db(self.db, [self._node("s", 1, "user", wrapped, True)])
        got, _ = self._list()
        self.assertEqual(got[0]["title"], "In `./sb agents`, fix the kill hotkey")

    def test_task_header_title_without_prompt_is_stripped(self):
        _make_sessions_db(self.db, [("s", "## Task In x, fix it", "/w", 1, 0)])
        _make_db(self.db, [self._node("other", 1, "user", "hi", True)])
        got, _ = self._list()
        self.assertEqual(got[0]["title"], "## Task In x, fix it")
        self.assertEqual(helper.display_name({"name": got[0]["title"]}, {}), "In x, fix it")

    def test_leaked_title_without_prompt_is_kept(self):
        _make_sessions_db(self.db, [("s", self.LEAKED, "/w", 1, 0)])
        _make_db(self.db, [self._node("other", 1, "user", "hi", True)])
        got, _ = self._list()
        self.assertEqual(got[0]["title"], self.LEAKED)

    def test_leaked_title_with_no_message_nodes_table_is_kept(self):
        _make_sessions_db(self.db, [("s", self.LEAKED, "/w", 1, 0)])
        got, run = self._list()
        run.assert_not_called()
        self.assertEqual(got[0]["title"], self.LEAKED)

    def test_empty_title_uses_first_prompt(self):
        _make_sessions_db(self.db, [("s", None, "/w", 1, 0)])
        _make_db(self.db, [
            self._node("s", 1, "user", "Review PR #534\nmore detail", True),
        ])
        got, _ = self._list()
        self.assertEqual(got[0]["title"], "Review PR #534")

    def test_good_title_kept_and_prompt_becomes_intent(self):
        _make_sessions_db(self.db, [("s", "Write standup info", "/w", 1, 0)])
        _make_db(self.db, [self._node("s", 1, "user", "Something else", True)])
        got, _ = self._list()
        self.assertEqual(got[0]["title"], "Write standup info")
        self.assertEqual(got[0]["intent"], "Something else")

    def test_intent_is_unwrapped_and_reaches_the_job(self):
        _make_sessions_db(self.db, [("s", "Good title", "/w", 1, 0)])
        _make_db(self.db, [
            self._node("s", 1, "user",
                       helper.wrap_devin_prompt("Fix it\nline two"), True),
        ])
        got, _ = self._list()
        self.assertEqual(got[0]["intent"], "Fix it\nline two")
        job = helper.devin_session_to_job(got[0], locks_dir=self.tmp.name)
        self.assertEqual(job["intent"], "Fix it\nline two")

    def test_no_prompt_means_empty_intent(self):
        _make_sessions_db(self.db, [("s", "Good title", "/w", 1, 0)])
        got, _ = self._list()
        self.assertEqual(got[0]["intent"], "")


class TestDevinTitleFromPrompt(unittest.TestCase):
    def test_long_first_line_truncated(self):
        got = helper.devin_title_from_prompt("x" * 200)
        self.assertEqual(got, "x" * 79 + "\u2026")
        self.assertEqual(len(got), 80)

    def test_blank_and_none(self):
        self.assertEqual(helper.devin_title_from_prompt(None), "")
        self.assertEqual(helper.devin_title_from_prompt("  \n \n"), "")

    def test_leading_blank_lines_skipped(self):
        self.assertEqual(
            helper.devin_title_from_prompt("\n\n  Hello there \nrest"),
            "Hello there",
        )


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


class TestPendingQuestionIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "sessions.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_latest_assistant_ask_is_pending(self):
        _make_db(self.db, [
            ("asking", 1, _node("user", "do it")),
            ("asking", 2, _node("assistant", "", _exec())),
            ("asking", 3, _node("tool", "output")),
            ("asking", 4, _node("assistant", "Two decisions:", _ask())),
        ])
        self.assertEqual(
            helper.devin_pending_question_ids(self.db), {"asking"}
        )

    def test_answered_question_is_not_pending(self):
        _make_db(self.db, [
            ("answered", 1, _node("assistant", "", _ask())),
            ("answered", 2, _node("tool", "User answered your questions:")),
            ("answered", 3, _node("assistant", "", _exec())),
        ])
        self.assertEqual(helper.devin_pending_question_ids(self.db), set())

    def test_finished_turn_without_question_is_not_pending(self):
        _make_db(self.db, [
            ("idle", 1, _node("user", "hi")),
            ("idle", 2, _node("assistant", "Done.")),
        ])
        self.assertEqual(helper.devin_pending_question_ids(self.db), set())

    def test_mid_turn_tool_call_is_not_pending(self):
        _make_db(self.db, [
            ("busy", 1, _node("assistant", "", _exec())),
        ])
        self.assertEqual(helper.devin_pending_question_ids(self.db), set())

    def test_only_the_newest_node_counts(self):
        # An old unanswered-looking ask earlier in the chain must not leak.
        _make_db(self.db, [
            ("old", 5, _node("assistant", "", _ask())),
            ("old", 6, _node("tool", "User answered your questions:")),
            ("old", 7, _node("assistant", "", _exec())),
            ("old", 8, _node("tool", "ok")),
            ("new", 1, _node("assistant", "", _ask())),
        ])
        self.assertEqual(helper.devin_pending_question_ids(self.db), {"new"})

    def test_missing_db_is_empty(self):
        self.assertEqual(
            helper.devin_pending_question_ids(self.db / "nope.db"), set()
        )

    def test_unreadable_rows_are_skipped(self):
        _make_db(self.db, [
            ("junk", 1, "not json"),
            ("ok", 1, _node("assistant", "", _ask())),
        ])
        self.assertEqual(helper.devin_pending_question_ids(self.db), {"ok"})

    def test_does_not_create_a_db_file(self):
        helper.devin_pending_question_ids(self.db)
        self.assertFalse(self.db.exists())


GREETING = (
    "Hi — I'm set up in the `my-org` Sarban workspace. "
    "What would you like to work on?"
)


class TestIgnoredPromptIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "sessions.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_tool_less_greeting_is_ignored_not_pending(self):
        _make_db(self.db, [
            ("g", 1, _node("user", "do the thing")),
            ("g", 2, _node("assistant", GREETING)),
        ])
        pending, ignored = helper.devin_session_signals(self.db)
        self.assertEqual(ignored, {"g"})
        self.assertEqual(pending, set())
        self.assertEqual(helper.devin_ignored_prompt_ids(self.db), {"g"})

    def test_greeting_with_tool_call_is_not_ignored(self):
        _make_db(self.db, [("g", 1, _node("assistant", GREETING, _exec()))])
        self.assertEqual(helper.devin_session_signals(self.db)[1], set())

    def test_finished_work_followup_is_not_ignored(self):
        _make_db(self.db, [("g", 1, _node(
            "assistant",
            "I've finished the refactor and pushed. "
            "What would you like to work on next?",
        ))])
        self.assertEqual(helper.devin_session_signals(self.db)[1], set())

    def test_user_message_after_greeting_is_not_ignored(self):
        _make_db(self.db, [
            ("g", 1, _node("assistant", GREETING)),
            ("g", 2, _node("user", "do the thing")),
        ])
        self.assertEqual(helper.devin_session_signals(self.db)[1], set())

    def test_long_message_is_not_ignored(self):
        _make_db(self.db, [
            ("g", 1, _node("assistant", GREETING + " " + "x" * 400)),
        ])
        self.assertEqual(helper.devin_session_signals(self.db)[1], set())

    def test_missing_db_is_empty_pair(self):
        self.assertEqual(
            helper.devin_session_signals(self.db / "nope.db"), (set(), set())
        )


class TestSessionToJobState(unittest.TestCase):
    def test_live_ignored_prompt_is_blocked_with_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            locks = Path(tmp)
            (locks / "abc123.lock").write_text(str(os.getpid()))
            job = dash.devin_session_to_job(
                _session(), locks, ignored={"abc123"}
            )
        self.assertEqual(job["state"], "blocked")
        self.assertEqual(job["detail"], "prompt not picked up — resend it")

    def test_ignored_prompt_without_lock_is_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = dash.devin_session_to_job(
                _session(), Path(tmp), ignored={"abc123"}
            )
        self.assertEqual(job["state"], "stopped")
        self.assertNotIn("detail", job)

    def test_pending_wins_over_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            locks = Path(tmp)
            (locks / "abc123.lock").write_text(str(os.getpid()))
            job = dash.devin_session_to_job(
                _session(), locks, pending={"abc123"}, ignored={"abc123"}
            )
        self.assertEqual(job["state"], "blocked")
        self.assertNotIn("detail", job)


class TestSessionToJobStateLocks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.locks = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_lock_with_pending_question_is_blocked(self):
        (self.locks / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(
            _session(), self.locks, pending={"abc123"}
        )
        self.assertEqual(job["state"], "blocked")

    def test_live_lock_without_question_is_open(self):
        (self.locks / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(_session(), self.locks, pending=set())
        self.assertEqual(job["state"], "open")

    def test_pending_question_without_lock_is_stopped(self):
        job = dash.devin_session_to_job(
            _session(), self.locks, pending={"abc123"}
        )
        self.assertEqual(job["state"], "stopped")

    def test_default_pending_is_none(self):
        (self.locks / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "open")

    def test_blocked_devin_is_zombie(self):
        self.assertTrue(helper.is_zombie({"backend": "devin", "state": "blocked"}))
        self.assertTrue(helper.is_zombie({"backend": "devin", "state": "open"}))
        self.assertFalse(helper.is_zombie({"backend": "devin", "state": "stopped"}))

    def test_blocked_has_a_state_colour(self):
        self.assertIn("blocked", dash.STATE_COLORS)


if __name__ == "__main__":
    unittest.main()
