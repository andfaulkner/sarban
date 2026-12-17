#!/usr/bin/env python3
"""Unit tests for the branch data layer (scripts/sb-agents-branches.py).

Every test works in a git repo made under a temp dir, with a fixed git environment (no
user or system git config, fixed identity, fixed dates). It never touches this checkout
or ~/.claude: the write helpers refuse a folder outside the temp dir.

Run directly:  python3 tests/sb-agents/test_branches.py
"""

import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "branches_data", SCRIPTS_DIR / "sb-agents-branches.py"
)
br = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(br)

T0 = 1_700_000_000  # a fixed Tuesday in 2023
DAY = 86400
TMP_ROOT = Path(tempfile.gettempdir()).resolve()


def fixed_env(stamp=T0):
    return {
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Ann Author", "GIT_AUTHOR_EMAIL": "ann@example.com",
        "GIT_COMMITTER_NAME": "Ann Author", "GIT_COMMITTER_EMAIL": "ann@example.com",
        "GIT_AUTHOR_DATE": f"{stamp} +0000", "GIT_COMMITTER_DATE": f"{stamp} +0000",
        "GIT_TERMINAL_PROMPT": "0",
    }


class RepoTestBase(unittest.TestCase):
    """A fresh repo `self.repo` with one commit on `main` at T0, and a fixed git env."""

    def setUp(self):
        patch = mock.patch.dict(os.environ, fixed_env())
        patch.start()
        self.addCleanup(patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.sh("init", "-q", "-b", "main")
        self.commit("a.txt", "one\n", "first commit", T0)

    # -- helpers --
    def at(self, stamp):
        os.environ["GIT_AUTHOR_DATE"] = f"{stamp} +0000"
        os.environ["GIT_COMMITTER_DATE"] = f"{stamp} +0000"

    def sh(self, *args, cwd=None, stamp=None, check=True):
        cwd = Path(cwd or self.repo)
        self.assertTrue(str(cwd.resolve()).startswith(str(self.root)), f"not a temp repo: {cwd}")
        if stamp is not None:
            self.at(stamp)
        proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
        if check:
            self.assertEqual(proc.returncode, 0, f"git {args}: {proc.stderr}")
        return proc.stdout.strip()

    def commit(self, name, text, subject, stamp, cwd=None):
        cwd = Path(cwd or self.repo)
        (cwd / name).write_text(text)
        self.sh("add", name, cwd=cwd)
        self.sh("commit", "-q", "-m", subject, cwd=cwd, stamp=stamp)

    def branch_from_main(self, name, stamp, commit=True):
        """Create `name` from main at `stamp` (a reflog entry too) and commit on it."""
        self.sh("switch", "-q", "main", stamp=stamp)
        self.sh("switch", "-q", "-c", name, stamp=stamp)
        if commit:
            self.commit(f"{name.replace('/', '_')}.txt", name, f"work on {name}", stamp)

    def names(self, branches):
        return [b["name"] for b in branches]

    def current(self):
        return self.sh("symbolic-ref", "--short", "HEAD")

    def with_origin(self):
        """A bare origin with main and feat pushed, and this repo's clone in self.clone."""
        origin = self.root / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        self.sh("remote", "add", "origin", str(origin))
        self.branch_from_main("feat", T0 + DAY)
        self.sh("switch", "-q", "main")
        self.sh("push", "-q", "origin", "main", "feat")
        self.at(T0 - 100)  # the clone's own reflog is older than every commit above
        self.clone = self.root / "clone"
        subprocess.run(["git", "clone", "-q", str(origin), str(self.clone)], check=True)
        return origin


# ── git runner ─────────────────────────────────────────────────────────────

class TestRunner(RepoTestBase):
    def test_returns_code_out_err(self):
        rc, out, err = br.git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")
        self.assertEqual((rc, out.strip(), err), (0, "main", ""))

    def test_failure_is_a_code_not_an_exception(self):
        rc, out, err = br.git(self.repo, "no-such-subcommand")
        self.assertNotEqual(rc, 0)
        self.assertTrue(err)

    def test_missing_folder_gives_127(self):
        rc, _, err = br.git(self.root / "nowhere", "status")
        self.assertEqual(rc, 127)
        self.assertIn("cannot run git", err)

    def test_missing_git_gives_127(self):
        with mock.patch.object(br.subprocess, "run", side_effect=FileNotFoundError("git")):
            rc, _, err = br.git(self.repo, "status")
        self.assertEqual(rc, 127)
        self.assertTrue(err)

    def test_timeout_gives_124(self):
        boom = br.subprocess.TimeoutExpired(["git"], 1)
        with mock.patch.object(br.subprocess, "run", side_effect=boom):
            rc, _, err = br.git(self.repo, "status", timeout=1)
        self.assertEqual(rc, 124)
        self.assertIn("timed out", err)

    def test_read_calls_skip_optional_locks_and_never_prompt(self):
        with mock.patch.object(br.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            br.git(self.repo, "status")
            br.git(self.repo, "switch", "x", readonly=False)
        read, write = run.call_args_list
        self.assertEqual(read.args[0][:2], ["git", "--no-optional-locks"])
        self.assertEqual(write.args[0][:2], ["git", "switch"])
        self.assertEqual(read.kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")


class TestNotARepo(unittest.TestCase):
    """Everything answers with an empty value in a folder that is not a repo."""

    def setUp(self):
        patch = mock.patch.dict(os.environ, fixed_env())
        patch.start()
        self.addCleanup(patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        # Stop git from finding a repo above the temp dir.
        os.environ["GIT_CEILING_DIRECTORIES"] = str(self.dir.parent)

    def test_reads(self):
        for folder in (self.dir, self.dir / "missing"):
            self.assertFalse(br.is_repo(folder))
            self.assertEqual(br.current_branch(folder), "")
            self.assertEqual(br.list_branches(folder), [])
            self.assertEqual(br.list_branches(folder, remotes=True), [])
            self.assertEqual(br.list_tags(folder), [])
            self.assertIsNone(br.latest_tag(folder))
            self.assertEqual(br.dirty_files(folder), [])
            self.assertFalse(br.merge_in_progress(folder))
            self.assertEqual(br.checkout_times(folder), {})
            self.assertEqual(br.created_times(folder, ["main"]), {})
            self.assertEqual(br.default_branch(folder), "")

    def test_writes_fail_with_a_message(self):
        res = br.switch_branch(self.dir, "main")
        self.assertFalse(res["ok"])
        self.assertTrue(res["message"])
        res = br.merge_into(self.dir, "main")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "refused")
        self.assertFalse(br.abort_merge(self.dir, "main")["ok"])

    def test_cli_says_so(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(br._main(["--dir", str(self.dir)]), 1)
        self.assertIn("Not a git repository", err.getvalue())

    def test_a_crash_inside_a_function_does_not_escape(self):
        with mock.patch.object(br, "git", side_effect=RuntimeError("boom")):
            self.assertEqual(br.list_branches(self.dir), [])
            self.assertFalse(br.is_repo(self.dir))
            self.assertFalse(br.switch_branch(self.dir, "x")["ok"])
            res = br.merge_into(self.dir, "x")
            self.assertEqual((res["ok"], res["stage"]), (False, "refused"))
            self.assertFalse(br.abort_merge(self.dir, "x")["ok"])


# ── read functions ─────────────────────────────────────────────────────────

class TestBasics(RepoTestBase):
    def test_is_repo_and_current_branch(self):
        self.assertTrue(br.is_repo(self.repo))
        self.assertEqual(br.current_branch(self.repo), "main")

    def test_detached_head_has_no_branch(self):
        self.sh("switch", "-q", "--detach", "HEAD")
        self.assertEqual(br.current_branch(self.repo), "")
        self.assertFalse(any(b["current"] for b in br.list_branches(self.repo)))

    def test_a_repo_with_no_commit_yet(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.sh("init", "-q", "-b", "trunk", cwd=empty)
        self.assertEqual(br.current_branch(empty), "trunk")
        self.assertEqual(br.list_branches(empty), [])
        self.assertIsNone(br.latest_tag(empty))

    def test_dirty_files_counts_tracked_changes_only(self):
        self.assertEqual(br.dirty_files(self.repo), [])
        (self.repo / "untracked.txt").write_text("x")
        self.assertEqual(br.dirty_files(self.repo), [])
        (self.repo / "a.txt").write_text("changed\n")
        self.assertEqual(br.dirty_files(self.repo), ["a.txt"])
        (self.repo / "b.txt").write_text("staged\n")
        self.sh("add", "b.txt")
        self.assertEqual(sorted(br.dirty_files(self.repo)), ["a.txt", "b.txt"])

    def test_dirty_files_names_a_rename_once(self):
        self.sh("mv", "a.txt", "renamed.txt")
        self.assertEqual(br.dirty_files(self.repo), ["renamed.txt"])

    def test_merge_in_progress_follows_merge_head(self):
        self.assertFalse(br.merge_in_progress(self.repo))
        (self.repo / ".git" / "MERGE_HEAD").write_text(self.sh("rev-parse", "HEAD") + "\n")
        self.assertTrue(br.merge_in_progress(self.repo))


class TestListBranches(RepoTestBase):
    def test_fields_of_a_local_branch(self):
        self.branch_from_main("feat/x", T0 + DAY)
        got = {b["name"]: b for b in br.list_branches(self.repo)}
        self.assertEqual(set(got), {"main", "feat/x"})
        feat = got["feat/x"]
        self.assertEqual(feat["short"], "feat/x")
        self.assertFalse(feat["remote"])
        self.assertTrue(feat["current"])
        self.assertFalse(got["main"]["current"])
        self.assertEqual(feat["sha"], self.sh("rev-parse", "feat/x"))
        self.assertEqual(feat["commit_at"], T0 + DAY)
        self.assertEqual(feat["author"], "Ann Author")
        self.assertEqual(feat["subject"], "work on feat/x")
        self.assertEqual(feat["upstream"], "")
        self.assertEqual(got["main"]["subject"], "first commit")

    def test_more_than_a_hundred_branches_are_all_returned(self):
        names = [f"b{n:03d}" for n in range(130)]
        for name in names:
            self.sh("branch", name)
        got = br.list_branches(self.repo)
        self.assertEqual(len(got), 131)
        self.assertEqual(sorted(self.names(got)), sorted(names + ["main"]))

    def test_a_subject_with_odd_characters_survives(self):
        self.commit("a.txt", "two\n", "fix: tab\there and \u00fcber \u2713", T0 + 5)
        self.assertEqual(br.list_branches(self.repo)[0]["subject"], "fix: tab\there and \u00fcber \u2713")

    def test_remote_branches_only_when_asked(self):
        self.with_origin()
        self.assertEqual(self.names(br.list_branches(self.clone)), ["main"])
        both = br.list_branches(self.clone, remotes=True)
        self.assertEqual(sorted(self.names(both)), ["main", "origin/feat", "origin/main"])
        remote = {b["name"]: b for b in both}["origin/feat"]
        self.assertTrue(remote["remote"])
        self.assertFalse(remote["current"])
        self.assertEqual(remote["short"], "feat")
        self.assertEqual(remote["subject"], "work on feat")
        self.assertNotIn("origin/HEAD", self.names(both))
        self.assertNotIn("origin", self.names(both))

    def test_upstream_is_named(self):
        self.with_origin()
        self.sh("switch", "-q", "feat", cwd=self.clone)
        got = {b["name"]: b for b in br.list_branches(self.clone)}
        self.assertEqual(got["feat"]["upstream"], "origin/feat")
        self.assertEqual(got["main"]["upstream"], "origin/main")


class TestCheckoutAndCreatedTimes(RepoTestBase):
    def test_both_sides_of_a_checkout_count(self):
        self.sh("switch", "-q", "-c", "one", stamp=T0 + 10)
        self.sh("switch", "-q", "main", stamp=T0 + 20)
        self.sh("switch", "-q", "one", stamp=T0 + 30)
        self.sh("switch", "-q", "-c", "two", stamp=T0 + 40)
        times = br.checkout_times(self.repo)
        # "two" was opened at +40; "one" was open until +40; main until +30.
        self.assertEqual(times["two"], T0 + 40)
        self.assertEqual(times["one"], T0 + 40)
        self.assertEqual(times["main"], T0 + 30)

    def test_no_checkout_history_gives_nothing(self):
        self.assertEqual(br.checkout_times(self.repo), {})

    def test_created_times_read_the_first_reflog_line(self):
        self.branch_from_main("feat", T0 + 2 * DAY)
        self.sh("branch", "later", stamp=T0 + 5 * DAY)
        got = br.created_times(self.repo, ["feat", "later", "main"])
        self.assertEqual(got["feat"], T0 + 2 * DAY)
        self.assertEqual(got["later"], T0 + 5 * DAY)
        self.assertEqual(got["main"], T0)

    def test_created_times_accept_dicts_and_skip_a_missing_log(self):
        self.sh("branch", "x", stamp=T0 + DAY)
        (self.repo / ".git" / "logs" / "refs" / "heads" / "x").unlink()
        got = br.created_times(self.repo, [{"name": "x"}, {"name": "main", "remote": False}])
        self.assertEqual(got, {"main": T0})

    def test_created_times_for_a_remote_branch(self):
        self.with_origin()  # the push leaves a reflog for origin/feat here, not in the clone
        got = br.created_times(self.repo, [{"name": "origin/feat", "remote": True}])
        self.assertEqual(got, {"origin/feat": T0 + DAY})
        self.assertEqual(br.created_times(self.clone, [{"name": "origin/feat", "remote": True}]), {})

    def test_created_times_work_from_a_linked_worktree(self):
        self.sh("branch", "x", stamp=T0 + DAY)
        wt = self.root / "wt"
        self.sh("worktree", "add", "-q", str(wt), "x")
        self.assertEqual(br.created_times(wt, ["x"]), {"x": T0 + DAY})

    def test_list_branches_fills_both_times(self):
        self.branch_from_main("feat", T0 + 3 * DAY)
        self.sh("switch", "-q", "main", stamp=T0 + 4 * DAY)
        got = {b["name"]: b for b in br.list_branches(self.repo)}
        self.assertEqual(got["feat"]["created_at"], T0 + 3 * DAY)
        self.assertEqual(got["feat"]["opened_at"], T0 + 4 * DAY)
        self.assertEqual(got["main"]["opened_at"], T0 + 4 * DAY)

    def test_a_fresh_clone_has_no_history_and_falls_back_to_commit_dates(self):
        self.with_origin()
        got = br.list_branches(self.clone, remotes=True)
        for b in got:
            if b["remote"]:
                self.assertEqual(b["opened_at"], 0)
        by = {b["name"]: b for b in got}
        self.assertEqual(by["origin/feat"]["opened_at"], 0)
        order = [b["name"] for b in br.sort_branches(got, br.SORT_OPENED)]
        self.assertEqual(order[0], "main")  # the current branch
        self.assertEqual(order[1], "origin/feat")  # newest commit
        self.assertEqual(br.sort_branches(got, br.SORT_CREATED)[0]["name"], "origin/feat")


def fake(name, commit_at=0, opened_at=0, created_at=0, current=False, remote=False):
    return {"name": name, "short": name.split("/", 1)[-1] if remote else name, "remote": remote,
            "current": current, "commit_at": commit_at, "opened_at": opened_at,
            "created_at": created_at}


class TestSortBranches(unittest.TestCase):
    def names(self, items):
        return [b["name"] for b in items]

    def test_constants(self):
        self.assertEqual(br.SORT_MODES, ("opened", "created", "name"))
        self.assertEqual([br.SORT_LABELS[m] for m in br.SORT_MODES],
                         ["last opened", "date created", "alphabetical"])
        self.assertEqual(br.TAG_SORT_MODES, ("newest", "name"))
        self.assertEqual(set(br.TAG_SORT_LABELS), set(br.TAG_SORT_MODES))

    def test_opened_puts_the_current_branch_first_then_newest_use(self):
        items = [fake("old", commit_at=10), fake("committed", commit_at=50),
                 fake("opened", commit_at=5, opened_at=80), fake("cur", commit_at=1, current=True)]
        self.assertEqual(self.names(br.sort_branches(items, br.SORT_OPENED)),
                         ["cur", "opened", "committed", "old"])

    def test_opened_uses_the_later_of_open_and_commit(self):
        items = [fake("a", commit_at=100, opened_at=20), fake("b", commit_at=30, opened_at=90)]
        self.assertEqual(self.names(br.sort_branches(items, br.SORT_OPENED)), ["a", "b"])

    def test_created_falls_back_to_the_commit_date(self):
        items = [fake("known", commit_at=1, created_at=70), fake("unknown", commit_at=90),
                 fake("older", commit_at=5, created_at=10)]
        self.assertEqual(self.names(br.sort_branches(items, br.SORT_CREATED)),
                         ["unknown", "known", "older"])

    def test_name_is_case_insensitive_with_locals_before_remotes(self):
        items = [fake("origin/a", remote=True), fake("Zed"), fake("alpha"), fake("Beta")]
        self.assertEqual(self.names(br.sort_branches(items, br.SORT_NAME)),
                         ["alpha", "Beta", "Zed", "origin/a"])

    def test_ties_break_by_name_and_the_input_is_not_changed(self):
        items = [fake("b", commit_at=5), fake("a", commit_at=5), fake("c", commit_at=5)]
        for mode in (br.SORT_OPENED, br.SORT_CREATED):
            self.assertEqual(self.names(br.sort_branches(items, mode)), ["a", "b", "c"])
        self.assertEqual(self.names(items), ["b", "a", "c"])

    def test_remote_branches_mix_in_by_date_outside_name_mode(self):
        items = [fake("main", commit_at=10, current=True), fake("origin/x", commit_at=99, remote=True),
                 fake("y", commit_at=50)]
        self.assertEqual(self.names(br.sort_branches(items, br.SORT_OPENED)),
                         ["main", "origin/x", "y"])

    def test_unknown_mode_and_empty_input(self):
        self.assertEqual(br.sort_branches([], br.SORT_NAME), [])
        self.assertEqual(br.sort_branches(None, br.SORT_NAME), [])
        self.assertEqual(self.names(br.sort_branches([fake("b"), fake("a")], "bogus")), ["a", "b"])


class TestRealSorts(RepoTestBase):
    def test_the_three_orders(self):
        self.branch_from_main("old", T0 + 1 * DAY)
        self.branch_from_main("mid", T0 + 2 * DAY)
        self.branch_from_main("zed", T0 + 3 * DAY)
        # old gets opened last, without a new commit.
        self.sh("switch", "-q", "old", stamp=T0 + 9 * DAY)
        self.sh("switch", "-q", "main", stamp=T0 + 9 * DAY + 60)
        got = br.list_branches(self.repo)
        self.assertEqual(self.names(br.sort_branches(got, br.SORT_OPENED)),
                         ["main", "old", "zed", "mid"])
        self.assertEqual(self.names(br.sort_branches(got, br.SORT_CREATED)),
                         ["zed", "mid", "old", "main"])
        self.assertEqual(self.names(br.sort_branches(got, br.SORT_NAME)),
                         ["main", "mid", "old", "zed"])


class TestMerged(RepoTestBase):
    def merged(self, cwd=None, remotes=False):
        return {b["name"]: b["merged"] for b in br.list_branches(cwd or self.repo, remotes=remotes)}

    def test_merge_base_is_main(self):
        self.sh("branch", "master")
        self.assertEqual(br.merge_base(self.repo), {"name": "main", "ref": "refs/heads/main"})

    def test_merge_base_is_master_when_there_is_no_main(self):
        self.sh("branch", "-m", "main", "master")
        self.assertEqual(br.merge_base(self.repo), {"name": "master", "ref": "refs/heads/master"})

    def test_merge_base_falls_back_to_origin(self):
        self.with_origin()
        self.sh("switch", "-q", "-c", "work", cwd=self.clone)
        self.sh("branch", "-D", "main", cwd=self.clone)
        self.assertEqual(br.merge_base(self.clone),
                         {"name": "origin/main", "ref": "refs/remotes/origin/main"})

    def test_no_main_or_master_means_no_base_and_merged_is_none(self):
        self.sh("branch", "-m", "main", "trunk")
        self.sh("branch", "feat")
        self.assertIsNone(br.merge_base(self.repo))
        self.assertEqual(self.merged(), {"trunk": None, "feat": None})

    def test_branches_are_marked_merged_or_not(self):
        self.branch_from_main("done", T0 + DAY)
        self.branch_from_main("open", T0 + 2 * DAY)
        self.sh("switch", "-q", "main")
        self.sh("merge", "-q", "--no-edit", "--no-ff", "done", stamp=T0 + 3 * DAY)
        self.sh("branch", "fresh")  # no commits of its own: in main's history
        self.assertEqual(self.merged(),
                         {"main": None, "done": True, "open": False, "fresh": True})

    def test_judged_against_master_when_there_is_no_main(self):
        self.sh("branch", "-m", "main", "master")
        self.sh("switch", "-q", "-c", "feat")
        self.commit("b.txt", "b\n", "feat work", T0 + DAY)
        self.assertEqual(self.merged(), {"master": None, "feat": False})

    def test_remote_branches_are_judged_too(self):
        self.with_origin()
        got = self.merged(self.clone, remotes=True)
        self.assertEqual(got, {"main": None, "origin/main": True, "origin/feat": False})
        self.assertNotIn("origin/feat", br.merged_names(self.clone, "refs/heads/main"))

    def test_merged_names_never_raises(self):
        self.assertEqual(br.merged_names(self.root / "missing", "refs/heads/main"), set())
        self.assertEqual(br.merged_names(self.repo, ""), set())
        self.assertIsNone(br.merge_base(self.root / "missing"))


class TestPull(RepoTestBase):
    def setUp(self):
        super().setUp()
        self.with_origin()

    def advance_origin(self, branch="main", stamp=T0 + 2 * DAY, n=1):
        """n new commits on `branch` in self.repo, pushed to origin."""
        self.sh("switch", "-q", branch)
        for i in range(n):
            self.commit(f"up{i}.txt", f"{i}\n", f"upstream {i}", stamp + i)
        self.sh("push", "-q", "origin", branch)

    def tip(self, ref, cwd=None):
        return self.sh("rev-parse", ref, cwd=cwd or self.clone)

    def test_pull_source(self):
        self.assertEqual(br.pull_source(self.clone, "main"), ("origin", "main"))
        self.sh("branch", "feat", "origin/feat", "--no-track", cwd=self.clone)
        self.assertEqual(br.pull_source(self.clone, "feat"), ("origin", "feat"))
        self.sh("branch", "lonely", cwd=self.clone)
        self.assertIsNone(br.pull_source(self.clone, "lonely"))
        self.assertIsNone(br.pull_source(self.clone, ""))

    def test_pull_the_checked_out_branch(self):
        self.advance_origin(n=2)
        res = br.pull_branch(self.clone, "main")
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["updated"])
        self.assertEqual(res["commits"], 2)
        self.assertEqual(self.tip("main"), self.tip("main", cwd=self.repo))
        self.assertTrue((self.clone / "up1.txt").exists())

    def test_pull_a_branch_that_is_not_checked_out(self):
        self.advance_origin()
        self.sh("switch", "-q", "-c", "work", cwd=self.clone)
        res = br.pull_branch(self.clone, "main")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["commits"], 1)
        self.assertEqual(self.tip("main"), self.tip("main", cwd=self.repo))
        self.assertEqual(self.current_in(self.clone), "work")
        self.assertFalse((self.clone / "up0.txt").exists())

    def test_already_up_to_date(self):
        res = br.pull_branch(self.clone, "main")
        self.assertTrue(res["ok"], res)
        self.assertFalse(res["updated"])
        self.assertEqual(res["commits"], 0)

    def test_a_branch_that_went_its_own_way_is_refused(self):
        self.advance_origin()
        self.sh("switch", "-q", "-c", "work", cwd=self.clone)
        self.sh("switch", "-q", "main", cwd=self.clone)
        self.commit("mine.txt", "m\n", "local only", T0 + 3 * DAY, cwd=self.clone)
        self.sh("switch", "-q", "work", cwd=self.clone)
        before = self.tip("main")
        res = br.pull_branch(self.clone, "main")
        self.assertFalse(res["ok"])
        self.assertIn("rejected", res["message"])
        self.assertEqual(self.tip("main"), before)

    def test_no_remote_branch(self):
        self.sh("branch", "lonely", cwd=self.clone)
        res = br.pull_branch(self.clone, "lonely")
        self.assertFalse(res["ok"])
        self.assertEqual(res["message"], "lonely has no remote branch to pull from")
        self.assertFalse(br.pull_branch(self.clone, "nope")["ok"])

    def test_a_remote_branch_is_fetched(self):
        self.advance_origin("feat")
        res = br.pull_branch(self.clone, "origin/feat")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["commits"], 1)
        self.assertEqual(self.tip("origin/feat"), self.tip("feat", cwd=self.repo))

    def current_in(self, cwd):
        return self.sh("symbolic-ref", "--short", "HEAD", cwd=cwd)


class TestDefaultAndMergeTarget(RepoTestBase):
    def test_main_wins(self):
        self.sh("branch", "master")
        self.assertEqual(br.default_branch(self.repo), "main")

    def test_given_branches_are_used_instead_of_asking_git(self):
        self.assertEqual(br.default_branch(self.repo, [fake("master")]), "master")
        self.assertEqual(br.default_branch(self.repo, [fake("x"), fake("origin/main", remote=True)]), "")

    def test_master_when_there_is_no_main(self):
        self.sh("branch", "-m", "main", "master")
        self.assertEqual(br.default_branch(self.repo), "master")

    def test_origin_head_beats_master(self):
        self.sh("branch", "-m", "main", "trunk")
        self.sh("branch", "master")
        origin = self.root / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "trunk", str(origin)], check=True)
        self.sh("remote", "add", "origin", str(origin))
        self.sh("push", "-q", "origin", "trunk")
        self.sh("remote", "set-head", "origin", "trunk")
        self.assertEqual(br.default_branch(self.repo), "trunk")

    def test_origin_head_pointing_at_a_missing_local_branch_is_skipped(self):
        origin = self.with_origin()
        self.sh("branch", "-m", "main", "other", cwd=self.clone)
        self.assertEqual(br.default_branch(self.clone), "")
        self.sh("branch", "master", cwd=self.clone)
        self.assertEqual(br.default_branch(self.clone), "master")
        self.assertTrue(origin.exists())

    def test_none(self):
        self.sh("branch", "-m", "main", "dev")
        self.assertEqual(br.default_branch(self.repo), "")

    def test_merge_target_is_main_when_on_another_branch(self):
        branches = [fake("main"), fake("feat", current=True), fake("other")]
        self.assertEqual(br.merge_target_default("feat", branches, "main", cursor="other"), "main")

    def test_on_main_the_cursor_branch_is_used_when_it_is_local_and_other(self):
        branches = [fake("main", current=True), fake("feat"), fake("other"),
                    fake("origin/zzz", remote=True)]
        self.assertEqual(br.merge_target_default("main", branches, "main", cursor=branches[2]), "other")
        self.assertEqual(br.merge_target_default("main", branches, "main", cursor="feat"), "feat")

    def test_on_main_a_cursor_on_main_or_a_remote_falls_back_to_the_first_other(self):
        branches = [fake("main", current=True), fake("feat"), fake("origin/zzz", remote=True)]
        for cursor in (None, "main", branches[0], branches[2], "gone"):
            self.assertEqual(br.merge_target_default("main", branches, "main", cursor=cursor), "feat")

    def test_no_default_branch_falls_back_to_cursor_then_first(self):
        branches = [fake("dev", current=True), fake("a"), fake("b")]
        self.assertEqual(br.merge_target_default("dev", branches, "", cursor="b"), "b")
        self.assertEqual(br.merge_target_default("dev", branches, "", cursor=None), "a")

    def test_main_is_not_used_as_target_when_it_is_not_a_local_branch(self):
        branches = [fake("feat", current=True), fake("x")]
        self.assertEqual(br.merge_target_default("feat", branches, "main"), "x")

    def test_no_other_local_branch(self):
        self.assertEqual(br.merge_target_default("main", [fake("main", current=True)], "main"), "")
        self.assertEqual(br.merge_target_default("main", [], "main"), "")
        only_remote = [fake("main", current=True), fake("origin/x", remote=True)]
        self.assertEqual(br.merge_target_default("main", only_remote, "main", cursor=only_remote[1]), "")

    def test_detached_head_takes_main(self):
        branches = [fake("main"), fake("feat")]
        self.assertEqual(br.merge_target_default("", branches, "main"), "main")


