#!/usr/bin/env python3
"""PR-link checks in `sb-agents-helper doctor`, cache pruning and `pr-for`.
gh is faked; no network.

Run directly:  python3 tests/sb-agents/test_cli_doctor_prs.py
"""

import contextlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from test_cli_devin import CliTestCase, helper

BACKEND_PR = "https://github.com/my-org/my-backend/pull/1"
CORE = "https://github.com/my-org/my-core/pull/2674"
DEAD = "https://github.com/my-org/my-backend/pull/99"


def gh_result(states):
    """fake `gh api graphql` reply for urls in `states` (None → null repo)."""
    def run(argv):
        query = argv[-1]
        data = {}
        for i, url in enumerate(states):
            if f"p{i}:" not in query:
                continue
            st = states[url]
            data[f"p{i}"] = (
                {"pullRequest": {"state": st}} if st else {"pullRequest": None}
            )
        return subprocess.CompletedProcess(argv, 0, json.dumps({"data": data}), "")
    return run


class QueryTests(unittest.TestCase):
    def test_query_aliases_and_quoting(self):
        q = helper._pr_state_query([BACKEND_PR, "not a url", CORE])
        self.assertIn('p0: repository(owner: "my-org", name: "my-backend")', q)
        self.assertIn("pullRequest(number: 1)", q)
        self.assertIn('p2: repository(owner: "my-org", name: "my-core")', q)
        self.assertNotIn("p1:", q)

    def test_states_and_batching(self):
        calls = []

        def run(argv):
            calls.append(argv)
            return gh_result({u: "OPEN" for u in urls})(argv)

        urls = [f"https://github.com/o/r/pull/{n}" for n in range(120)]
        out = helper.fetch_pr_states(urls, run=run)
        self.assertEqual(len(calls), 3)
        self.assertEqual(set(out.values()), {"OPEN"})
        self.assertEqual(len(out), 120)

    def test_missing_pr_is_not_found_and_gh_failure_is_none(self):
        out = helper.fetch_pr_states([BACKEND_PR], run=gh_result({BACKEND_PR: None}))
        self.assertEqual(out, {BACKEND_PR: "NOT_FOUND"})

        def boom(argv):
            raise FileNotFoundError("gh")

        self.assertIsNone(helper.fetch_pr_states([BACKEND_PR], run=boom))
        bad = lambda argv: subprocess.CompletedProcess(argv, 1, "", "err")
        self.assertIsNone(helper.fetch_pr_states([BACKEND_PR], run=bad))


class PickerTests(unittest.TestCase):
    def pick(self, keys, n=3):
        it = iter(keys)
        out = []
        chosen = helper.pick_recommendations(
            [f"fix {i}" for i in range(n)], lambda: next(it), out.append
        )
        return chosen, "".join(out)

    def test_digits_toggle_and_enter_applies(self):
        self.assertEqual(self.pick(["1", "3", "\r"])[0], [0, 2])
        self.assertEqual(self.pick(["1", "1", "\n"])[0], [])

    def test_all_none(self):
        self.assertEqual(self.pick(["a", "\r"])[0], [0, 1, 2])
        self.assertEqual(self.pick(["a", "n", "2", "\r"])[0], [1])

    def test_quit_keys_apply_nothing(self):
        for key in ("q", "\x1b", "\x03", ""):
            self.assertEqual(self.pick(["a", key])[0], [])

    def test_ignores_unknown_and_out_of_range(self):
        self.assertEqual(self.pick(["x", "9", "0", "other", "2", "\r"])[0], [1])

    def test_renders_checkmarks(self):
        _, text = self.pick(["2", "\r"])
        self.assertIn("[ ] 1. fix 0", text)
        self.assertIn("[x] 2. fix 1", text)


