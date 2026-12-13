#!/usr/bin/env python3
"""The dashboard code run from a folder that is not the Sarban workspace.

Covers step 1 of docs/todos/todo-sbagents-global-executable.md: bundle mode
(a code root with the .sbagents-bundle.json marker), checkout mode staying as
it was, the per-project temp folder (tmp/ or .sarban/), the CLI's job scope,
the dashboard's project-relative paths, and a real --render / `where` run
from a temp folder.

Temp folders only: HOME, SB_AGENTS_DASH_PREFS and SBAGENTS_CONFIG_DIR point
at temp paths before any module loads, and SB_AGENTS_ENV_FILE points at an
empty temp file in every subprocess, so the real ~/.claude and the
checkout's .env are never read.

Run directly:  python3 tests/sb-agents/test_anywhere.py
"""

import atexit
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO / "scripts"

# ── Isolated environment, set before anything is imported ──────────────────

_BASE = Path(tempfile.mkdtemp(prefix="sb-anywhere-"))
atexit.register(shutil.rmtree, _BASE, True)
HOME = _BASE / "home"
CONFIG = _BASE / "config"
HOME.mkdir()
os.environ["HOME"] = str(HOME)
os.environ["SB_AGENTS_DASH_PREFS"] = str(_BASE / "dash-prefs.json")
os.environ["SBAGENTS_CONFIG_DIR"] = str(CONFIG)
for _key in ("SB_AGENTS_ENV_FILE", "CHAIN_ROOT", "XDG_CONFIG_HOME"):
    os.environ.pop(_key, None)

_counter = itertools.count()


def load(path, name=None):
    """A fresh module from `path` (module constants are computed at import)."""
    spec = importlib.util.spec_from_file_location(
        name or f"anywhere_mod_{next(_counter)}", path
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


helper = load(SCRIPTS_DIR / "sb-agents-helper.py", "helper")
dash = load(SCRIPTS_DIR / "sb-agents-dash.py", "dash")
chains = load(SCRIPTS_DIR / "sb-agents-chains.py", "chains_data")
attach = load(SCRIPTS_DIR / "sb-agents-attach.py", "attach")


def tmpdir(test):
    d = Path(tempfile.mkdtemp(dir=_BASE))
    test.addCleanup(shutil.rmtree, d, True)
    return d


class chdir:
    """Run a block with the current folder set to `path`."""

    def __init__(self, path):
        self.path, self.old = str(path), None

    def __enter__(self):
        self.old = os.getcwd()
        os.chdir(self.path)

    def __exit__(self, *exc):
        os.chdir(self.old)


def make_workspace(root):
    """A folder that counts as a Sarban workspace: `sb` and scripts/sb-agents."""
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "sb").write_text("#!/bin/bash\n")
    (root / "scripts" / "sb-agents").write_text("#!/bin/bash\n")
    return root


def make_bundle(root, manifest):
    """An unpacked bundle: the helper (and the jira and setup modules it
    loads) under scripts/, the shipped categories file and the marker."""
    (root / "scripts").mkdir(parents=True)
    for name in ("sb-agents-helper.py", "sb-agents-jira.py", "sb-agents-attach.py",
                 "sb-agents-setup.py"):
        shutil.copy2(SCRIPTS_DIR / name, root / "scripts" / name)
    (root / ".claude").mkdir()
    (root / ".claude" / "agent-categories.txt").write_text("SHIPPED\n")
    if manifest is not None:
        (root / ".sbagents-bundle.json").write_text(
            manifest if isinstance(manifest, str) else json.dumps(manifest)
        )
    return root


# ── Bundle mode ────────────────────────────────────────────────────────────