class TestTags(RepoTestBase):
    def test_no_tags(self):
        self.assertEqual(br.list_tags(self.repo), [])
        self.assertIsNone(br.latest_tag(self.repo))

    def test_lightweight_and_annotated_tags(self):
        self.sh("tag", "v1")
        self.commit("a.txt", "two\n", "second", T0 + DAY)
        self.sh("tag", "-a", "v2", "-m", "release two", stamp=T0 + 2 * DAY)
        tags = {t["name"]: t for t in br.list_tags(self.repo)}
        self.assertEqual(set(tags), {"v1", "v2"})
        self.assertFalse(tags["v1"]["annotated"])
        self.assertTrue(tags["v2"]["annotated"])
        self.assertEqual(tags["v1"]["at"], T0)
        self.assertEqual(tags["v2"]["at"], T0 + 2 * DAY)
        self.assertEqual(tags["v1"]["subject"], "first commit")
        self.assertEqual(tags["v2"]["subject"], "release two")
        # sha is always the commit the tag points at.
        self.assertEqual(tags["v2"]["sha"], self.sh("rev-parse", "v2^{commit}"))
        self.assertEqual(tags["v1"]["sha"], self.sh("rev-parse", "v1"))

    def test_slashes_in_a_tag_name(self):
        self.sh("tag", "rel/1.0")
        self.assertEqual(self.names(br.list_tags(self.repo)), ["rel/1.0"])

    def test_latest_tag_and_its_distance(self):
        self.sh("tag", "v1")
        self.assertEqual(br.latest_tag(self.repo), {"name": "v1", "distance": 0})
        self.commit("a.txt", "two\n", "second", T0 + DAY)
        self.commit("a.txt", "three\n", "third", T0 + 2 * DAY)
        self.assertEqual(br.latest_tag(self.repo), {"name": "v1", "distance": 2})
        self.sh("tag", "v2")
        self.assertEqual(br.latest_tag(self.repo), {"name": "v2", "distance": 0})

    def test_a_tag_on_another_branch_is_not_in_the_history(self):
        self.branch_from_main("side", T0 + DAY)
        self.sh("tag", "side-only")
        self.sh("switch", "-q", "main")
        self.commit("a.txt", "two\n", "second", T0 + 2 * DAY)
        self.assertIsNone(br.latest_tag(self.repo))
        self.assertEqual(self.names(br.list_tags(self.repo)), ["side-only"])

    def test_latest_tag_follows_head_not_the_newest_tag(self):
        self.sh("tag", "old")
        self.commit("a.txt", "two\n", "second", T0 + DAY)
        self.sh("tag", "new")
        self.sh("switch", "-q", "--detach", "old")
        self.assertEqual(br.latest_tag(self.repo), {"name": "old", "distance": 0})

    def test_sort_tags(self):
        tags = [{"name": "b", "at": 10}, {"name": "A", "at": 30}, {"name": "c", "at": 20}]
        self.assertEqual([t["name"] for t in br.sort_tags(tags, "newest")], ["A", "c", "b"])
        self.assertEqual([t["name"] for t in br.sort_tags(tags, "name")], ["A", "b", "c"])
        self.assertEqual([t["name"] for t in tags], ["b", "A", "c"])
        same = [{"name": "z", "at": 5}, {"name": "a", "at": 5}]
        self.assertEqual([t["name"] for t in br.sort_tags(same, "newest")], ["a", "z"])
        self.assertEqual(br.sort_tags(None, "newest"), [])


