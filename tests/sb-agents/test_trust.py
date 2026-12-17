#!/usr/bin/env python3
"""Unit tests for the Claude Code trust check: the helper's dir_trusted,
write_trust, ask_trust and `trust` command, and the dashboard's
_ensure_trusted with the launch, queue and chain paths that call it.

Run directly:  python3 tests/sb-agents/test_trust.py

Nothing here runs the real claude or reads the real ~/.claude.json: the
config is a temp file and Claude Code is a small Python script.
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_jira as tj  # noqa: E402

dash = tj.dash
helper = dash._helper
HELPER_PATH = HERE.parent.parent / "scripts" / "sb-agents-helper.py"

# A stand-in for `claude /exit`: argv is (config, mode). "yes" saves the
# answer as Claude Code does and exits; "no" exits without it; "stay" saves
# it and then stays open, like a version that does not take /exit.
FAKE_CLAUDE = textwrap.dedent("""\
    import json, os, sys, time
    config, mode = sys.argv[1], sys.argv[2]
    if mode in ("yes", "stay"):
        try:
            data = json.load(open(config))
        except OSError:
            data = {}
        data.setdefault("projects", {})[os.path.realpath(os.getcwd())] = {
            "hasTrustDialogAccepted": True}
        json.dump(data, open(config, "w"))
    if mode == "stay":
        time.sleep(60)
    sys.exit(1 if mode == "no" else 0)
