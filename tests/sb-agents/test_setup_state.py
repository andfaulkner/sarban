#!/usr/bin/env python3
"""The data layer of Sarban setup in any folder (scripts/sb-agents-setup.py)
and the helper's settings functions that read a set-up folder's own file.

Plan: docs/todos/todo-sarban-project-setup.md, Part 2 (step 3).

Temp folders only: HOME, SB_AGENTS_DASH_PREFS and SBAGENTS_CONFIG_DIR point
at temp paths before any module loads; the base settings file is patched to
a temp file, so the checkout's .env is never read or written.

Run directly:  python3 tests/sb-agents/test_setup_state.py
"""

import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO / "scripts"

_BASE = Path(tempfile.mkdtemp(prefix="sb-setup-state-"))
atexit.register(shutil.rmtree, _BASE, True)
_BASE = Path(os.path.realpath(_BASE))
HOME = _BASE / "home"
HOME.mkdir()
os.environ["HOME"] = str(HOME)
os.environ["SB_AGENTS_DASH_PREFS"] = str(_BASE / "dash-prefs.json")
os.environ["SBAGENTS_CONFIG_DIR"] = str(_BASE / "config")
for _key in ("SB_AGENTS_ENV_FILE", "SB_AGENTS_SETUP_BIN", "SB_SETUP_BASE_ENV",
             "XDG_CONFIG_HOME", "JIRA_EMAIL", "JIRA_API_TOKEN", "SLACK_USER_TOKEN",
             "username", "github_username", "JIRA_DOMAIN"):
    os.environ.pop(_key, None)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


setup = load(SCRIPTS_DIR / "sb-agents-setup.py", "setup_data")
helper = load(SCRIPTS_DIR / "sb-agents-helper.py", "helper")


def tmpdir(test):
    d = Path(tempfile.mkdtemp(dir=_BASE))
    test.addCleanup(shutil.rmtree, d, True)
    return d


def git_repo(path):
    """A folder with a .git entry (a folder is enough: nothing runs git)."""
    (path / ".git").mkdir(parents=True)
    return path


def checkout(path):
    """A folder that looks like a Sarban checkout."""
    (path / "scripts").mkdir(parents=True)
    (path / "sb").write_text("#!/bin/bash\n")
    (path / "scripts" / "sb-agents").write_text("#!/bin/bash\n")
    return path


class chdir:
    def __init__(self, path):
        self.path, self.old = str(path), None

    def __enter__(self):
        self.old = os.getcwd()
        os.chdir(self.path)

    def __exit__(self, *exc):
        os.chdir(self.old)


class FindTests(unittest.TestCase):
    def test_git_top_and_checkout(self):
        root = tmpdir(self)
        repo = git_repo(root / "repo")
        (repo / "a" / "b").mkdir(parents=True)
        self.assertEqual(setup.git_top(repo / "a" / "b"), repo)
        self.assertIsNone(setup.git_top(root))
        co = checkout(root / "co")
        (co / "repos" / "x").mkdir(parents=True)
        self.assertEqual(setup.find_checkout(co / "repos" / "x"), co)
        self.assertIsNone(setup.find_checkout(repo))

    def test_new_root(self):
        root = tmpdir(self)
        repo = git_repo(root / "repo")
        (repo / "sub").mkdir()
        self.assertEqual(setup.new_root(repo / "sub", "single"), repo)
        self.assertEqual(setup.new_root(repo / "sub", "polyrepo"), repo / "sub")
        self.assertEqual(setup.new_root(root, "single"), root)

    def test_root_refused(self):
        self.assertIn("home", setup.root_refused(HOME, HOME))
        self.assertIn("/", setup.root_refused("/", HOME))
        self.assertIsNone(setup.root_refused(tmpdir(self), HOME))