# ── write functions ────────────────────────────────────────────────────────

class WriteTestBase(RepoTestBase):
    """Write functions only ever run on a repo under the temp dir."""

    def w(self, func, cwd, *args, **kwargs):
        resolved = Path(cwd).resolve()
        self.assertTrue(str(resolved).startswith(str(self.root)), f"refusing to write in {cwd}")
        self.assertFalse((resolved / "sb").exists(), "this looks like the Sarban checkout")
        return func(cwd, *args, **kwargs)

    def two_branches(self):
        """main (a.txt) and feat (a.txt + feat.txt), one commit ahead; on feat."""
        self.branch_from_main("feat", T0 + DAY)


class TestSwitch(WriteTestBase):
    def test_local_by_name_and_by_dict(self):
        self.two_branches()
        res = self.w(br.switch_branch, self.repo, "main")
        self.assertEqual((res["ok"], res["branch"]), (True, "main"))
        self.assertEqual(self.current(), "main")
        feat = {b["name"]: b for b in br.list_branches(self.repo)}["feat"]
        res = self.w(br.switch_branch, self.repo, feat)
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.current(), "feat")

    def test_remote_with_a_local_twin_switches_to_the_twin(self):
        self.with_origin()
        self.sh("branch", "feat", "origin/feat", cwd=self.clone)
        self.sh("switch", "-q", "main", cwd=self.clone)
        remote = {b["name"]: b for b in br.list_branches(self.clone, remotes=True)}["origin/feat"]
        res = self.w(br.switch_branch, self.clone, remote)
        self.assertEqual((res["ok"], res["branch"]), (True, "feat"), res)
        self.assertEqual(self.sh("symbolic-ref", "--short", "HEAD", cwd=self.clone), "feat")

    def test_remote_without_a_local_twin_creates_a_tracking_branch(self):
        self.with_origin()
        self.assertNotIn("feat", self.names(br.list_branches(self.clone)))
        remote = {b["name"]: b for b in br.list_branches(self.clone, remotes=True)}["origin/feat"]
        res = self.w(br.switch_branch, self.clone, remote)
        self.assertEqual((res["ok"], res["branch"]), (True, "feat"), res)
        self.assertEqual(self.sh("symbolic-ref", "--short", "HEAD", cwd=self.clone), "feat")
        self.assertEqual(self.sh("rev-parse", "--abbrev-ref", "feat@{upstream}", cwd=self.clone),
                         "origin/feat")

    def test_an_unknown_branch_fails_with_gits_message(self):
        res = self.w(br.switch_branch, self.repo, "nope")
        self.assertFalse(res["ok"])
        self.assertIn("nope", res["message"])
        self.assertEqual(self.current(), "main")

    def test_no_name(self):
        res = self.w(br.switch_branch, self.repo, "")
        self.assertFalse(res["ok"])
        self.assertTrue(res["message"])

    def test_git_refuses_a_switch_that_would_lose_changes(self):
        self.two_branches()
        self.sh("switch", "-q", "main")
        self.commit("a.txt", "main edit\n", "edit a on main", T0 + 3 * DAY)
        self.sh("switch", "-q", "feat")
        (self.repo / "a.txt").write_text("my uncommitted edit\n")
        res = self.w(br.switch_branch, self.repo, "main")
        self.assertFalse(res["ok"])
        self.assertIn("a.txt", res["message"])
        self.assertEqual(self.current(), "feat")
        self.assertEqual((self.repo / "a.txt").read_text(), "my uncommitted edit\n")

    def test_an_edit_that_does_not_clash_goes_along(self):
        self.two_branches()
        (self.repo / "a.txt").write_text("my uncommitted edit\n")
        res = self.w(br.switch_branch, self.repo, "main")
        self.assertTrue(res["ok"], res)
        self.assertEqual((self.repo / "a.txt").read_text(), "my uncommitted edit\n")

    def test_a_switch_never_stashes(self):
        self.two_branches()
        (self.repo / "a.txt").write_text("edit\n")
        self.w(br.switch_branch, self.repo, "main")
        self.assertEqual(self.sh("stash", "list"), "")