class BundleModeTests(unittest.TestCase):
    def setUp(self):
        self.base = tmpdir(self)
        self.src = make_workspace(self.base / "checkout")
        self.code = make_bundle(self.base / "cache" / "v-abc", {
            "name": "sbagents", "format": 1, "version": "abc123",
            "source_root": str(self.src),
        })
        self.config = self.base / "config"
        env = mock.patch.dict(os.environ, {"SBAGENTS_CONFIG_DIR": str(self.config)})
        env.start()
        self.addCleanup(env.stop)

    def bundle_helper(self):
        return load(self.code / "scripts" / "sb-agents-helper.py")

    def test_bundle_info_reads_the_marker(self):
        h = self.bundle_helper()
        self.assertEqual(h.BUNDLE_MARKER, ".sbagents-bundle.json")
        info = h.bundle_info()
        self.assertEqual(info["version"], "abc123")
        self.assertEqual(info["source_root"], str(self.src))
        self.assertEqual(h.where_info()["mode"], "bundle")
        self.assertEqual(h.where_info()["bundle_version"], "abc123")

    def test_unreadable_marker_is_checkout_mode(self):
        shutil.rmtree(self.code)
        make_bundle(self.code, "{not json")
        self.assertIsNone(self.bundle_helper().bundle_info())

    def test_env_file_from_override(self):
        override = self.base / "elsewhere.env"
        (self.src / ".env").write_text("x=1\n")
        with mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": str(override)}):
            self.assertEqual(self.bundle_helper().workspace_env_path(), override)

    def test_env_file_from_source_root(self):
        (self.src / ".env").write_text("username=me\n")
        h = self.bundle_helper()
        self.assertEqual(h.workspace_env_path(), self.src / ".env")
        self.assertEqual(h.env_value("username"), "me")

    def test_env_file_from_config_dir_without_source_env(self):
        self.assertEqual(self.bundle_helper().workspace_env_path(), self.config / ".env")

    def test_env_file_from_config_dir_when_source_is_gone(self):
        shutil.rmtree(self.src)
        h = self.bundle_helper()
        self.assertEqual(h.workspace_env_path(), self.config / ".env")
        self.assertIsNone(h.settings_root())

    def test_config_dir_defaults_to_xdg(self):
        h = self.bundle_helper()
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.base / "xdg")}):
            os.environ.pop("SBAGENTS_CONFIG_DIR")
            self.assertEqual(h.config_dir(), self.base / "xdg" / "sarban")
            os.environ.pop("XDG_CONFIG_HOME")
            self.assertEqual(h.config_dir(), Path.home() / ".config" / "sarban")

    def test_categories_shipped_copy(self):
        h = self.bundle_helper()
        self.assertEqual(
            h.CATEGORIES_FILE, self.code.resolve() / ".claude" / "agent-categories.txt"
        )
        self.assertEqual(h.load_categories(), ["SHIPPED"])

    def test_categories_override_in_config_dir(self):
        self.config.mkdir()
        (self.config / "agent-categories.txt").write_text("MINE\n")
        h = self.bundle_helper()
        self.assertEqual(h.CATEGORIES_FILE, self.config / "agent-categories.txt")
        self.assertEqual(h.load_categories(), ["MINE"])

    def test_watcher_never_restarts_and_never_calls_git(self):
        h = self.bundle_helper()
        run = mock.Mock(return_value=mock.Mock(returncode=0))
        self.assertFalse(h.watcher_should_restart(0, path=h.HELPER_PATH, run=run))
        run.assert_not_called()

    def test_watcher_check_still_reaches_git_in_checkout_mode(self):
        # Same call against this checkout's helper: the bundle guard is what
        # returned False above, not the mtime or compile checks.
        src = self.base / "helper-copy.py"
        src.write_text("x = 1\n")
        run = mock.Mock(return_value=mock.Mock(returncode=0))
        with mock.patch.dict(os.environ, {"SB_AGENTS_QUEUE_WATCH_RELOAD": "1"}):
            self.assertTrue(helper.watcher_should_restart(0, path=src, run=run))
        run.assert_called_once()

    def test_settings_root_is_the_live_source(self):
        self.assertEqual(self.bundle_helper().settings_root(), self.src)

    def test_attach_captures_beside_the_versions(self):
        a = load(self.code / "scripts" / "sb-agents-attach.py")
        self.assertEqual(
            os.path.realpath(a.capture_dir_from_env({})),
            os.path.realpath(self.base / "cache" / "attach-debug"),
        )
        self.assertEqual(a.capture_dir_from_env({"SB_AGENTS_ATTACH_CAPTURE": "0"}), "")


# ── Checkout mode is unchanged ─────────────────────────────────────────────