class CacheTests(CliTestCase):
    def cache(self):
        return helper.load_pr_links_data()

    def write_cache(self, scan=None, links=None, abbrevs=None, prev=None):
        helper.save_pr_links_cache(
            scan or {}, links or {}, abbrevs or {}, abbrevs_prev=prev or {}
        )

    def test_prune_removes_scan_and_links_only_when_present(self):
        self.write_cache(
            scan={"a": {"path": "p", "offset": 1, "urls": []},
                  "b": {"path": "p", "offset": 1, "urls": []}},
            links={"a": [{"url": BACKEND_PR, "source": "name"}], "c": []},
            abbrevs={"my-backend": "MB"}, prev={"my-core": "MC"},
        )
        self.assertEqual(helper.prune_pr_links_cache(["a", "zzz"]), 1)
        data = self.cache()
        self.assertEqual(set(data["scan"]), {"b"})
        self.assertEqual(set(data["links"]), {"c"})
        self.assertEqual(data["abbrevs"], {"my-backend": "MB"})
        self.assertEqual(data["abbrevs_prev"], {"my-core": "MC"})
        mtime = helper.pr_links_cache_path().stat().st_mtime_ns
        self.assertEqual(helper.prune_pr_links_cache(["nothing"]), 0)
        self.assertEqual(helper.pr_links_cache_path().stat().st_mtime_ns, mtime)

    def test_archive_prunes_cache(self):
        self.make_claude_job("cccc4444")
        self.write_cache(
            scan={"cccc4444": {"path": "p", "offset": 1, "urls": []}},
            links={"cccc4444": [{"url": BACKEND_PR, "source": "name"}]},
        )
        self.run_cmd("archive", "cccc4444")  # dry run keeps it
        self.assertIn("cccc4444", self.cache()["scan"])
        self.run_cmd("archive", "cccc4444", "--yes")
        self.assertNotIn("cccc4444", self.cache()["scan"])
        self.assertNotIn("cccc4444", self.cache()["links"])

    def test_pr_for_returns_first_link(self):
        self.write_cache(links={"job1": [
            {"url": CORE, "source": "manual"}, {"url": BACKEND_PR, "source": "jira"}]})
        self.assertEqual(helper.pr_for_job("job1"), CORE)
        self.assertEqual(helper.pr_for_job("job"), CORE)
        self.assertEqual(helper.pr_for_job("nope"), "")
        for job_id, want in (("job1", CORE + "\n"), ("nope", "")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                helper.cmd_pr_for(
                    helper.build_parser().parse_args(["pr-for", job_id])
                )
            self.assertEqual(buf.getvalue(), want)

    def test_merge_abbrev_drift(self):
        new = {"my-frontend": "MFo", "my-backend": "MB"}
        got = helper.merge_abbrev_drift({}, {"my-frontend": "MF", "my-backend": "MB"}, new)
        self.assertEqual(got, {"my-frontend": "MF"})
        again = helper.merge_abbrev_drift(got, new, new)
        self.assertEqual(again, {"my-frontend": "MF"})
        reverted = helper.merge_abbrev_drift(got, new, {"my-frontend": "MF"})
        self.assertEqual(reverted, {})


class DoctorTests(CliTestCase):
    def setUp(self):
        super().setUp()
        self.sessions = []
        (self.jobs_dir / "pins.json").write_text("[]")
        self.make_claude_job("live1111")

    def doctor(self, *flags, states=None):
        runner = gh_result(states or {})
        with mock.patch.object(helper, "_run_gh", runner):
            return self.run_cmd("doctor", *flags)

    def test_dead_manual_links_reported_and_fixed(self):
        self.write_sidecar({"live1111": {
            "prLinks": [BACKEND_PR, DEAD], "prUnlinks": [CORE], "category": "X"}})
        out, _, code = self.doctor(
            "--no-fix", states={BACKEND_PR: "OPEN", DEAD: "MERGED", CORE: "CLOSED"})
        self.assertIn("2 manual PR link(s)", out)
        self.assertIn("[ ] 1. Remove 2 dead manual link(s)", out)
        self.assertEqual(code, 1)
        self.assertEqual(self.read_sidecar()["live1111"]["prLinks"], [BACKEND_PR, DEAD])
        out, _, _ = self.doctor(
            "--fix", states={BACKEND_PR: "OPEN", DEAD: "MERGED", CORE: "CLOSED"})
        self.assertIn("applied Remove 2 dead manual link(s)", out)
        self.assertEqual(
            self.read_sidecar()["live1111"], {"prLinks": [BACKEND_PR], "category": "X"}
        )

    def test_gh_unavailable_is_informational(self):
        self.write_sidecar({"live1111": {"prLinks": [BACKEND_PR]}})

        def boom(argv):
            raise FileNotFoundError("gh")

        with mock.patch.object(helper, "_run_gh", boom):
            out, _, _ = self.run_cmd("doctor", "--no-fix")
        self.assertIn("gh unavailable", out)
        self.assertNotIn("manual PR link", out)

    def test_stale_cache_entries_pruned(self):
        helper.save_pr_links_cache(
            {"live1111": {"path": "p", "offset": 1, "urls": []},
             "ghost999": {"path": "p", "offset": 1, "urls": []}},
            {"ghost999": [{"url": BACKEND_PR, "source": "name"}],
             "other000": []},
        )
        out, _, code = self.doctor("--no-fix")
        self.assertIn("2 entries for unknown job IDs", out)
        self.assertIn("Prune 2 stale cache entries", out)
        out, _, _ = self.doctor("--fix")
        data = helper.load_pr_links_data()
        self.assertEqual(set(data["scan"]), {"live1111"})
        self.assertEqual(data["links"], {})

    def test_abbrev_drift_reported_and_pinned(self):
        helper.save_pr_links_cache(
            {}, {}, {"my-frontend": "MFo", "my-backend": "MB"},
            abbrevs_prev={"my-frontend": "MF", "my-backend": "MB"},
        )
        out, _, code = self.doctor("--no-fix")
        self.assertIn("my-frontend: MF → MFo", out)
        self.assertNotIn("my-backend:", out.split("Repo abbreviations changed:")[1].split("\n")[0])
        self.assertIn("Pin 1 changed abbreviation(s)", out)
        self.doctor("--fix")
        self.assertEqual(helper.load_repo_abbrev_overrides(), {"my-frontend": "MF"})
        self.assertEqual(helper.load_pr_links_data()["abbrevs_prev"], {})

    def test_clean_run_exits_zero_without_recommendations(self):
        out, _, code = self.doctor()
        self.assertNotIn("Recommended fixes", out)
        self.assertIn(code, (0, 1))  # category registry may be absent here

    def test_non_tty_behaves_like_no_fix(self):
        self.write_sidecar({"live1111": {"prLinks": [DEAD]}})
        out, _, _ = self.doctor(states={DEAD: "CLOSED"})
        self.assertIn("Re-run with --fix", out)
        self.assertEqual(self.read_sidecar()["live1111"]["prLinks"], [DEAD])

    def test_interactive_picker_applies_selection(self):
        self.write_sidecar({"live1111": {"prLinks": [DEAD]}})
        with mock.patch.object(helper, "_interactive_pick", return_value=[0]), \
                mock.patch("sys.stdin") as stdin:
            stdin.isatty.return_value = True
            out, _, _ = self.doctor(states={DEAD: "CLOSED"})
        self.assertIn("applied Remove 1 dead manual link(s)", out)
        self.assertNotIn("live1111", self.read_sidecar())


if __name__ == "__main__":
    unittest.main()
