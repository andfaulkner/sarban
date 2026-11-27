#!/usr/bin/env python3
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, ".devin", "skills", "fix-pr-loop", "scripts", "pr_state.py")
FIX = os.path.join(HERE, "fixtures")
PR_URL = "https://github.com/my-org/my-backend/pull/4242"

spec = importlib.util.spec_from_file_location("pr_state", SCRIPT)
pr_state = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_state)


def fixture(name):
    return os.path.join(FIX, f"pr-state-{name}.json")


class PureTest(unittest.TestCase):
    def test_parse_target(self):
        for t in (PR_URL, PR_URL + "?x=1", PR_URL + "#discussion_r5", PR_URL + "/files",
                  "my-org/my-backend#4242"):
            self.assertEqual(pr_state.parse_target(t), ("my-org", "my-backend", 4242), t)
        for t in ("nonsense", "https://github.com/my-org/my-backend/issues/3", "a/b#x"):
            self.assertIsNone(pr_state.parse_target(t), t)

    def test_clamp_interval(self):
        self.assertEqual(pr_state.clamp_interval(5, 120), 120)
        self.assertEqual(pr_state.clamp_interval(300, 120), 300)
        self.assertEqual(pr_state.clamp_interval(5, 0), 5)
        old = os.environ.pop("PR_STATE_MIN_INTERVAL", None)
        try:
            self.assertEqual(pr_state.clamp_interval(5), 120)
            os.environ["PR_STATE_MIN_INTERVAL"] = "0"
            self.assertEqual(pr_state.clamp_interval(5), 5)
        finally:
            os.environ.pop("PR_STATE_MIN_INTERVAL", None)
            if old is not None:
                os.environ["PR_STATE_MIN_INTERVAL"] = old

    def test_clamp_timeout(self):
        self.assertEqual(pr_state.clamp_timeout(1800), 1800)
        self.assertEqual(pr_state.clamp_timeout(99999), 3600)
        self.assertEqual(pr_state.clamp_timeout(-5), 0)

    def test_classify_check(self):
        cr = lambda status, conc: {"__typename": "CheckRun", "status": status, "conclusion": conc}
        sc = lambda state: {"__typename": "StatusContext", "state": state}
        cases = [
            (cr("IN_PROGRESS", None), "pending"), (cr("QUEUED", None), "pending"),
            (cr("COMPLETED", "SUCCESS"), "passing"), (cr("COMPLETED", "NEUTRAL"), "passing"),
            (cr("COMPLETED", "SKIPPED"), "skipped"), (cr("COMPLETED", "FAILURE"), "failing"),
            (cr("COMPLETED", "TIMED_OUT"), "failing"), (cr("COMPLETED", "CANCELLED"), "failing"),
            (cr("COMPLETED", "ACTION_REQUIRED"), "failing"), (cr("COMPLETED", "STALE"), "failing"),
            (cr("COMPLETED", "STARTUP_FAILURE"), "failing"),
            (sc("SUCCESS"), "passing"), (sc("PENDING"), "pending"), (sc("EXPECTED"), "pending"),
            (sc("ERROR"), "failing"), (sc("FAILURE"), "failing"),
        ]
        for node, want in cases:
            self.assertEqual(pr_state.classify_check(node), want, node)

    def test_thread_source(self):
        for login, want in [("devin-ai-integration[bot]", "devin"), ("unblocked", "unblocked"),
                            ("copilot-pull-request-reviewer[bot]", "github"),
                            ("dependabot[bot]", "bot"), ("alice", "human")]:
            self.assertEqual(pr_state.thread_source(login), want, login)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="prs-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.count_file = os.path.join(self.root, "count")

    def write_exec(self, name, content):
        p = os.path.join(self.root, name)
        with open(p, "w") as f:
            f.write(content)
        os.chmod(p, 0o755)
        return p

    def fake_gh(self, *names):
        """Serve fixtures in order, repeating the last; records call count."""
        branches = "".join(
            f'  {i + 1}) cat "{fixture(n)}";;\n' for i, n in enumerate(names[:-1]))
        script = (f'#!/bin/sh\nn=$(cat "{self.count_file}" 2>/dev/null || echo 0)\n'
                  f'n=$((n+1))\necho $n > "{self.count_file}"\ncase $n in\n{branches}'
                  f'  *) cat "{fixture(names[-1])}";;\nesac\n')
        return self.write_exec("gh", script)

    def calls(self):
        with open(self.count_file) as f:
            return int(f.read())

    def run_script(self, gh, *args):
        env = dict(os.environ, GH_BIN=gh, PR_STATE_MIN_INTERVAL="0")
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True,
                              text=True, env=env)

    def test_bad_target_exits_2(self):
        res = self.run_script(self.fake_gh("clean"), "not-a-pr")
        self.assertEqual(res.returncode, 2)
        self.assertIn("usage", res.stderr)

    def test_gh_failure_exits_2(self):
        gh = self.write_exec("gh_fail", "#!/bin/sh\necho boom >&2\nexit 1\n")
        res = self.run_script(gh, PR_URL)
        self.assertEqual(res.returncode, 2)
        self.assertIn("boom", res.stderr)

    def test_null_pr_exits_2(self):
        gh = self.write_exec("gh_null", '#!/bin/sh\necho \'{"data":{"repository":{"pullRequest":null}}}\'\n')
        res = self.run_script(gh, "my-org/my-backend#1")
        self.assertEqual(res.returncode, 2)
        self.assertIn("not found", res.stderr)

    def test_mixed(self):
        res = self.run_script(self.fake_gh("mixed"), PR_URL + "?foo=bar")
        self.assertEqual(res.returncode, 1)
        out = json.loads(res.stdout)
        self.assertEqual(out["pr"]["repo"], "my-org/my-backend")
        self.assertEqual(out["pr"]["number"], 4242)
        self.assertEqual(out["pr"]["head_sha"], "abc123def")
        self.assertEqual(out["pr"]["mergeable"], "CONFLICTING")
        c = out["checks"]
        self.assertEqual((c["total"], c["passing"], c["failing"], c["pending"], c["skipped"]),
                         (7, 3, 2, 1, 1))
        self.assertEqual(c["failing_names"], ["ci/legacy", "e2e"])
        self.assertEqual(c["pending_names"], ["build"])
        by_name = {f["name"]: f for f in c["failing_checks"]}
        self.assertTrue(by_name["e2e"]["required"])
        self.assertEqual(by_name["e2e"]["conclusion"], "FAILURE")
        self.assertEqual(by_name["ci/legacy"]["url"], "https://status/ci/legacy")
        t = out["threads"]
        self.assertEqual(t["unresolved"], 2)
        self.assertEqual(t["needs_action"], 1)
        self.assertEqual(t["by_source"], {"devin": 1, "unblocked": 0, "github": 0, "bot": 0,
                                          "human": 1})
        self.assertEqual(out["reviews"], {"changes_requested_by": ["alice"],
                                          "approved_by": ["carol"]})
        self.assertFalse(out["clean"])
        self.assertEqual(out["blockers"], ["conflicts", "checks_failing", "checks_pending",
                                           "threads_unresolved"])
        self.assertEqual(out["human_gates"], ["changes_requested"])
        self.assertEqual(out["waited_seconds"], 0)
        self.assertFalse(out["timed_out"])

    def test_clean(self):
        res = self.run_script(self.fake_gh("clean"), "my-org/my-backend#4242", "--pretty")
        self.assertEqual(res.returncode, 0)
        out = json.loads(res.stdout)
        self.assertTrue(out["clean"])
        self.assertEqual(out["blockers"], [])
        self.assertEqual(out["human_gates"], [])
        self.assertIn("\n", res.stdout.strip())

    def test_no_rollup(self):
        res = self.run_script(self.fake_gh("no-rollup"), PR_URL)
        self.assertEqual(res.returncode, 0)
        c = json.loads(res.stdout)["checks"]
        self.assertEqual((c["total"], c["passing"], c["failing"], c["pending"], c["skipped"]),
                         (0, 0, 0, 0, 0))

    def test_wait_until_checks_finish(self):
        res = self.run_script(self.fake_gh("pending", "clean"), PR_URL, "--wait",
                              "--interval", "1", "--timeout", "30")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.calls(), 2)
        out = json.loads(res.stdout)
        self.assertGreater(out["waited_seconds"], 0)
        self.assertFalse(out["timed_out"])
        self.assertIn("waiting: 1 pending", res.stderr)

    def test_wait_timeout(self):
        res = self.run_script(self.fake_gh("pending"), PR_URL, "--wait", "--interval", "1",
                              "--timeout", "1")
        self.assertEqual(res.returncode, 3)
        out = json.loads(res.stdout)
        self.assertTrue(out["timed_out"])
        self.assertEqual(out["blockers"], ["checks_pending"])


if __name__ == "__main__":
    unittest.main()
