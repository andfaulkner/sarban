#!/usr/bin/env python3
"""Unit tests for the `H` chain-file launcher in sb-agents-dash.

Covers list_chain_files, chain_launch_cmd, chain_launch_log, the
_launch_chain_file launch step and _action_run_chain (which now opens the
chain launcher, tested in test_dash_chain_launcher.py), plus the key wiring
and menu ordering.

Run directly:  python3 tests/sb-agents/test_dash_run_chain.py
"""

import datetime
import importlib.util
import inspect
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

# The folder these tests run in counts as trusted by Claude Code, whatever the
# machine's ~/.claude.json says: no test here opens its trust prompt
# (test_trust.py covers that).
dash._helper.dir_trusted = lambda cwd, config_path=None: True


def make_dashboard():
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.flash_msg = ""
    return d


class ListChainFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        prompts_dir = self.root / "docs" / "prompts"
        prompts_dir.mkdir(parents=True)
        (prompts_dir / "aaa-2026-01-02-prompt.md").write_text(
            "# Chain A\n\nstep one\n-----[NEXT_PROMPT]-----\nstep two\n"
        )
        (prompts_dir / "bbb-2026-03-04-prompt.md").write_text(
            "no heading here\njust text\n"
        )
        (prompts_dir / "ccc-prompt.md").write_text(
            "# Chain C\n\none\n-----[NEXT_PROMPT]-----\ntwo\n"
            "-----[NEXT_PROMPT]-----\nthree\n"
        )
        (prompts_dir / "chain-step-preamble.md").write_text("anything")

    def test_list(self):
        items = dash.list_chain_files(str(self.root))
        self.assertEqual(len(items), 3)

        self.assertEqual(items[0]["title"], "bbb-2026-03-04-prompt.md")
        self.assertEqual(items[0]["date"], "2026-03-04")
        self.assertEqual(items[0]["steps"], 1)
        self.assertEqual(items[0]["rel"], "docs/prompts/bbb-2026-03-04-prompt.md")

        self.assertEqual(items[1]["title"], "Chain A")
        self.assertEqual(items[1]["date"], "2026-01-02")
        self.assertEqual(items[1]["steps"], 2)
        self.assertEqual(items[1]["rel"], "docs/prompts/aaa-2026-01-02-prompt.md")

        self.assertEqual(items[2]["title"], "Chain C")
        self.assertEqual(items[2]["date"], "")
        self.assertEqual(items[2]["steps"], 3)
        self.assertEqual(items[2]["rel"], "docs/prompts/ccc-prompt.md")


class ChainLaunchCmdTests(unittest.TestCase):
    # The runner is the claude-chain shipped beside the dashboard, not
    # <repo>/scripts/claude-chain: other repos have no scripts/ of their own.
    RUNNER = str(SCRIPTS_DIR / "claude-chain")

    def test_default_stop_on_fail(self):
        cmd = dash.chain_launch_cmd("/repo", "/repo/docs/prompts/x-prompt.md")
        self.assertEqual(
            cmd,
            [self.RUNNER, "/repo/docs/prompts/x-prompt.md", "--stop-on-fail"],
        )

    def test_no_stop_on_fail(self):
        cmd = dash.chain_launch_cmd(
            "/repo", "/repo/docs/prompts/x-prompt.md", stop_on_fail=False
        )
        self.assertEqual(cmd, [self.RUNNER, "/repo/docs/prompts/x-prompt.md"])


class ChainLaunchLogTests(unittest.TestCase):
    def test_log_path_and_dir_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = dash.chain_launch_log(
                tmp, "/x/y/my-chain-prompt.md",
                now=datetime.datetime(2026, 10, 22, 13, 5, 9),
            )
            self.assertEqual(
                log_path,
                f"{tmp}/tmp/chain-runs/logs/my-chain-prompt-launch-20261022-130509.log",
            )
            self.assertTrue(Path(tmp, "tmp", "chain-runs", "logs").is_dir())

    def test_state_dir_gets_the_runners_gitignore(self):
        # In a repo that is not a Sarban workspace, tmp/ is not ignored. The
        # dash makes the logs dir before the runner starts, so it writes the
        # same `*` .gitignore the runner's ensure_state_dir writes; a run that
        # stops early then leaves nothing in the repo's git status.
        with tempfile.TemporaryDirectory() as tmp:
            dash.chain_launch_log(tmp, "/x/y/my-chain-prompt.md")
            ignore = Path(tmp, "tmp", "chain-runs", ".gitignore")
            self.assertEqual(ignore.read_text(), "*\n")

    def test_existing_gitignore_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp, "tmp", "chain-runs")
            state.mkdir(parents=True)
            (state / ".gitignore").write_text("mine\n")
            dash.chain_launch_log(tmp, "/x/y/my-chain-prompt.md")
            self.assertEqual((state / ".gitignore").read_text(), "mine\n")