class FindRecordTests(unittest.TestCase):
    def test_single_covers_its_repo_only(self):
        root = tmpdir(self)
        repo = git_repo(root / "repo")
        (repo / "src").mkdir()
        setup.write_record(repo, "single")
        found = setup.find_record(repo / "src", HOME)
        self.assertEqual(found[0], repo)
        self.assertEqual(found[1]["type"], "single")
        # A repo beside it is not covered.
        beside = git_repo(root / "beside")
        self.assertIsNone(setup.find_record(beside, HOME))
        # A repo below it (its own .git) is not covered either.
        below = git_repo(repo / "vendor" / "lib")
        self.assertIsNone(setup.find_record(below, HOME))

    def test_single_without_git_covers_plain_folders(self):
        root = tmpdir(self) / "plain"
        (root / "a").mkdir(parents=True)
        setup.write_record(root, "single")
        self.assertEqual(setup.find_record(root / "a", HOME)[0], root)
        inner = git_repo(root / "inner")
        self.assertIsNone(setup.find_record(inner, HOME))

    def test_polyrepo_covers_listed_and_repos_dir(self):
        root = tmpdir(self) / "ws"
        root.mkdir()
        setup.write_record(root, "polyrepo")
        cloned = git_repo(root / "repos" / "a")
        in_place = git_repo(root / "b")
        other = git_repo(root / "c")
        (root / ".claude").mkdir()
        (root / ".claude" / "selected-repo-paths.txt").write_text(
            f"a\t{cloned}\nb\t{in_place}\n"
        )
        (root / "docs").mkdir()
        self.assertEqual(setup.find_record(root, HOME)[0], root)
        self.assertEqual(setup.find_record(root / "docs", HOME)[0], root)
        self.assertEqual(setup.find_record(cloned, HOME)[0], root)
        self.assertEqual(setup.find_record(in_place, HOME)[0], root)
        self.assertIsNone(setup.find_record(other, HOME))

    def test_nearest_record_is_the_only_candidate(self):
        root = tmpdir(self) / "ws"
        root.mkdir()
        setup.write_record(root, "polyrepo")
        repo = git_repo(root / "repos" / "a")
        setup.write_record(repo, "single")
        self.assertEqual(setup.find_record(repo, HOME), (repo, setup.read_record(repo)))
        # A single record that does not cover cwd hides the polyrepo one above.
        nested = git_repo(repo / "nested")
        self.assertIsNone(setup.find_record(nested, HOME))

    def test_home_is_never_a_root(self):
        setup.write_record(HOME, "single")
        self.addCleanup(shutil.rmtree, HOME / ".sarban", True)
        (HOME / "work").mkdir(exist_ok=True)
        self.assertIsNone(setup.find_record(HOME / "work", HOME))
        self.assertIsNone(setup.find_record(HOME, HOME))

    def test_unknown_type_is_ignored(self):
        root = tmpdir(self)
        (root / ".sarban").mkdir()
        (root / ".sarban" / "setup.json").write_text('{"type": "other"}')
        self.assertIsNone(setup.find_record(root, HOME))


class StateTests(unittest.TestCase):
    def test_checkout_none_and_done(self):
        co = checkout(tmpdir(self) / "co")
        (co / "repos" / "x").mkdir(parents=True)
        state = setup.state(co / "repos" / "x", HOME)
        self.assertEqual(
            (state["kind"], state["status"], state["type"], state["root"], state["label"]),
            ("checkout", "none", None, str(co), "Setup"),
        )
        (co / ".claude").mkdir()
        (co / ".claude" / "selected-repos.txt").write_text("x\n")
        state = setup.state(co, HOME)
        self.assertEqual((state["status"], state["label"]), ("done", "Rerun setup"))

    def test_checkout_found_before_a_record(self):
        co = checkout(tmpdir(self) / "co")
        setup.write_record(co, "single")
        self.assertEqual(setup.state(co, HOME)["kind"], "checkout")

    def test_project_none(self):
        repo = git_repo(tmpdir(self) / "repo")
        (repo / "sub").mkdir()
        state = setup.state(repo / "sub", HOME)
        self.assertEqual(
            (state["kind"], state["status"], state["type"], state["root"],
             state["record"], state["label"]),
            ("project", "none", None, str(repo), None, "Setup"),
        )

    def test_project_done_single_and_polyrepo(self):
        repo = git_repo(tmpdir(self) / "repo")
        setup.write_record(repo, "single")
        state = setup.state(repo, HOME)
        self.assertEqual((state["status"], state["type"], state["label"]),
                         ("done", "single", "Rerun setup"))
        self.assertEqual(state["record"]["runs"], 1)
        ws = tmpdir(self) / "ws"
        ws.mkdir()
        setup.write_record(ws, "polyrepo")
        state = setup.state(ws, HOME)
        self.assertEqual((state["status"], state["type"], state["root"]),
                         ("done", "polyrepo", str(ws)))