class CheckoutModeTests(unittest.TestCase):
    def test_no_marker_in_the_checkout(self):
        self.assertFalse((REPO / ".sbagents-bundle.json").exists())
        self.assertIsNone(helper.bundle_info())

    def test_env_file_is_the_checkout_env(self):
        self.assertEqual(helper.workspace_env_path(), helper.WORKSPACE / ".env")
        self.assertEqual(helper.WORKSPACE, REPO)

    def test_categories_file_is_the_checkout_copy(self):
        self.assertEqual(
            helper.CATEGORIES_FILE, REPO / ".claude" / "agent-categories.txt"
        )

    def test_settings_root_is_the_checkout(self):
        self.assertEqual(helper.settings_root(), REPO)

    def test_attach_captures_in_checkout_tmp(self):
        self.assertEqual(
            attach.capture_dir_from_env({}), str(REPO / "tmp" / "attach-debug")
        )

    def test_this_checkout_is_a_workspace(self):
        self.assertTrue(helper.is_sarban_workspace(REPO))


# ── Per-project temp folder ────────────────────────────────────────────────


class ProjectTmpDirTests(unittest.TestCase):
    def setUp(self):
        self.base = tmpdir(self)

    def test_workspace_uses_tmp(self):
        ws = make_workspace(self.base / "ws")
        self.assertTrue(helper.is_sarban_workspace(ws))
        self.assertEqual(helper.project_tmp_dir(ws), ws / "tmp")
        self.assertFalse((ws / "tmp").exists())
        self.assertEqual(helper.project_tmp_dir(ws, create=True), ws / "tmp")
        self.assertTrue((ws / "tmp").is_dir())
        self.assertFalse((ws / "tmp" / ".gitignore").exists())

    def test_only_sb_or_only_scripts_is_not_a_workspace(self):
        (self.base / "sb").write_text("")
        self.assertFalse(helper.is_sarban_workspace(self.base))
        self.assertEqual(helper.project_tmp_dir(self.base), self.base / ".sarban")

    def test_other_folder_uses_sarban_and_creates_nothing(self):
        proj = self.base / "proj"
        proj.mkdir()
        self.assertEqual(helper.project_tmp_dir(proj), proj / ".sarban")
        self.assertEqual(list(proj.iterdir()), [])

    def test_default_project_is_the_current_folder(self):
        with chdir(self.base):
            got = helper.project_tmp_dir()
        self.assertEqual(os.path.realpath(got), os.path.realpath(self.base / ".sarban"))
        self.assertFalse((self.base / ".sarban").exists())

    def test_create_writes_gitignore(self):
        path = helper.project_tmp_dir(self.base, create=True)
        self.assertEqual(path, self.base / ".sarban")
        self.assertEqual((path / ".gitignore").read_text(), "*\n")

    def test_create_keeps_an_existing_gitignore(self):
        (self.base / ".sarban").mkdir()
        (self.base / ".sarban" / ".gitignore").write_text("mine\n")
        helper.project_tmp_dir(self.base, create=True)
        self.assertEqual((self.base / ".sarban" / ".gitignore").read_text(), "mine\n")

    def test_where_reports_the_project(self):
        with chdir(self.base):
            info = helper.where_info()
        self.assertEqual(info["mode"], "checkout")
        self.assertEqual(info["code_root"], str(REPO))
        self.assertEqual(os.path.realpath(info["project"]), os.path.realpath(self.base))
        self.assertTrue(info["project_tmp_dir"].endswith("/.sarban"))
        self.assertEqual(info["config_dir"], os.environ["SBAGENTS_CONFIG_DIR"])
        self.assertEqual(set(info), {
            "code_root", "mode", "bundle_version", "source_root", "env_file",
            "categories_file", "project", "project_tmp_dir", "config_dir",
            "setup", "project_env_file",
        })


# ── CLI job scope ──────────────────────────────────────────────────────────


