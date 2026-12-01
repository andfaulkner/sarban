#!/usr/bin/env python3
"""Unit tests for Devin session support in the sb-agents-helper.py CLI
subcommands (list, tag, archive, restore, prompts, rename, zombies, pins,
doctor). Devin discovery is monkeypatched; no devin binary is run.

Run directly:  python3 tests/sb-agents/test_cli_devin.py
"""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "helper", SCRIPTS_DIR / "sb-agents-helper.py"
)
helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helper)

OPEN_ID = "aaaa1111-open"
STOPPED_ID = "bbbb2222-stopped"
OTHER_ID = "bbbb3333-other"


def _session(sid, title, **kw):
    sess = {
        "id": sid,
        "working_directory": helper.WORKSPACE_STR,
        "last_activity_at": 1700000000,
        "title": title,
    }
    sess.update(kw)
    return sess


SESSIONS = [
    _session(OPEN_ID, "Open one"),
    _session(STOPPED_ID, "Stopped one"),
    _session(OTHER_ID, "Other stopped"),
]


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.jobs_dir = root / "jobs"
        self.jobs_dir.mkdir()
        self.archive_dir = root / "archive"
        self.sidecar = root / "sidecar.json"
        self.log = root / "archive.log"
        self.transcripts = root / "transcripts"
        self.transcripts.mkdir()
        self.sessions = list(SESSIONS)

        env = mock.patch.dict(
            os.environ, {
                "SB_AGENTS_DEVIN_BIN": "sb-agents-test-no-devin",
                "SB_AGENTS_PR_LINKS_CACHE": str(root / "pr-links.json"),
                "SB_AGENTS_REPO_ABBREVS": str(root / "abbrevs.json"),
                "SB_AGENTS_JIRA_CACHE": str(root / "jira-cache.json"),
            }
        )
        env.start()
        self.addCleanup(env.stop)

        pids = {OPEN_ID: os.getpid()}
        patches = [
            mock.patch.object(
                helper, "list_devin_sessions",
                side_effect=lambda cwd, timeout=5: list(self.sessions),
            ),
            mock.patch.object(
                helper, "devin_lock_pid",
                side_effect=lambda sid, locks_dir=None: pids.get(sid),
            ),
            mock.patch.object(
                helper, "find_devin_transcript",
                side_effect=lambda sid: (
                    str(self.transcripts / f"{sid}.json")
                    if (self.transcripts / f"{sid}.json").is_file() else ""
                ),
            ),
            mock.patch.object(helper, "read_roster", return_value={}),
            mock.patch.object(
                helper, "_read_process_table", return_value=({}, {})
            ),
            mock.patch.object(helper, "load_hidden_columns", return_value=set()),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def run_cmd(self, *argv):
        args = helper.build_parser().parse_args([
            "--jobs-dir", str(self.jobs_dir),
            "--sidecar", str(self.sidecar),
            "--archive-dir", str(self.archive_dir),
            "--archive-log", str(self.log),
            *argv,
        ])
        fn = {
            "list": helper.cmd_list, "tag": helper.cmd_tag,
            "archive": helper.cmd_archive, "restore": helper.cmd_restore,
            "prompts": helper.cmd_prompts, "rename": helper.cmd_rename,
            "zombies": helper.cmd_zombies, "pins": helper.cmd_pins,
            "doctor": helper.cmd_doctor,
            "devin-sessions": helper.cmd_devin_sessions,
            "devin-state": helper.cmd_devin_state,
        }[args.command]
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                fn(args)
            except SystemExit as e:
                code = e.code
        return out.getvalue(), err.getvalue(), code

    def write_sidecar(self, data):
        self.sidecar.write_text(json.dumps(data))

    def read_sidecar(self):
        return json.loads(self.sidecar.read_text())

    def make_claude_job(self, jid, **kw):
        d = self.jobs_dir / jid
        d.mkdir()
        state = {
            "state": "done", "name": f"claude {jid}",
            "createdAt": "2026-01-01T00:00:00Z",
            "updatedAt": "2026-01-01T00:00:00Z",
            "sessionId": jid, "cwd": helper.WORKSPACE_STR,
        }
        state.update(kw)
        (d / "state.json").write_text(json.dumps(state))


class TestSharedPieces(CliTestCase):
    def test_job_category_has_no_devin_default(self):
        job = {"backend": "devin", "name": "zzz"}
        self.assertEqual(helper.job_category(job, {}), "")
        self.assertEqual(helper.job_category(job, {"category": "X"}), "X")
        self.assertEqual(helper.job_category({"name": "zzz"}, {}), "")

    def test_is_zombie(self):
        self.assertTrue(helper.is_zombie({"backend": "devin", "state": "open"}))
        self.assertFalse(helper.is_zombie({"backend": "devin", "state": "stopped"}))
        self.assertTrue(helper.is_zombie({"state": "working"}))
        self.assertFalse(helper.is_zombie({"state": "open"}))

    def test_write_devin_name(self):
        sc = {}
        self.assertEqual(helper.write_devin_name(sc, "s", "a", "a"), "Name unchanged")
        self.assertEqual(sc, {})
        self.assertIsNone(helper.write_devin_name(sc, "s", "[ABC] new", "old"))
        self.assertEqual(sc["s"]["category"], "ABC")
        helper.write_devin_name(sc, "s", "newer", "[ABC] new")
        self.assertEqual(sc["s"]["originalName"], "old")

    def test_partial_devin_id_resolution(self):
        ids = [OPEN_ID, STOPPED_ID, OTHER_ID]
        self.assertEqual(
            helper._resolve_job_id("aaaa", self.jobs_dir, ids), OPEN_ID
        )
        self.assertEqual(
            helper._resolve_job_id("bbbb2", self.jobs_dir, ids), STOPPED_ID
        )
        _, err = None, io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(helper._resolve_job_id("bbbb", self.jobs_dir, ids))
        self.assertIn("Ambiguous", err.getvalue())

    def test_workspace_job_accepts_devin_job(self):
        job = helper.devin_session_to_job(_session(STOPPED_ID, "t"))
        self.assertTrue(helper.is_workspace_job(job))


class TestList(CliTestCase):
    def test_merges_claude_and_devin(self):
        self.make_claude_job("cccc0000")
        out, _, _ = self.run_cmd("list", "--json")
        rows = json.loads(out)
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id["cccc0000"]["backend"], "claude")
        self.assertEqual(by_id[OPEN_ID]["backend"], "devin")
        self.assertEqual(by_id[OPEN_ID]["category"], "")
        self.assertEqual(len(rows), 4)

    def test_backend_filter(self):
        self.make_claude_job("cccc0000")
        rows = json.loads(self.run_cmd("list", "--json", "--backend", "devin")[0])
        self.assertEqual({r["backend"] for r in rows}, {"devin"})
        rows = json.loads(self.run_cmd("list", "--json", "--backend", "claude")[0])
        self.assertEqual([r["id"] for r in rows], ["cccc0000"])

    def test_claude_codes_own_backend_value_counts_as_claude(self):
        self.make_claude_job("cccc0000", backend="daemon")
        rows = json.loads(self.run_cmd("list", "--json", "--backend", "claude")[0])
        self.assertEqual([(r["id"], r["backend"]) for r in rows],
                         [("cccc0000", "claude")])

    def test_state_filter_over_merged_set(self):
        rows = json.loads(self.run_cmd("list", "--json", "--state", "open")[0])
        self.assertEqual([r["id"] for r in rows], [OPEN_ID])

    def test_archived_flag_swaps_devin_set(self):
        self.write_sidecar({STOPPED_ID: {"backend": "devin", "archivedAt": "x"}})
        live = json.loads(self.run_cmd("list", "--json")[0])
        self.assertNotIn(STOPPED_ID, {r["id"] for r in live})
        arch = json.loads(self.run_cmd("list", "--json", "--archived")[0])
        self.assertEqual([r["id"] for r in arch], [STOPPED_ID])

    def test_display_name_and_tag_filter(self):
        self.write_sidecar({OPEN_ID: {"displayName": "Renamed", "category": "FOO"}})
        rows = json.loads(self.run_cmd("list", "--json", "--tag", "FOO")[0])
        self.assertEqual([(r["id"], r["name"]) for r in rows], [(OPEN_ID, "Renamed")])

    def test_text_row_has_no_devin_tag(self):
        out, _, _ = self.run_cmd("list")
        self.assertNotIn("[DEVIN]", out)