""")


class _Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.config = self.tmp / "claude.json"
        self.project = self.tmp / "project"
        (self.project / "sub").mkdir(parents=True)
        self.fake = self.tmp / "fake_claude.py"
        self.fake.write_text(FAKE_CLAUDE)

    def trust(self, folder):
        self.config.write_text(json.dumps(
            {"projects": {str(folder): {"hasTrustDialogAccepted": True}}}))

    def argv(self, mode):
        return [sys.executable, str(self.fake), str(self.config), mode]


class DirTrustedTests(_Temp):
    def test_no_config_file_means_not_trusted(self):
        self.assertFalse(helper.dir_trusted(self.project, self.config))

    def test_a_trusted_folder_covers_the_folders_in_it(self):
        self.trust(self.project)
        self.assertTrue(helper.dir_trusted(self.project, self.config))
        self.assertTrue(helper.dir_trusted(self.project / "sub", self.config))
        self.assertFalse(helper.dir_trusted(self.tmp, self.config))

    def test_a_config_that_cannot_be_read_does_not_block(self):
        self.config.write_text("{not json")
        self.assertTrue(helper.dir_trusted(self.project, self.config))


class ConfigFileTests(unittest.TestCase):
    def path(self, **env):
        keep = {k: v for k, v in os.environ.items()
                if k not in ("SB_AGENTS_CLAUDE_CONFIG", "CLAUDE_CONFIG_DIR")}
        with mock.patch.dict(os.environ, {**keep, **env}, clear=True):
            return helper._claude_config_file()

    def test_the_home_file_by_default(self):
        self.assertEqual(self.path(), Path.home() / ".claude.json")

    def test_claude_config_dir_moves_it(self):
        self.assertEqual(self.path(CLAUDE_CONFIG_DIR="/x/cfg"),
                         Path("/x/cfg/.claude.json"))

    def test_the_override_wins(self):
        self.assertEqual(
            self.path(CLAUDE_CONFIG_DIR="/x/cfg", SB_AGENTS_CLAUDE_CONFIG="/y.json"),
            Path("/y.json"))


class WriteTrustTests(_Temp):
    def test_creates_config_when_missing(self):
        self.assertEqual(helper.write_trust(self.project, self.config), "")
        self.assertTrue(helper.dir_trusted(self.project, self.config))

    def test_preserves_existing_config_keys(self):
        self.config.write_text(json.dumps({"foo": "bar"}))
        self.assertEqual(helper.write_trust(self.project, self.config), "")
        data = json.loads(self.config.read_text())
        self.assertEqual(data["foo"], "bar")
        self.assertTrue(helper.dir_trusted(self.project, self.config))

    def test_preserves_other_trusted_folders(self):
        self.trust(self.project / "other")
        self.assertEqual(helper.write_trust(self.project, self.config), "")
        self.assertTrue(helper.dir_trusted(self.project, self.config))
        self.assertTrue(helper.dir_trusted(self.project / "other", self.config))

    def test_preserves_existing_project_entry_keys(self):
        self.config.write_text(json.dumps(
            {"projects": {str(self.project): {"custom": 42}}}))
        self.assertEqual(helper.write_trust(self.project, self.config), "")
        data = json.loads(self.config.read_text())
        entry = data["projects"][str(self.project)]
        self.assertTrue(entry["hasTrustDialogAccepted"])
        self.assertEqual(entry["custom"], 42)

    def test_malformed_config_is_the_error(self):
        self.config.write_text("{not json")
        self.assertNotEqual(helper.write_trust(self.project, self.config), "")

    def test_read_only_dir_is_the_error(self):
        ro = self.tmp / "ro"
        ro.mkdir()
        ro.chmod(0o555)
        self.addCleanup(lambda: ro.chmod(0o755))
        err = helper.write_trust(self.project, ro / "claude.json")
        self.assertNotEqual(err, "")


class AskTrustTests(_Temp):
    def ask(self, mode, folder=None):
        return helper.ask_trust(
            folder or self.project, argv=self.argv(mode), config_path=self.config)

    def test_yes_is_saved_by_claude_code_and_reported(self):
        self.assertEqual(self.ask("yes"), "")
        self.assertTrue(helper.dir_trusted(self.project, self.config))

    def test_no_leaves_the_folder_untrusted(self):
        self.assertEqual(self.ask("no"), helper.TRUST_NOT_TRUSTED)
        self.assertFalse(helper.dir_trusted(self.project, self.config))

    def test_claude_code_runs_in_the_folder_it_asks_about(self):
        self.assertEqual(self.ask("yes", self.project / "sub"), "")
        self.assertTrue(helper.dir_trusted(self.project / "sub", self.config))
        self.assertFalse(helper.dir_trusted(self.project, self.config))

    def test_nothing_is_opened_for_a_trusted_folder(self):
        self.trust(self.project)
        with mock.patch.object(helper.subprocess, "Popen") as popen:
            self.assertEqual(self.ask("no"), "")
        popen.assert_not_called()

    def test_a_claude_that_cannot_start_is_the_error(self):
        err = helper.ask_trust(
            self.project, argv=[str(self.tmp / "missing")], config_path=self.config)
        self.assertTrue(err)
        self.assertNotEqual(err, helper.TRUST_NOT_TRUSTED)

    def test_a_claude_that_stays_open_is_closed_once_the_answer_is_saved(self):
        with mock.patch.object(helper, "TRUST_CLOSE_SECS", 0.2), \
                mock.patch.object(helper, "TRUST_POLL_SECS", 0.05):
            self.assertEqual(self.ask("stay"), "")

    def test_the_default_opens_claude_with_exit_as_its_prompt(self):
        self.assertEqual(helper.TRUST_PROMPT_ARGV, ("claude", "/exit"))


class TrustCommandTests(_Temp):
    def run_cli(self, *args):
        env = {**os.environ, "SB_AGENTS_CLAUDE_CONFIG": str(self.config)}
        return subprocess.run(
            [sys.executable, str(HELPER_PATH), "trust", *args],
            capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)

    def test_check_says_no_without_opening_anything(self):
        proc = self.run_cli("--check", str(self.project))
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (1, "", ""))

    def test_a_trusted_folder_exits_zero(self):
        self.trust(self.project)
        for args in (("--check", str(self.project)), (str(self.project / "sub"),)):
            self.assertEqual(self.run_cli(*args).returncode, 0)

    def test_without_a_terminal_it_only_says_so(self):
        proc = self.run_cli(str(self.project))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("does not trust", proc.stderr)
        self.assertIn("on a terminal", proc.stderr)


class _Released:
    """Stands in for Dashboard._terminal_released; counts its uses."""

    def __init__(self):
        self.count = 0

    def __call__(self):
        return self

    def __enter__(self):
        self.count += 1

    def __exit__(self, *exc):
        return False


def make_dash():
    d = tj.make_dash(tab=dash.TAB_JOBS)
    d._terminal_released = _Released()
    d.reload = mock.Mock()
    d._select_by_id = mock.Mock()
    d._rebuild_rows = mock.Mock()
    d.draw = mock.Mock()
    d._row_name = lambda rid: "parent"
    return d


def untrusted(answer):
    """Patches for a folder Claude Code does not trust.  answer="" means the
    user trusts it (dialog returns "yes", write_trust succeeds); anything
    else means decline (dialog returns None)."""
    dialog_return = "yes" if answer == "" else None
    return (
        mock.patch.object(dash._helper, "dir_trusted", return_value=False),
        mock.patch.object(dash._helper, "write_trust", return_value=""),
        mock.patch.object(dash.Dashboard, "_choice_dialog",
                          return_value=dialog_return),
    )


class EnsureTrustedTests(unittest.TestCase):
    def test_a_trusted_folder_opens_nothing(self):
        d = make_dash()
        with mock.patch.object(dash._helper, "dir_trusted", return_value=True), \
                mock.patch.object(dash._helper, "write_trust") as write:
            self.assertTrue(d._ensure_trusted("/some/where"))
        write.assert_not_called()

    def test_yes_writes_the_trust_flag(self):
        d = make_dash()
        trusted, write, dialog = untrusted("")
        with trusted, write as write_mock, dialog as dialog_mock:
            self.assertTrue(d._ensure_trusted("/some/where", "Launch cancelled"))
        dialog_mock.assert_called_once()
        write_mock.assert_called_once_with("/some/where")
        self.assertEqual(d.flash_msg, "")

    def test_no_is_the_flash(self):
        d = make_dash()
        trusted, write, dialog = untrusted(helper.TRUST_NOT_TRUSTED)
        with trusted, write as write_mock, dialog:
            self.assertFalse(d._ensure_trusted("/some/where", "Launch cancelled"))
        write_mock.assert_not_called()
        self.assertEqual(d.flash_msg, "Launch cancelled: folder not trusted")

    def test_write_failure_is_the_flash(self):
        d = make_dash()
        with mock.patch.object(dash._helper, "dir_trusted", return_value=False), \
                mock.patch.object(dash._helper, "write_trust",
                                  return_value="permission denied") as write, \
                mock.patch.object(dash.Dashboard, "_choice_dialog",
                                  return_value="yes"):
            self.assertFalse(d._ensure_trusted("/some/where", "Launch cancelled"))
        write.assert_called_once()
        self.assertEqual(d.flash_msg, "Launch cancelled: permission denied")


class LaunchPathTests(unittest.TestCase):
    """Each path that starts or queues a Claude job asks first, and does
    nothing after a no."""

    def refused(self, d, call):
        trusted, write, dialog = untrusted(helper.TRUST_NOT_TRUSTED)
        with trusted as trusted_mock, write, dialog, \
                mock.patch.object(dash.subprocess, "run") as run, \
                mock.patch.object(dash.subprocess, "Popen") as popen, \
                mock.patch.object(dash._helper, "enqueue") as enqueue, \
                mock.patch.object(dash._helper, "claim_queue_entry") as claim, \
                mock.patch.object(dash._helper, "start_chain_entry") as start:
            call(d)
        for started in (run, popen, enqueue, claim, start):
            started.assert_not_called()
        return trusted_mock

    def test_a_new_job(self):
        d = make_dash()
        trusted = self.refused(d, lambda d: d._launch_job("", "go", "body"))
        trusted.assert_called_once_with(os.getcwd())
        self.assertEqual(d.flash_msg, "Launch cancelled: folder not trusted")

    def test_a_new_job_starts_after_a_yes(self):
        d = make_dash()
        d.sidecar_path = d.jobs_dir / "meta.json"
        d.sidecar = {}
        d._save_sidecar = mock.Mock()
        d._find_new_job = lambda before, name: "newjob01"
        done = subprocess.CompletedProcess([], 0, "", "")
        trusted, write, dialog = untrusted("")
        with trusted, write, dialog, \
                mock.patch.object(dash.subprocess, "run", return_value=done) as run, \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])):
            d._launch_job("", "go", "body", open_after=False)
        self.assertEqual(run.call_args.args[0],
                         ["claude", "--bg", "--name", "go", "body"])
        self.assertEqual(d.flash_msg, "Launched: go")

    def test_a_queued_claude_job(self):
        d = make_dash()
        self.refused(d, lambda d: d._enqueue_after(
            ["j1"], "claude", "", "next", "do it", None))
        self.assertEqual(d.flash_msg, "Not queued: folder not trusted")

    def test_a_queued_devin_session_is_not_asked(self):
        d = make_dash()
        with mock.patch.object(dash._helper, "dir_trusted", return_value=False), \
                mock.patch.object(dash._helper, "write_trust") as write, \
                mock.patch.object(dash._helper, "enqueue",
                                  side_effect=lambda jobs_dir, entry, **k: entry):
            d._enqueue_after(["j1"], "devin", "", "next", "do it", None)
        write.assert_not_called()
        self.assertEqual(d.flash_msg, "Queued after parent: next")

    def test_a_queued_job_started_now_asks_about_its_own_folder(self):
        d = make_dash()
        with tempfile.TemporaryDirectory() as folder:
            d.queue = [{"id": "q1", "cwd": folder, "backend": "claude"}]
            d._confirm = mock.Mock(return_value=True)
            row = {"qid": "q1", "id": "queued:q1", "name": "next",
                   "backend": "claude"}
            trusted = self.refused(d, lambda d: d._action_launch_queued_now(row))
            trusted.assert_called_once_with(folder)
        self.assertEqual(d.flash_msg, "Launch cancelled: folder not trusted")

    def test_a_parked_job_resumed_now_is_not_asked(self):
        d = make_dash()
        d.queue = []
        d._confirm = mock.Mock(return_value=True)
        d._show_working = mock.Mock()
        row = {"qid": "q1", "id": "queued:q1", "name": "next",
               "backend": "claude", "held": True}
        with mock.patch.object(dash._helper, "dir_trusted", return_value=False), \
                mock.patch.object(dash._helper, "write_trust") as write, \
                mock.patch.object(dash._helper, "claim_queue_entry",
                                  return_value=None):
            d._action_launch_queued_now(row)
        write.assert_not_called()
        self.assertEqual(d.flash_msg, "Already launched or removed")

    def test_a_queued_chain_started_now(self):
        d = make_dash()
        d.queue = []
        d._confirm = mock.Mock(return_value=True)
        row = {"qid": "q1", "id": "queued:q1", "name": "chain",
               "chain_header": True}
        self.refused(d, lambda d: d._launch_queued_chain_now(row))
        self.assertEqual(d.flash_msg, "Chain not started: folder not trusted")

    def test_a_chain_put_in_a_queue(self):
        d = make_dash()
        target = {"root": "j1", "name": "queue", "root_name": "job"}
        d._move_targets = lambda skip: [target]
        d._fuzzy_pick = mock.Mock(return_value=target)
        chain = {"title": "X", "path": "/nowhere/x-prompt.md"}
        with mock.patch.object(dash._chains, "project_root",
                               return_value="/nowhere"):
            trusted = self.refused(
                d, lambda d: self.assertFalse(d._enqueue_chain(chain)))
        trusted.assert_called_once_with("/nowhere")
        self.assertEqual(d.flash_msg, "Not queued: folder not trusted")

    def test_a_chain_file(self):
        d = make_dash()
        d._confirm = mock.Mock(return_value=True)
        item = {"steps": 2, "rel": "docs/prompts/x-prompt.md", "title": "X",
                "path": "/nowhere/x-prompt.md"}
        trusted, write, dialog = untrusted(helper.TRUST_NOT_TRUSTED)
        with trusted, write, dialog, \
                mock.patch.object(dash.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], 1)), \
                mock.patch.object(dash.subprocess, "Popen") as popen:
            self.assertFalse(d._launch_chain_file(item))
        popen.assert_not_called()
        self.assertEqual(d.flash_msg, "Chain not started: folder not trusted")


if __name__ == "__main__":
    unittest.main()