class WorkspaceJobScopeTests(unittest.TestCase):
    def test_from_inside_the_workspace(self):
        with chdir(REPO / "scripts"):
            self.assertTrue(helper.is_workspace_job({"cwd": str(REPO)}))
            self.assertTrue(helper.is_workspace_job({"cwd": str(REPO / "repos" / "x")}))
            self.assertFalse(helper.is_workspace_job({"cwd": str(_BASE)}))
            self.assertTrue(helper.is_workspace_job({}))

    def test_from_another_folder(self):
        base = tmpdir(self)
        (base / "sub").mkdir()
        with chdir(base):
            self.assertTrue(helper.is_workspace_job({"cwd": str(base)}))
            self.assertTrue(helper.is_workspace_job({"cwd": str(base / "sub")}))
            self.assertFalse(helper.is_workspace_job({"cwd": str(REPO)}))
            self.assertTrue(helper.is_workspace_job({"cwd": ""}))


# ── Dashboard paths ────────────────────────────────────────────────────────


class DashboardPathTests(unittest.TestCase):
    def setUp(self):
        self.base = tmpdir(self)

    def test_agent_images_dir_from_another_folder(self):
        with chdir(self.base):
            got = dash.agent_images_dir()
        self.assertEqual(
            os.path.realpath(got), os.path.realpath(self.base / ".sarban" / "agent-images")
        )
        self.assertFalse((self.base / ".sarban").exists())

    def test_agent_images_dir_in_a_workspace(self):
        ws = make_workspace(self.base / "ws")
        self.assertEqual(dash.agent_images_dir(ws), ws / "tmp" / "agent-images")

    def test_clipboard_paste_makes_sarban_with_gitignore(self):
        def osascript(script):
            if "furl" in script:
                return False, ""
            dest = re.search(r'POSIX file "([^"]+)"', script).group(1)
            Path(dest).write_bytes(b"\x89PNG")
            return True, ""

        with chdir(self.base), \
                mock.patch.object(dash.sys, "platform", "darwin"), \
                mock.patch.object(dash, "_osascript", side_effect=osascript):
            path, err = dash.clipboard_image_to_file()
        self.assertEqual(err, "")
        real = os.path.realpath(self.base)
        self.assertTrue(os.path.realpath(path).startswith(
            os.path.join(real, ".sarban", "agent-images", "paste-")
        ))
        self.assertEqual((self.base / ".sarban" / ".gitignore").read_text(), "*\n")

    def test_discover_skills_reads_the_current_folder(self):
        skill = self.base / ".claude" / "skills" / "only-here"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: only-here\ndescription: a skill\n---\n"
        )
        with chdir(self.base):
            self.assertIn("only-here", dash.discover_skills())
            self.assertIn("only-here", dash.discover_skill_hints())
            self.assertNotIn("create-pr", dash.discover_skills())

    def test_chain_runner_is_beside_the_dashboard(self):
        cmd = dash.chain_launch_cmd(str(self.base), str(self.base / "c-prompt.md"))
        self.assertEqual(cmd[0], str(SCRIPTS_DIR / "claude-chain"))
        self.assertTrue(Path(cmd[0]).is_file())


class ProjectRootTests(unittest.TestCase):
    def setUp(self):
        self.base = tmpdir(self)

    def test_git_top_level_from_a_subfolder(self):
        repo = self.base / "repo"
        (repo / "a" / "b").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        got = chains.project_root(str(repo / "a" / "b"))
        self.assertEqual(os.path.realpath(got), os.path.realpath(repo))
        with chdir(repo / "a"):
            self.assertEqual(os.path.realpath(chains.project_root()), os.path.realpath(repo))

    def test_folder_itself_outside_git(self):
        self.assertEqual(chains.project_root(str(self.base)), str(self.base))
        with chdir(self.base):
            self.assertEqual(
                os.path.realpath(chains.project_root()), os.path.realpath(self.base)
            )

    def test_chain_root_wins(self):
        with mock.patch.dict(os.environ, {"CHAIN_ROOT": str(self.base / "x")}):
            self.assertEqual(chains.project_root(str(REPO)), str(self.base / "x"))

    def test_this_workspace(self):
        self.assertEqual(os.path.realpath(chains.project_root(str(SCRIPTS_DIR))),
                         os.path.realpath(REPO))


