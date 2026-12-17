#!/usr/bin/env python3
"""Unit tests for the Jobs-tab scope (this project's jobs by default, * for
every project): job_in_dir and list_devin_sessions(None) in
scripts/sb-agents-helper.py; the * key, the . menu entry, the Settings toggle,
the scoped rows / queue and the job_scope dash pref in scripts/sb-agents-dash.py.

Run directly:  python3 tests/sb-agents/test_dash_scope.py
"""

import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Never shell out to a real `devin` when sessions.db is unusable.
os.environ.setdefault("SB_AGENTS_DEVIN_BIN", "sb-agents-test-no-devin")

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
helper = dash._helper

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
})
_watcher_patch = mock.patch.object(helper, "ensure_queue_watcher")


def setUpModule():
    _env_patch.start()
    _watcher_patch.start()


def tearDownModule():
    _watcher_patch.stop()
    _env_patch.stop()
    _tmp.cleanup()


def write_state(jobs_dir, jid, **fields):
    d = Path(jobs_dir) / jid
    d.mkdir(parents=True, exist_ok=True)
    state = {
        "name": jid, "state": "done", "createdAt": "2026-01-01T01:00:00Z",
        "updatedAt": "2026-01-01T01:00:00Z", **fields,
    }
    (d / "state.json").write_text(json.dumps(state))


def entry(qid, after, **kw):
    return {
        "id": qid, "after": [after], "backend": "claude", "category": "",
        "name": f"name {qid}", "prompt": f"prompt {qid}", "cwd": "/tmp",
        "group_id": "", "created": "2026-01-01T00:00:00.000Z", **kw,
    }


class FakeScr:
    def getmaxyx(self):
        return (30, 100)


class RealDash(dash.Dashboard):
    """Dashboard over a real temp jobs dir so reload() runs for real."""

    def __init__(self, jobs_dir, archive_dir, project_dir):
        self.scr = FakeScr()
        self.jobs_dir = jobs_dir
        self.archive_dir = archive_dir
        self.sidecar_path = jobs_dir / "sidecar.json"
        self.project_dir = project_dir
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0
        self.group_idx = 0
        self.search = ""
        self.expanded_chains = set()
        self.expanded_groups = set()
        self.groups = []
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
        self.jobs = []
        self.total_jobs = 0
        self.reload()

    def _devin_sessions(self, force=False):
        return [], set(), set()

    def _clamp_scroll(self):
        pass

    def goto(self, kind, **match):
        for i, r in enumerate(self.rows):
            if r["kind"] == kind and all(r.get(k) == v for k, v in match.items()):
                self.cursor = i
                return
        raise AssertionError(f"no {kind} row {match}")

    def job_ids(self):
        return [r["id"] for r in self.rows if r["kind"] == dash.ROW_JOB]

    def row_ids(self):
        return [r["id"] for r in self.rows]


class JobInDirTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.root, "repos", "x"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_inside_and_below(self):
        self.assertTrue(helper.job_in_dir({"cwd": self.root}, self.root))
        self.assertTrue(helper.job_in_dir({"cwd": self.root + "/"}, self.root))
        self.assertTrue(helper.job_in_dir(
            {"cwd": os.path.join(self.root, "repos", "x")}, self.root + "/"
        ))

    def test_outside(self):
        self.assertFalse(helper.job_in_dir({"cwd": self.tmp.name}, self.root))
        self.assertFalse(helper.job_in_dir({"cwd": self.root + "-other"}, self.root))
        self.assertFalse(helper.job_in_dir({"cwd": "/elsewhere"}, self.root))

    def test_no_cwd_counts_as_inside(self):
        self.assertTrue(helper.job_in_dir({}, self.root))
        self.assertTrue(helper.job_in_dir({"cwd": ""}, self.root))

    def test_root_slash_contains_everything(self):
        self.assertTrue(helper.job_in_dir({"cwd": "/anything/at/all"}, "/"))

    def test_symlinked_project_is_the_same_project(self):
        link = os.path.join(self.tmp.name, "link")
        os.symlink(self.root, link)
        self.assertTrue(helper.job_in_dir(
            {"cwd": os.path.join(link, "repos", "x")}, self.root
        ))
        self.assertTrue(helper.job_in_dir(
            {"cwd": os.path.join(self.root, "repos")}, link
        ))

    def test_is_workspace_job_still_uses_the_workspace(self):
        self.assertTrue(helper.is_workspace_job({"cwd": helper.WORKSPACE_STR}))
        self.assertTrue(helper.is_workspace_job({}))
        self.assertFalse(helper.is_workspace_job({"cwd": "/nowhere/else"}))