class SignsTests(unittest.TestCase):
    def test_empty_folder(self):
        self.assertEqual(setup.codebase_signs(tmpdir(self)), [])

    def test_folder_of_repos(self):
        ws = tmpdir(self)
        for name in ("a", "b"):
            git_repo(ws / name)
            (ws / name / "package.json").write_text("{}")
        git_repo(ws / "repos" / "c")
        for name in (".sarban", ".claude", "docs"):
            (ws / name).mkdir()
        for name in ("CLAUDE.md", "README.md", ".env", "notes.py"):
            (ws / name).write_text("x")
        self.assertEqual(setup.codebase_signs(ws), [])

    def test_each_sign(self):
        root = tmpdir(self)
        repo = git_repo(root / "repo")
        self.assertEqual(setup.codebase_signs(repo), ["it is a git repository"])
        (repo / "inner").mkdir()
        self.assertEqual(setup.codebase_signs(repo / "inner"),
                         [f"it is inside the git repository {repo}"])
        plain = root / "plain"
        plain.mkdir()
        for name in setup.BUILD_FILES + ("App.sln", "x.csproj"):
            (plain / name).write_text("")
        signs = setup.codebase_signs(plain)
        for name in setup.BUILD_FILES + ("App.sln", "x.csproj"):
            self.assertIn(f"it has {name}", signs)

    def test_code_folders_need_a_file(self):
        plain = tmpdir(self)
        (plain / "src").mkdir()
        (plain / "lib" / "deep").mkdir(parents=True)
        (plain / "app").mkdir()
        self.assertEqual(setup.codebase_signs(plain), [])
        (plain / "lib" / "deep" / "x.txt").write_text("")
        (plain / "app" / "y").write_text("")
        self.assertEqual(setup.codebase_signs(plain), [
            "it has a lib/ folder with files", "it has a app/ folder with files",
        ])

    def test_source_files(self):
        plain = tmpdir(self)
        for i in range(4):
            (plain / f"f{i}.py").write_text("")
        self.assertEqual(setup.codebase_signs(plain), [])
        (plain / "main.go").write_text("")
        self.assertEqual(setup.codebase_signs(plain), ["it has 5 source files"])


class RecordTests(unittest.TestCase):
    def test_created_and_rerun(self):
        root = tmpdir(self)
        first = setup.write_record(root, "single", now="2026-12-01T10:00:00Z",
                                   base_branch="main", repos=["a"])
        self.assertEqual(first["created_at"], "2026-12-01T10:00:00Z")
        self.assertEqual(first["runs"], 1)
        self.assertEqual(first["version"], 1)
        self.assertEqual(first["root"], str(root))
        self.assertEqual((root / ".sarban" / ".gitignore").read_text(), "*\n")
        again = setup.write_record(root, "single", now="2026-12-13T10:00:00Z",
                                   repos=["b"])
        self.assertEqual(again["created_at"], "2026-12-01T10:00:00Z")
        self.assertEqual(again["updated_at"], "2026-12-13T10:00:00Z")
        self.assertEqual(again["runs"], 2)
        self.assertEqual(again["base_branch"], "main")
        self.assertEqual(again["repos"], ["b"])
        self.assertEqual(setup.read_record(root), again)
        self.assertEqual(sorted(p.name for p in (root / ".sarban").iterdir()),
                         [".gitignore", "setup.json"])

    def test_bad_type_and_unreadable(self):
        root = tmpdir(self)
        with self.assertRaises(ValueError):
            setup.write_record(root, "both")
        self.assertIsNone(setup.read_record(root))
        (root / ".sarban").mkdir()
        (root / ".sarban" / "setup.json").write_text("{nope")
        self.assertIsNone(setup.read_record(root))