class LaunchChainFileTests(unittest.TestCase):
    """_launch_chain_file: the confirm + duplicate check + detached launch
    that the chain launcher (and _action_run_chain through it) calls."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        prompts_dir = self.root / "docs" / "prompts"
        prompts_dir.mkdir(parents=True)
        (prompts_dir / "aaa-prompt.md").write_text("# Chain A\n")
        self.item = dash.list_chain_files(str(self.root))[0]
        p = mock.patch.object(dash.os, "getcwd", return_value=str(self.root))
        p.start()
        self.addCleanup(p.stop)

    def test_happy_path(self):
        d = make_dashboard()
        d._confirm = mock.Mock(return_value=True)
        d.reload = mock.Mock()
        no_match = mock.Mock(returncode=1)
        with mock.patch.object(dash.subprocess, "run", return_value=no_match), \
                mock.patch.object(dash.subprocess, "Popen") as popen:
            self.assertTrue(d._launch_chain_file(self.item))

        d._confirm.assert_called_once()
        self.assertEqual(d._confirm.call_args.args[0], "Run chain: Chain A")
        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], dash.chain_launch_cmd(str(self.root), self.item["path"]))
        self.assertEqual(kwargs["cwd"], str(self.root))
        self.assertIs(kwargs["stdin"], dash.subprocess.DEVNULL)
        self.assertIs(kwargs["start_new_session"], True)
        self.assertIn("tmp/chain-runs/logs/", kwargs["stdout"].name)
        self.assertTrue(kwargs["stdout"].name.endswith(".log"))
        d.reload.assert_called_once_with()
        self.assertTrue(d.flash_msg.startswith("Chain started: Chain A"))

    def test_confirm_shows_the_last_run(self):
        d = make_dashboard()
        d._confirm = mock.Mock(return_value=False)
        item = dict(self.item, last_run="2026-11-20 10:00", status="failed")
        self.assertFalse(d._launch_chain_file(item))
        self.assertIn("Last run 2026-11-20 10:00 (failed)", d._confirm.call_args.args[1])

    def test_confirm_declined(self):
        d = make_dashboard()
        d._confirm = mock.Mock(return_value=False)
        with mock.patch.object(dash.subprocess, "Popen") as popen:
            self.assertFalse(d._launch_chain_file(self.item))
        popen.assert_not_called()
        self.assertEqual(d.flash_msg, "")

    def test_already_running_declined(self):
        d = make_dashboard()
        d._confirm = mock.Mock(side_effect=[True, False])
        match = mock.Mock(returncode=0)
        with mock.patch.object(dash.subprocess, "run", return_value=match), \
                mock.patch.object(dash.subprocess, "Popen") as popen:
            self.assertFalse(d._launch_chain_file(self.item))
        self.assertEqual(d._confirm.call_args.args[0], "Chain already running")
        popen.assert_not_called()

    def test_popen_failure_flashes(self):
        d = make_dashboard()
        d._confirm = mock.Mock(return_value=True)
        d.reload = mock.Mock()
        with mock.patch.object(dash.subprocess, "run", return_value=mock.Mock(returncode=1)), \
                mock.patch.object(dash.subprocess, "Popen", side_effect=OSError("nope")):
            self.assertFalse(d._launch_chain_file(self.item))
        self.assertEqual(d.flash_msg, "Chain launch failed: nope")
        d.reload.assert_not_called()


class ActionRunChainTests(unittest.TestCase):
    def test_opens_the_launcher(self):
        d = make_dashboard()
        d._action_chain_launcher = mock.Mock()
        d._action_run_chain()
        d._action_chain_launcher.assert_called_once_with()

    def test_no_chain_files(self):
        empty_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(empty_tmp.cleanup)
        d = make_dashboard()
        d._fuzzy_pick = mock.Mock()
        with mock.patch.object(dash.os, "getcwd", return_value=empty_tmp.name):
            d._action_run_chain()

        d._fuzzy_pick.assert_not_called()
        self.assertEqual(d.flash_msg, "No chain files under docs/prompts/")


class KeyWiringAndMenuTests(unittest.TestCase):
    def test_method_exists(self):
        self.assertTrue(callable(getattr(dash.Dashboard, "_action_run_chain", None)))

    def test_key_wired(self):
        source = inspect.getsource(dash.Dashboard._handle_key)
        self.assertIn('ord("H")', source)
        self.assertIn("_action_chain_launcher", source)

    def test_plain_job_row_order(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "running"}
        labels = [e[0] for e in dash.job_action_entries(row, 0)]
        i = labels.index("New Claude job…")
        self.assertEqual(
            labels[i:i + 4],
            ["New Claude job…", "New Devin session…", "Chain launcher…",
             "Prompt history…"],
        )

    def test_jobgroup_header_order(self):
        row = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "name": "g"}
        labels = [e[0] for e in dash.job_action_entries(row, 0)]
        i = labels.index("New Claude job in this group…")
        self.assertEqual(
            labels[i + 1:i + 3],
            ["New Devin session in this group…", "Chain launcher…"],
        )

    def test_jobgroup_header_pr_url_order(self):
        row = {"kind": dash.ROW_JOBGROUP_HEADER, "id": "jobgroup:pr:u",
               "group_id": "pr:u", "pr_url": "u", "name": "MC#1"}
        labels = [e[0] for e in dash.job_action_entries(row, 0)]
        i = labels.index("New Claude job in this group…")
        self.assertEqual(
            labels[i + 1:i + 3],
            ["New Devin session in this group…", "Chain launcher…"],
        )

    def test_empty_table_entries(self):
        labels = [e[0] for e in dash.job_action_entries(None, 0)]
        self.assertEqual(
            labels, ["New Claude job…", "New Devin session…", "Chain launcher…", "Prompt history…"]
        )


if __name__ == "__main__":
    unittest.main()
