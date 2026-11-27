#!/usr/bin/env python3
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, ".devin", "skills", "dispatch-comment-fix", "scripts",
                      "dispatch_comment_fix.py")
FIXTURE = os.path.join(HERE, "fixtures", "pr-threads.json")
PR_URL = "https://github.com/my-org/my-backend/pull/4242"
CTRL = "\x07"


class DispatchTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="dcf-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, ".claude"))
        self.set_categories("# categories\n\nPR\nFIX\n")
        self.argv_file = os.path.join(self.root, "sb-argv.txt")
        self.sb = self.write_exec("sb", f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.argv_file}"\n'
                                        'echo "Launching: $*"\n')
        self.gh = self.write_exec("gh", f'#!/bin/sh\ncat "{FIXTURE}"\n')

    def write_exec(self, name, content):
        p = os.path.join(self.root, name)
        with open(p, "w") as f:
            f.write(content)
        os.chmod(p, 0o755)
        return p

    def set_categories(self, text):
        with open(os.path.join(self.root, ".claude", "agent-categories.txt"), "w") as f:
            f.write(text)

    def run_script(self, *args, gh=None):
        env = dict(os.environ, SB_ROOT=self.root, GH_BIN=gh or self.gh)
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True,
                              text=True, env=env, cwd=self.root)

    def recorded_argv(self):
        with open(self.argv_file) as f:
            return f.read().splitlines()

    def test_target_forms_parse_to_same_pr(self):
        for target in (f"{PR_URL}#discussion_r1001", PR_URL + "?foo=1#issuecomment-5",
                       "my-org/my-backend#4242"):
            r = self.run_script(target, "--list")
            self.assertEqual(r.returncode, 0, r.stderr)
            pr = json.loads(r.stdout)["pr"]
            self.assertEqual((pr["repo"], pr["number"]), ("my-org/my-backend", 4242))
        for bad in ("garbage", "https://example.com/x/y/pull/1", "my-backend#12"):
            r = self.run_script(bad)
            self.assertEqual(r.returncode, 1)
            self.assertIn("usage", r.stderr)

    def test_comment_url_selects_single_thread(self):
        r = self.run_script(f"{PR_URL}#discussion_r1001", "--print-prompt")
        self.assertEqual(r.returncode, 0, r.stderr)
        p = r.stdout
        self.assertIn(PR_URL, p)
        self.assertIn("(branch fix/PROJ-1-x → dev)", p)
        self.assertIn("GraphQL thread id: PRRT_1", p)
        self.assertIn("- alice: Please rename this helper.\n  It shadows the builtin.", p)
        self.assertIn("this review thread", p)
        self.assertNotIn("PRRT_2", p)
        self.assertNotIn("PRRT_3", p)
        self.assertNotIn(CTRL, p)
        self.assertNotIn("delete the repo", p)

    def test_resolved_thread_allowed_by_comment_url(self):
        r = self.run_script(f"{PR_URL}#discussion_r3001", "--print-prompt")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("(resolved)", r.stdout)
        self.assertIn("PRRT_3", r.stdout)

    def test_unknown_comment_fails(self):
        r = self.run_script(f"{PR_URL}#discussion_r999", "--print-prompt")
        self.assertEqual(r.returncode, 1)
        self.assertIn("comment not in any review thread", r.stderr)

    def test_ambiguous_exits_3_with_unresolved_list(self):
        r = self.run_script(PR_URL)
        self.assertEqual(r.returncode, 3)
        ids = [t["id"] for t in json.loads(r.stdout)["threads"]]
        self.assertEqual(ids, ["PRRT_1", "PRRT_2"])
        self.assertFalse(os.path.exists(self.argv_file))

    def test_all_bundles_threads(self):
        r = self.run_script(PR_URL, "--all", "--print-prompt")
        self.assertEqual(r.returncode, 0, r.stderr)
        p = r.stdout
        self.assertIn("GraphQL thread ids: PRRT_1, PRRT_2", p)
        self.assertIn("these review threads", p)
        self.assertIn("each thread", p)
        self.assertIn("Null check missing here.", p)
        self.assertNotIn(CTRL, p)
        self.assertIn("(outdated)", p)
        self.assertNotIn("PRRT_3", p)
        r = self.run_script(PR_URL, "--all")
        self.assertIn("Fix my-backend#4242 — 2 review threads", r.stdout)

    def test_path_filter(self):
        r = self.run_script(PR_URL, "--path", "a/b.py", "--print-prompt")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("PRRT_1", r.stdout)
        self.assertNotIn("PRRT_3", r.stdout)

    def test_thread_flag(self):
        r = self.run_script(PR_URL, "--thread", "PRRT_2", "--print-prompt")
        self.assertIn("GraphQL thread id: PRRT_2", r.stdout)
        r = self.run_script(PR_URL, "--thread", "PRRT_nope", "--print-prompt")
        self.assertEqual(r.returncode, 1)

    def test_list_json_and_original_line_fallback(self):
        r = self.run_script(PR_URL, "--list")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["pr"]["head_ref"], "fix/PROJ-1-x")
        by_id = {t["id"]: t for t in data["threads"]}
        self.assertEqual(set(by_id), {"PRRT_1", "PRRT_2"})
        self.assertEqual(by_id["PRRT_2"]["location"], "c.ts:7")
        self.assertEqual(by_id["PRRT_1"]["location"], "a/b.py:12")

    def test_devin_review_title(self):
        title = "🔴 Missing null check"
        data = json.loads(self.run_script(PR_URL, "--list").stdout)
        t2 = next(t for t in data["threads"] if t["id"] == "PRRT_2")
        self.assertEqual(t2["first_line"], title)
        target = f"{PR_URL}#discussion_r2001"
        self.assertEqual(self.run_script(target).returncode, 0)
        expected = f"Fix my-backend#4242 c.ts:7 — devin-ai-integration[bot]: {title}"[:60]
        self.assertEqual(self.recorded_argv()[2], expected)
        prompt = self.run_script(target, "--print-prompt").stdout
        self.assertIn("<!-- devin-review-comment", prompt)

    def test_launch_argv_and_prompt_file(self):
        r = self.run_script(f"{PR_URL}#discussion_r1001")
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = self.recorded_argv()
        self.assertEqual(argv[:2], ["bg", "FIX"])
        self.assertEqual(argv[-2], "--file")
        name = argv[2]
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.startswith("Fix my-backend#4242 a/b.py:12 — alice: "))
        path = argv[-1]
        self.assertTrue(path.startswith(os.path.join(self.root, "tmp") + os.sep))
        printed = self.run_script(f"{PR_URL}#discussion_r1001", "--print-prompt").stdout
        with open(path) as f:
            self.assertEqual(f.read(), printed)
        self.assertIn("Launching:", r.stdout)
        self.assertIn(f"Prompt: {path}", r.stdout)
        self.assertIn(f"Dispatched 1 thread(s) on {PR_URL} as [FIX] {name}", r.stdout)

    def test_category_and_devin_flags(self):
        self.set_categories("PR\n")
        self.run_script(f"{PR_URL}#discussion_r1001")
        self.assertEqual(self.recorded_argv()[:2], ["bg", "PR"])
        self.run_script(f"{PR_URL}#discussion_r1001", "--devin")
        self.assertEqual(self.recorded_argv()[:3], ["bg", "--devin", "PR"])
        self.run_script(f"{PR_URL}#discussion_r1001", "--category", "X")
        self.assertEqual(self.recorded_argv()[:2], ["bg", "X"])
        r = self.run_script(f"{PR_URL}#discussion_r1001", "--dry-run")
        self.assertIn("--dry-run", self.recorded_argv())
        self.assertNotIn("Dispatched", r.stdout)

    def test_print_prompt_launches_nothing(self):
        r = self.run_script(f"{PR_URL}#discussion_r1001", "--print-prompt")
        self.assertEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.argv_file))
        self.assertFalse(os.path.exists(os.path.join(self.root, "tmp")))

    def test_gh_failure(self):
        bad = self.write_exec("badgh", '#!/bin/sh\necho "boom: not authenticated" >&2\nexit 1\n')
        r = self.run_script(PR_URL, "--list", gh=bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("boom: not authenticated", r.stderr)


if __name__ == "__main__":
    unittest.main()