class TestMerge(WriteTestBase):
    def merge_head_exists(self):
        return (self.repo / ".git" / "MERGE_HEAD").exists()

    def test_fast_forward(self):
        self.two_branches()
        feat_sha = self.sh("rev-parse", "feat")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"], res["source"], res["target"]),
                         (True, "done", "feat", "main"), res)
        self.assertTrue(res["fast_forward"])
        self.assertFalse(res["already"])
        self.assertEqual(self.current(), "main")
        self.assertEqual(self.sh("rev-parse", "main"), feat_sha)

    def test_true_merge_makes_a_merge_commit_with_two_parents(self):
        self.two_branches()
        self.sh("switch", "-q", "main")
        self.commit("m.txt", "main work\n", "work on main", T0 + 2 * DAY)
        self.sh("switch", "-q", "feat")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (True, "done"), res)
        self.assertFalse(res["fast_forward"])
        self.assertFalse(res["already"])
        self.assertEqual(self.current(), "main")
        self.assertEqual(len(self.sh("rev-list", "--parents", "-n1", "main").split()), 3)
        self.assertTrue((self.repo / "feat.txt").exists())
        self.assertTrue((self.repo / "m.txt").exists())

    def test_already_up_to_date(self):
        self.two_branches()
        self.sh("switch", "-q", "main")
        self.sh("merge", "-q", "feat")
        self.sh("switch", "-q", "feat")
        before = self.sh("rev-parse", "main")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (True, "done"), res)
        self.assertTrue(res["already"])
        self.assertFalse(res["fast_forward"])
        self.assertEqual(self.sh("rev-parse", "main"), before)
        self.assertEqual(self.current(), "main")

    def test_dirty_tracked_files_refuse_and_change_nothing(self):
        self.two_branches()
        (self.repo / "a.txt").write_text("edit\n")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (False, "refused"))
        self.assertIn("uncommitted", res["message"])
        self.assertEqual(self.current(), "feat")
        self.assertEqual(self.sh("stash", "list"), "")

    def test_untracked_files_do_not_block(self):
        self.two_branches()
        (self.repo / "scratch.txt").write_text("x")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertTrue(res["ok"], res)
        self.assertTrue((self.repo / "scratch.txt").exists())

    def test_refusals(self):
        self.two_branches()
        for target, why in (("feat", "other than the current"), ("", "other than the current"),
                            ("nope", "not a local branch")):
            res = self.w(br.merge_into, self.repo, target)
            self.assertEqual((res["ok"], res["stage"]), (False, "refused"), target)
            self.assertIn(why, res["message"])
            self.assertEqual(self.current(), "feat")

    def test_a_remote_branch_is_not_a_target(self):
        self.with_origin()
        self.sh("switch", "-q", "-c", "work", cwd=self.clone)
        res = self.w(br.merge_into, self.clone, "origin/feat")
        self.assertEqual((res["ok"], res["stage"]), (False, "refused"))
        res = self.w(br.merge_into, self.clone, {"name": "origin/feat", "remote": True})
        self.assertEqual((res["ok"], res["stage"]), (False, "refused"))
        self.assertEqual(self.sh("symbolic-ref", "--short", "HEAD", cwd=self.clone), "work")

    def test_detached_head_is_refused(self):
        self.two_branches()
        self.sh("switch", "-q", "--detach", "HEAD")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (False, "refused"))
        self.assertIn("Not on a branch", res["message"])
        self.assertEqual(res["source"], "")

    def test_a_merge_already_in_progress_is_refused(self):
        self.two_branches()
        (self.repo / ".git" / "MERGE_HEAD").write_text(self.sh("rev-parse", "HEAD") + "\n")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (False, "refused"))
        self.assertIn("already in progress", res["message"])

    def conflict(self):
        """feat and main both change a.txt; on feat."""
        self.sh("switch", "-q", "-c", "feat", stamp=T0 + DAY)
        self.commit("a.txt", "feat side\n", "feat edits a", T0 + DAY)
        self.sh("switch", "-q", "main")
        self.commit("a.txt", "main side\n", "main edits a", T0 + 2 * DAY)
        self.sh("switch", "-q", "feat")

    def test_conflict_is_left_in_place_and_can_be_aborted(self):
        self.conflict()
        feat_sha = self.sh("rev-parse", "feat")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (False, "conflict"), res)
        self.assertEqual(res["conflicts"], ["a.txt"])
        self.assertIn("CONFLICT", res["message"])
        self.assertEqual(self.current(), "main")
        self.assertTrue(br.merge_in_progress(self.repo))
        # a second merge is refused while this one waits
        again = self.w(br.merge_into, self.repo, "feat")
        self.assertEqual((again["stage"], again["ok"]), ("refused", False))
        out = self.w(br.abort_merge, self.repo, "feat")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.current(), "feat")
        self.assertFalse(br.merge_in_progress(self.repo))
        self.assertEqual(self.sh("rev-parse", "feat"), feat_sha)
        self.assertEqual(br.dirty_files(self.repo), [])
        self.assertEqual((self.repo / "a.txt").read_text(), "feat side\n")

    def test_conflict_left_in_place_keeps_the_target_checked_out(self):
        self.conflict()
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual(res["stage"], "conflict")
        self.assertEqual(self.current(), "main")
        self.assertTrue(self.merge_head_exists())
        self.assertIn("<<<<<<<", (self.repo / "a.txt").read_text())

    def test_abort_with_no_merge_fails_with_a_message(self):
        res = self.w(br.abort_merge, self.repo, "main")
        self.assertFalse(res["ok"])
        self.assertTrue(res["message"])

    def test_switch_stage_when_the_target_is_checked_out_elsewhere(self):
        self.two_branches()
        wt = self.root / "wt"
        self.sh("worktree", "add", "-q", str(wt), "main")
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (False, "switch"), res)
        self.assertTrue(res["message"])
        self.assertEqual(self.current(), "feat")

    def test_other_merge_failure_switches_back_to_the_source(self):
        self.sh("switch", "-q", "--orphan", "island")
        self.commit("island.txt", "x\n", "unrelated root", T0 + DAY)
        res = self.w(br.merge_into, self.repo, "main")
        self.assertEqual((res["ok"], res["stage"]), (False, "merge"), res)
        self.assertIn("unrelated histories", res["message"])
        self.assertEqual(self.current(), "island")
        self.assertFalse(br.merge_in_progress(self.repo))

    def test_nothing_is_pushed_or_stashed(self):
        self.with_origin()
        self.sh("switch", "-q", "-c", "work", cwd=self.clone)
        self.commit("w.txt", "w\n", "work", T0 + 3 * DAY, cwd=self.clone)
        remote_before = self.sh("rev-parse", "main", cwd=self.root / "origin.git")
        res = self.w(br.merge_into, self.clone, "main")
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.sh("rev-parse", "main", cwd=self.root / "origin.git"), remote_before)
        self.assertEqual(self.sh("stash", "list", cwd=self.clone), "")