class FixLoopGuardTests(unittest.TestCase):
    PR = {"url": "https://github.com/o/r/pull/1", "repo_short": "r",
          "number": 1, "title": "T"}

    def setUp(self):
        self.base = tmpdir(self)

    def dashboard(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.flash_msg = ""
        d._pr_fix_targets = mock.Mock(return_value=[self.PR])
        d._fix_loop_launch_one = mock.Mock()
        return d

    def test_installed_check(self):
        self.assertFalse(dash.loop_fix_devin_skill_installed(self.base))
        skill = self.base / ".devin" / "skills" / "fix-pr-loop"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("x")
        self.assertTrue(dash.loop_fix_devin_skill_installed(self.base))
        self.assertTrue(dash.loop_fix_devin_skill_installed(REPO))

    def test_devin_without_the_skill_launches_nothing(self):
        d = self.dashboard()
        with chdir(self.base), \
                mock.patch.object(dash.shutil, "which", return_value="/bin/devin"):
            d._action_pr_fix_loop(devin=True)
        self.assertEqual(d.flash_msg, dash.LOOP_FIX_MISSING_MSG)
        self.assertIn("fix-pr-loop skill is not installed", d.flash_msg)
        d._fix_loop_launch_one.assert_not_called()

    def test_workspace_still_launches(self):
        d = self.dashboard()
        with chdir(REPO), \
                mock.patch.object(dash.shutil, "which", return_value="/bin/devin"):
            d._action_pr_fix_loop(devin=True)
        d._fix_loop_launch_one.assert_called_once()


# ── A real run from another folder ─────────────────────────────────────────


class RealRunTests(unittest.TestCase):
    def setUp(self):
        self.base = tmpdir(self)
        self.proj = self.base / "proj"
        self.proj.mkdir()
        self.jobs = self.base / "jobs"
        for jid, name, cwd in (
            ("aaaaaaaa", "Here job", str(self.proj)),
            ("bbbbbbbb", "Elsewhere job", str(self.base / "other")),
        ):
            (self.jobs / jid).mkdir(parents=True)
            (self.jobs / jid / "state.json").write_text(json.dumps({
                "name": name, "state": "done", "cwd": cwd,
                "createdAt": "2026-11-30T10:00:00Z",
                "updatedAt": "2026-11-30T10:00:00Z",
            }))
        home = self.base / "home"
        home.mkdir()
        self.env = {
            **os.environ,
            "HOME": str(home),
            "SB_AGENTS_DASH_PREFS": str(self.base / "prefs.json"),
            "SBAGENTS_CONFIG_DIR": str(self.base / "config"),
            "SB_AGENTS_ENV_FILE": str(self.base / "empty.env"),
            "SB_AGENTS_USAGE_POLL_SECS": "0",
        }

    def test_render_from_another_folder(self):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"),
             "--render", "--color", "never",
             "--jobs-dir", str(self.jobs),
             "--sidecar", str(self.base / "sidecar.json"),
             "--archive-dir", str(self.base / "archive")],
            cwd=self.proj, env=self.env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        # --render lists every project's jobs (no job_scope), as before.
        self.assertIn("Here job", out.stdout)
        self.assertEqual(list(self.proj.iterdir()), [])

    def test_where_from_another_folder(self):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-helper.py"), "where", "--json"],
            cwd=self.proj, env=self.env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        info = json.loads(out.stdout)
        self.assertEqual(info["mode"], "checkout")
        self.assertEqual(info["code_root"], str(REPO))
        self.assertEqual(os.path.realpath(info["project"]), os.path.realpath(self.proj))
        self.assertEqual(info["env_file"], str(self.base / "empty.env"))
        self.assertIsNone(info["bundle_version"])
        self.assertEqual(list(self.proj.iterdir()), [])

    def test_where_plain_text(self):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-helper.py"), "where"],
            cwd=self.proj, env=self.env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertRegex(out.stdout, r"(?m)^mode:\s+checkout$")
        self.assertRegex(out.stdout, r"(?m)^bundle_version:\s+-$")

    def test_where_through_the_bash_entry_point(self):
        out = subprocess.run(
            ["bash", str(SCRIPTS_DIR / "sb-agents"), "where", "--json"],
            cwd=self.proj, env=self.env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["mode"], "checkout")


if __name__ == "__main__":
    unittest.main()