class RerunLinesTests(unittest.TestCase):
    def check_shape(self, lines):
        self.assertLessEqual(len(lines), 12)
        for line in lines:
            self.assertLessEqual(len(line), 70, line)

    def done_state(self, root, setup_type, runs=1):
        record = {"type": setup_type, "created_at": "2026-12-01T10:00:00Z", "runs": runs}
        return {"kind": "project", "status": "done", "type": setup_type,
                "root": str(root), "record": record, "label": "Rerun setup"}

    def test_single(self):
        lines = setup.rerun_lines(self.done_state(HOME / "code" / "app", "single"), HOME)
        self.check_shape(lines)
        self.assertEqual(lines[0], "Folder: ~/code/app")
        self.assertEqual(lines[1], "Set up 2026-12-01 as a single repo. Run 1 time.")
        self.assertEqual(lines[-1],
                         "It does not touch your code, commits, jobs, chains or queues.")
        self.assertEqual(len(lines), 10)

    def test_polyrepo(self):
        single = setup.rerun_lines(self.done_state("/srv/ws", "single", 3), HOME)
        lines = setup.rerun_lines(self.done_state("/srv/ws", "polyrepo", 3), HOME)
        self.check_shape(lines)
        self.assertEqual(lines[0], "Folder: /srv/ws")
        self.assertEqual(lines[1], "Set up 2026-12-01 as a polyrepo workspace. Run 3 times.")
        self.assertEqual(lines[2:6], single[2:6])
        self.assertIn("  scans repos/ again with your selection kept, and can clone more",
                      lines)
        self.assertEqual(lines[-1],
                         "It never deletes a repo. It does not touch commits, jobs or chains.")

    def test_checkout(self):
        state = {"kind": "checkout", "status": "done", "type": None,
                 "root": str(HOME / "sarban"), "record": None, "label": "Rerun setup"}
        lines = setup.rerun_lines(state, HOME)
        self.check_shape(lines)
        self.assertEqual(lines[0], "Folder: ~/sarban")
        self.assertIn("./sb setup", lines[1])

    def test_long_root_is_cut_in_the_middle(self):
        root = "/" + "/".join(f"folder{i:02d}" for i in range(20)) + "/the-end"
        lines = setup.rerun_lines(self.done_state(root, "polyrepo"), HOME)
        self.check_shape(lines)
        self.assertEqual(len(lines[0]), 70)
        self.assertTrue(lines[0].startswith("Folder: /folder00/"))
        self.assertTrue(lines[0].endswith("/the-end"))
        self.assertIn("…", lines[0])

    def test_not_set_up(self):
        state = {"kind": "project", "status": "none", "type": None, "root": "/x",
                 "record": None, "label": "Setup"}
        self.assertEqual(setup.rerun_lines(state, HOME), [])


class ArgvTests(unittest.TestCase):
    def test_project(self):
        state = {"kind": "project", "status": "none", "root": "/r"}
        self.assertEqual(setup.setup_argv("/code", state, "single"), [
            "bash", "/code/scripts/setup/setup-project.sh", "--type", "single",
            "--root", "/r",
        ])
        self.assertEqual(
            setup.setup_argv("/code", state, "polyrepo", confirmed_codebase=True)[-1],
            "--confirmed-codebase",
        )
        done = dict(state, status="done")
        self.assertEqual(setup.setup_argv("/code", done, "single")[-1], "--rerun")

    def test_checkout(self):
        state = {"kind": "checkout", "status": "done", "root": "/co"}
        self.assertEqual(setup.setup_argv("/code", state, None), ["bash", "/co/sb", "setup"])

    def test_bin_override(self):
        state = {"kind": "project", "status": "none", "root": "/r"}
        with mock.patch.dict(os.environ, {"SB_AGENTS_SETUP_BIN": "/stub.sh"}):
            argv = setup.setup_argv("/code", state, "single")
        self.assertEqual(argv[:2], ["bash", "/stub.sh"])