class TestTag(CliTestCase):
    def test_tag_by_partial_devin_id(self):
        self.run_cmd("tag", "aaaa", "--category", "FOO")
        self.assertEqual(self.read_sidecar()[OPEN_ID]["category"], "FOO")

    def test_auto_covers_devin(self):
        self.sessions = [_session(OPEN_ID, "Review the thing")]
        self.run_cmd("tag", "--auto")
        self.assertEqual(self.read_sidecar()[OPEN_ID]["category"], "REVIEW")

    def test_auto_does_not_persist_devin_fallback(self):
        self.sessions = [_session(OPEN_ID, "zzz qqq")]
        self.run_cmd("tag", "--auto")
        self.assertNotIn(OPEN_ID, self.read_sidecar())


class TestArchive(CliTestCase):
    def test_archive_stopped_session(self):
        out, err, code = self.run_cmd("archive", "bbbb2")
        self.assertEqual(code, 0, err)
        out, err, code = self.run_cmd("archive", "bbbb2", "--yes")
        self.assertEqual(code, 0, err)
        meta = self.read_sidecar()[STOPPED_ID]
        self.assertEqual(meta["backend"], "devin")
        self.assertEqual(meta["originalName"], "Stopped one")
        self.assertIn("archivedAt", meta)
        self.assertFalse(self.archive_dir.exists())
        self.assertIn(f"ARCHIVE {STOPPED_ID}", self.log.read_text())

    def test_dry_run_marks_devin_and_writes_nothing(self):
        out, _, _ = self.run_cmd("archive", "bbbb2")
        self.assertIn("[devin]", out)
        self.assertFalse(self.sidecar.exists())

    def test_open_session_refused(self):
        _, err, code = self.run_cmd("archive", "aaaa", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("stop it before archiving", err)
        self.assertFalse(self.sidecar.exists())

    def test_older_than_includes_stopped_skips_open_and_keep(self):
        self.write_sidecar({OTHER_ID: {"tags": ["keep"]}})
        out, _, _ = self.run_cmd("archive", "--older-than", "1d", "--yes")
        meta = self.read_sidecar()
        self.assertIn("archivedAt", meta[STOPPED_ID])
        self.assertNotIn("archivedAt", meta[OTHER_ID])
        self.assertNotIn(OPEN_ID, meta)
        self.assertFalse(self.archive_dir.exists())


class TestRestore(CliTestCase):
    def test_restore_clears_archivedat_keeps_display_name(self):
        self.write_sidecar({STOPPED_ID: {
            "backend": "devin", "archivedAt": "x", "displayName": "Mine",
        }})
        out, err, code = self.run_cmd("restore", "bbbb2")
        self.assertEqual(code, 0, err)
        meta = self.read_sidecar()[STOPPED_ID]
        self.assertNotIn("archivedAt", meta)
        self.assertEqual(meta["displayName"], "Mine")
        self.assertIn(f"RESTORE {STOPPED_ID}", self.log.read_text())
        live = json.loads(self.run_cmd("list", "--json")[0])
        self.assertIn(STOPPED_ID, {r["id"] for r in live})


class TestPrompts(CliTestCase):
    def _transcript(self):
        (self.transcripts / f"{OPEN_ID}.json").write_text(json.dumps({"steps": [
            {"source": "user", "message": "first prompt"},
            {"source": "agent", "message": "reply"},
            {"source": "user", "message": "x" * 50},
        ]}))

    def test_prompts_from_atif(self):
        self._transcript()
        out, _, code = self.run_cmd("prompts", "aaaa", "--json", "--max-chars", "10")
        data = json.loads(out)
        self.assertEqual(data["prompts"], ["first prompt"[:10] + " …[truncated]",
                                           "x" * 10 + " …[truncated]"])
        self.assertTrue(data["transcript"].endswith(f"{OPEN_ID}.json"))

    def test_missing_transcript_errors(self):
        _, err, code = self.run_cmd("prompts", "aaaa")
        self.assertEqual(code, 1)
        self.assertIn("no transcript found", err)


class TestRename(CliTestCase):
    def test_rename_open_session_without_force(self):
        out, err, code = self.run_cmd("rename", "aaaa", "[ABC-1]", "shiny")
        self.assertEqual(code, 0, err)
        meta = self.read_sidecar()[OPEN_ID]
        self.assertEqual(meta["displayName"], "[ABC-1] shiny")
        self.assertEqual(meta["originalName"], "Open one")
        self.assertEqual(meta["category"], "ABC-1")
        self.assertIn(f"RENAME {OPEN_ID}", self.log.read_text())
        rows = json.loads(self.run_cmd("list", "--json")[0])
        self.assertIn("[ABC-1] shiny", {r["name"] for r in rows})

    def test_rename_unchanged(self):
        out, _, _ = self.run_cmd("rename", "aaaa", "Open one")
        self.assertIn("Name unchanged", out)
        self.assertFalse(self.sidecar.exists())


class TestZombies(CliTestCase):
    def test_open_devin_is_zombie(self):
        out, _, _ = self.run_cmd("zombies")
        self.assertIn("1 zombie", out)
        self.assertIn(OPEN_ID[:8], out)
        self.assertNotIn(STOPPED_ID[:8], out)
        self.assertIn("devin rm <id>", out)
        self.assertIn("claude rm <id>", out)


class TestPins(CliTestCase):
    def test_pinned_devin_not_orphaned(self):
        (self.jobs_dir / "pins.json").write_text(
            json.dumps([OPEN_ID, STOPPED_ID, "gone0000"])
        )
        self.write_sidecar({STOPPED_ID: {"backend": "devin", "archivedAt": "x"}})
        out, _, _ = self.run_cmd("pins")
        self.assertEqual(out.count("ORPHANED"), 1)
        self.assertIn("Open one", out)
        self.assertIn("gone0000"[:8], out)


class TestDoctor(CliTestCase):
    def test_stale_devin_record_in_this_cwd_reported(self):
        self.sessions = [_session(OPEN_ID, "Open one", working_directory=os.getcwd())]
        (self.jobs_dir / "pins.json").write_text(json.dumps([OPEN_ID]))
        self.write_sidecar({
            "dead0000": {"backend": "devin", "cwd": os.getcwd()},
            OPEN_ID: {"backend": "devin", "cwd": os.getcwd()},
        })
        out, _, _ = self.run_cmd("doctor")
        self.assertIn("1 stale Devin record(s)", out)
        self.assertIn("dead0000", out)
        self.assertNotIn("unknown job IDs", out)

    def test_other_cwd_and_legacy_records_not_flagged(self):
        self.sessions = [_session(OPEN_ID, "Open one", working_directory=os.getcwd())]
        self.write_sidecar({
            "elsewhere": {"backend": "devin", "cwd": "/some/other/dir"},
            "legacy00": {"backend": "devin", "displayName": "x"},
        })
        out, _, _ = self.run_cmd("doctor")
        self.assertNotIn("stale Devin", out)
        self.assertNotIn("unknown job IDs", out)

    def test_live_devin_not_flagged(self):
        (self.jobs_dir / "pins.json").write_text(json.dumps([OPEN_ID]))
        self.write_sidecar({OPEN_ID: {"backend": "devin", "displayName": "x"}})
        out, _, _ = self.run_cmd("doctor")
        self.assertNotIn("stale Devin", out)
        self.assertNotIn("unknown job IDs", out)


class TestRecordsCwd(CliTestCase):
    def test_rename_and_archive_record_cwd(self):
        self.run_cmd("rename", "aaaa", "new name")
        self.run_cmd("archive", "bbbb2", "--yes")
        sc = self.read_sidecar()
        self.assertEqual(sc[OPEN_ID]["cwd"], helper.WORKSPACE_STR)
        self.assertEqual(sc[STOPPED_ID]["cwd"], helper.WORKSPACE_STR)

    def test_single_devin_list_call_for_rename(self):
        helper.list_devin_sessions.reset_mock()
        self.run_cmd("rename", "aaaa", "new name")
        self.assertEqual(helper.list_devin_sessions.call_count, 1)


class TestChainRunnerCommands(CliTestCase):
    def state(self, sess, signals=(set(), set())):
        with mock.patch.object(
            helper, "devin_session_by_id", return_value=sess
        ), mock.patch.object(
            helper, "devin_session_signals", return_value=signals
        ):
            return self.run_cmd("devin-state", OPEN_ID)

    def test_devin_sessions_prints_ids(self):
        out, _, code = self.run_cmd("devin-sessions")
        self.assertEqual(out.split(), [OPEN_ID, STOPPED_ID, OTHER_ID])
        self.assertEqual(code, 0)

    def test_devin_sessions_empty_on_failure(self):
        with mock.patch.object(
            helper, "list_devin_sessions", side_effect=OSError("boom")
        ):
            out, _, code = self.run_cmd("devin-sessions")
        self.assertEqual((out, code), ("", 0))

    def test_state_open(self):
        sess = dict(_session(OPEN_ID, "t"), acu=0.5)
        out, _, code = self.state(sess)
        self.assertEqual(out, "open\t-\t0.50\n")
        self.assertEqual(code, 0)

    def test_state_pending_is_blocked(self):
        sess = dict(_session(OPEN_ID, "t"), acu=None)
        out, _, _ = self.state(sess, ({OPEN_ID}, set()))
        self.assertEqual(out, "blocked\tpending\t-\n")

    def test_state_stopped_keeps_ignored_signal(self):
        sess = dict(_session(STOPPED_ID, "t"), acu=1.0)
        with mock.patch.object(
            helper, "devin_session_by_id", return_value=sess
        ), mock.patch.object(
            helper, "devin_session_signals", return_value=(set(), {STOPPED_ID})
        ):
            out, _, _ = self.run_cmd("devin-state", STOPPED_ID)
        self.assertEqual(out, "stopped\tignored\t1.00\n")

    def test_state_unknown_session(self):
        out, _, code = self.state(None)
        self.assertEqual(out, "unknown\t-\t-\n")
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
