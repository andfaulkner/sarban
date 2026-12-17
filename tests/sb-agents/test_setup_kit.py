#!/usr/bin/env python3
"""The kit of Sarban setup in any folder: scripts/setup/kit.json, its
templates, and kit_groups / kit_install / kit_status / git_exclude in
scripts/sb-agents-setup.py, plus the helper's `setup kit-*` and `exclude`.

Plan: docs/todos/todo-sarban-project-setup.md, Part 3 (step 4).

Temp folders only: HOME and the dashboard's prefs and config dir point at
temp paths before any module loads. Installs go into temp roots; `git` runs
only on temp repos made here (with GIT_CONFIG_GLOBAL pointing at /dev/null).

Run directly:  python3 tests/sb-agents/test_setup_kit.py
"""

import atexit
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO / "scripts"

_BASE = Path(tempfile.mkdtemp(prefix="sb-setup-kit-"))
atexit.register(shutil.rmtree, _BASE, True)
_BASE = Path(os.path.realpath(_BASE))
HOME = _BASE / "home"
HOME.mkdir()
os.environ["HOME"] = str(HOME)
os.environ["SB_AGENTS_DASH_PREFS"] = str(_BASE / "dash-prefs.json")
os.environ["SBAGENTS_CONFIG_DIR"] = str(_BASE / "config")
os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
for _key in ("SB_AGENTS_ENV_FILE", "SB_AGENTS_SETUP_BIN", "SB_SETUP_BASE_ENV",
             "XDG_CONFIG_HOME", "GIT_DIR", "GIT_WORK_TREE"):
    os.environ.pop(_key, None)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


setup = load(SCRIPTS_DIR / "sb-agents-setup.py", "setup_data_kit")


def tmpdir(test):
    d = Path(tempfile.mkdtemp(dir=_BASE))
    test.addCleanup(shutil.rmtree, d, True)
    return d


def git_init(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True, timeout=30)
    return path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fake_code_root(path):
    """A small code root with its own kit.json: a required template, a
    default-yes file, a folder (with things to skip), a polyrepo-only
    if_missing file, and a default-no group."""
    (path / "scripts" / "setup" / "templates").mkdir(parents=True)
    (path / "scripts" / "setup" / "templates" / "rule.md.tmpl").write_text(
        "type {{TYPE}} on {{DATE}}, base {{BASE_BRANCH}}, in {{ROOT_NAME}}\n")
    (path / "scripts" / "setup" / "templates" / "CLAUDE.md.tmpl").write_text(
        "# {{ROOT_NAME}}\n")
    (path / "agents").mkdir()
    (path / "agents" / "helper.md").write_text("helper v1\n")
    (path / "agents" / "extra.md").write_text("extra\n")
    skill = path / "skills" / "tool"
    (skill / "scripts").mkdir(parents=True)
    (skill / "SKILL.md").write_text("skill v1\n")
    run = skill / "scripts" / "run.sh"
    run.write_text("#!/bin/bash\necho hi\n")
    run.chmod(0o755)
    for skip in ("__pycache__", "node_modules", "tests", ".hidden"):
        (skill / skip).mkdir()
        (skill / skip / "junk.txt").write_text("skip me\n")
    (skill / "linked.md").symlink_to(skill / "SKILL.md")
    kit = {
        "version": 1,
        "groups": [
            {"id": "core", "title": "Core", "types": ["single", "polyrepo"],
             "default": {"single": True, "polyrepo": True}, "required": True,
             "files": [{"src": "scripts/setup/templates/rule.md.tmpl",
                        "dest": ".claude/rules/sarban.md"}]},
            {"id": "helper", "title": "Helper", "types": ["single", "polyrepo"],
             "default": {"single": True, "polyrepo": True}, "required": False,
             "files": [{"src": "agents/helper.md", "dest": ".claude/agents/helper.md"},
                       {"src": "skills/tool", "dest": ".claude/skills/tool"}]},
            {"id": "poly", "title": "Poly", "types": ["polyrepo"],
             "default": {"polyrepo": True}, "required": True,
             "files": [{"src": "scripts/setup/templates/CLAUDE.md.tmpl",
                        "dest": "CLAUDE.md", "if_missing": True}]},
            {"id": "extra", "title": "Extra", "types": ["single", "polyrepo"],
             "default": {"polyrepo": True, "single": False}, "required": False,
             "files": [{"src": "agents/extra.md", "dest": ".claude/agents/extra.md",
                        "types": ["single"]}]},
        ],
    }
    (path / "scripts" / "setup" / "kit.json").write_text(json.dumps(kit))
    return path