class SettingsTests(unittest.TestCase):
    """env_values / env_value / env_write_path with a folder file."""

    def setUp(self):
        self.dir = tmpdir(self)
        self.base = self.dir / "base.env"
        self.base.write_text(
            "full_name=Base Name\nJIRA_DOMAIN=base.example\n"
            "SLACK_USER_TOKEN=xoxp-base\nemail=base@example.com\n"
        )
        patcher = mock.patch.object(helper, "workspace_env_path", return_value=self.base)
        patcher.start()
        self.addCleanup(patcher.stop)
        helper.drop_settings_cache()
        self.addCleanup(helper.drop_settings_cache)

    def project(self, folder_lines):
        root = git_repo(self.dir / "proj")
        setup.write_record(root, "single")
        (root / ".sarban" / ".env").write_text(folder_lines)
        return root

    def test_no_folder_file_reads_and_writes_the_base(self):
        root = git_repo(self.dir / "plain")
        with chdir(root):
            self.assertIsNone(helper.project_env_path())
            self.assertEqual(helper.env_values(), helper.read_env_file(self.base))
            self.assertEqual(helper.env_value("JIRA_DOMAIN"), "base.example")
            self.assertEqual(helper.env_write_path("JIRA_DOMAIN"), self.base)
            helper.save_username("me")
        env = helper.read_env_file(self.base)
        self.assertEqual((env["username"], env["github_username"]), ("me", "me"))

    def test_reused_declined_and_own(self):
        root = self.project("# Sarban settings for this folder\n"
                            "SLACK_USER_TOKEN=\nemail=own@example.com\n")
        with chdir(root / ".sarban"):
            self.assertEqual(helper.project_env_path(), root / ".sarban" / ".env")
            self.assertEqual(helper.env_value("full_name"), "Base Name")  # reused
            self.assertEqual(helper.env_value("JIRA_DOMAIN"), "base.example")
            self.assertEqual(helper.env_value("SLACK_USER_TOKEN"), "")  # declined
            self.assertIn("SLACK_USER_TOKEN", helper.env_values())
            self.assertEqual(helper.env_value("email"), "own@example.com")  # own
            with mock.patch.dict(os.environ, {"email": "shell@example.com"}):
                self.assertEqual(helper.env_value("email"), "shell@example.com")

    def test_write_path_per_key(self):
        root = self.project("SLACK_USER_TOKEN=\nJIRA_EMAIL=own@example.com\n")
        folder = root / ".sarban" / ".env"
        with chdir(root):
            self.assertEqual(helper.env_write_path("SLACK_USER_TOKEN"), folder)
            self.assertEqual(helper.env_write_path("JIRA_API_TOKEN"), self.base)
            helper.save_slack_user_token("xoxp-folder")
            helper.save_jira_credentials("new@example.com", "tok")
            helper.save_username("me")
            self.assertEqual(helper.env_write_paths_text(["JIRA_EMAIL", "JIRA_API_TOKEN"]),
                             f"{folder} and {self.base}")
        own = helper.read_env_file(folder)
        base = helper.read_env_file(self.base)
        self.assertEqual(own["SLACK_USER_TOKEN"], "xoxp-folder")
        self.assertEqual(own["JIRA_EMAIL"], "new@example.com")
        self.assertNotIn("JIRA_API_TOKEN", own)
        self.assertEqual(base["JIRA_API_TOKEN"], "tok")
        self.assertEqual(base["SLACK_USER_TOKEN"], "xoxp-base")
        self.assertEqual(base["username"], "me")
        self.assertNotIn("username", own)

    def test_checkout_ignores_a_folder_file(self):
        co = checkout(self.dir / "co")
        setup.write_record(co, "single")
        (co / ".sarban" / ".env").write_text("full_name=\n")
        with chdir(co):
            self.assertIsNone(helper.project_env_path())
            self.assertEqual(helper.env_value("full_name"), "Base Name")

    def test_env_file_override_ignores_a_folder_file(self):
        root = self.project("full_name=\n")
        with chdir(root), mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": str(self.base)}):
            self.assertIsNone(helper.project_env_path())

    def test_cache_and_drop(self):
        root = self.project("full_name=Own\n")
        with chdir(root):
            self.assertEqual(helper.env_value("full_name"), "Own")
            shutil.rmtree(root / ".sarban")
            self.assertIsNotNone(helper.project_env_path())  # cached
            helper.drop_settings_cache()
            self.assertIsNone(helper.project_env_path())
            self.assertEqual(helper.env_value("full_name"), "Base Name")

    def test_jira_and_slack_readers(self):
        root = self.project("JIRA_DOMAIN=own.example\nSLACK_USER_TOKEN=\n")
        jira = load(SCRIPTS_DIR / "sb-agents-jira.py", "jira_data")
        with chdir(root):
            self.assertEqual(jira.jira_base_url(helper.env_value), "https://own.example")
            self.assertFalse(helper.env_values().get(helper.SLACK_USER_TOKEN_KEY))