class TestDeleteLocal(WriteTestBase):
    def test_delete_a_merged_branch(self):
        self.two_branches()
        self.sh("switch", "-q", "main")
        self.sh("merge", "-q", "--no-edit", "feat")
        res = self.w(br.delete_local_branch, self.repo, "feat")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["branch"], "feat")
        self.assertNotIn("feat", self.names(br.list_branches(self.repo)))
        self.assertFalse(res["unmerged"])

    def test_delete_unmerged_without_force_fails(self):
        self.two_branches()
        self.sh("switch", "-q", "main")
        res = self.w(br.delete_local_branch, self.repo, "feat")
        self.assertFalse(res["ok"])
        self.assertTrue(res["unmerged"])
        self.assertIn("feat", self.names(br.list_branches(self.repo)))

    def test_force_delete_unmerged(self):
        self.two_branches()
        self.sh("switch", "-q", "main")
        res = self.w(br.delete_local_branch, self.repo, "feat", force=True)
        self.assertTrue(res["ok"], res)
        self.assertNotIn("feat", self.names(br.list_branches(self.repo)))

    def test_cannot_delete_checked_out_branch(self):
        self.two_branches()
        res = self.w(br.delete_local_branch, self.repo, "feat")
        self.assertFalse(res["ok"])
        self.assertIn("checked-out", res["message"])
        self.assertIn("feat", self.names(br.list_branches(self.repo)))

    def test_cannot_delete_nonexistent_branch(self):
        res = self.w(br.delete_local_branch, self.repo, "nope")
        self.assertFalse(res["ok"])
        self.assertIn("not a local branch", res["message"])

    def test_no_name(self):
        res = self.w(br.delete_local_branch, self.repo, "")
        self.assertFalse(res["ok"])
        self.assertIn("No branch", res["message"])