class RealKitTests(unittest.TestCase):
    """The kit.json that ships, against the files in this checkout."""

    def setUp(self):
        self.kit = setup.load_kit(REPO)

    def test_every_src_is_real_and_not_through_a_symlink(self):
        for group in self.kit["groups"]:
            for entry in group["files"]:
                src = REPO / entry["src"]
                self.assertTrue(src.exists(), entry["src"])
                self.assertEqual(os.path.realpath(src), os.path.abspath(src),
                                 f"{entry['src']} goes through a symlink")
                if src.is_file() and entry["src"].endswith(".tmpl"):
                    self.assertTrue(entry["src"].startswith("scripts/setup/templates/"))

    def test_no_src_is_gitignored(self):
        # A release packs only files git tracks (Part 7), so no kit src may be
        # one the deny-all .gitignore leaves out.
        for group in self.kit["groups"]:
            for entry in group["files"]:
                out = subprocess.run(
                    ["git", "-C", str(REPO), "check-ignore", "-q", "--", entry["src"]],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(out.returncode, 1, f"{entry['src']} is gitignored")

    def test_groups_per_type(self):
        single = {g["id"]: g for g in setup.kit_groups(REPO, "single")}
        poly = {g["id"]: g for g in setup.kit_groups(REPO, "polyrepo")}
        self.assertIn("core", single)
        self.assertTrue(single["core"]["required"])
        self.assertNotIn("polyrepo", single)
        self.assertNotIn("specialists", single)
        self.assertTrue(poly["polyrepo"]["required"])
        self.assertTrue(poly["specialists"]["default"])
        self.assertEqual([f["dest"] for f in single["core"]["files"]],
                         [".claude/rules/sarban.md"])
        self.assertTrue(single["core"]["files"][0]["src"].endswith("rule-sarban-single.md.tmpl"))
        self.assertTrue(poly["core"]["files"][0]["src"].endswith("rule-sarban-polyrepo.md.tmpl"))
        claude = [f for f in poly["polyrepo"]["files"] if f["dest"] == "CLAUDE.md"]
        self.assertTrue(claude and claude[0]["if_missing"])
        pr = [f["dest"] for f in single["pr"]["files"]]
        self.assertIn(".claude/skills/fix-pr-loop", pr)
        devin = [f["dest"] for f in single["devin"]["files"]]
        self.assertIn(".devin/skills/fix-pr-loop", devin)
        agents = [f["dest"] for f in poly["specialists"]["files"]]
        for name in ("sidekick", "integration-finder", "skill-author"):
            self.assertNotIn(f".claude/agents/{name}.md", agents)

    def test_chains_group_and_review_pr(self):
        for setup_type in setup.TYPES:
            groups = {g["id"]: g for g in setup.kit_groups(REPO, setup_type)}
            chains = groups["chains"]
            self.assertFalse(chains["required"])
            self.assertTrue(chains["default"])
            self.assertEqual(
                [(f["src"], f["dest"]) for f in chains["files"]],
                [(f".claude/skills/{n}", f".claude/skills/{n}")
                 for n in ("create-chain", "feature-chain")])
            pr = groups["pr"]
            self.assertIn(".claude/skills/review-pr", [f["dest"] for f in pr["files"]])
            self.assertIn("/review-pr", pr["title"])
        # Real folders in the checkout, with the skill inside.
        for name in ("create-chain", "feature-chain", "review-pr"):
            src = REPO / ".claude" / "skills" / name
            self.assertFalse(src.is_symlink(), name)
            self.assertTrue((src / "SKILL.md").is_file(), name)
        # The skills name a way to run chains outside a checkout.
        for name in ("create-chain", "feature-chain"):
            text = (REPO / ".claude" / "skills" / name / "SKILL.md").read_text()
            self.assertIn("sarban chain", text, name)
        for tmpl in ("rule-sarban-single.md.tmpl", "rule-sarban-polyrepo.md.tmpl"):
            text = (REPO / "scripts" / "setup" / "templates" / tmpl).read_text()
            self.assertIn("claude-chain <file>", text, tmpl)
            self.assertIn("sarban chain <file>", text, tmpl)

    def test_whole_kit_installs_with_every_template_filled(self):
        for setup_type in setup.TYPES:
            root = git_init(tmpdir(self) / setup_type)
            ids = [g["id"] for g in setup.kit_groups(REPO, setup_type)]
            results = setup.kit_install(REPO, root, setup_type, ids, {"BASE_BRANCH": "dev"})
            self.assertTrue(results)
            self.assertEqual({st for _d, st in results}, {"installed"})
            rule = (root / ".claude" / "rules" / "sarban.md").read_text()
            self.assertNotIn("{{", rule)
            self.assertIn("Sarban", rule)
            if setup_type == "single":
                self.assertIn("`dev`", rule)
            else:
                self.assertNotIn("{{", (root / "CLAUDE.md").read_text())
                self.assertIn(root.name, (root / "CLAUDE.md").read_text())
            for dest, _st in results:
                self.assertNotIn("__pycache__", dest)
                self.assertNotIn("/tests/", dest)
            again = setup.kit_install(REPO, root, setup_type, ids)
            self.assertEqual({st for _d, st in again}, {"current"})


class KitGroupsTests(unittest.TestCase):
    def test_types_defaults_and_file_filter(self):
        code = fake_code_root(tmpdir(self) / "code")
        single = {g["id"]: g for g in setup.kit_groups(code, "single")}
        poly = {g["id"]: g for g in setup.kit_groups(code, "polyrepo")}
        self.assertEqual(list(single), ["core", "helper", "extra"])
        self.assertEqual(list(poly), ["core", "helper", "poly", "extra"])
        self.assertTrue(single["core"]["default"])
        self.assertFalse(single["extra"]["default"])
        self.assertTrue(poly["extra"]["default"])
        self.assertEqual(len(single["extra"]["files"]), 1)
        self.assertEqual(poly["extra"]["files"], [])
        with self.assertRaises(setup.KitError):
            setup.kit_groups(code, "other")

    def test_bad_kit(self):
        code = fake_code_root(tmpdir(self) / "code")
        kit_path = code / setup.KIT_REL
        kit = json.loads(kit_path.read_text())
        kit["groups"][0]["files"][0]["dest"] = "../outside.md"
        kit_path.write_text(json.dumps(kit))
        with self.assertRaises(setup.KitError):
            setup.kit_groups(code, "single")
        kit_path.write_text("{not json")
        with self.assertRaises(setup.KitError):
            setup.load_kit(code)


class KitInstallTests(unittest.TestCase):
    def setUp(self):
        self.code = fake_code_root(tmpdir(self) / "code")
        self.root = git_init(tmpdir(self) / "repo")

    def install(self, groups=("helper",), values=None, setup_type="single", root=None):
        return dict(setup.kit_install(self.code, root or self.root, setup_type,
                                      list(groups), values))

    def test_install_copies_and_records(self):
        res = self.install(values={"BASE_BRANCH": "dev"})
        self.assertEqual(set(res.values()), {"installed"})
        self.assertEqual(sorted(res), [
            ".claude/agents/helper.md",
            ".claude/rules/sarban.md",
            ".claude/skills/tool/SKILL.md",
            ".claude/skills/tool/scripts/run.sh",
        ])
        skill = self.root / ".claude" / "skills" / "tool"
        for skipped in ("__pycache__", "node_modules", "tests", ".hidden", "linked.md"):
            self.assertFalse(os.path.lexists(skill / skipped), skipped)
        self.assertTrue(os.access(skill / "scripts" / "run.sh", os.X_OK))
        self.assertFalse(os.access(self.root / ".claude" / "agents" / "helper.md", os.X_OK))
        rule = (self.root / ".claude" / "rules" / "sarban.md").read_text()
        self.assertIn("type single", rule)
        self.assertIn("base dev", rule)
        self.assertIn(f"in {self.root.name}", rule)
        record = setup.read_record(self.root)
        self.assertEqual(record["type"], "single")
        self.assertEqual(record["runs"], 0)
        self.assertEqual(record["kit"]["groups"], ["core", "helper"])
        self.assertEqual(record["kit"]["values"]["BASE_BRANCH"], "dev")
        self.assertEqual(
            record["kit"]["files"][".claude/agents/helper.md"]["sha256"],
            sha(b"helper v1\n"))
        self.assertEqual((self.root / ".sarban" / ".gitignore").read_text(), "*\n")

    def test_required_groups_only(self):
        res = self.install(groups=())
        self.assertEqual(list(res), [".claude/rules/sarban.md"])

    def test_unknown_group_fails_and_writes_nothing(self):
        with self.assertRaises(setup.KitError):
            self.install(groups=("helper", "nope"))
        self.assertFalse((self.root / ".claude").exists())
        self.assertIsNone(setup.read_record(self.root))

    def test_current_updated_kept(self):
        self.install()
        # Same code again: everything current, no write.
        res = self.install()
        self.assertEqual(set(res.values()), {"current"})
        # New code: an unedited copy is updated, an edited one kept.
        (self.code / "agents" / "helper.md").write_text("helper v2\n")
        (self.code / "skills" / "tool" / "SKILL.md").write_text("skill v2\n")
        edited = self.root / ".claude" / "skills" / "tool" / "SKILL.md"
        edited.write_text("my own notes\n")
        res = self.install()
        self.assertEqual(res[".claude/agents/helper.md"], "updated")
        self.assertEqual(res[".claude/skills/tool/SKILL.md"], "kept")
        self.assertEqual((self.root / ".claude" / "agents" / "helper.md").read_text(),
                         "helper v2\n")
        self.assertEqual(edited.read_text(), "my own notes\n")
        files = setup.read_record(self.root)["kit"]["files"]
        self.assertEqual(files[".claude/agents/helper.md"]["sha256"], sha(b"helper v2\n"))
        # The kept file's entry still holds Sarban's earlier sha.
        self.assertEqual(files[".claude/skills/tool/SKILL.md"]["sha256"], sha(b"skill v1\n"))

    def test_users_own_file_is_kept_and_not_recorded(self):
        mine = self.root / ".claude" / "agents" / "helper.md"
        mine.parent.mkdir(parents=True)
        mine.write_text("the user's helper\n")
        res = self.install()
        self.assertEqual(res[".claude/agents/helper.md"], "kept")
        self.assertEqual(mine.read_text(), "the user's helper\n")
        files = setup.read_record(self.root)["kit"]["files"]
        self.assertNotIn(".claude/agents/helper.md", files)
        # A later version of the code still leaves it alone.
        (self.code / "agents" / "helper.md").write_text("helper v2\n")
        self.assertEqual(self.install()[".claude/agents/helper.md"], "kept")
        self.assertEqual(mine.read_text(), "the user's helper\n")

    def test_identical_file_counts_as_current(self):
        same = self.root / ".claude" / "agents" / "helper.md"
        same.parent.mkdir(parents=True)
        same.write_text("helper v1\n")
        self.assertEqual(self.install()[".claude/agents/helper.md"], "current")

    def test_symlink_in_root_is_kept(self):
        target = tmpdir(self) / "elsewhere"
        target.mkdir()
        skills = self.root / ".claude" / "skills"
        skills.mkdir(parents=True)
        (skills / "tool").symlink_to(target)
        res = self.install()
        self.assertEqual(res[".claude/skills/tool/SKILL.md"], "kept")
        self.assertEqual(list(target.iterdir()), [])

    def test_never_deletes(self):
        self.install()
        extra = self.root / ".claude" / "skills" / "tool" / "mine.md"
        extra.write_text("mine\n")
        self.install(groups=())          # helper not chosen this time
        self.assertTrue(extra.exists())
        self.assertTrue((self.root / ".claude" / "agents" / "helper.md").exists())
        record = setup.read_record(self.root)
        self.assertEqual(record["kit"]["groups"], ["core"])
        self.assertIn(".claude/agents/helper.md", record["kit"]["files"])

    def test_template_values_kept_across_reruns(self):
        self.install(values={"BASE_BRANCH": "dev"})
        res = self.install()
        self.assertEqual(res[".claude/rules/sarban.md"], "current")
        res = self.install(values={"BASE_BRANCH": "main"})
        self.assertEqual(res[".claude/rules/sarban.md"], "updated")
        self.assertIn("base main", (self.root / ".claude/rules/sarban.md").read_text())

    def test_date_is_the_first_setup_day(self):
        setup.write_record(self.root, "single", now="2026-01-02T03:04:05Z")
        self.install()
        self.assertIn("on 2026-01-02", (self.root / ".claude/rules/sarban.md").read_text())

    def test_runs_counted_by_write_record_only(self):
        self.install()
        self.assertEqual(setup.read_record(self.root)["runs"], 0)
        record = setup.write_record(self.root, "single")
        self.assertEqual(record["runs"], 1)
        self.assertIn("kit", record)
        self.install()
        self.assertEqual(setup.read_record(self.root)["runs"], 1)

    def test_type_is_kept(self):
        self.install()
        with self.assertRaises(setup.KitError):
            self.install(setup_type="polyrepo")

    def test_if_missing_never_replaces_the_users_file(self):
        poly = tmpdir(self) / "poly"
        poly.mkdir()
        res = self.install(groups=(), setup_type="polyrepo", root=poly)
        self.assertEqual(res["CLAUDE.md"], "installed")
        self.assertEqual((poly / "CLAUDE.md").read_text(), f"# {poly.name}\n")
        other = tmpdir(self) / "poly2"
        other.mkdir()
        (other / "CLAUDE.md").write_text("their own\n")
        res = self.install(groups=(), setup_type="polyrepo", root=other)
        self.assertEqual(res["CLAUDE.md"], "kept")
        self.assertEqual((other / "CLAUDE.md").read_text(), "their own\n")


class KitStatusTests(unittest.TestCase):
    def test_states(self):
        code = fake_code_root(tmpdir(self) / "code")
        root = git_init(tmpdir(self) / "repo")
        self.assertEqual(setup.kit_status(code, root), [])
        mine = root / ".claude" / "agents" / "helper.md"
        mine.parent.mkdir(parents=True)
        mine.write_text("the user's\n")
        setup.kit_install(code, root, "single", ["helper"])
        (code / "skills" / "tool" / "SKILL.md").write_text("skill v2\n")
        (root / ".claude" / "skills" / "tool" / "scripts" / "run.sh").write_text("edited\n")
        (root / ".claude" / "rules" / "sarban.md").unlink()
        states = {r["dest"]: r["state"] for r in setup.kit_status(code, root)}
        self.assertEqual(states, {
            ".claude/rules/sarban.md": "missing",
            ".claude/agents/helper.md": "kept",
            ".claude/skills/tool/SKILL.md": "stale",
            ".claude/skills/tool/scripts/run.sh": "edited",
        })
        groups = {r["dest"]: r["group"] for r in setup.kit_status(code, root)}
        self.assertEqual(groups[".claude/rules/sarban.md"], "core")


class GitExcludeTests(unittest.TestCase):
    def exclude_text(self, repo):
        return (repo / ".git" / "info" / "exclude").read_text()

    def test_block_written_once_and_replaced(self):
        code = fake_code_root(tmpdir(self) / "code")
        repo = git_init(tmpdir(self) / "repo")
        setup.kit_install(code, repo, "single", ["helper"])
        exclude = repo / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text(exclude.read_text() + "*.log\n" if exclude.exists() else "*.log\n")
        before = exclude.read_text()
        paths = setup.kit_exclude_paths(code, repo)
        self.assertEqual(paths, [".claude/agents/helper.md", ".claude/rules/sarban.md",
                                 ".claude/skills/tool/"])
        path = setup.git_exclude(repo, paths)
        self.assertEqual(Path(path).resolve(), (repo / ".git" / "info" / "exclude").resolve())
        first = self.exclude_text(repo)
        setup.git_exclude(repo, paths)
        text = self.exclude_text(repo)
        self.assertEqual(text, first)
        self.assertEqual(text.count(setup.EXCLUDE_BEGIN), 1)
        self.assertEqual(text.count(setup.EXCLUDE_END), 1)
        self.assertIn("/.claude/skills/tool/\n", text)
        # git itself now ignores them.
        out = subprocess.run(["git", "-C", str(repo), "status", "--porcelain",
                              "--untracked-files=all"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.stdout, "")
        # A new list replaces the old block; what was there before is kept.
        setup.git_exclude(repo, [".claude/rules/sarban.md"])
        text = self.exclude_text(repo)
        self.assertEqual(text.count(setup.EXCLUDE_BEGIN), 1)
        self.assertNotIn("helper.md", text)
        self.assertTrue(first.startswith(before))    # the lines already there stay
        self.assertTrue(text.startswith(before))
        setup.git_exclude(repo, [])
        self.assertEqual(self.exclude_text(repo), before)

    def test_user_file_not_listed(self):
        code = fake_code_root(tmpdir(self) / "code")
        repo = git_init(tmpdir(self) / "repo")
        mine = repo / ".claude" / "agents" / "helper.md"
        mine.parent.mkdir(parents=True)
        mine.write_text("mine\n")
        setup.kit_install(code, repo, "single", ["helper"])
        self.assertNotIn(".claude/agents/helper.md", setup.kit_exclude_paths(code, repo))

    def test_root_below_the_work_tree_top(self):
        repo = git_init(tmpdir(self) / "repo")
        sub = repo / "a" / "b"
        sub.mkdir(parents=True)
        setup.git_exclude(sub, [".claude/rules/sarban.md"])
        self.assertIn("/a/b/.claude/rules/sarban.md\n", self.exclude_text(repo))

    def test_not_a_repo(self):
        self.assertIsNone(setup.git_exclude(tmpdir(self), [".claude/x"]))


class HelperCliTests(unittest.TestCase):
    """`setup kit-groups | kit-install | kit-status | exclude` in the helper,
    against the real kit."""

    def run_helper(self, *args, cwd=_BASE):
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-helper.py"), "setup", *args],
            cwd=cwd, env=dict(os.environ), capture_output=True, text=True, timeout=60,
        )

    def test_kit_commands(self):
        out = self.run_helper("kit-groups", "--type", "single")
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = [line.split("\t") for line in out.stdout.splitlines()]
        self.assertEqual(rows[0][:2], ["core", "required"])
        out = self.run_helper("kit-groups", "--type", "polyrepo", "--json")
        self.assertIn("specialists", [g["id"] for g in json.loads(out.stdout)])

        repo = git_init(tmpdir(self) / "repo")
        out = self.run_helper("kit-install", "--root", str(repo), "--type", "single",
                              "--groups", "sidekick", "--set", "BASE_BRANCH=trunk")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("installed\t.claude/rules/sarban.md", out.stdout)
        self.assertIn("installed\t.claude/agents/sidekick.md", out.stdout)
        self.assertIn("`trunk`", (repo / ".claude/rules/sarban.md").read_text())

        out = self.run_helper("kit-status", "--root", str(repo), "--json")
        self.assertEqual({r["state"] for r in json.loads(out.stdout)}, {"current"})

        out = self.run_helper("exclude", "--root", str(repo))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("/.claude/agents/sidekick.md", self.exclude_text(repo))

    def exclude_text(self, repo):
        return (repo / ".git" / "info" / "exclude").read_text()

    def test_errors(self):
        out = self.run_helper("kit-groups")
        self.assertEqual(out.returncode, 2)
        repo = git_init(tmpdir(self) / "repo")
        out = self.run_helper("kit-install", "--root", str(repo), "--type", "single",
                              "--groups", "nope")
        self.assertEqual(out.returncode, 1)
        self.assertIn("no such kit group", out.stderr)
        out = self.run_helper("kit-install", "--root", str(repo), "--type", "single",
                              "--set", "novalue")
        self.assertEqual(out.returncode, 2)
        out = self.run_helper("kit-install", "--root", str(HOME), "--type", "single")
        self.assertEqual(out.returncode, 1)
        self.assertIn("home folder", out.stderr)
        out = self.run_helper("kit-status", "--root", str(repo))
        self.assertEqual(out.returncode, 1)
        self.assertIn("not set up", out.stderr)
        plain = tmpdir(self)
        out = self.run_helper("exclude", "--root", str(plain))
        self.assertEqual(out.returncode, 1)
        self.assertIn("not in a git repository", out.stderr)
        self.run_helper("kit-install", "--root", str(repo), "--type", "single")
        out = self.run_helper("kit-install", "--root", str(repo), "--type", "polyrepo")
        self.assertEqual(out.returncode, 1)
        self.assertIn("a rerun keeps the type", out.stderr)


if __name__ == "__main__":
    unittest.main()