class CliTests(unittest.TestCase):
    """`sb-agents-helper.py setup …` and `where`, run as a process."""

    def run_helper(self, *args, cwd, env=None):
        full = dict(os.environ, **(env or {}))
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-helper.py"), *args],
            cwd=cwd, env=full, capture_output=True, text=True, timeout=60,
        )

    def test_state_signs_record_and_rerun_text(self):
        repo = git_repo(tmpdir(self) / "repo")
        (repo / "package.json").write_text("{}")
        out = self.run_helper("setup", "state", "--json", cwd=repo)
        self.assertEqual(out.returncode, 0, out.stderr)
        state = json.loads(out.stdout)
        self.assertEqual((state["kind"], state["status"], state["root"]),
                         ("project", "none", str(repo)))
        out = self.run_helper("setup", "signs", "--json", "--dir", str(repo), cwd=_BASE)
        self.assertEqual(json.loads(out.stdout),
                         ["it is a git repository", "it has package.json"])
        base = tmpdir(self) / "base.env"
        out = self.run_helper(
            "setup", "record", "--root", str(repo), "--type", "single",
            "--base-branch", "main", "--groups", "core,sidekick", "--git-exclude", "1",
            "--reused", "full_name,JIRA_DOMAIN", "--declined", "SLACK_USER_TOKEN",
            "--own", "email", cwd=repo, env={"SB_SETUP_BASE_ENV": str(base)},
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        record = setup.read_record(repo)
        self.assertEqual(record["settings"], {
            "base": str(base), "reused": ["full_name", "JIRA_DOMAIN"],
            "declined": ["SLACK_USER_TOKEN"], "own": ["email"],
        })
        self.assertEqual(record["kit"], {"groups": ["core", "sidekick"], "files": {}})
        self.assertEqual((record["base_branch"], record["git_exclude"]), ("main", True))
        self.assertEqual(record["sarban"]["code_root"], str(REPO))
        # A rerun keeps what it is not given, and the type.
        out = self.run_helper("setup", "record", "--root", str(repo), "--type", "single",
                              cwd=repo, env={"SB_SETUP_BASE_ENV": "none"})
        self.assertEqual(out.returncode, 0, out.stderr)
        again = setup.read_record(repo)
        self.assertEqual(again["runs"], 2)
        self.assertEqual(again["settings"]["reused"], ["full_name", "JIRA_DOMAIN"])
        self.assertIsNone(again["settings"]["base"])
        self.assertEqual(again["kit"]["groups"], ["core", "sidekick"])
        out = self.run_helper("setup", "record", "--root", str(repo), "--type", "polyrepo",
                              cwd=repo)
        self.assertEqual(out.returncode, 1)
        self.assertIn("a rerun keeps the type", out.stderr)
        out = self.run_helper("setup", "rerun-text", cwd=repo)
        self.assertIn("as a single repo. Run 2 times.", out.stdout)
        out = self.run_helper("setup", "state", cwd=repo)
        self.assertEqual(out.stdout.strip(), f"done single {repo}")

    def test_record_refuses_home(self):
        out = self.run_helper("setup", "record", "--root", str(HOME), "--type", "single",
                              cwd=HOME)
        self.assertEqual(out.returncode, 1)
        self.assertIn("home folder", out.stderr)
        self.assertFalse((HOME / ".sarban").exists())

    def test_base_env(self):
        out = self.run_helper("setup", "base-env", cwd=_BASE,
                              env={"SB_SETUP_BASE_ENV": "/x/base.env"})
        self.assertEqual(out.stdout.strip(), "/x/base.env")
        out = self.run_helper("setup", "base-env", cwd=_BASE)
        self.assertEqual(out.stdout.strip(), str(REPO / ".env"))

    def test_where(self):
        repo = git_repo(tmpdir(self) / "repo")
        out = self.run_helper("where", "--json", cwd=repo)
        info = json.loads(out.stdout)
        self.assertEqual(info["setup"], f"none - {repo}")
        self.assertIsNone(info["project_env_file"])
        setup.write_record(repo, "single")
        (repo / ".sarban" / ".env").write_text("email=\n")
        info = json.loads(self.run_helper("where", "--json", cwd=repo).stdout)
        self.assertEqual(info["setup"], f"done single {repo}")
        self.assertEqual(info["project_env_file"], str(repo / ".sarban" / ".env"))


if __name__ == "__main__":
    unittest.main()