class TestDeleteRemote(WriteTestBase):
    def test_delete_a_remote_branch(self):
        self.with_origin()
        res = self.w(br.delete_remote_branch, self.clone, "origin", "feat")
        self.assertTrue(res["ok"], res)
        remotes = self.names(br.list_branches(self.clone, remotes=True))
        self.assertNotIn("origin/feat", remotes)

    def test_delete_nonexistent_remote_branch_fails(self):
        self.with_origin()
        res = self.w(br.delete_remote_branch, self.clone, "origin", "nope")
        self.assertFalse(res["ok"])
        self.assertTrue(res["message"])

    def test_no_remote_or_branch(self):
        res = self.w(br.delete_remote_branch, self.repo, "", "feat")
        self.assertFalse(res["ok"])
        self.assertIn("No remote", res["message"])
        res = self.w(br.delete_remote_branch, self.repo, "origin", "")
        self.assertFalse(res["ok"])


# ── plain listing ──────────────────────────────────────────────────────────

class TestRender(RepoTestBase):
    def test_age_text(self):
        now = 1_000_000_000
        cases = [(0, ""), (now, "now"), (now - 59, "now"), (now - 60, "1m"),
                 (now - 3599, "59m"), (now - 3600, "1h"), (now - 2 * 3600, "2h"),
                 (now - 3 * 86400, "3d"), (now - 14 * 86400, "2w"), (now - 60 * 86400, "2mo"),
                 (now - 800 * 86400, "2y"), (now + 100, "now")]
        for when, want in cases:
            self.assertEqual(br.age_text(when, now), want, when)

    def test_render_branches_marks_the_current_one(self):
        self.branch_from_main("feat", T0 + DAY)
        text = br.render_branches(br.list_branches(self.repo), br.SORT_OPENED, now=T0 + 2 * DAY)
        first, second = text.splitlines()
        self.assertTrue(first.startswith("\u25cf feat  1d  Ann Author  work on feat"), first)
        self.assertTrue(second.startswith("  main  "), second)

    def test_render_tags_names_the_latest_tag(self):
        self.sh("tag", "v1")
        self.commit("a.txt", "two\n", "second", T0 + DAY)
        text = br.render_tags(br.list_tags(self.repo), br.latest_tag(self.repo),
                              "newest", now=T0 + 2 * DAY)
        lines = text.splitlines()
        self.assertEqual(lines[0], "Latest tag in history: v1 (1 commits before HEAD)")
        self.assertTrue(lines[1].startswith("\u25c6 v1  2d  first commit"), lines[1])

    def test_render_tags_none(self):
        self.assertEqual(br.render_tags([], None).splitlines(),
                         ["No tag in the history of HEAD", "No tags"])
        self.sh("tag", "v1")
        head = br.render_tags(br.list_tags(self.repo), br.latest_tag(self.repo)).splitlines()[0]
        self.assertEqual(head, "Latest tag in history: v1 (at HEAD)")


class TestCli(RepoTestBase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = br._main(["--dir", str(self.repo), *args])
        return code, out.getvalue()

    def test_default_listing(self):
        self.branch_from_main("feat", T0 + DAY)
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn("feat", out.splitlines()[0])

    def test_sort_and_remotes(self):
        self.with_origin()
        self.repo = self.clone
        code, out = self.run_cli("--sort", "name", "--remotes")
        self.assertEqual(code, 0)
        self.assertEqual([l.replace("\u25cf", " ").split()[0] for l in out.splitlines()],
                         ["main", "origin/feat", "origin/main"])

    def test_tags(self):
        self.sh("tag", "v1")
        code, out = self.run_cli("--tags")
        self.assertEqual(code, 0)
        self.assertIn("v1", out)
        self.assertTrue(out.startswith("Latest tag in history: v1"))

    def test_unknown_sort_is_an_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, _ = self.run_cli("--sort", "bogus")
        self.assertEqual(code, 2)
        self.assertIn("Unknown sort", err.getvalue())
        with contextlib.redirect_stderr(err):
            code, _ = self.run_cli("--tags", "--sort", "opened")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