def _make_sessions_db(path, rows):
    """rows: (id, title, working_directory, last_activity_at, hidden)."""
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE sessions (id TEXT, title TEXT, working_directory TEXT,"
        " last_activity_at INTEGER, hidden INTEGER)"
    )
    con.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", rows)
    con.execute(
        "CREATE TABLE message_nodes (row_id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " session_id TEXT NOT NULL, node_id INTEGER NOT NULL,"
        " parent_node_id INTEGER, chat_message TEXT NOT NULL,"
        " created_at INTEGER NOT NULL, metadata TEXT,"
        " UNIQUE(session_id, node_id))"
    )
    con.commit()
    con.close()


class ListDevinSessionsAllDirsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "sessions.db")
        _make_sessions_db(self.db, [
            ("a", "A", "/w", 100, 0),
            ("b", "B", "/elsewhere", 200, 0),
            ("hid", "Hidden", "/w", 300, 1),
            ("c", "C", "/third", 400, 0),
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_none_lists_every_working_directory(self):
        got = helper.list_devin_sessions(None, db_path=self.db)
        self.assertEqual([s["id"] for s in got], ["c", "b", "a"])
        self.assertEqual(
            [s["working_directory"] for s in got], ["/third", "/elsewhere", "/w"]
        )

    def test_cwd_still_scopes(self):
        got = helper.list_devin_sessions("/w", db_path=self.db)
        self.assertEqual([s["id"] for s in got], ["a"])


class ScopeBase(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.jobs_dir = self.base / "jobs"
        self.jobs_dir.mkdir()
        self.archive_dir = self.base / "archive"
        self.archive_dir.mkdir()
        self.proj = self.base / "proj"
        (self.proj / "repos" / "x").mkdir(parents=True)
        self.other = self.base / "other"
        self.other.mkdir()
        self._orig_prefs = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.base / "prefs.json"
        write_state(self.jobs_dir, "here1", cwd=str(self.proj),
                    createdAt="2026-01-01T01:00:00Z")
        write_state(self.jobs_dir, "sub1", cwd=str(self.proj / "repos" / "x"),
                    createdAt="2026-01-01T02:00:00Z")
        write_state(self.jobs_dir, "other1", cwd=str(self.other),
                    createdAt="2026-01-01T03:00:00Z")
        write_state(self.jobs_dir, "nocwd", createdAt="2026-01-01T04:00:00Z")
        self.d = RealDash(self.jobs_dir, self.archive_dir, str(self.proj))

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig_prefs

    def prefs(self):
        return json.loads(dash.DASH_PREFS_FILE.read_text())


class DefaultScopeTests(ScopeBase):
    def test_lists_only_this_projects_jobs_by_default(self):
        d = self.d
        self.assertEqual(sorted(d.job_ids()), ["here1", "nocwd", "sub1"])
        self.assertEqual(d.total_jobs, 3)
        self.assertEqual(len(d.jobs), 4, "self.jobs stays complete")
        self.assertFalse(d._all_projects())
        parent = os.path.basename(os.path.dirname(d.project_dir))
        self.assertEqual(d._scope_label(), f"{parent}/proj")

    def test_pref_loader_defaults_and_validates(self):
        self.assertEqual(dash._load_job_scope({}), "project")
        self.assertEqual(dash._load_job_scope({"job_scope": "all"}), "all")
        self.assertEqual(dash._load_job_scope({"job_scope": "bogus"}), "project")
        self.assertEqual(dash._load_job_scope({"job_scope": 3}), "project")


class ToggleTests(ScopeBase):
    def test_star_shows_all_projects_and_back(self):
        d = self.d
        d._handle_key(ord("*"))
        self.assertTrue(d._all_projects())
        self.assertIn("other1", d.job_ids())
        self.assertEqual(d.total_jobs, 4)
        self.assertEqual(d._scope_label(), "all projects")
        self.assertEqual(self.prefs()["job_scope"], "all")
        self.assertIn("all projects", d.flash_msg)
        d._handle_key(ord("*"))
        self.assertFalse(d._all_projects())
        self.assertNotIn("other1", d.job_ids())
        self.assertEqual(self.prefs()["job_scope"], "project")
        self.assertIn("proj", d.flash_msg)

    def test_cursor_stays_on_the_job(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="sub1")
        d._action_toggle_scope()
        self.assertEqual(d.rows[d.cursor]["id"], "sub1")
        d._action_toggle_scope()
        self.assertEqual(d.rows[d.cursor]["id"], "sub1")

    def test_set_job_scope_ignores_unknown(self):
        self.d._set_job_scope("nope")
        self.assertFalse(self.d._all_projects())
        self.assertFalse(dash.DASH_PREFS_FILE.exists())

    def test_settings_toggle_and_value(self):
        d = self.d
        self.assertEqual(d._settings_job_scope_value(), "this project")
        d._settings_job_scope()
        self.assertEqual(d._settings_job_scope_value(), "all projects")
        self.assertEqual(self.prefs()["job_scope"], "all")

    def test_stored_pref_applies_on_the_next_launch(self):
        dash.DASH_PREFS_FILE.write_text(json.dumps({"job_scope": "all"}))
        d = RealDash(self.jobs_dir, self.archive_dir, str(self.proj))
        d.job_scope = dash._load_job_scope()
        d._rebuild_rows()
        self.assertIn("other1", d.job_ids())


class ActionsMenuTests(ScopeBase):
    def entries(self):
        d = self.d
        d._fuzzy_pick = mock.Mock(return_value=None)
        d._action_menu()
        return d._fuzzy_pick.call_args[0][1]

    def test_menu_offers_the_toggle_with_the_right_label(self):
        self.d.goto(dash.ROW_JOB, id="here1")
        self.assertIn(
            ("Show jobs from all projects", "*", "_action_toggle_scope", ()),
            self.entries(),
        )
        self.d.job_scope = "all"
        self.assertIn(
            ("Show only this project's jobs", "*", "_action_toggle_scope", ()),
            self.entries(),
        )

    def test_choosing_the_entry_toggles(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="here1")
        d._fuzzy_pick = mock.Mock(return_value=dash.job_scope_entry(False))
        d._action_menu()
        self.assertTrue(d._all_projects())
        self.assertIn("other1", d.job_ids())

    def test_pure_entry_builder_is_unchanged(self):
        row = {"kind": dash.ROW_JOB, "id": "here1", "state": "done"}
        self.assertNotIn(
            "_action_toggle_scope",
            [e[2] for e in dash.job_action_entries(row, 0)],
        )


class QueueScopeTests(ScopeBase):
    def test_queued_rows_follow_their_parent(self):
        helper.write_queue(self.jobs_dir, [
            entry("qa", "other1"),
            entry("qb", "queued:qa"),
            entry("qc", "here1"),
        ])
        d = self.d
        d.reload()
        ids = d.row_ids()
        self.assertIn("queued:qc", ids)
        self.assertNotIn("queued:qa", ids)
        self.assertNotIn("queued:qb", ids)
        self.assertEqual(len(d.queue), 3, "self.queue stays complete")
        d._action_toggle_scope()
        ids = d.row_ids()
        for q in ("queued:qa", "queued:qb", "queued:qc"):
            self.assertIn(q, ids)


class DevinScopeTests(ScopeBase):
    def sessions(self, scope, force=False):
        d = self.d
        d.job_scope = scope
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=[]) as lds, \
                mock.patch.object(helper, "devin_session_signals",
                                  return_value=(set(), set())):
            dash.Dashboard._devin_sessions(d, force)
        return lds

    def test_project_scope_lists_the_cwd_all_lists_every_dir(self):
        self.d._devin_cache = None
        self.sessions("project", force=True).assert_called_once_with(os.getcwd())
        self.sessions("all", force=True).assert_called_once_with(None)

    def test_cache_is_per_scope(self):
        self.d._devin_cache = None
        self.sessions("project", force=True)
        self.sessions("project").assert_not_called()
        self.sessions("all").assert_called_once_with(None)
        self.sessions("all").assert_not_called()
        self.sessions("project").assert_called_once_with(os.getcwd())

    def test_old_two_tuple_cache_still_counts_for_project_scope(self):
        self.d._devin_cache = (dash.time.monotonic(), ([], set(), set()))
        self.sessions("project").assert_not_called()


if __name__ == "__main__":
    unittest.main()
